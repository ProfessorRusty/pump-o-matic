"""The WebSocket protocol between the hub and an agent.

The agent always dials out to the hub (ws://hub/agent), so a camera box behind NAT
needs no open ports. Every frame is one JSON object with a "type" field.

Agent -> hub: hello, result, state, run_report, reset_stats, popped
Hub -> agent: pairing_code, paired, welcome, rejected, run, stats (only to agents that set hello.stats)

Bump PROTOCOL_VERSION on any incompatible change.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field, TypeAdapter

PROTOCOL_VERSION = 1


class Requester(BaseModel):
    """Who pressed the button. user_id is platform-scoped, so (platform, user_id) is unique.

    account: the hub's account id when the presser has one. Linked Telegram and
    Discord identities share it, so the agent can count one person once. Agents
    from before Discord ignore it, and it is None from hubs before Discord.
    """

    platform: str  # "telegram" or "discord"
    user_id: str
    name: str
    account: str | None = None

    @property
    def key(self) -> str:
        """Who this is, for per-person limits: the account if known, else the platform id."""
        return f"account:{self.account}" if self.account else f"{self.platform}:{self.user_id}"


class ActionSpec(BaseModel):
    """One thing the agent can do. The hub builds panel buttons from these.

    args: one button per arg (e.g. pump durations). Empty means a single button.
    label: may contain "{arg}".
    admin_only: the hub only lets the device owner press it.
    """

    id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,15}$")
    label: str
    args: list[str] = []
    admin_only: bool = False


class QueueItem(BaseModel):
    requester: Requester
    seconds: float
    note: str = ""


class PumpState(BaseModel):
    """A full snapshot. The agent sends one after every change; the hub renders it."""

    plug: Literal["off", "switching", "on", "fault"] = "off"
    accepting: bool = False  # False while disconnected, faulted or shutting down.
    paused: bool = False
    running: QueueItem | None = None
    queue: list[QueueItem] = []  # Waiting entries, not including `running`.
    total_on_seconds: float = 0
    detail: str = ""  # Human-readable reason, e.g. why it is not accepting.


# ---- agent -> hub ---------------------------------------------------------


class Hello(BaseModel):
    type: Literal["hello"] = "hello"
    protocol: int = PROTOCOL_VERSION
    token: str | None = None  # None asks the hub for a pairing code.
    name: str
    actions: list[ActionSpec]
    liters_per_minute: float | None = Field(default=None, gt=0)  # Pump flow, for "Air pumped".
    stats: bool = False  # Set by agents that show the hub's stats. Hubs send StatsUpdate only to these.


class Result(BaseModel):
    """The outcome of one run.

    code says what happened and data holds its numbers, e.g. code "queued" with
    {"seconds": 5, "position": 2}. The hub writes the words people see from these,
    so the bot's voice lives in one place (hub/wording.py). message is the agent's
    own plain wording: the fallback for a code the hub doesn't know, and for
    agents from before codes. Hubs from before codes ignore code and data.
    """

    type: Literal["result"] = "result"
    request_id: str
    ok: bool
    message: str = ""
    code: str | None = None
    data: dict[str, str | int | float] = {}
    photo_b64: str | None = None


class State(BaseModel):
    type: Literal["state"] = "state"
    state: PumpState


class Contributor(BaseModel):
    requester: Requester
    seconds: float


class RunReport(BaseModel):
    """One finished run, for the stats. Sent at least once; run_id lets the hub drop repeats.

    ran_seconds is the measured on time. Credit goes to the requester, or is split
    between contributors (burst mode) by their share of requested_seconds.
    """

    type: Literal["run_report"] = "run_report"
    run_id: str
    requester: Requester
    contributors: list[Contributor] = []
    requested_seconds: float
    ran_seconds: float
    outcome: Literal["finished", "stopped", "failed"]
    finished_at: float  # Unix time on the agent.


# ---- hub -> agent ---------------------------------------------------------


class PairingCode(BaseModel):
    type: Literal["pairing_code"] = "pairing_code"
    code: str
    expires_in: int  # seconds


class Paired(BaseModel):
    type: Literal["paired"] = "paired"
    device_id: str
    token: str  # Store it; send it in every later hello.
    owner: str


class Welcome(BaseModel):
    type: Literal["welcome"] = "welcome"
    device_id: str
    owner: str


class Rejected(BaseModel):
    """The hub refused the hello. If forget_token, the agent should drop its token and re-pair."""

    type: Literal["rejected"] = "rejected"
    reason: str
    forget_token: bool = False


class Run(BaseModel):
    type: Literal["run"] = "run"
    request_id: str
    action: str
    arg: str | None = None
    requester: Requester
    note: str = ""
    contributors: list[Contributor] = []  # For burst mode: who added what.


class StatsPumper(BaseModel):
    name: str
    seconds: float
    platforms: list[str] = []


class StatsUpdate(BaseModel):
    """The same totals the chat panels show: sent on connect, and after each recorded run or stats reset."""

    type: Literal["stats"] = "stats"
    total_seconds: float = 0
    runs: int = 0
    liters_per_minute: float | None = None
    since: float = 0  # Unix time of the last reset; 0 means never.
    top: list[StatsPumper] = []


class ResetStats(BaseModel):
    """Start this device's stats from zero, like /resetstats in a chat. The hub answers with a StatsUpdate."""

    type: Literal["reset_stats"] = "reset_stats"


class Popped(BaseModel):
    """The pump reached its max volume on this person's run and stopped taking requests.
    Hubs that don't know this message log it and carry on."""

    type: Literal["popped"] = "popped"
    requester: Requester
    limit_liters: float = Field(gt=0)


AgentMessage = Annotated[Hello | Result | State | RunReport | ResetStats | Popped, Field(discriminator="type")]
HubMessage = Annotated[
    PairingCode | Paired | Welcome | Rejected | Run | StatsUpdate, Field(discriminator="type")
]

_agent_adapter: TypeAdapter[AgentMessage] = TypeAdapter(AgentMessage)
_hub_adapter: TypeAdapter[HubMessage] = TypeAdapter(HubMessage)


def parse_agent_message(raw: str | bytes) -> Hello | Result | State | RunReport | ResetStats | Popped:
    """Raises pydantic.ValidationError on anything malformed."""
    return _agent_adapter.validate_json(raw)


def parse_hub_message(raw: str | bytes) -> PairingCode | Paired | Welcome | Rejected | Run | StatsUpdate:
    return _hub_adapter.validate_json(raw)


def dump(message: BaseModel) -> str:
    return message.model_dump_json()
