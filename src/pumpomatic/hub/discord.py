"""Discord adapter (discord.py 2.7). Slash commands go to Service calls, and PanelViews
become messages with buttons. Gateway connection: no public URL needed.

Buttons carry the same "p:<panel>:<index>" tokens as Telegram, as custom_id. Presses
are read straight from on_interaction rather than through discord.py Views, so a
panel keeps working across hub restarts with nothing to re-register.

Every interaction must be answered within 3 seconds, and a press can wait that long
for the agent, so presses and slow commands are deferred first and answered with a
follow-up.
"""

from __future__ import annotations

import asyncio
import io
import logging

import aiohttp
import discord
from discord import app_commands

from pumpomatic.core.adapter import Identity, StartupError
from pumpomatic.core.panel import PanelView

from .service import Service

logger = logging.getLogger(__name__)

MAX_RETRY_SECONDS = 60
MAX_CONTENT = 2000  # Discord's message limit.
MAX_NAME = 32  # Discord display names.
MAX_ROWS = 5  # Discord allows at most 5 rows of components per message.
MAX_CHOICES = 25  # Autocomplete limit.
STYLES = {"arg": discord.ButtonStyle.primary, "plain": discord.ButtonStyle.secondary, "admin": discord.ButtonStyle.danger}
# What the bot needs in a channel: see it, post panels and photos, and reply to its own panels.
PERMISSIONS = discord.Permissions(
    view_channel=True, send_messages=True, send_messages_in_threads=True, attach_files=True, read_message_history=True
)

# The voice: Professor Rusty, a fat raccoon and quirky mad scientist. Sly, flirty and playfully
# dominant, PG-13. Facts come first and errors stay plain. See docs/VOICE.md.

# The app's profile description (max 400 characters). Set at every hub start, so
# edit it here rather than in the Developer Portal.
DESCRIPTION = (
    "Professor Rusty's lab. 🦝 A real pump, run by a whole server, with a webcam so everyone can admire the "
    "results. Press ⚡ to queue a run and 📸 for a closer look. One experiment at a time, in order, and every "
    "second you pump goes on the Top pumpers board. Type /help, you menace, and I'll walk you through it. "
    "Hold still. 😏"
)

# /help, first message. HELP follows as a second one: together they pass Discord's 2000 characters.
WELCOME = """\
🦝 **Ahh, a new guinea pig. Come in, and mind the pressure gauge.**
I'm Professor Rusty, and this is pump-o-matic: a real pump that a whole server runs together, with a webcam to admire the results. Hold still{who}, and I'll walk you through it. 😏

**Today's lesson**
1. The pump's owner posts a control panel with `/panel`.
2. Anyone there presses a ⚡ button to queue that many seconds, or uses `/pump` with a message.
3. Runs go one at a time, in order. The panel shows who's on and who's waiting.
4. Press 📸 Photo for a fresh camera picture.

**Lab rules**
• You can have a few runs waiting at once. At the limit, wait for one to finish.
• Buttons have a short cooldown.
• The owner can pause or stop the queue at any time.
• Every second you pump counts toward Top pumpers: `/stats` shows the board. 🎮 marks Discord pumpers, ✈️ Telegram ones.
• Stats save your Discord display name and how long your runs lasted.

**Own apparatus?** Run the agent next to your pump, then send `/pair` with the code it shows; only you see it. On Telegram too? Send `/link` to merge stats. 😉"""

# Posted once in the server's system channel when the bot is added.
SERVER_GREETING = """\
🦝 Ahh, a new lab! Professor Rusty here; I run the pump controls on this server. A pump's owner sends `/panel` in a channel to set up the bench, then anyone there can press ⚡ to queue a run. Type `/help` for the full lesson, you troublemakers. Privately, of course. 😉"""

HELP = """\
**The lab manual.** Pay attention, you menaces:

**Owner** (my replies to these are only visible to you):
`/pair CODE` — link the agent showing CODE to your account
`/devices` — your devices and whether they are online
`/unpair NAME` — remove a device
`/link` — get a code to link your Telegram account, or `/link CODE` to redeem one
`/unlink` — split this account from a linked Telegram one

**In any channel:**
`/panel [NAME]` — post the controls here so everyone can use them
`/pump SECONDS [MESSAGE] [DEVICE]` — queue a run, e.g. `/pump 5 here we go`. With several pumps, pick one with DEVICE, or all.
`/stats` — total pump time and top pumpers here
`/resetstats [NAME]` — owner only: start the stats from zero

Anyone can press pump and photo buttons. Pause, Resume and Stop are owner-only."""


class DiscordStartupError(StartupError):
    """Startup can't succeed by retrying (e.g. a rejected token). str() is user-facing."""


def identity(user: discord.User | discord.Member) -> Identity:
    # The account-wide display name, not a per-server nickname: one name everywhere.
    return Identity("discord", str(user.id), user.global_name or user.name)


def welcome_text(name: str = "") -> str:
    """The /help intro. The name goes in the flourish once, escaped for markdown and mentions,
    and cut to Discord's 32-character display name limit first."""
    who = f", {safe_name(name)}" if name else ""
    return WELCOME.format(who=who)


def safe_name(name: str) -> str:
    return discord.utils.escape_markdown(discord.utils.escape_mentions(name[:MAX_NAME]))


def escape(text: str) -> str:
    """Plain reply text: no markdown and no pings."""
    return discord.utils.escape_markdown(discord.utils.escape_mentions(text))


def panel_content(view: PanelView) -> str:
    text = discord.utils.escape_markdown(view.text)
    return text if len(text) <= MAX_CONTENT else text[: MAX_CONTENT - 1] + "…"


def build_view(view: PanelView) -> discord.ui.View:
    """Buttons for a panel. The View is only a container: it's stopped before sending, so
    discord.py doesn't track it, and presses arrive through on_interaction instead."""
    rows = view.rows
    if len(rows) > MAX_ROWS:
        logger.warning("Panel has %d rows of buttons; Discord shows only %d.", len(rows), MAX_ROWS)
        rows = rows[:MAX_ROWS]
    ui = discord.ui.View(timeout=None)
    for number, row in enumerate(rows):
        for button in row:
            ui.add_item(
                discord.ui.Button(
                    label=button.label, custom_id=button.token, style=STYLES.get(button.kind, STYLES["plain"]), row=number
                )
            )
    ui.stop()
    return ui


def photo_file(photo: bytes) -> discord.File:
    name = "photo.png" if photo.startswith(b"\x89PNG") else "photo.jpg"
    return discord.File(io.BytesIO(photo), filename=name)


def invite_url(client_id: int) -> str:
    return discord.utils.oauth_url(client_id, permissions=PERMISSIONS, scopes=("bot", "applications.commands"))


def choices(pairs: list[tuple[str, str]], current: str) -> list[app_commands.Choice[str]]:
    """Autocomplete: (value, label) pairs whose label contains what has been typed."""
    typed = current.strip().lower()
    matching = [(value, label) for value, label in pairs if typed in label.lower()]
    return [app_commands.Choice(name=label[:100], value=value[:100]) for value, label in matching[:MAX_CHOICES]]


async def retry_network(call, what: str) -> None:
    """Retry `call` while Discord is unreachable. A rejected token stops the hub instead."""
    delay = 2
    while True:
        try:
            await call()
            return
        except discord.LoginFailure:
            raise DiscordStartupError(
                "Discord rejected DISCORD.bot_token. Copy it again from the Developer Portal (your app → Bot → Reset Token)."
            ) from None
        except (OSError, aiohttp.ClientError, discord.DiscordServerError, TimeoutError) as exc:
            logger.warning("Can't reach Discord to %s (%s). Retrying in %ds.", what, exc or type(exc).__name__, delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, MAX_RETRY_SECONDS)


class DiscordAdapter:
    platform = "discord"

    def __init__(self, token: str, service: Service) -> None:
        self.token = token
        self.service = service
        # Slash commands and buttons need no privileged intents, and no message content.
        # Guilds is a plain intent that discord.py's cache expects.
        discord.VoiceClient.warn_nacl = discord.VoiceClient.warn_dave = False  # No voice here.
        self.client = discord.Client(
            intents=discord.Intents(guilds=True), allowed_mentions=discord.AllowedMentions.none()  # Notes can't ping.
        )
        self.tree = app_commands.CommandTree(self.client)
        self.tree.on_error = self._command_error
        self.client.setup_hook = self._setup_hook
        self.client.event(self.on_ready)
        self.client.event(self.on_interaction)
        self.client.event(self.on_guild_join)
        self._register_commands()
        self._runner: asyncio.Task | None = None
        service.add_adapter(self)

    # ---- lifecycle --------------------------------------------------------

    async def start(self) -> None:
        """Log in, retrying until Discord is reachable, then keep the gateway connected."""
        await retry_network(lambda: self.client.login(self.token), "log in")
        self._runner = asyncio.create_task(self._connect())

    async def _connect(self) -> None:
        try:
            await self.client.connect(reconnect=True)  # Reconnects by itself after drops.
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Discord gateway stopped")

    async def _setup_hook(self) -> None:
        try:
            synced = await self.tree.sync()
            logger.info("Discord: %d slash commands registered", len(synced))
        except discord.HTTPException as exc:
            logger.warning("Could not register Discord slash commands: %s", exc)
        try:
            app = await self.client.application_info()
            if app.description != DESCRIPTION:
                await app.edit(description=DESCRIPTION)
        except discord.HTTPException as exc:
            logger.warning("Could not set the Discord app description: %s", exc)

    async def on_guild_join(self, guild: discord.Guild) -> None:
        logger.info("Discord: added to server %s (%s)", guild.name, guild.id)
        channel = guild.system_channel
        if channel is None or not channel.permissions_for(guild.me).send_messages:
            return  # No welcome channel we may post in: stay quiet rather than pick one.
        try:
            await channel.send(SERVER_GREETING)
        except discord.HTTPException as exc:
            logger.info("Could not greet server %s: %s", guild.id, exc)

    async def on_ready(self) -> None:
        user = self.client.user
        if user:
            logger.info("Discord: connected as %s. Invite link: %s", user, invite_url(user.id))

    async def stop(self) -> None:
        await self.client.close()
        if self._runner:
            await asyncio.gather(self._runner, return_exceptions=True)

    # ---- ChatAdapter ------------------------------------------------------

    def _channel(self, chat_id: str) -> discord.PartialMessageable:
        return self.client.get_partial_messageable(int(chat_id))

    def _reference(self, chat_id: str, message_id: str | None) -> discord.MessageReference | None:
        if not message_id:
            return None
        return discord.MessageReference(message_id=int(message_id), channel_id=int(chat_id), fail_if_not_exists=False)

    async def send_panel(self, chat_id: str, view: PanelView) -> str:
        message = await self._channel(chat_id).send(panel_content(view), view=build_view(view))
        return str(message.id)

    async def edit_panel(self, chat_id: str, message_id: str, view: PanelView) -> bool:
        message = self._channel(chat_id).get_partial_message(int(message_id))
        try:
            await message.edit(content=panel_content(view), view=build_view(view))
        except (discord.NotFound, discord.Forbidden):
            return False  # Deleted, or we lost access to the channel.
        return True

    async def close_panel(self, chat_id: str, message_id: str, text: str) -> None:
        message = self._channel(chat_id).get_partial_message(int(message_id))
        try:
            await message.edit(content=discord.utils.escape_markdown(text), view=None)
        except discord.HTTPException as exc:
            logger.info("Could not close panel message %s: %s", message_id, exc)

    async def send_photo(self, chat_id: str, photo: bytes, caption: str, reply_to: str | None = None) -> None:
        await self._channel(chat_id).send(
            discord.utils.escape_markdown(caption), file=photo_file(photo), reference=self._reference(chat_id, reply_to)
        )

    async def send_text(self, chat_id: str, text: str, reply_to: str | None = None) -> None:
        await self._channel(chat_id).send(
            discord.utils.escape_markdown(text), reference=self._reference(chat_id, reply_to)
        )

    # ---- button presses ---------------------------------------------------

    async def on_interaction(self, interaction: discord.Interaction) -> None:
        if interaction.type != discord.InteractionType.component:
            return  # Slash commands and autocomplete go to the command tree.
        token = (interaction.data or {}).get("custom_id", "")
        await interaction.response.defer()  # Acknowledge now; the agent may take up to 3 seconds.
        try:
            toast = await self.service.press(identity(interaction.user), token)
        except Exception:
            logger.exception("Press failed")
            await interaction.followup.send("Something went wrong in the lab. Try again in a moment.", ephemeral=True)
            return
        if toast.text:
            await interaction.followup.send(discord.utils.escape_markdown(toast.text), ephemeral=True)

    # ---- slash commands ---------------------------------------------------

    def _register_commands(self) -> None:
        service = self.service
        tree = self.tree

        async def my_devices(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
            names = [name for name, _ in service.device_summary(identity(interaction.user))]
            return choices([(name, name) for name in names], current)

        async def pumps_here(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
            return choices(service.pump_choices("discord", str(interaction.channel_id)), current)

        def command(name: str, description: str):
            """A slash command usable in servers that installed the bot, and in DMs with it."""

            def wrap(func):
                func = app_commands.allowed_installs(guilds=True, users=False)(func)
                func = app_commands.allowed_contexts(guilds=True, dms=True, private_channels=False)(func)
                return tree.command(name=name, description=description)(func)

            return wrap

        async def reply(interaction: discord.Interaction, text: str, *, private: bool) -> None:
            text = escape(text)
            if interaction.response.is_done():
                await interaction.followup.send(text, ephemeral=private)
            else:
                await interaction.response.send_message(text, ephemeral=private)

        @command("help", "The full lecture")
        async def help_(interaction: discord.Interaction) -> None:
            await interaction.response.send_message(welcome_text(identity(interaction.user).name), ephemeral=True)
            await interaction.followup.send(HELP, ephemeral=True)

        @command("pair", "Introduce your agent with the code it shows")
        @app_commands.describe(code="The code the agent shows")
        async def pair(interaction: discord.Interaction, code: str) -> None:
            # Slash command options aren't shown to others, and the reply is ephemeral,
            # so pairing is safe in any channel.
            await reply(interaction, service.pair(identity(interaction.user), code), private=True)

        @command("devices", "Your equipment, and whether it's online")
        async def devices(interaction: discord.Interaction) -> None:
            await reply(interaction, service.list_devices(identity(interaction.user)), private=True)

        @command("unpair", "Retire one of your devices from the lab")
        @app_commands.describe(name="Which device. Leave empty to pick from buttons.")
        @app_commands.autocomplete(name=my_devices)
        async def unpair(interaction: discord.Interaction, name: str = "") -> None:
            if name:
                await reply(interaction, service.unpair(identity(interaction.user), name), private=True)
                return
            picker = service.unpair_picker(identity(interaction.user))
            if isinstance(picker, str):
                await reply(interaction, picker, private=True)
            else:
                await interaction.response.send_message(
                    panel_content(picker), view=build_view(picker), ephemeral=True
                )

        @command("link", "Bring your Telegram account into the lab, or redeem a code from it")
        @app_commands.describe(code="A code from /link in Telegram. Leave empty to get a code for Telegram.")
        async def link(interaction: discord.Interaction, code: str = "") -> None:
            await reply(interaction, service.link(identity(interaction.user), code), private=True)

        @command("unlink", "Split this account from your linked Telegram one")
        async def unlink(interaction: discord.Interaction) -> None:
            await reply(interaction, service.unlink(identity(interaction.user)), private=True)

        @command("panel", "Set up the lab bench: post the controls here")
        @app_commands.describe(name="Which of your devices, if you have several")
        @app_commands.autocomplete(name=my_devices)
        async def panel(interaction: discord.Interaction, name: str = "") -> None:
            await interaction.response.defer(ephemeral=True, thinking=True)
            try:
                error = await service.publish_panel(identity(interaction.user), str(interaction.channel_id), name)
            except discord.Forbidden:
                error = "I can't post in this channel. Give me View Channel, Send Messages and Attach Files here."
            await reply(interaction, error or f"The bench is set. Eyes on the gauge, {identity(interaction.user).name}. 🧪", private=True)

        @command("pump", "Queue a run with a note")
        @app_commands.describe(
            seconds="How long to run",
            message="Shown in the queue, up to 40 characters",
            device="Which pump, when this channel has several",
        )
        @app_commands.autocomplete(device=pumps_here)
        async def pump(
            interaction: discord.Interaction,
            seconds: app_commands.Range[float, 0.1, 3600.0],
            message: app_commands.Range[str, None, 40] = "",
            device: str = "",
        ) -> None:
            await interaction.response.defer(thinking=True)  # Public, like /pump in a Telegram group.
            text = await service.pump_on(identity(interaction.user), str(interaction.channel_id), seconds, message, device)
            await reply(interaction, text, private=False)

        @command("stats", "The Top pumpers board and total pump time")
        @app_commands.describe(name="One of your devices, if no pump has a panel in this channel")
        @app_commands.autocomplete(name=my_devices)
        async def stats(interaction: discord.Interaction, name: str = "") -> None:
            text = service.stats(identity(interaction.user), str(interaction.channel_id), name)
            await reply(interaction, text, private=False)

        @command("resetstats", "Owner only: a clean page in the lab notebook")
        @app_commands.describe(name="Which of your devices")
        @app_commands.autocomplete(name=my_devices)
        async def resetstats(interaction: discord.Interaction, name: str = "") -> None:
            await reply(interaction, service.reset_stats(identity(interaction.user), name), private=True)

    async def _command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
        logger.error("Slash command failed: %s", error, exc_info=error)
        try:
            if interaction.response.is_done():
                await interaction.followup.send("Something went wrong in the lab. Try again in a moment.", ephemeral=True)
            else:
                await interaction.response.send_message("Something went wrong in the lab. Try again in a moment.", ephemeral=True)
        except discord.HTTPException:
            pass
