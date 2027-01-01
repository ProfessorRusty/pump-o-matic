"""agent.ini: created on first run next to where you start the agent."""

from __future__ import annotations

import json
import os
from configparser import ConfigParser
from dataclasses import dataclass
from pathlib import Path

from pumpomatic.core.config import load_ini

DEFAULT_INI = """\
[HUB]
# The hosted hub. For a hub on this machine (development), use ws://localhost:8780/agent.
url = wss://pump-o-matic.rustys-workshop.dev/agent
# Shown in chats and in /devices.
name = My pump

[PLUG]
# stub (no hardware), kasa, tuya (Geeni, Smart Life and other Tuya plugs) or none (camera only)
driver = stub
# The plug's address. Leave blank to find it on the network.
ip =
# Kasa only: your TP-Link account, for newer plugs.
username =
password =
# Tuya only: from the tinytuya wizard (see AGENT_SETUP_TUYA.md).
device_id =
local_key =
# Tuya protocol version, 3.1 to 3.5. Leave blank to detect it.
version =

[PUMP]
# One button per duration, in seconds.
buttons = 2, 5, 10
# Hard cap for any single run, whatever the hub asks for.
max_seconds = 60
max_user_in_queue = 3
# Pause between one run finishing and the next starting.
gap_seconds = 3
# Pump flow, for the "Air pumped" stat. 0 hides it.
liters_per_minute = 1.3
# Optional. Stop taking requests once this much air has been pumped since the stats
# were last reset. 0 or blank turns it off. Ignored unless liters_per_minute is set.
max_volume = 0
# liters or gallons
max_volume_unit = liters

[WEBCAM]
# stub (test pattern), opencv or none
driver = stub
port = 0
resolution_width = 1920
resolution_height = 1080

[UI]
# Local status page on 127.0.0.1. 0 turns it off.
port = 8781
"""


@dataclass(frozen=True, slots=True)
class AgentSettings:
    hub_url: str
    name: str
    plug_driver: str
    plug_ip: str
    kasa_username: str
    kasa_password: str
    tuya_device_id: str
    tuya_local_key: str
    tuya_version: str
    buttons: tuple[str, ...]
    max_seconds: float
    max_user_in_queue: int
    gap_seconds: float
    liters_per_minute: float | None
    max_volume: float | None  # In max_volume_unit. None when off.
    max_volume_unit: str  # "liters" or "gallons"
    camera_driver: str
    camera_port: int
    camera_width: int
    camera_height: int
    ui_port: int
    state_path: Path


class SettingsError(Exception):
    """Invalid settings. `errors` maps "SECTION.key" to a message naming the field."""

    def __init__(self, errors: dict[str, str]) -> None:
        self.errors = errors
        super().__init__(next(iter(errors.values()), "Invalid settings."))


def ensure_ini(path: Path) -> bool:
    """Create agent.ini with the defaults if it is missing. Returns True when it did."""
    if path.exists():
        return False
    path.write_text(DEFAULT_INI, encoding="utf-8")
    if os.name == "posix":
        path.chmod(0o600)
    return True


def config_from_values(values: dict[str, str | None]) -> ConfigParser:
    """Defaults overlaid with "SECTION.key" -> value. None values keep the default."""
    config = ConfigParser(interpolation=None)
    config.read_string(DEFAULT_INI)
    for name, value in values.items():
        if value is None:
            continue
        section, _, key = name.partition(".")
        if not config.has_section(section):
            config.add_section(section)
        config.set(section, key, value)
    return config


def _number(config: ConfigParser, section: str, key: str, minimum: float, integer: bool, errors: dict[str, str]) -> float | None:
    raw = config.get(section, key).strip()
    try:
        value = int(raw) if integer else float(raw)
    except ValueError:
        value = None
    if value is None or value < minimum:
        kind = "a whole number" if integer else "a number"
        errors.setdefault(f"{section}.{key}", f"{section}.{key} must be {kind}, {minimum:g} or more (got {raw!r}).")
        return None
    return value


def collect_errors(config: ConfigParser) -> dict[str, str]:
    """Every problem in the config, keyed by "SECTION.key", in the order startup reports them."""
    errors: dict[str, str] = {}
    plug = config.get("PLUG", "driver").strip().lower()
    if plug not in ("stub", "kasa", "tuya", "none"):
        errors["PLUG.driver"] = "PLUG.driver must be stub, kasa, tuya or none."
    user, password = config.get("PLUG", "username").strip(), config.get("PLUG", "password")
    if bool(user) != bool(password):
        errors["PLUG.username"] = errors["PLUG.password"] = "Set both PLUG.username and PLUG.password, or neither."
    if plug == "tuya":
        if not config.get("PLUG", "device_id").strip():
            errors["PLUG.device_id"] = "PLUG.driver = tuya needs PLUG.device_id from the tinytuya wizard."
        if len(config.get("PLUG", "local_key").strip()) != 16:
            errors["PLUG.local_key"] = "PLUG.local_key must be the 16-character key from the tinytuya wizard."
        version = config.get("PLUG", "version").strip()
        if version not in ("", "3.1", "3.2", "3.3", "3.4", "3.5"):
            errors["PLUG.version"] = f"PLUG.version must be 3.1 to 3.5, or blank to detect it (got {version!r})."
    if config.get("WEBCAM", "driver").strip().lower() not in ("stub", "opencv", "none"):
        errors["WEBCAM.driver"] = "WEBCAM.driver must be stub, opencv or none."
    max_seconds = _number(config, "PUMP", "max_seconds", 1, False, errors)
    if max_seconds is not None:
        for button in (part.strip() for part in config.get("PUMP", "buttons").split(",") if part.strip()):
            try:
                ok = 0 < float(button) <= max_seconds
            except ValueError:
                ok = False
            if not ok:
                errors["PUMP.buttons"] = f"PUMP.buttons: {button!r} must be a number of seconds up to PUMP.max_seconds."
                break
    if not config.get("HUB", "url").strip().startswith(("ws://", "wss://")):
        errors["HUB.url"] = "HUB.url must start with ws:// or wss://."
    _number(config, "PUMP", "max_user_in_queue", 1, True, errors)
    _number(config, "PUMP", "gap_seconds", 0, False, errors)
    _number(config, "PUMP", "liters_per_minute", 0, False, errors)
    if config.get("PUMP", "max_volume").strip():  # Blank means off.
        _number(config, "PUMP", "max_volume", 0, False, errors)
    if config.get("PUMP", "max_volume_unit").strip().lower() not in ("liters", "gallons"):
        errors["PUMP.max_volume_unit"] = "PUMP.max_volume_unit must be liters or gallons."
    _number(config, "WEBCAM", "port", 0, True, errors)
    _number(config, "WEBCAM", "resolution_width", 1, True, errors)
    _number(config, "WEBCAM", "resolution_height", 1, True, errors)
    _number(config, "UI", "port", 0, True, errors)
    return errors


def settings_from_config(config: ConfigParser, path: Path) -> AgentSettings:
    """Build settings from a config. Raises SettingsError listing every problem."""
    errors = collect_errors(config)
    if errors:
        raise SettingsError(errors)
    get = config.get
    lpm = float(get("PUMP", "liters_per_minute").strip())
    max_volume = float(get("PUMP", "max_volume").strip() or 0)
    return AgentSettings(
        hub_url=get("HUB", "url").strip(),
        name=get("HUB", "name").strip() or "My pump",
        plug_driver=get("PLUG", "driver").strip().lower(),
        plug_ip=get("PLUG", "ip").strip(),
        kasa_username=get("PLUG", "username").strip(),
        kasa_password=get("PLUG", "password"),
        tuya_device_id=get("PLUG", "device_id").strip(),
        tuya_local_key=get("PLUG", "local_key").strip(),
        tuya_version=get("PLUG", "version").strip(),
        buttons=tuple(part.strip() for part in get("PUMP", "buttons").split(",") if part.strip()),
        max_seconds=float(get("PUMP", "max_seconds").strip()),
        max_user_in_queue=int(get("PUMP", "max_user_in_queue").strip()),
        gap_seconds=float(get("PUMP", "gap_seconds").strip()),
        liters_per_minute=lpm or None,
        max_volume=max_volume or None,
        max_volume_unit=get("PUMP", "max_volume_unit").strip().lower(),
        camera_driver=get("WEBCAM", "driver").strip().lower(),
        camera_port=int(get("WEBCAM", "port").strip()),
        camera_width=int(get("WEBCAM", "resolution_width").strip()),
        camera_height=int(get("WEBCAM", "resolution_height").strip()),
        ui_port=int(get("UI", "port").strip()),
        state_path=path.with_name("agent-state.json"),
    )


def load_settings(path: Path) -> AgentSettings:
    config = load_ini(path, DEFAULT_INI)
    try:
        return settings_from_config(config, path)
    except SettingsError as error:
        raise SystemExit(str(error)) from None


class TokenStore:
    """The device token the hub issued at pairing. Treat it like a password."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> str | None:
        try:
            return json.loads(self.path.read_text(encoding="utf-8")).get("token")
        except (FileNotFoundError, ValueError):
            return None

    def save(self, token: str, device_id: str) -> None:
        self.path.write_text(json.dumps({"token": token, "device_id": device_id}), encoding="utf-8")
        if os.name == "posix":
            self.path.chmod(0o600)

    def clear(self) -> None:
        self.path.unlink(missing_ok=True)
