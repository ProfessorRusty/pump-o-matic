"""Describes every agent.ini setting so the web form can be built from data."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Kind = Literal["text", "number", "choice", "list", "secret"]


@dataclass(frozen=True, slots=True)
class FieldSpec:
    section: str
    key: str
    label: str
    help: str
    kind: Kind
    choices: tuple[str, ...] = ()
    # ("PLUG.driver", ("tuya",)): show only while that field has one of those values.
    visible_when: tuple[str, tuple[str, ...]] | None = None
    secret: bool = False

    @property
    def name(self) -> str:
        return f"{self.section}.{self.key}"


_KASA = ("PLUG.driver", ("kasa",))
_TUYA = ("PLUG.driver", ("tuya",))

FIELDS: tuple[FieldSpec, ...] = (
    FieldSpec("HUB", "url", "Hub address",
              "The hosted hub. For a hub on this machine (development), use ws://localhost:8780/agent.", "text"),
    FieldSpec("HUB", "name", "Pump name",
              "Shown in chats and in /devices.", "text"),
    FieldSpec("PLUG", "driver", "Plug driver",
              "stub (no hardware), kasa, tuya (Geeni, Smart Life and other Tuya plugs) or none (camera only).",
              "choice", choices=("stub", "kasa", "tuya", "none")),
    FieldSpec("PLUG", "ip", "Plug IP address",
              "The plug's address. Leave blank to find it on the network.", "text",
              visible_when=("PLUG.driver", ("kasa", "tuya"))),
    FieldSpec("PLUG", "username", "Kasa username",
              "Kasa only: your TP-Link account, for newer plugs.", "text", visible_when=_KASA),
    FieldSpec("PLUG", "password", "Kasa password",
              "Kasa only: your TP-Link account password, for newer plugs.", "secret",
              visible_when=_KASA, secret=True),
    FieldSpec("PLUG", "device_id", "Tuya device ID",
              "Tuya only: from the tinytuya wizard (see AGENT_SETUP_TUYA.md).", "text", visible_when=_TUYA),
    FieldSpec("PLUG", "local_key", "Tuya local key",
              "Tuya only: the 16-character key from the tinytuya wizard.", "secret",
              visible_when=_TUYA, secret=True),
    FieldSpec("PLUG", "version", "Tuya protocol version",
              "Tuya protocol version, 3.1 to 3.5. Leave blank to detect it.", "text", visible_when=_TUYA),
    FieldSpec("PUMP", "buttons", "Button durations",
              "One button per duration, in seconds.", "list"),
    FieldSpec("PUMP", "max_seconds", "Longest run (seconds)",
              "Hard cap for any single run, whatever the hub asks for.", "number"),
    FieldSpec("PUMP", "max_user_in_queue", "Queue limit per user",
              "How many runs one user can have waiting in the queue at once.", "number"),
    FieldSpec("PUMP", "gap_seconds", "Pause between runs (seconds)",
              "Pause between one run finishing and the next starting.", "number"),
    FieldSpec("PUMP", "liters_per_minute", "Pump flow (liters per minute)",
              "Pump flow, for the \"Air pumped\" stat. 0 hides it.", "number"),
    FieldSpec("PUMP", "max_volume", "Max volume",
              "Stop taking requests once this much air has been pumped since the stats were last reset. "
              "0 or blank turns it off. Needs the pump flow to be set.", "number"),
    FieldSpec("PUMP", "max_volume_unit", "Max volume unit",
              "Whether max volume is in liters or gallons.", "choice", choices=("liters", "gallons")),
    FieldSpec("WEBCAM", "driver", "Camera driver",
              "stub (test pattern), opencv or none.", "choice", choices=("stub", "opencv", "none")),
    FieldSpec("WEBCAM", "port", "Camera number",
              "Which camera to use. 0 is the first one.", "number"),
    FieldSpec("WEBCAM", "resolution_width", "Camera width (pixels)",
              "Picture width requested from the camera.", "number"),
    FieldSpec("WEBCAM", "resolution_height", "Camera height (pixels)",
              "Picture height requested from the camera.", "number"),
    FieldSpec("UI", "port", "Status page port",
              "Local status page on 127.0.0.1. 0 turns it off.", "number"),
)
