"""The agent's connection to the hub: dial out, say hello, run what the hub sends."""

from __future__ import annotations

import asyncio
import base64
import logging
import random
import time
from collections import deque
from dataclasses import dataclass, field

import aiohttp
from pydantic import ValidationError

from pumpomatic.core import protocol as p

from .camera import Camera
from .logbuffer import redact_json
from .pump import Entry, PumpQueue, Refused
from .settings import TokenStore

logger = logging.getLogger(__name__)
HEARTBEAT_SECONDS = 10  # A dead link is noticed within about two heartbeats.
OUTBOX_SIZE = 1000  # Run reports kept while the hub is unreachable.
MAX_BACKOFF_SECONDS = 30


CHAT_LINES = 60


@dataclass
class AgentStatus:
    """What the local status page shows."""

    connected: bool = False
    paired: bool = False
    owner: str = ""
    pairing_code: str = ""
    pairing_expires_at: float = 0.0  # Epoch seconds; 0 when there is no code.
    rejected_reason: str = ""
    last_error: str = ""
    log: deque[str] = field(default_factory=lambda: deque(maxlen=50))
    chat: deque[dict] = field(default_factory=lambda: deque(maxlen=CHAT_LINES))  # Live queue feed, oldest first.
    chat_seq: int = 0
    stats: p.StatsUpdate | None = None  # The hub's totals, as /stats shows them. None until the hub sends them.


class AgentClient:
    def __init__(
        self,
        *,
        url: str,
        name: str,
        tokens: TokenStore,
        pump: PumpQueue | None,
        camera: Camera | None,
        buttons: tuple[str, ...],
        liters_per_minute: float | None = None,
        max_liters: float | None = None,
    ) -> None:
        self.url = url
        self.max_liters = max_liters  # The max volume in liters, for the popped message. None when off.
        self.name = name
        self.tokens = tokens
        self.pump = pump
        self.camera = camera
        self.buttons = buttons
        self.liters_per_minute = liters_per_minute
        # Reports wait here until the hub has welcomed us. Kept across reconnects; the
        # hub ignores repeats, so resending after a half-delivered flush is harmless.
        self._outbox: deque[p.RunReport | p.Popped] = deque(maxlen=OUTBOX_SIZE)
        self._outbox_task: asyncio.Task | None = None
        self.status = AgentStatus()
        self._ws: aiohttp.ClientWebSocketResponse | None = None
        self._tasks: set[asyncio.Task] = set()
        self._latest_state: p.PumpState | None = None
        self._state_task: asyncio.Task | None = None
        if pump:
            pump.on_change = self._send_state
            pump.on_run_finished = self._queue_report
            pump.on_popped = self._popped

    def actions(self) -> list[p.ActionSpec]:
        """The manifest. The hub builds the panel from this, so adding an action here adds a button."""
        specs: list[p.ActionSpec] = []
        if self.pump:
            specs.append(p.ActionSpec(id="pump", label="⚡ {arg}s", args=list(self.buttons)))
        if self.camera:
            specs.append(p.ActionSpec(id="photo", label="📸 Photo"))
        if self.pump:
            specs += [
                p.ActionSpec(id="pause", label="⏸ Pause", admin_only=True),
                p.ActionSpec(id="resume", label="▶ Resume", admin_only=True),
                p.ActionSpec(id="stop", label="⏹ Stop", admin_only=True),
            ]
        return specs

    # ---- connection loop --------------------------------------------------

    async def run_forever(self) -> None:
        backoff = 1.0
        async with aiohttp.ClientSession() as session:
            while True:
                try:
                    async with session.ws_connect(self.url, heartbeat=HEARTBEAT_SECONDS) as ws:
                        self._ws = ws
                        self.status.connected = True
                        self.status.last_error = ""
                        self._log(f"Connected to {self.url}")
                        backoff = 1.0
                        await self._session(ws)
                except (aiohttp.ClientError, OSError) as exc:
                    error = str(exc) or type(exc).__name__
                    if error != self.status.last_error:  # Say why once, not on every retry.
                        logger.warning("Can't connect to the hub: %s", error)
                    self.status.last_error = error
                finally:
                    was_connected = self.status.connected
                    self._ws = None
                    self.status.connected = False
                    self.status.pairing_code = ""
                    self.status.pairing_expires_at = 0.0
                    if self.pump:
                        await self.pump.halt("Lost the hub connection. Pump stopped until it reconnects.")
                    if was_connected:
                        self._log("Disconnected from the hub.")
                delay = backoff * random.uniform(0.8, 1.2)
                logger.info("Reconnecting in %.1fs", delay)
                await asyncio.sleep(delay)
                backoff = min(backoff * 2, MAX_BACKOFF_SECONDS)

    async def _session(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        hello = p.Hello(
            token=self.tokens.load(),
            name=self.name,
            actions=self.actions(),
            liters_per_minute=self.liters_per_minute,
            stats=True,
        )
        await self._send(ws, hello)
        async for msg in ws:
            if msg.type != aiohttp.WSMsgType.TEXT:
                continue
            logger.debug("hub -> agent %s", redact_json(msg.data))
            try:
                message = p.parse_hub_message(msg.data)
            except ValidationError as exc:
                logger.warning("Ignoring a bad message from the hub: %s", exc)
                continue
            await self._handle(ws, message)

    async def _handle(self, ws, message) -> None:
        match message:
            case p.PairingCode(code=code, expires_in=expires_in):
                self.status.paired = False
                self.status.pairing_code = code
                self.status.pairing_expires_at = time.time() + expires_in
                self.status.rejected_reason = ""
                self._log(f"Pairing code {code}: send /pair {code} to the bot within {expires_in // 60} minutes.")
                print(f"\n    Pair this device: send  /pair {code}  to the bot.\n", flush=True)
            case p.Paired(token=token, device_id=device_id, owner=owner):
                self.tokens.save(token, device_id)
                self._ready(owner, f"Paired with {owner}.")
            case p.StatsUpdate() as update:
                self.status.stats = update
                if self.pump:
                    self.pump.set_used_seconds(update.total_seconds)
            case p.Welcome(owner=owner):
                self._ready(owner, f"Hub welcomed us back. Owner: {owner}.")
            case p.Rejected(reason=reason, forget_token=forget):
                self.status.rejected_reason = reason
                self._log(f"Hub rejected us: {reason}")
                if forget:
                    self.tokens.clear()
                    self.status.paired = False
                    self.status.owner = ""
                await ws.close()
            case p.Run():
                task = asyncio.create_task(self._run(ws, message))
                self._tasks.add(task)
                task.add_done_callback(self._tasks.discard)

    def _ready(self, owner: str, text: str) -> None:
        self.status.paired = True
        self.status.owner = owner
        self.status.pairing_code = ""
        self.status.pairing_expires_at = 0.0
        self.status.rejected_reason = ""
        self._log(text)
        if self.pump:
            self.pump.set_accepting(True)
        self._send_state(self.pump.snapshot() if self.pump else None)
        self._flush_outbox()

    async def reconnect(self) -> None:
        """Close the current connection. run_forever dials again, and an unpaired agent gets a fresh code."""
        ws = self._ws
        if ws is not None and not ws.closed:
            await ws.close()

    async def forget_pairing(self) -> None:
        """Drop the device token and reconnect to ask the hub for a new pairing code."""
        self.tokens.clear()
        self.status.paired = False
        self.status.owner = ""
        self.status.pairing_code = ""
        self.status.pairing_expires_at = 0.0
        self._log("Pairing forgotten. Requesting a new code.")
        await self.reconnect()

    # ---- actions ----------------------------------------------------------

    async def _run(self, ws, run: p.Run) -> None:
        try:
            result = await self._execute(run)
        except Refused as exc:
            result = p.Result(request_id=run.request_id, ok=False, message=str(exc), code=exc.code, data=exc.data)
        except Exception as exc:
            logger.exception("Action %s failed", run.action)
            result = p.Result(request_id=run.request_id, ok=False, message=f"{run.action} failed: {exc}")
        self._log(f"{run.requester.name}: {run.action} {run.arg or ''} -> {result.message}")
        if not ws.closed:
            await self._send(ws, result)

    async def _execute(self, run: p.Run) -> p.Result:
        def ok(text: str, code: str, photo_b64: str | None = None, **data: str | int | float) -> p.Result:
            return p.Result(request_id=run.request_id, ok=True, message=text, code=code, data=data, photo_b64=photo_b64)

        match run.action:
            case "pump" if self.pump:
                try:
                    seconds = float(run.arg or "")
                except ValueError:
                    raise Refused("Invalid duration.") from None
                position = self.pump.enqueue(Entry(run.requester, seconds, run.note, list(run.contributors)))
                self._chat("queued", run.note, requester=run.requester, seconds=seconds)
                return ok(f"Queued {seconds:g}s at position {position}.", "queued", seconds=seconds, position=position)
            case "photo" if self.camera:
                image = await self.camera.capture()
                return ok("Photo taken.", "photo_taken", photo_b64=base64.b64encode(image).decode())
            case "pause" if self.pump:
                self.pump.pause()
                self._chat("system", f"{run.requester.name} paused the pump.")
                return ok("Paused.", "paused")
            case "resume" if self.pump:
                self.pump.resume()
                self._chat("system", f"{run.requester.name} resumed the pump.")
                return ok("Resumed.", "resumed")
            case "stop" if self.pump:
                dropped = await self.pump.stop()
                self._chat("system", f"{run.requester.name} stopped the pump and cleared {dropped} from the queue.")
                return ok(f"Stopped. Cleared {dropped} entries.", "stopped", cleared=dropped)
        raise Refused(f"This device has no {run.action!r} action.")

    # ---- helpers ----------------------------------------------------------

    def _send_state(self, state: p.PumpState | None) -> None:
        """Send the newest snapshot. Bursts of changes collapse to the latest, in order."""
        ws = self._ws
        if state is None or ws is None or ws.closed or not self.status.paired:
            return
        self._latest_state = state
        if self._state_task is None or self._state_task.done():
            self._state_task = asyncio.create_task(self._flush_state(ws))

    async def _flush_state(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        while self._latest_state is not None and not ws.closed:
            state, self._latest_state = self._latest_state, None
            try:
                await self._send(ws, p.State(state=state))
            except (aiohttp.ClientError, ConnectionError):
                return

    def _queue_report(self, report: p.RunReport) -> None:
        self._chat("done", report.outcome, requester=report.requester, seconds=report.ran_seconds)
        self._outbox.append(report)
        self._flush_outbox()

    def _popped(self, requester: p.Requester) -> None:
        self._chat("system", f"{requester.name} popped it! Max volume reached. Reset the stats to pump again.")
        if self.max_liters:
            self._outbox.append(p.Popped(requester=requester, limit_liters=self.max_liters))
            self._flush_outbox()

    def _flush_outbox(self) -> None:
        ws = self._ws
        if not self._outbox or ws is None or ws.closed or not self.status.paired:
            return  # Sent after the next welcome.
        if self._outbox_task is None or self._outbox_task.done():
            self._outbox_task = asyncio.create_task(self._send_outbox(ws))

    async def _send_outbox(self, ws: aiohttp.ClientWebSocketResponse) -> None:
        while self._outbox and not ws.closed:
            try:
                await self._send(ws, self._outbox[0])
            except (aiohttp.ClientError, ConnectionError):
                return
            self._outbox.popleft()

    async def reset_stats(self) -> bool:
        """Ask the hub to start this pump's stats from zero. False when there is no paired connection."""
        ws = self._ws
        if ws is None or ws.closed or not self.status.paired:
            return False
        await self._send(ws, p.ResetStats())
        self._log("Asked the hub to reset the stats.")
        return True

    async def _send(self, ws: aiohttp.ClientWebSocketResponse, message) -> None:
        raw = p.dump(message)
        logger.debug("agent -> hub %s", redact_json(raw))
        await ws.send_str(raw)

    def _chat(self, kind: str, text: str = "", *, requester: p.Requester | None = None, seconds: float = 0.0) -> None:
        """One line for the live queue feed: kind is queued, done, or system."""
        self.status.chat_seq += 1
        self.status.chat.append(
            {
                "seq": self.status.chat_seq,
                "t": time.time(),
                "kind": kind,
                "name": requester.name if requester else "",
                "platform": requester.platform if requester else "",
                "seconds": seconds,
                "text": text,
            }
        )

    def _log(self, text: str) -> None:
        logger.info(text)
        self.status.log.appendleft(text)
