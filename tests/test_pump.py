import asyncio

import pytest

from pumpomatic.agent.plug import StubPlug
from pumpomatic.agent.pump import Entry, PumpQueue, Refused
from pumpomatic.core.protocol import Requester

AMY = Requester(platform="telegram", user_id="1", name="@amy")
BOB = Requester(platform="telegram", user_id="2", name="@bob")


@pytest.fixture
async def queue():
    plug = StubPlug()
    q = PumpQueue(plug, max_seconds=5, max_per_user=2, gap_seconds=0)
    await q.start()
    q.set_accepting(True)
    yield q
    await q.close()


async def wait_for(condition, timeout=2.0):
    async with asyncio.timeout(timeout):
        while not condition():
            await asyncio.sleep(0.01)


async def test_startup_switches_off_first():
    plug = StubPlug()
    q = PumpQueue(plug, max_seconds=5, max_per_user=2, gap_seconds=0)
    await q.start()
    assert plug.history == ["connect", "off"]
    await q.close()
    assert plug.history[-2:] == ["off", "close"]


async def test_refuses_until_hub_says_ok():
    q = PumpQueue(StubPlug(), max_seconds=5, max_per_user=2, gap_seconds=0)
    await q.start()
    with pytest.raises(Refused):
        q.enqueue(Entry(AMY, 1))
    await q.close()


async def test_runs_in_order_and_switches_off(queue):
    queue.enqueue(Entry(AMY, 0.05))
    queue.enqueue(Entry(BOB, 0.05))
    await wait_for(lambda: queue.plug.history.count("on") == 2 and not queue.snapshot().running)
    assert queue.plug.history[1:] == ["off", "on", "off", "on", "off"]
    assert not queue.plug.is_on
    assert queue.total_on_seconds >= 0.1


async def test_per_user_limit_and_cap(queue):
    queue.pause()
    queue.enqueue(Entry(AMY, 1))
    queue.enqueue(Entry(AMY, 1))
    with pytest.raises(Refused, match="Limit reached"):
        queue.enqueue(Entry(AMY, 1))
    with pytest.raises(Refused, match="at most 5"):
        queue.enqueue(Entry(BOB, 6))


async def test_halt_mid_run_switches_off_and_refuses(queue):
    queue.enqueue(Entry(AMY, 5))
    queue.enqueue(Entry(BOB, 5))
    await wait_for(lambda: queue.plug.is_on)
    dropped = await queue.halt("Lost the hub connection.")
    assert dropped == 2
    assert not queue.plug.is_on
    assert queue.snapshot().accepting is False
    with pytest.raises(Refused, match="Lost the hub"):
        queue.enqueue(Entry(AMY, 1))


async def test_stop_clears_paused_queue(queue):
    queue.pause()
    queue.enqueue(Entry(AMY, 1))
    assert await queue.stop() == 1
    state = queue.snapshot()
    assert state.queue == [] and not state.paused


async def test_failed_switch_off_faults_and_refuses(queue, monkeypatch):
    monkeypatch.setattr("pumpomatic.agent.pump.OFF_RETRY_SECONDS", 0.05)
    queue.enqueue(Entry(AMY, 0.05))
    await wait_for(lambda: queue.plug.is_on)
    queue.plug.fail_off = True
    await wait_for(lambda: queue.snapshot().plug == "fault")
    with pytest.raises(Refused, match="not confirmed"):
        queue.enqueue(Entry(BOB, 1))
    queue.set_accepting(True)  # The hub reconnecting must not clear a fault.
    assert queue.snapshot().accepting is False
    queue.plug.fail_off = False
    await wait_for(lambda: queue.snapshot().plug == "off")
    assert not queue.plug.is_on
    queue.set_accepting(True)  # Still latched after the retry succeeds: restart required.
    assert queue.snapshot().accepting is False
    assert "restart" in queue.snapshot().detail
    with pytest.raises(Refused):
        queue.enqueue(Entry(BOB, 1))


async def test_limit_counts_by_user_id_not_name(queue):
    queue.pause()
    queue.enqueue(Entry(AMY, 1))
    queue.enqueue(Entry(AMY.model_copy(update={"name": "Amy (renamed)"}), 1))
    with pytest.raises(Refused, match="Limit reached"):
        queue.enqueue(Entry(AMY.model_copy(update={"name": "someone else"}), 1))
    queue.enqueue(Entry(BOB.model_copy(update={"name": AMY.name}), 1))  # Same name, other id: fine.


async def test_reports_each_run_with_measured_time(queue):
    reports = []
    queue.on_run_finished = reports.append
    queue.enqueue(Entry(AMY, 0.05))
    await wait_for(lambda: len(reports) == 1)
    assert reports[0].outcome == "finished" and reports[0].requester == AMY
    assert 0.04 <= reports[0].ran_seconds < 0.5

    queue.enqueue(Entry(BOB, 5))
    await wait_for(lambda: queue.plug.is_on)
    await queue.stop()
    assert reports[1].outcome == "stopped" and reports[1].ran_seconds < 1  # Only the time it was on.
