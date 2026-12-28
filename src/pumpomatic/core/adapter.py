"""What a chat platform must provide. Telegram and Discord implement it.

The hub's Service is platform-neutral: it decides *what* to show and who may press
what. An adapter only translates commands/presses in, and PanelViews/photos out.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from .panel import PanelView


@dataclass(frozen=True, slots=True)
class Identity:
    platform: str
    user_id: str
    name: str


class StartupError(Exception):
    """An adapter can't start by retrying (e.g. a rejected token). str() is user-facing."""


@dataclass(frozen=True, slots=True)
class Toast:
    """The short reply to a button press (Telegram: answerCallbackQuery; Discord: an ephemeral message)."""

    text: str
    alert: bool = False


class ChatAdapter(Protocol):
    platform: str

    async def send_panel(self, chat_id: str, view: PanelView) -> str:
        """Post a panel. Returns the new message id."""
        ...

    async def edit_panel(self, chat_id: str, message_id: str, view: PanelView) -> bool:
        """Update a panel in place. Return False if the message is gone."""
        ...

    async def close_panel(self, chat_id: str, message_id: str, text: str) -> None:
        """Replace a panel with plain text and no buttons."""
        ...

    async def send_photo(
        self, chat_id: str, photo: bytes, caption: str, reply_to: str | None = None
    ) -> None: ...

    async def send_text(self, chat_id: str, text: str, reply_to: str | None = None) -> None: ...
