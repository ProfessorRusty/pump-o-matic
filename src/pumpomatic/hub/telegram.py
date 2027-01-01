"""Telegram adapter (python-telegram-bot 22). Translates updates into Service calls
and PanelViews into inline keyboards. Long polling: no public URL needed."""

from __future__ import annotations

import asyncio
import logging
from html import escape
from collections.abc import Awaitable, Callable

from telegram import (
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyParameters,
    Update,
    User,
)
from telegram.constants import ChatType, ParseMode
from telegram.error import BadRequest, InvalidToken, NetworkError, TelegramError
from telegram.ext import AIORateLimiter, Application, CallbackQueryHandler, CommandHandler, ContextTypes

from pumpomatic.core.adapter import Identity, StartupError
from pumpomatic.core.panel import PanelView

from .service import Service

logger = logging.getLogger(__name__)

# Shown on the empty chat screen before someone taps Start (max 512 characters),
# and on the bot's profile and in shared links (max 120). Set at every hub start,
# so edit them here rather than in @BotFather.
# The voice: Professor Rusty, a fat, furry raccoon who teaches science and technology.
# Sly and flirty, but the facts stay accurate and the privacy line stays plain.
DESCRIPTION = """\
Well, hello there. Professor Rusty here. Welcome to my laboratory.

Here we study fluid dynamics the fun way: a real pump, run by a whole group chat, with a webcam so nobody misses the results.

Tap ⚡ to queue a run and 📸 for a closer look. One experiment at a time, strictly in order. I do insist on proper procedure. Every second you pump goes on the Top pumpers board.

Tap Start and I'll walk you through it. Personally. 😏"""
SHORT_DESCRIPTION = (
    "Professor Rusty's lab is open. Run a real pump with your fellow menaces, watch it on a webcam, and make Top pumpers. 😉"
)

WELCOME = """\
🦝 <b>Ahh, a new guinea pig. Come in, and mind the pressure gauge.</b>

I'm Professor Rusty, and this is pump-o-matic: a real pump that a whole group chat runs together, with a webcam so we can all admire the results. Hold still{who}, and I'll walk you through today's experiment. 😏

<b>Today's lesson</b>
1. The pump's owner posts a control panel in a group chat. That's our lab bench.
2. Anyone in that group taps a ⚡ button to queue a run of that many seconds. Short and firm, or long and steady: your call.
3. Runs happen one at a time, in the order they were pressed. The panel shows who's on and who's waiting. Patience builds pressure.
4. Tap 📸 Photo for a fresh picture from the camera. Eyes on the results.

<b>Lab rules</b> (mine, so follow them)
• You can have a few runs waiting at once. Hit the limit and you wait for one to finish, like everyone else.
• Buttons have a short cooldown. Tapping faster won't speed up the experiment.
• The owner can pause or stop the queue at any time. Safety comes first.
• Every second you pump counts toward Top pumpers. Send /stats in the group for the full leaderboard.
• The stats save your Telegram name and how long your runs lasted. Proper science keeps proper notes.

{owner_section}

Questions? Send /help. My lab is always open. 😉"""

OWNER_NEW = """\
<b>Brought your own equipment?</b>
Run the pump-o-matic agent on the computer next to your pump. It shows a pairing code: send <code>/pair CODE</code> here and we'll be properly introduced. Then send /panel in any group to put your apparatus on display. Bold of you, and I approve."""

OWNER_EXISTING = """\
<b>Your equipment</b>
{devices}
Send /panel in a group to put it to work. I'll be watching the gauge. 🧐"""

GROUP_START = """\
🦝 Professor Rusty here; I run the pump controls in this chat. The pump's owner sends /panel to set up the bench, then anyone here can tap ⚡ to queue a run. Take your places, you menaces.
<a href="https://t.me/{username}?start=welcome">Drop by my office</a> for the full lecture. 😉"""

HELP = """\
🦝 Professor Rusty's lab manual. This chat runs a real pump and webcam. Here is every command, so pay attention.

Owner, in a private chat with me:
/pair CODE — link the agent showing CODE to your account
/devices — your devices and whether they are online
/unpair NAME — remove a device
/link — get a code to link your Discord account, or /link CODE to redeem one from Discord
/unlink — split this Telegram account from a linked Discord one

In any chat, including groups:
/panel [NAME] — post the controls here so everyone can use them
/pump SECONDS [MESSAGE] — queue a run with a message, e.g. /pump 5 here we go
/pump @OWNER SECONDS [MESSAGE] — on that person's pump in this chat
/pump all SECONDS [MESSAGE] — on every pump in this chat
   (or reply to a pump's panel with /pump to pick that one)
/stats — total pump time and top pumpers for the pump in this chat
/resetstats [NAME] — owner only: start the stats from zero

Anyone can press pump and photo buttons. Pause, Resume and Stop are owner-only. Class dismissed when I say so. 😏"""

COMMANDS = [
    BotCommand("panel", "Set up the lab bench: post the controls here"),
    BotCommand("pump", "Queue a run with a note: /pump 5 hello"),
    BotCommand("stats", "The Top pumpers board and total pump time"),
    BotCommand("pair", "Introduce your agent: /pair CODE"),
    BotCommand("devices", "Your equipment, and whether it's online"),
    BotCommand("link", "Bring your Discord account into the lab"),
    BotCommand("help", "The full lecture"),
]


TIMEOUT_SECONDS = 15  # PTB's default 5s connect timeout is too tight on flaky Wi-Fi.
MAX_RETRY_SECONDS = 60


class TelegramStartupError(StartupError):
    """Startup can't succeed by retrying (e.g. a rejected token). str() is user-facing."""


async def retry_network(call: Callable[[], Awaitable[None]], what: str) -> None:
    """Retry `call` while Telegram is unreachable. A rejected token stops the hub instead."""
    delay = 2
    while True:
        try:
            await call()
            return
        except InvalidToken:
            raise TelegramStartupError(
                "Telegram rejected TELEGRAM.bot_token. Copy it again from @BotFather (/mybots → API Token)."
            ) from None
        except NetworkError as exc:  # Includes TimedOut.
            logger.warning("Can't reach Telegram to %s (%s). Retrying in %ds.", what, exc or type(exc).__name__, delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, MAX_RETRY_SECONDS)


def identity(user: User) -> Identity:
    name = f"@{user.username}" if user.username else user.full_name
    return Identity("telegram", str(user.id), name)


def welcome_text(devices: list[tuple[str, bool]], name: str = "") -> str:
    """The /start reply in a private chat. `devices` is the caller's (name, online) list.
    `name` is the user's name for the flourish: used once, escaped for HTML."""
    if devices:
        lines = "\n".join(f"• {escape(name, quote=False)} — {'🟢 online' if online else '🔴 offline'}" for name, online in devices)
        owner = OWNER_EXISTING.format(devices=lines)
    else:
        owner = OWNER_NEW
    who = f", {escape(name, quote=False)}" if name else ""
    return WELCOME.format(owner_section=owner, who=who)


def keyboard(view: PanelView) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton(b.label, callback_data=b.token) for b in row] for row in view.rows]
    )


def _reply_to(message_id: str | None) -> ReplyParameters | None:
    return ReplyParameters(message_id=int(message_id), allow_sending_without_reply=True) if message_id else None


class TelegramAdapter:
    platform = "telegram"

    def __init__(self, token: str, service: Service) -> None:
        self.service = service
        self.app = (
            Application.builder()
            .token(token)
            .rate_limiter(AIORateLimiter())
            .connect_timeout(TIMEOUT_SECONDS)
            .read_timeout(TIMEOUT_SECONDS)
            .write_timeout(TIMEOUT_SECONDS)
            .pool_timeout(TIMEOUT_SECONDS)
            .build()
        )
        self.app.add_handler(CommandHandler("start", self._start))
        self.app.add_handler(CommandHandler("help", self._help))
        self.app.add_handler(CommandHandler("pair", self._pair))
        self.app.add_handler(CommandHandler("devices", self._devices))
        self.app.add_handler(CommandHandler("unpair", self._unpair))
        self.app.add_handler(CommandHandler("link", self._link))
        self.app.add_handler(CommandHandler("unlink", self._unlink))
        self.app.add_handler(CommandHandler("panel", self._panel))
        self.app.add_handler(CommandHandler("pump", self._pump))
        self.app.add_handler(CommandHandler("stats", self._stats))
        self.app.add_handler(CommandHandler("resetstats", self._reset_stats))
        self.app.add_handler(CallbackQueryHandler(self._press))
        self.app.add_error_handler(self._error)
        service.add_adapter(self)

    # ---- lifecycle --------------------------------------------------------

    async def start(self) -> None:
        """Connect to Telegram, retrying until it is reachable. Agents can connect meanwhile."""
        await retry_network(self.app.initialize, "start up")
        try:
            await self.app.bot.set_my_commands(COMMANDS)
            await self.app.bot.set_my_description(DESCRIPTION)
            await self.app.bot.set_my_short_description(SHORT_DESCRIPTION)
        except TelegramError as exc:
            logger.warning("Could not set the command menu or description: %s", exc)
        await self.app.start()
        # Drop presses queued while we were down, so an old press can't start the pump.
        await retry_network(
            lambda: self.app.updater.start_polling(
                allowed_updates=[Update.MESSAGE, Update.CALLBACK_QUERY], drop_pending_updates=True
            ),
            "start polling",
        )
        logger.info("Telegram: polling as @%s", self.app.bot.username)

    async def stop(self) -> None:
        if self.app.updater.running:
            await self.app.updater.stop()
        if self.app.running:
            await self.app.stop()
        await self.app.shutdown()

    # ---- ChatAdapter ------------------------------------------------------

    async def send_panel(self, chat_id: str, view: PanelView) -> str:
        message = await self.app.bot.send_message(int(chat_id), view.text, reply_markup=keyboard(view))
        return str(message.message_id)

    async def edit_panel(self, chat_id: str, message_id: str, view: PanelView) -> bool:
        try:
            await self.app.bot.edit_message_text(
                view.text, chat_id=int(chat_id), message_id=int(message_id), reply_markup=keyboard(view)
            )
        except BadRequest as exc:
            text = str(exc).lower()
            if "not modified" in text:
                return True
            if "not found" in text or "can't be edited" in text:
                return False
            raise
        return True

    async def close_panel(self, chat_id: str, message_id: str, text: str) -> None:
        try:
            await self.app.bot.edit_message_text(text, chat_id=int(chat_id), message_id=int(message_id))
        except TelegramError as exc:
            logger.info("Could not close panel message %s: %s", message_id, exc)

    async def send_photo(self, chat_id: str, photo: bytes, caption: str, reply_to: str | None = None) -> None:
        await self.app.bot.send_photo(int(chat_id), photo, caption=caption, reply_parameters=_reply_to(reply_to))

    async def send_text(self, chat_id: str, text: str, reply_to: str | None = None) -> None:
        await self.app.bot.send_message(int(chat_id), text, reply_parameters=_reply_to(reply_to))

    # ---- handlers ---------------------------------------------------------

    async def _start(self, update: Update, _: ContextTypes.DEFAULT_TYPE) -> None:
        message, user, chat = update.effective_message, update.effective_user, update.effective_chat
        if not message or not user or not chat:
            return
        if chat.type == ChatType.PRIVATE:
            logger.info("/start from %s, Telegram user id %s", identity(user).name, user.id)
            text = welcome_text(self.service.device_summary(identity(user)), identity(user).name)
        else:
            text = GROUP_START.format(username=self.app.bot.username)
        await message.reply_text(text, parse_mode=ParseMode.HTML, disable_web_page_preview=True)

    async def _help(self, update: Update, _: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_message:
            await update.effective_message.reply_text(HELP)

    async def _pair(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        message, user, chat = update.effective_message, update.effective_user, update.effective_chat
        if not message or not user or not chat:
            return
        if chat.type != ChatType.PRIVATE:
            await message.reply_text("Send /pair in a private chat with me, so nobody else sees your code. Somewhere private. 😏")
            return
        code = context.args[0] if context.args else ""
        await message.reply_text(self.service.pair(identity(user), code))

    async def _link(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        message, user, chat = update.effective_message, update.effective_user, update.effective_chat
        if not message or not user or not chat:
            return
        if chat.type != ChatType.PRIVATE:
            await message.reply_text("Link in a private chat with me. Whoever sees a link code can take over your pumps, so keep it between us.")
            return
        code = context.args[0] if context.args else ""
        await message.reply_text(self.service.link(identity(user), code))

    async def _unlink(self, update: Update, _: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_message and update.effective_user:
            await update.effective_message.reply_text(self.service.unlink(identity(update.effective_user)))

    async def _devices(self, update: Update, _: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_message and update.effective_user:
            await update.effective_message.reply_text(self.service.list_devices(identity(update.effective_user)))

    async def _unpair(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        message, user, chat = update.effective_message, update.effective_user, update.effective_chat
        if not message or not user or not chat:
            return
        if chat.type != ChatType.PRIVATE:
            await message.reply_text("Send /unpair in a private chat with me. Message me directly and we'll sort it out.")
            return
        name = " ".join(context.args or [])
        if name:
            await message.reply_text(self.service.unpair(identity(user), name))
            return
        picker = self.service.unpair_picker(identity(user))
        if isinstance(picker, str):
            await message.reply_text(picker)
        else:
            await message.reply_text(picker.text, reply_markup=keyboard(picker))
    async def _panel(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        message, user, chat = update.effective_message, update.effective_user, update.effective_chat
        if not message or not user or not chat:
            return
        error = await self.service.publish_panel(identity(user), str(chat.id), " ".join(context.args or []))
        if error:
            await message.reply_text(error)

    async def _pump(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        message, user, chat = update.effective_message, update.effective_user, update.effective_chat
        if message and user and chat:
            reply_to = str(message.reply_to_message.message_id) if message.reply_to_message else None
            text = await self.service.pump(identity(user), str(chat.id), list(context.args or []), reply_to)
            await message.reply_text(text)

    async def _stats(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        message, user, chat = update.effective_message, update.effective_user, update.effective_chat
        if message and user and chat:
            await message.reply_text(self.service.stats(identity(user), str(chat.id), " ".join(context.args or [])))

    async def _reset_stats(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        message, user = update.effective_message, update.effective_user
        if message and user:
            await message.reply_text(self.service.reset_stats(identity(user), " ".join(context.args or [])))

    async def _press(self, update: Update, _: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        if not query:
            return
        try:
            toast = await self.service.press(identity(query.from_user), query.data or "")
        except Exception:
            logger.exception("Press failed")
            await query.answer("Something went wrong in the lab. Try again in a moment.", show_alert=True)  # Never leave the spinner.
            return
        await query.answer(toast.text or None, show_alert=toast.alert)

    async def _error(self, update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
        if isinstance(context.error, NetworkError):
            logger.warning("Telegram unreachable, update dropped: %s", context.error)
        else:
            logger.error("Update failed: %s", context.error, exc_info=context.error)
