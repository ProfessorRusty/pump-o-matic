"""The pump queue. The single owner of the plug.

Safety rules (from the original bot, plus new ones for the split design):
- The plug is switched off at startup and in a `finally` after every run.
- Stop and halt act immediately: the running timer is cancelled and the plug goes off.
- Losing the hub halts the queue and refuses new work until the hub welcomes us back.
- If switch-off fails, the queue faults, refuses work and keeps retrying switch-off.
  A fault latches: even once switch-off is confirmed, only an agent restart accepts
  work again, so a person has to look at the plug first.
- max_seconds caps any single run, whatever the hub asks for.

A software timer is not a safety device: a power or network failure on this
machine can still leave the plug on.
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

from pumpomatic.core.protocol import Contributor, PumpState, QueueItem, Requester, RunReport

from .plug import Plug

logger = logging.getLogger(__name__)
POPPED_DETAIL = "Max volume reached. Reset the stats to pump again."
VOLUME_SLACK = 0.05  # Seconds. Timer jitter mustn't leave a useless sliver of volume.
OFF_RETRY_SECONDS = 5


class Refused(Exception):
    """The queue would not take the request. str(exc) is the plain wording;
    code and data let the hub word it itself (see protocol.Result)."""

    def __init__(self, message: str, code: str | None = None, **data: str | int | float) -> None:
        super().__init__(message)
        self.code = code
        self.data = data


@dataclass(slots=True)
class Entry:
    requester: Requester
    seconds: float
    note: str = ""
    contributors: list[Contributor] = field(default_factory=list)  # Burst mode.
    id: str = field(default_factory=lambda: uuid.uuid4().hex)

    def item(self) -> QueueItem:
        return QueueItem(requester=self.requester, seconds=self.seconds, note=self.note)


class PumpQueue:
    def __init__(
        self,
        plug: Plug,
        *,
        max_seconds: float,
        max_per_user: int,
        gap_seconds: float,
        max_queue: int = 512,
        on_change: Callable[[PumpState], None] | None = None,
        on_run_finished: Callable[[RunReport], None] | None = None,
        volume_limit_seconds: float | None = None,
    ) -> None:
        self.plug = plug
        self.max_seconds = max_seconds
        self.max_per_user = max_per_user  # Lives here, not on the hub: this is where the queue is.
        self.gap_seconds = gap_seconds
        self.max_queue = max_queue
        self.on_change = on_change
        self.on_run_finished = on_run_finished
        self._waiting: deque[Entry] = deque()
        self._running: Entry | None = None
        self._run_task: asyncio.Task | None = None
        self._worker: asyncio.Task | None = None
        self._fault_task: asyncio.Task | None = None
        self._wake = asyncio.Event()
        self._gate = asyncio.Event()
        self._gate.set()
        self._plug_state = "off"
        self._accepting = False
        self._latched = False  # Set by a switch-off fault; cleared only by restarting.
        self._detail = "Waiting for the hub."
        self.total_on_seconds = 0.0
        # Max volume, as seconds of pumping since the stats were last reset. None means no limit.
        # used_seconds follows the hub's stats (set_used_seconds) and counts runs locally in between.
        self.volume_limit_seconds = volume_limit_seconds
        self.used_seconds = 0.0
        self.on_popped: Callable[[Requester], None] | None = None
        self._want_accepting = False  # What the hub connection asked for, before the volume limit.
        self._want_detail = self._detail

    # ---- lifecycle --------------------------------------------------------

    async def start(self) -> None:
        await self.plug.connect()
        await self.plug.turn_off()  # Never trust the plug's state at startup.
        self._worker = asyncio.create_task(self._work(), name="pump-worker")
        self._notify()

    async def close(self) -> None:
        self._accepting = self._want_accepting = False
        self._detail = self._want_detail = "Shutting down."
        await self.stop()
        for task in (self._worker, self._fault_task):
            if task:
                task.cancel()
        await asyncio.gather(*(t for t in (self._worker, self._fault_task) if t), return_exceptions=True)
        try:
            await self.plug.turn_off()
        finally:
            await self.plug.close()

    def set_accepting(self, accepting: bool, detail: str = "") -> None:
        self._want_accepting, self._want_detail = accepting, detail
        if self._latched:
            return  # A fault needs a restart, not just a reconnect.
        self._apply_accepting()
        self._notify()

    @property
    def popped(self) -> bool:
        """Max volume reached: no new requests until the stats are reset."""
        return self.volume_limit_seconds is not None and self.used_seconds >= self.volume_limit_seconds - VOLUME_SLACK

    def remaining_seconds(self) -> float | None:
        if self.volume_limit_seconds is None:
            return None
        return max(0.0, self.volume_limit_seconds - self.used_seconds)

    def set_used_seconds(self, seconds: float) -> None:
        """The hub's running total since the last reset. A reset (0) reopens a popped pump."""
        self.used_seconds = max(0.0, seconds)
        if not self._latched:
            self._apply_accepting()
        self._notify()

    def _apply_accepting(self) -> None:
        if self.popped:
            self._accepting = False
            self._detail = POPPED_DETAIL
            self._waiting.clear()  # Nothing more can run until a reset.
        else:
            self._accepting, self._detail = self._want_accepting, self._want_detail

    async def halt(self, reason: str) -> int:
        """Stop everything and refuse new work. Used when the hub connection drops."""
        was_active = self._accepting or self._running is not None
        self._accepting = self._want_accepting = False
        self._want_detail = reason
        if not self._latched:
            self._detail = reason
        dropped = await self.stop()
        if was_active or dropped:  # Quiet while merely retrying a connection.
            logger.warning("Halted: %s (%d entries dropped)", reason, dropped)
        return dropped

    # ---- commands ---------------------------------------------------------

    def enqueue(self, entry: Entry) -> int:
        """Returns the 1-based position, counting the running entry."""
        if self.popped and not self._latched:
            raise Refused(POPPED_DETAIL, "popped")
        if not self._accepting:
            detail = self._detail or "The pump is not accepting requests right now."
            raise Refused(detail, "not_accepting", detail=detail)
        if not 0 < entry.seconds <= self.max_seconds:
            raise Refused(f"Seconds must be more than 0 and at most {self.max_seconds:g}.", "bad_seconds", max=self.max_seconds)
        if len(self._waiting) >= self.max_queue:
            raise Refused("The queue is full. Try again later.", "queue_full")
        who = entry.requester.key  # Names change and collide; ids don't. Linked accounts count once.
        mine = sum(e.requester.key == who for e in self._entries())
        if mine >= self.max_per_user:
            raise Refused(
                f"Limit reached: you have {mine} in the queue (max {self.max_per_user}). "
                "Try again when one finishes.",
                "limit_reached",
                mine=mine,
                max=self.max_per_user,
            )
        self._waiting.append(entry)
        self._wake.set()
        self._notify()
        return len(self._entries())

    def pause(self) -> None:
        self._gate.clear()
        self._notify()

    def resume(self) -> None:
        self._gate.set()
        self._notify()

    async def stop(self) -> int:
        """Cancel the running entry (plug goes off) and drop the waiting ones."""
        dropped = len(self._waiting) + (1 if self._running else 0)
        self._waiting.clear()
        task = self._run_task
        if task and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        self._gate.set()  # A stopped queue must not stay paused.
        self._notify()
        return dropped

    def snapshot(self) -> PumpState:
        return PumpState(
            plug=self._plug_state,
            accepting=self._accepting,
            paused=not self._gate.is_set(),
            running=self._running.item() if self._running else None,
            queue=[e.item() for e in self._waiting],
            total_on_seconds=round(self.total_on_seconds, 1),
            detail=self._detail,
        )

    # ---- internals --------------------------------------------------------

    def _entries(self) -> list[Entry]:
        return ([self._running] if self._running else []) + list(self._waiting)

    def _notify(self) -> None:
        if self.on_change:
            self.on_change(self.snapshot())

    async def _work(self) -> None:
        while True:
            if not self._waiting:
                self._wake.clear()
                await self._wake.wait()
                continue
            if not self._gate.is_set():
                await self._gate.wait()
                continue  # The queue may have changed while paused.
            self._running = self._waiting.popleft()
            self._run_task = asyncio.create_task(self._run(self._running))
            await asyncio.gather(self._run_task, return_exceptions=True)
            self._running = self._run_task = None
            self._notify()
            if self._plug_state == "fault":
                await self._wait_for_fault_to_clear()
            elif self.gap_seconds:
                await asyncio.sleep(self.gap_seconds)

    async def _run(self, entry: Entry) -> None:
        started = None
        outcome = "failed"
        try:
            self._plug_state = "switching"
            self._notify()
            await self.plug.turn_on()
            started = time.monotonic()
            self._plug_state = "on"
            self._notify()
            seconds = entry.seconds
            remaining = self.remaining_seconds()
            if remaining is not None and remaining < seconds:
                seconds = remaining  # Stop exactly at the max volume.
                logger.info("Run trimmed to %.1fs to stay within the max volume", seconds)
            logger.info("Pump ON for %gs (%s)", seconds, entry.requester.name)
            await asyncio.sleep(seconds)
            outcome = "finished"
        except asyncio.CancelledError:
            outcome = "stopped"
            raise
        finally:
            # Runs on success, failure and cancellation (Stop, halt, shutdown).
            await self._switch_off()
            if started is not None:
                ran = time.monotonic() - started  # Until switch-off was confirmed or gave up.
                self.total_on_seconds += ran
                self._report(entry, ran, outcome)
                self._count_volume(entry, ran)
            logger.info("Pump OFF (%s)", entry.requester.name)

    def _count_volume(self, entry: Entry, ran: float) -> None:
        if self.volume_limit_seconds is None:
            return
        was_popped = self.popped
        self.used_seconds += ran  # The hub's next stats update replaces this with its own total.
        if self.popped and not was_popped:
            logger.warning("Max volume reached on %s's run. Not taking requests until the stats are reset.", entry.requester.name)
            if not self._latched:
                self._apply_accepting()
            if self.on_popped:
                try:
                    self.on_popped(entry.requester)
                except Exception:
                    logger.exception("Could not report reaching the max volume")

    def _report(self, entry: Entry, ran: float, outcome: str) -> None:
        if not self.on_run_finished:
            return
        try:
            self.on_run_finished(
                RunReport(
                    run_id=entry.id,
                    requester=entry.requester,
                    contributors=entry.contributors,
                    requested_seconds=entry.seconds,
                    ran_seconds=round(ran, 3),
                    outcome=outcome,
                    finished_at=time.time(),
                )
            )
        except Exception:
            logger.exception("Could not record the run report")  # Never block switch-off.

    async def _switch_off(self) -> None:
        try:
            await self.plug.turn_off()
            self._plug_state = "off"
        except Exception:
            logger.exception("Switch-off failed. Refusing work and retrying.")
            self._plug_state = "fault"
            self._latched = True
            self._accepting = False
            self._detail = "Switch-off was not confirmed. Check the plug. Retrying..."
            self._waiting.clear()
            if not self._fault_task or self._fault_task.done():
                self._fault_task = asyncio.create_task(self._retry_off())
        self._notify()

    async def _retry_off(self) -> None:
        while self._plug_state == "fault":
            await asyncio.sleep(OFF_RETRY_SECONDS)
            try:
                await self.plug.turn_off()
            except Exception as exc:
                logger.warning("Switch-off retry failed: %s", exc)
                continue
            self._plug_state = "off"
            self._detail = "Switch-off confirmed after a fault. Check the plug, then restart the agent."
            logger.info("Switch-off confirmed after a fault.")
            self._notify()

    async def _wait_for_fault_to_clear(self) -> None:
        while self._plug_state == "fault":
            await asyncio.sleep(0.5)
