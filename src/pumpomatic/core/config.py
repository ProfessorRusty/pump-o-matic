"""INI config helper, in the style of the original bot: created on first run, chmod 600,
and every bad value stops startup with a message that names the setting."""

from __future__ import annotations

import os
from configparser import ConfigParser
from pathlib import Path


def load_ini(path: Path, default_text: str) -> ConfigParser:
    if not path.exists():
        path.write_text(default_text, encoding="utf-8")
        if os.name == "posix":
            path.chmod(0o600)
        raise SystemExit(f"Created {path}. Fill it in and start again.")
    config = ConfigParser(interpolation=None)
    config.read_string(default_text)  # Defaults for anything missing.
    with path.open(encoding="utf-8-sig") as file:
        config.read_file(file)
    return config


def get_number(config: ConfigParser, section: str, key: str, *, minimum: float, integer: bool = False) -> float:
    raw = config.get(section, key).strip()
    try:
        value = int(raw) if integer else float(raw)
    except ValueError:
        value = None
    if value is None or value < minimum:
        kind = "a whole number" if integer else "a number"
        raise SystemExit(f"{section}.{key} must be {kind}, {minimum:g} or more (got {raw!r}).")
    return value
