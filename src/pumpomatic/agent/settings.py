"""agent.ini: created on first run next to where you start the agent."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from pumpomatic.core.config import get_number, load_ini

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
    camera_driver: str
    camera_port: int
    camera_width: int
    camera_height: int
    ui_port: int
    state_path: Path


def load_settings(path: Path) -> AgentSettings:
    config = load_ini(path, DEFAULT_INI)
    plug = config.get("PLUG", "driver").strip().lower()
    if plug not in ("stub", "kasa", "tuya", "none"):
        raise SystemExit("PLUG.driver must be stub, kasa, tuya or none.")
    user, password = config.get("PLUG", "username").strip(), config.get("PLUG", "password")
    if bool(user) != bool(password):
        raise SystemExit("Set both PLUG.username and PLUG.password, or neither.")
    device_id = config.get("PLUG", "device_id").strip()
    local_key = config.get("PLUG", "local_key").strip()
    version = config.get("PLUG", "version").strip()
    if plug == "tuya":
        if not device_id:
            raise SystemExit("PLUG.driver = tuya needs PLUG.device_id from the tinytuya wizard.")
        if len(local_key) != 16:
            raise SystemExit("PLUG.local_key must be the 16-character key from the tinytuya wizard.")
        if version not in ("", "3.1", "3.2", "3.3", "3.4", "3.5"):
            raise SystemExit(f"PLUG.version must be 3.1 to 3.5, or blank to detect it (got {version!r}).")
    camera = config.get("WEBCAM", "driver").strip().lower()
    if camera not in ("stub", "opencv", "none"):
        raise SystemExit("WEBCAM.driver must be stub, opencv or none.")
    max_seconds = get_number(config, "PUMP", "max_seconds", minimum=1)
    buttons = tuple(part.strip() for part in config.get("PUMP", "buttons").split(",") if part.strip())
    for button in buttons:
        try:
            ok = 0 < float(button) <= max_seconds
        except ValueError:
            ok = False
        if not ok:
            raise SystemExit(f"PUMP.buttons: {button!r} must be a number of seconds up to PUMP.max_seconds.")
    url = config.get("HUB", "url").strip()
    if not url.startswith(("ws://", "wss://")):
        raise SystemExit("HUB.url must start with ws:// or wss://.")
    return AgentSettings(
        hub_url=url,
        name=config.get("HUB", "name").strip() or "My pump",
        plug_driver=plug,
        plug_ip=config.get("PLUG", "ip").strip(),
        kasa_username=user,
        kasa_password=password,
        tuya_device_id=device_id,
        tuya_local_key=local_key,
        tuya_version=version,
        buttons=buttons,
        max_seconds=max_seconds,
        max_user_in_queue=int(get_number(config, "PUMP", "max_user_in_queue", minimum=1, integer=True)),
        gap_seconds=get_number(config, "PUMP", "gap_seconds", minimum=0),
        liters_per_minute=get_number(config, "PUMP", "liters_per_minute", minimum=0) or None,
        camera_driver=camera,
        camera_port=int(get_number(config, "WEBCAM", "port", minimum=0, integer=True)),
        camera_width=int(get_number(config, "WEBCAM", "resolution_width", minimum=1, integer=True)),
        camera_height=int(get_number(config, "WEBCAM", "resolution_height", minimum=1, integer=True)),
        ui_port=int(get_number(config, "UI", "port", minimum=0, integer=True)),
        state_path=path.with_name("agent-state.json"),
    )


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
