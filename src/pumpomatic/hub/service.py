"""Platform-neutral bot logic. Chat adapters call in; this decides what happens.

The Telegram and Discord adapters call the same methods. A person can link their
Telegram and Discord identities into one account with /link.
"""

from __future__ import annotations

import asyncio
import base64
import logging
import secrets
import time
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass

from pumpomatic.core import protocol as p
from pumpomatic.core.adapter import ChatAdapter, Identity, Toast
from pumpomatic.core.panel import (
    REFRESH,
    Button,
    PanelView,
    build_controls,
    decode_token,
    format_liters,
    render_panel,
    stats_lines,
)

from .devices import CODE_ALPHABET, PAIRING_TTL, DeviceHub, DeviceOffline
from .store import Device, Panel, Store
from .wording import BAD_SECONDS, POPPED, result_text

logger = logging.getLogger(__name__)
EDIT_GAP_SECONDS = 1.0  # Minimum pause between edits of one panel (Telegram and Discord rate limits).
TOAST_WAIT_SECONDS = 3.0  # How long a press waits for the agent before answering "sent".
PAIR_ATTEMPTS = 5  # Per identity per PAIR_WINDOW.
PAIR_WINDOW = 60.0
PANEL_ID_ALPHABET = "abcdefghijkmnpqrstuvwxyz23456789"
STATS_TOP = 10  # Pumpers listed by /stats.
MAX_NOTE_LENGTH = 40  # /pump message, as in v2.
LINK_TTL = 600.0  # Seconds a /link code stays valid.
MAX_LINK_CODES = 1000  # Live /link codes. Stops a script from filling memory.
UNPAIR_PREFIX = "u:"  # Picker buttons carry "u:<device id>". Panel buttons start with "p:".
MAX_UNPAIR_BUTTONS = 5  # Discord shows at most 5 rows of buttons.
PLATFORM_NAMES = {"telegram": "Telegram", "discord": "Discord"}
NO_PANELS = "No lab bench in this chat yet. Ask the pump's owner to set one up with /panel."


def platform_name(platform: str) -> str:
    return PLATFORM_NAMES.get(platform, platform.title())


@dataclass(frozen=True, slots=True)
class LinkCode:
    account_id: int
    platform: str  # Where it was issued. It must be redeemed on another platform.
    expires: float  # time.monotonic()


class Service:
    def __init__(
        self,
        store: Store,
        devices: DeviceHub,
        *,
        press_cooldown: float = 1.0,
        allowed_owners: dict[str, frozenset[str]] | None = None,
    ) -> None:
        self.store = store
        # platform -> user ids allowed to pair. With none at all, anyone may pair. Otherwise
        # a person may pair if any of their linked identities is listed for its platform.
        self.allowed_owners = {k: v for k, v in (allowed_owners or {}).items() if v}
        self.devices = devices
        self.press_cooldown = press_cooldown
        self.adapters: dict[str, ChatAdapter] = {}
        self._last_press: dict[tuple[str, str, str], float] = {}
        self._pair_attempts: dict[tuple[str, str], deque[float]] = defaultdict(deque)  # Also /link CODE.
        self._link_codes: dict[str, LinkCode] = {}
        self._dirty: set[str] = set()  # Panel ids waiting for an edit.
        self._refresher: dict[str, asyncio.Task] = {}
        self._tasks: set[asyncio.Task] = set()
        self._closing = False
        devices.on_change = self.device_changed
        devices.on_stats_change = self.push_stats
        devices.on_popped = self.popped

    def add_adapter(self, adapter: ChatAdapter) -> None:
        self.adapters[adapter.platform] = adapter

    # ---- commands ---------------------------------------------------------

    def pair(self, who: Identity, code: str) -> str:
        if self._throttled(who):
            return "That's a lot of attempts. Wait a minute, then try again. Easy does it."
        if not self.may_pair(who):
            logger.info("Refused /pair from %s (%s %s): not in owner_ids", who.name, who.platform, who.user_id)
            return (
                "This hub only pairs pumps for its owners. If you're one on another platform, send /link there "
                f"and redeem the code here. Otherwise send the hub's admin your {platform_name(who.platform)} "
                f"user id, {who.user_id}, and ask them to add it."
            )
        if not code:
            return "I need the code your agent shows: /pair CODE"
        account = self.store.account_for(who)
        device = self.devices.claim(code, account, who.name)
        if device is None:
            return (
                "That code is unknown or has expired. Codes only last "
                f"{PAIRING_TTL / 60:.0f} minutes. Restart the agent to get a fresh one, then send /pair CODE again."
            )
        return (
            f"🦝 “{device.name}” is paired. Send /panel in any chat to put it on the bench. "
            f"Let's see how much pressure it can take. Hold still, {who.name}, you overachiever. 😏"
        )

    def may_pair(self, who: Identity) -> bool:
        if not self.allowed_owners:
            return True
        account = self.store.account_for(who, create=False)
        identities = self.store.identities_of(account) if account else [who]
        return any(i.user_id in self.allowed_owners.get(i.platform, ()) for i in identities)

    def list_devices(self, who: Identity) -> str:
        account = self.store.account_for(who, create=False)
        devices = self.store.devices_of(account) if account else []
        lines = (
            [f"🦝 Your apparatus, {who.name}:"]
            if devices
            else ["Your bench is empty. Start the agent and send /pair CODE here, and I'll fill it with something fun. 🦝"]
        )
        for device in devices:
            online = "🟢 online" if self.devices.is_online(device.id) else "🔴 offline"
            lines.append(f"• {device.name} — {online}")
        if linked := self._linked_identities(account, who):
            lines += ["", "Linked: " + ", ".join(f"{i.name} on {platform_name(i.platform)}" for i in linked)]
        return "\n".join(lines)

    # ---- account linking ---------------------------------------------------

    def link(self, who: Identity, code: str = "") -> str:
        """/link issues a code; /link CODE on another platform joins that identity to the issuer's account.

        Whoever redeems a code gets the issuer's pumps, so adapters must only show
        a fresh code to its owner (Telegram: private chat; Discord: ephemeral).
        """
        self._expire_link_codes()
        if not code:
            if len(self._link_codes) >= MAX_LINK_CODES:
                return "Too many link codes are waiting. Try again in a few minutes."
            account = self.store.account_for(who)
            for stale in [c for c, pending in self._link_codes.items() if pending.account_id == account]:
                del self._link_codes[stale]  # One live code per account.
            code = self._new_link_code()
            self._link_codes[code] = LinkCode(account, who.platform, time.monotonic() + LINK_TTL)
            other = " or ".join(platform_name(p) for p in PLATFORM_NAMES if p != who.platform)
            return (
                f"Your link code: {code}\n\n"
                f"Within {LINK_TTL / 60:.0f} minutes, send /link {code} to me from your {other} account. "
                "Keep it to yourself: whoever sends it gets control of your pumps. 🦝"
            )

        if self._throttled(who):
            return "Too many attempts. Wait a minute and try again."
        code = code.strip().upper()
        pending = self._link_codes.get(code)
        if pending is None:
            return "That link code is unknown or expired. Send /link on your other account for a new one."
        if pending.platform == who.platform:
            return f"Send this code from your account on another platform, not from {platform_name(who.platform)}."
        mine = self.store.account_for(who, create=False)
        if mine == pending.account_id:
            return "These accounts are already linked."
        theirs = self.store.identities_of(pending.account_id)
        ours = self.store.identities_of(mine) if mine else [who]
        clash = {i.platform for i in theirs} & {i.platform for i in ours}
        if clash:
            names = " and ".join(platform_name(p) for p in sorted(clash))
            return (
                f"Both accounts already have a {names} identity, and an account can have only one per platform. "
                "Send /unlink from the one you want to split off, then link again."
            )
        del self._link_codes[code]
        mine = mine or self.store.account_for(who)
        self.store.merge_accounts(keep=pending.account_id, absorb=mine)
        logger.info("Linked %s (%s %s) into account %d", who.name, who.platform, who.user_id, pending.account_id)
        everyone = " and ".join(f"{i.name} on {platform_name(i.platform)}" for i in self.store.identities_of(pending.account_id))
        return (
            f"Linked. {everyone} are now one account. "
            "Your pumps, owner buttons and stats work from each. One set of lab notes, you overachiever. 🦝"
        )

    def unlink(self, who: Identity) -> str:
        account = self.store.account_for(who, create=False)
        others = self._linked_identities(account, who)
        if not others:
            return "This account isn't linked to any other."
        self.store.detach_identity(who)
        keepers = " and ".join(f"{i.name} on {platform_name(i.platform)}" for i in others)
        return f"Unlinked. Any pumps stay with {keepers}. This {platform_name(who.platform)} account no longer controls them."

    def _linked_identities(self, account: int | None, who: Identity) -> list[Identity]:
        if not account:
            return []
        return [i for i in self.store.identities_of(account) if (i.platform, i.user_id) != (who.platform, who.user_id)]

    def _new_link_code(self) -> str:
        while True:
            code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))
            if code not in self._link_codes:
                return code

    def _expire_link_codes(self) -> None:
        now = time.monotonic()
        for code in [c for c, pending in self._link_codes.items() if pending.expires < now]:
            del self._link_codes[code]

    def _throttled(self, who: Identity) -> bool:
        """Count an attempt at /pair or /link CODE. True once there were too many lately."""
        attempts = self._pair_attempts[(who.platform, who.user_id)]
        now = time.monotonic()
        while attempts and attempts[0] < now - PAIR_WINDOW:
            attempts.popleft()
        if len(attempts) >= PAIR_ATTEMPTS:
            return True
        attempts.append(now)
        return False

    def device_summary(self, who: Identity) -> list[tuple[str, bool]]:
        """(name, online) for each of the caller's devices. Doesn't create an account."""
        account = self.store.account_for(who, create=False)
        return [(d.name, self.devices.is_online(d.id)) for d in self.store.devices_of(account)] if account else []

    def unpair(self, who: Identity, name: str) -> str:
        device, error = self._pick_device(who, name)
        if device is None:
            return error
        return self._remove_device(device)

    def _remove_device(self, device: Device) -> str:
        for panel in self.store.open_panels(device.id):
            self._close_panel(panel, f"🎛 {device.name} has left the lab. This panel no longer works.")
        self.devices.disconnect(device.id)
        self.store.delete_device(device.id)
        return f"“{device.name}” has left the lab. To bring it back, pair its agent again."

    def unpair_picker(self, who: Identity) -> PanelView | str:
        """/unpair with no name: a button per device. A plain message when there is nothing to pick."""
        account = self.store.account_for(who, create=False)
        devices = self.store.devices_of(account) if account else []
        if not devices:
            return "You have no devices. Start the agent and send me /pair CODE privately."
        names = [d.name.lower() for d in devices]
        lines, rows = ["Which piece of equipment leaves the lab?"], []
        for device in devices[:MAX_UNPAIR_BUTTONS]:
            tail = f" …{device.id[-4:]}" if names.count(device.name.lower()) > 1 else ""
            status = "🟢 online" if self.devices.is_online(device.id) else "⚫ offline"
            lines.append(f"• {device.name} — {status}{f' (id{tail})' if tail else ''}")
            rows.append([Button(f"🗑 {device.name}{tail}", UNPAIR_PREFIX + device.id, "admin")])
        if len(devices) > MAX_UNPAIR_BUTTONS:
            lines.append("More devices than buttons. Use /unpair NAME for the rest.")
        return PanelView("\n".join(lines), rows)

    def _press_unpair(self, who: Identity, device_id: str) -> Toast:
        device = self.store.device(device_id)
        if device is None:
            return Toast("That one has already left the lab.", alert=True)
        if self.store.account_for(who, create=False) != device.account_id:
            return Toast("That isn't your device.", alert=True)
        return Toast(self._remove_device(device), alert=True)

    def stats(self, who: Identity, chat_id: str, name: str = "") -> str:
        """Stats for the device(s) with a panel in this chat, else the caller's own device."""
        devices = []
        if not name:
            seen = set()
            for panel in self.store.open_panels_in_chat_any(who.platform, chat_id):
                if panel.device_id not in seen and (device := self.store.device(panel.device_id)):
                    seen.add(device.id)
                    devices.append(device)
        if not devices:
            device, error = self._pick_device(who, name)
            if device is None:
                return error
            devices = [device]
        blocks = []
        for device in devices:
            stats = self.store.stats(device.id, top=STATS_TOP)
            since = time.strftime("%Y-%m-%d %H:%M", time.localtime(stats.since)) if stats.since else "the start"
            blocks.append(
                "\n".join([f"📊 {device.name}, since {since}", f"Runs: {stats.runs}", *stats_lines(stats, top=STATS_TOP)])
            )
        return "\n\n".join(blocks)

    def reset_stats(self, who: Identity, name: str = "") -> str:
        device, error = self._pick_device(who, name)
        if device is None:
            return error
        self.store.reset_stats(device.id)
        self.device_changed(device.id)
        self.push_stats(device.id)
        return (
            f"A clean page in the lab notebook: stats for “{device.name}” now count from zero. "
            "Earlier runs are kept but no longer shown."
        )

    async def publish_panel(self, who: Identity, chat_id: str, name: str = "") -> str | None:
        """Post a panel in this chat. Returns an error message, or None on success."""
        device, error = self._pick_device(who, name)
        if device is None:
            return error
        adapter = self.adapters[who.platform]
        conn = self.devices.connection(device.id)
        if conn is None:
            return f"“{device.name}” is offline. Start its agent, and I'll be waiting."
        panel_id = "".join(secrets.choice(PANEL_ID_ALPHABET) for _ in range(8))
        controls = build_controls(conn.actions)
        view = render_panel(panel_id, device.name, True, controls, conn.state, self.store.stats(device.id))
        message_id = await adapter.send_panel(chat_id, view)
        for old in self.store.open_panels_in_chat(device.id, who.platform, chat_id):
            self._close_panel(old, f"🎛 {device.name} has moved to a newer panel. Use the one below.")
        self.store.add_panel(Panel(panel_id, device.id, who.platform, chat_id, message_id, controls))
        return None

    # ---- button presses ---------------------------------------------------

    async def press(self, who: Identity, token: str) -> Toast:
        if token.startswith(UNPAIR_PREFIX):
            return self._press_unpair(who, token[len(UNPAIR_PREFIX):])
        decoded = decode_token(token)
        panel = self.store.panel(decoded[0]) if decoded else None
        if panel is None or decoded[1] >= len(panel.controls):
            return Toast("This bench has been cleared. Ask the owner to post a new /panel.", alert=True)
        control = panel.controls[decoded[1]]
        device = self.store.device(panel.device_id)
        if device is None:
            return Toast("This device was removed.", alert=True)
        if control.action == REFRESH:
            self._schedule_refresh(panel.id)
            return Toast("")

        if control.admin_only and self.store.account_for(who, create=False) != device.account_id:
            return Toast("Only the pump's owner can use that one. Hands off the controls. 😉", alert=True)
        return await self._dispatch(panel, device, who, control.action, control.arg)

    async def pump(self, who: Identity, chat_id: str, args: list[str], reply_to: str | None = None) -> str:
        """/pump [@owner | all] <seconds> [message]: queue a custom run, like v2's /add.

        Which pump: an explicit target (@owner or all), else the panel the command
        replies to, else the chat's only pump. With several pumps and nothing to go
        on, refuse: guessing would switch the wrong hardware.
        """
        usage = "Tell me how long: /pump [@owner | all] <seconds> [message], for example /pump 5 here we go"
        target = None
        if args and (args[0].lower() == "all" or args[0].startswith("@")):
            target, args = args[0].lower(), args[1:]
        if not args:
            return usage
        try:
            seconds = float(args[0])
        except ValueError:
            return usage
        note = " ".join(" ".join(args[1:]).split())[:MAX_NOTE_LENGTH]  # One line, like v2.

        panels = self.store.open_panels_in_chat_any(who.platform, chat_id)
        if not panels:
            return NO_PANELS
        by_device, names = self._pumps_here(panels)
        listed = ", ".join(sorted(names.values()))

        if target == "all":
            chosen = list(by_device.values())
        elif target:
            chosen = [pl for d, pl in by_device.items() if self._owned_by(d, who.platform, target)]
            if not chosen:
                return f"{target} has no pump in this chat. Pumps here: {listed}."
            if len(chosen) > 1:
                mine = ", ".join(sorted(names[pl.device_id] for pl in chosen))
                return f"{target} has several pumps here ({mine}). Reply to the panel of the one you want with /pump."
        elif replied := [pl for pl in panels if reply_to and pl.message_id == reply_to]:
            chosen = replied[:1]
        elif len(by_device) == 1:
            chosen = list(by_device.values())
        else:
            return (
                f"So many pumps, so little time. There are several here ({listed}): "
                "reply to the panel of the one you want with /pump, or use /pump @owner or /pump all."
            )

        return await self._pump_chosen(chosen, names, who, seconds, note)

    async def pump_on(self, who: Identity, chat_id: str, seconds: float, note: str = "", device: str = "") -> str:
        """/pump with the pump picked up front (Discord's slash command, which can't be a reply).

        device: a device id from pump_choices, a device name, "all", or empty for the chat's only pump.
        """
        note = " ".join(note.split())[:MAX_NOTE_LENGTH]
        panels = self.store.open_panels_in_chat_any(who.platform, chat_id)
        if not panels:
            return NO_PANELS
        by_device, names = self._pumps_here(panels)
        listed = ", ".join(sorted(names.values()))
        wanted = device.strip().lower()
        if wanted == "all":
            chosen = list(by_device.values())
        elif wanted:
            chosen = [pl for d, pl in by_device.items() if d == device.strip()] or [
                pl for d, pl in by_device.items() if names[d].lower() == wanted
            ]
            if not chosen:
                return f"I don't see a pump called “{device}” in this chat. Pumps here: {listed}."
            if len(chosen) > 1:
                return f"Several pumps here are called “{device}”. Pick one from the list."
        elif len(by_device) == 1:
            chosen = list(by_device.values())
        else:
            return (
                f"So many pumps, so little time. There are several here ({listed}): "
                "pick one with the device option, or choose all."
            )
        return await self._pump_chosen(chosen, names, who, seconds, note)

    def pump_choices(self, platform: str, chat_id: str) -> list[tuple[str, str]]:
        """(value, label) for each pump with a panel in this chat, plus "all" when there are several."""
        by_device, names = self._pumps_here(self.store.open_panels_in_chat_any(platform, chat_id))
        choices = []
        for device_id in by_device:
            device = self.store.device(device_id)
            owner = ""
            if device:
                owners = self.store.identity_names(device.account_id, platform) or [self.store.account_name(device.account_id)]
                owner = f" ({owners[0]})"
            choices.append((device_id, f"{names[device_id]}{owner}"))
        if len(choices) > 1:
            choices.insert(0, ("all", "All pumps here"))
        return choices

    def _pumps_here(self, panels: list[Panel]) -> tuple[dict[str, Panel], dict[str, str]]:
        by_device = {panel.device_id: panel for panel in panels}  # Newest panel per pump.
        names = {d: (dev.name if (dev := self.store.device(d)) else "?") for d in by_device}
        return by_device, names

    async def _pump_chosen(
        self, chosen: list[Panel], names: dict[str, str], who: Identity, seconds: float, note: str
    ) -> str:
        results = [(names[pl.device_id], await self._pump_one(pl, who, seconds, note)) for pl in chosen]
        if len(results) == 1:
            return results[0][1]
        return "\n".join(f"• {text}" if text.startswith(name) else f"• {name}: {text}" for name, text in results)

    def _owned_by(self, device_id: str, platform: str, target: str) -> bool:
        device = self.store.device(device_id)
        return bool(device) and target in {n.lower() for n in self.store.identity_names(device.account_id, platform)}

    async def _pump_one(self, panel: Panel, who: Identity, seconds: float, note: str) -> str:
        device = self.store.device(panel.device_id)
        if device is None:
            return "This pump was removed."
        conn = self.devices.connection(device.id)
        if conn is None:
            return f"{device.name} is offline."
        durations = [float(arg) for spec in conn.actions if spec.id == "pump" for arg in spec.args]
        if not durations:
            return f"{device.name} has no pump."
        longest = max(durations)
        if not 0 < seconds <= longest:
            return BAD_SECONDS.format(max=longest)
        toast = await self._dispatch(panel, device, who, "pump", f"{seconds:g}", note)
        return toast.text

    async def _dispatch(
        self, panel: Panel, device: Device, who: Identity, action: str, arg: str | None, note: str = ""
    ) -> Toast:
        """Send one action to the pump, with the per-person cooldown. Shared by buttons and /pump."""
        key = (panel.id, who.platform, who.user_id)
        now = time.monotonic()
        last = self._last_press.get(key)
        # A first press never waits. (Not .get(key, 0): the monotonic clock starts near 0 at boot.)
        wait = 0 if last is None else last + self.press_cooldown - now
        if wait > 0:
            return Toast(f"Patience: try again in {wait:.0f}s." if wait >= 1 else "Patience.")
        self._last_press[key] = now

        account = self.store.account_for(who, create=False)
        run = p.Run(
            request_id=uuid.uuid4().hex,
            action=action,
            arg=arg,
            note=note,
            requester=p.Requester(
                platform=who.platform, user_id=who.user_id, name=who.name, account=str(account) if account else None
            ),
        )
        try:
            future = await self.devices.send_run(device.id, run)
        except DeviceOffline:
            return Toast(f"{device.name} is offline.", alert=True)
        try:
            result = await asyncio.wait_for(asyncio.shield(future), TOAST_WAIT_SECONDS)
        except DeviceOffline:
            return Toast(f"{device.name} went offline.", alert=True)
        except TimeoutError:
            # Slow action: answer now, post the outcome to the chat when it arrives.
            future.add_done_callback(lambda f: self._spawn(self._deliver_late(panel, who, f)))
            return Toast("Sent to the pump. If it goes wrong, I'll say so here.")
        self._spawn(self._deliver(panel, who, result))
        return Toast(result_text(result), alert=not result.ok)

    async def _deliver_late(self, panel: Panel, who: Identity, future: asyncio.Future[p.Result]) -> None:
        adapter = self.adapters.get(panel.platform)
        try:
            result = future.result()
        except DeviceOffline:
            return
        except TimeoutError as exc:
            if adapter:
                await adapter.send_text(panel.chat_id, f"⚠️ {who.name}: {exc}", reply_to=panel.message_id)
            return
        if not result.ok and adapter:
            await adapter.send_text(panel.chat_id, f"⚠️ {who.name}: {result_text(result)}", reply_to=panel.message_id)
        await self._deliver(panel, who, result)

    async def _deliver(self, panel: Panel, who: Identity, result: p.Result) -> None:
        """Post what the press produced beyond the toast: currently, photos."""
        adapter = self.adapters.get(panel.platform)
        if adapter and result.photo_b64:
            photo = base64.b64decode(result.photo_b64)
            await adapter.send_photo(panel.chat_id, photo, f"📸 for {who.name}", reply_to=panel.message_id)

    # ---- panel refresh ----------------------------------------------------

    def popped(self, device_id: str, message: p.Popped) -> None:
        """Announce a max-volume pop in every chat with a panel for this pump, once per chat."""
        text = POPPED.format(name=message.requester.name, limit=format_liters(message.limit_liters))
        chats = {(panel.platform, panel.chat_id) for panel in self.store.open_panels(device_id)}
        for platform, chat_id in sorted(chats):
            adapter = self.adapters.get(platform)
            if adapter:
                self._spawn(self._announce(adapter, chat_id, text))

    @staticmethod
    async def _announce(adapter: ChatAdapter, chat_id: str, text: str) -> None:
        try:
            await adapter.send_text(chat_id, text)
        except Exception:
            logger.exception("Could not post the popped message in %s", chat_id)

    def push_stats(self, device_id: str) -> None:
        """Send the totals /stats shows to the agent, if it asked for them."""
        conn = self.devices.connection(device_id)
        if conn is None or not conn.wants_stats or self._closing:
            return
        stats = self.store.stats(device_id, top=STATS_TOP)
        self.devices.send_stats(
            conn,
            p.StatsUpdate(
                total_seconds=stats.total_seconds,
                runs=stats.runs,
                liters_per_minute=stats.liters_per_minute,
                since=stats.since,
                top=[p.StatsPumper(name=t.name, seconds=t.seconds, platforms=list(t.platforms)) for t in stats.top],
            ),
        )

    def device_changed(self, device_id: str) -> None:
        if self._closing:
            return  # Shutting down: agents dropping off must not mark panels offline.
        for panel in self.store.open_panels(device_id):
            self._schedule_refresh(panel.id)

    def _schedule_refresh(self, panel_id: str) -> None:
        """Coalesce edits: at most one per EDIT_GAP_SECONDS per panel, always with the latest state."""
        self._dirty.add(panel_id)
        task = self._refresher.get(panel_id)
        if task is None or task.done():
            self._refresher[panel_id] = self._spawn(self._refresh_loop(panel_id))

    async def _refresh_loop(self, panel_id: str) -> None:
        while panel_id in self._dirty:
            self._dirty.discard(panel_id)
            panel = self.store.panel(panel_id)
            device = self.store.device(panel.device_id) if panel else None
            adapter = self.adapters.get(panel.platform) if panel else None
            if not panel or not device or not adapter:
                return
            conn = self.devices.connection(device.id)
            view = render_panel(
                panel.id, device.name, conn is not None, panel.controls,
                conn.state if conn else None, self.store.stats(device.id),
            )
            try:
                if not await adapter.edit_panel(panel.chat_id, panel.message_id, view):
                    self.store.close_panel(panel.id)  # Deleted from the chat.
                    return
            except Exception:
                logger.exception("Could not refresh panel %s", panel_id)
            await asyncio.sleep(EDIT_GAP_SECONDS)

    def _close_panel(self, panel: Panel, text: str) -> None:
        self.store.close_panel(panel.id)
        adapter = self.adapters.get(panel.platform)
        if adapter:
            self._spawn(adapter.close_panel(panel.chat_id, panel.message_id, text))

    # ---- helpers ----------------------------------------------------------

    def _pick_device(self, who: Identity, name: str) -> tuple[Device | None, str]:
        account = self.store.account_for(who, create=False)
        devices = self.store.devices_of(account) if account else []
        if not devices:
            return None, "You have no devices. Start the agent and send me /pair CODE privately."
        if name:
            matches = [d for d in devices if d.name.lower() == name.strip().lower()]
            if not matches:
                return None, f"No device called “{name}”. Your devices: " + ", ".join(d.name for d in devices)
            return matches[0], ""
        if len(devices) > 1:
            return None, "You have several devices. Name one: " + ", ".join(d.name for d in devices)
        return devices[0], ""

    def _spawn(self, coro) -> asyncio.Task:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    async def close(self) -> None:
        self._closing = True
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
