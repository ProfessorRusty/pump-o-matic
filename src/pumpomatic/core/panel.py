"""Panels: the button grid posted into a chat.

A panel's controls are fixed when it is posted, so a button only carries a short
token ("p:<panel id>:<index>"). Telegram caps callback_data at 64 bytes and Discord
caps custom_id at 100, so all real state lives on the hub. Both platforms use the
same tokens.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from .protocol import ActionSpec, PumpState

REFRESH = "_refresh"  # Handled by the hub, never sent to the agent.
TOP_PUMPERS = 3  # On the panel. /stats shows more.
LITERS_PER_US_GALLON = 3.785411784
BUTTONS_PER_ROW = 4
MAX_QUEUE_SHOWN = 10
_TOKEN = re.compile(r"^p:([A-Za-z0-9]{1,16}):(\d{1,3})$")


@dataclass(frozen=True, slots=True)
class Control:
    action: str
    arg: str | None
    label: str
    admin_only: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


# Next to each name on the leaderboard, so people can tell who pumped from where.
PLATFORM_ICONS = {"telegram": "✈️", "discord": "🎮"}


@dataclass(frozen=True, slots=True)
class Pumper:
    """One person on the leaderboard. Linked Telegram and Discord identities count as one."""

    name: str  # The newest name they pumped under.
    seconds: float  # Credited on time.
    platforms: tuple[str, ...] = ()  # Where they pumped from, e.g. ("discord", "telegram").

    @property
    def label(self) -> str:
        icons = "".join(PLATFORM_ICONS.get(platform, "") for platform in self.platforms)
        return f"{icons} {self.name}" if icons else self.name


@dataclass(frozen=True, slots=True)
class Stats:
    """Running totals for one device, since its stats were last reset."""

    total_seconds: float = 0
    runs: int = 0
    liters_per_minute: float | None = None
    top: list[Pumper] = field(default_factory=list)  # Best first.
    since: float = 0  # Unix time of the last reset; 0 means never.


@dataclass(frozen=True, slots=True)
class Button:
    label: str
    token: str
    kind: str = "plain"  # "arg" (pump durations), "plain" or "admin". Discord colours by it.


@dataclass(frozen=True, slots=True)
class PanelView:
    text: str
    rows: list[list[Button]]


def encode_token(panel_id: str, index: int) -> str:
    return f"p:{panel_id}:{index}"


def decode_token(data: str | None) -> tuple[str, int] | None:
    match = _TOKEN.match(data or "")
    return (match[1], int(match[2])) if match else None


def build_controls(actions: list[ActionSpec]) -> list[Control]:
    """Turn the agent's manifest into an ordered control list.

    Order: one button per arg (pump durations), then plain actions plus Refresh,
    then admin actions.
    """
    with_args, plain, admin = [], [], []
    for spec in actions:
        if spec.args:
            for arg in spec.args:
                with_args.append(Control(spec.id, arg, spec.label.format(arg=arg), spec.admin_only))
        else:
            target = admin if spec.admin_only else plain
            target.append(Control(spec.id, None, spec.label, spec.admin_only))
    plain.append(Control(REFRESH, None, "↻ Refresh"))
    return [*with_args, *plain, *admin]


def format_duration(seconds: float) -> str:
    seconds = round(seconds)
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    parts = [f"{hours}h" if hours else "", f"{minutes}m" if minutes else ""]
    return " ".join([*filter(None, parts), f"{secs}s"])


def format_volume(seconds: float, liters_per_minute: float) -> str:
    return format_liters(seconds / 60 * liters_per_minute)


def format_liters(liters: float) -> str:
    return f"{liters:.2f} L ({liters / LITERS_PER_US_GALLON:.2f} gal)"


def pumper_amount(seconds: float, liters_per_minute: float | None) -> str:
    """On time, plus the air it moved when the pump's flow is known: "40s · 0.87 L (0.23 gal)"."""
    duration = format_duration(seconds)
    return f"{duration} · {format_volume(seconds, liters_per_minute)}" if liters_per_minute else duration


def stats_lines(stats: Stats, top: int = TOP_PUMPERS) -> list[str]:
    """The same block v2 showed under the queue."""
    lines = [f"Total on time: {format_duration(stats.total_seconds)}"]
    if stats.liters_per_minute:
        lines.append(f"Air pumped: {format_volume(stats.total_seconds, stats.liters_per_minute)}")
    ranked = [pumper for pumper in stats.top[:top] if pumper.seconds > 0]
    if ranked:
        lines += ["", "🏆 Top pumpers"]
        lines += [
            f"{rank}. {pumper.label}: {pumper_amount(pumper.seconds, stats.liters_per_minute)}"
            for rank, pumper in enumerate(ranked, 1)
        ]
    return lines


def _seconds(value: float) -> str:
    return f"{value:g}s"


def render_text(device_name: str, online: bool, state: PumpState | None, stats: Stats | None = None) -> str:
    lines = [f"🎛 {device_name} — {'🟢 online' if online else '🔴 offline'}"]
    if online and state is None:
        # Connected, but its first status report hasn't arrived yet: the next refresh fills this in.
        lines.append("Connecting to the pump. Its status will show here in a moment.")
        if stats:
            lines += ["", *stats_lines(stats)]
        return "\n".join(lines)
    if not online or state is None:  # state is None only when offline by now
        lines.append("The apparatus has stepped out of the lab. Buttons will work again when it reconnects.")
        if stats:
            lines += ["", *stats_lines(stats)]
        return "\n".join(lines)
    plug = {"off": "⚪ off", "switching": "🟠 switching", "on": "🟢 ON", "fault": "🔴 FAULT"}[state.plug]
    lines.append(f"Plug: {plug}")
    if state.detail:
        lines.append(state.detail)
    entries = ([state.running] if state.running else []) + state.queue
    if entries:
        lines.append("")
        lines.append("On the bench:")
        for position, item in enumerate(entries[:MAX_QUEUE_SHOWN], 1):
            running = " (pumping now)" if position == 1 and state.running else ""
            note = f" - {item.note}" if item.note else ""
            lines.append(f"{position}. {item.requester.name}: {_seconds(item.seconds)}{note}{running}")
        if len(entries) > MAX_QUEUE_SHOWN:
            lines.append(f"...and {len(entries) - MAX_QUEUE_SHOWN} more waiting their turn")
    else:
        lines.append("The bench is empty. Who's first? ⚡")
    if stats:
        lines += ["", *stats_lines(stats)]
    if state.paused:
        lines.append("")
        lines.append("⏸ Experiment paused. The current run finishes, then the queue waits for the owner.")
    return "\n".join(lines)


def render_panel(
    panel_id: str,
    device_name: str,
    online: bool,
    controls: list[Control],
    state: PumpState | None,
    stats: Stats | None = None,
) -> PanelView:
    paused = bool(state and state.paused)
    hidden = {"pause"} if paused else {"resume"}  # Show whichever one applies.
    rows: list[list[Button]] = []
    current: list[Button] = []
    group = None
    for index, control in enumerate(controls):
        if control.action in hidden:
            continue
        kind = "arg" if control.arg is not None else ("admin" if control.admin_only else "plain")
        if current and (kind != group or len(current) == BUTTONS_PER_ROW):
            rows.append(current)
            current = []
        group = kind
        current.append(Button(control.label, encode_token(panel_id, index), kind))
    if current:
        rows.append(current)
    return PanelView(render_text(device_name, online, state, stats), rows)
