"""hub.ini: created on first run next to where you start the hub."""

from __future__ import annotations

from configparser import ConfigParser
from dataclasses import dataclass
from pathlib import Path

from pumpomatic.core.config import get_number, load_ini

DEFAULT_INI = """\
[TELEGRAM]
# From @BotFather /newbot. Empty turns Telegram off. At least one of Telegram and
# Discord needs a token, unless you start with --no-telegram.
bot_token =
# Telegram user ids allowed to /pair a pump, comma-separated. With no owner ids on
# any platform, anyone can pair. Anyone can still press the buttons on a panel.
# Find your id in the hub log after /start.
owner_ids =

[DISCORD]
# From the Developer Portal: your app → Bot → Reset Token. Empty turns Discord off.
bot_token =
# Discord user ids allowed to /pair a pump, comma-separated. Someone already in
# TELEGRAM.owner_ids can instead /link their Discord account and pair from either.
# With no owner ids on any platform, anyone can pair.
owner_ids =

[HUB]
# Agents connect to ws://<host>:<port>/agent. Put TLS (wss://) in front for the internet.
host = 0.0.0.0
port = 8780
database = pumpomatic.db
# Minimum seconds between button presses from one person on one panel.
press_cooldown_seconds = 1
"""


@dataclass(frozen=True, slots=True)
class HubSettings:
    telegram_token: str
    telegram_owner_ids: frozenset[str]
    discord_token: str  # Empty: Discord is off.
    discord_owner_ids: frozenset[str]
    host: str
    port: int
    database: Path
    press_cooldown: float


def load_settings(path: Path, *, require_chat: bool = True) -> HubSettings:
    """require_chat: stop unless at least one chat platform has a token."""
    config = load_ini(path, DEFAULT_INI)
    token = config.get("TELEGRAM", "bot_token").strip()
    if require_chat and not token and not config.get("DISCORD", "bot_token").strip():
        raise SystemExit(
            f"Set TELEGRAM.bot_token (create a bot with /newbot in @BotFather) or DISCORD.bot_token in {path}, "
            "or start with --no-telegram to run only the agent hub."
        )
    owners = {section: _owner_ids(config, path, section) for section in ("TELEGRAM", "DISCORD")}
    database = Path(config.get("HUB", "database").strip() or "pumpomatic.db")
    if not database.is_absolute():
        database = path.parent / database
    return HubSettings(
        telegram_token=token,
        telegram_owner_ids=owners["TELEGRAM"],
        discord_token=config.get("DISCORD", "bot_token").strip(),
        discord_owner_ids=owners["DISCORD"],
        host=config.get("HUB", "host").strip() or "0.0.0.0",
        port=int(get_number(config, "HUB", "port", minimum=1, integer=True)),
        database=database,
        press_cooldown=get_number(config, "HUB", "press_cooldown_seconds", minimum=0),
    )


def _owner_ids(config: ConfigParser, path: Path, section: str) -> frozenset[str]:
    owners = config.get(section, "owner_ids").replace(",", " ").split()
    if not all(owner.isdecimal() for owner in owners):
        raise SystemExit(f"{section}.owner_ids in {path} must be numeric {section.title()} user ids, comma-separated.")
    return frozenset(owners)
