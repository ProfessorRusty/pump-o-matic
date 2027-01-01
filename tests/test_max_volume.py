"""Max volume: a running total since the last stats reset, enforced on the agent, announced by the hub."""
import asyncio
import time
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

from pumpomatic.agent.plug import StubPlug
from pumpomatic.agent.pump import POPPED_DETAIL, Entry, PumpQueue, Refused
from pumpomatic.agent.runtime import Runtime, max_liters, volume_limit_seconds
from pumpomatic.agent.settings import DEFAULT_INI, config_from_values, settings_from_config
from pumpomatic.agent.ui import build_ui
from pumpomatic.core import protocol as p
from pumpomatic.core.protocol import Requester

from test_end_to_end import CHAT, GUEST, OWNER, eventually, pair, system, token_for  # noqa: F401  (fixture)

AMY = Requester(platform="telegram", user_id="1", name="@amy")
BOB = Requester(platform="telegram", user_id="2", name="@bob")


def settings(tmp_path: Path, **values):
    return settings_from_config(config_from_values(values), tmp_path / "agent.ini")


def test_limit_converts_units_and_is_off_without_a_flow_rate(tmp_path):
    liters = settings(tmp_path, **{"PUMP.max_volume": "2", "PUMP.liters_per_minute": "1"})
    assert max_liters(liters) == 2 and volume_limit_seconds(liters) == 120
    gallons = settings(tmp_path, **{"PUMP.max_volume": "1", "PUMP.max_volume_unit": "gallons", "PUMP.liters_per_minute": "1"})
    assert max_liters(gallons) == pytest.approx(3.785411784)
    no_flow = settings(tmp_path, **{"PUMP.max_volume": "2", "PUMP.liters_per_minute": "0"})
    assert max_liters(no_flow) is None and volume_limit_seconds(no_flow) is None
    off = settings(tmp_path, **{"PUMP.max_volume": "", "PUMP.liters_per_minute": "1"})
    assert volume_limit_seconds(off) is None


@pytest.fixture
async def limited():
    plug = StubPlug()
    q = PumpQueue(plug, max_seconds=5, max_per_user=3, gap_seconds=0, volume_limit_seconds=0.3)
    popped = []
    q.on_popped = popped.append
    await q.start()
    q.set_accepting(True)
    yield q, plug, popped
    await q.close()


async def wait_for(condition, timeout=3.0):
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        await asyncio.sleep(0.01)


async def test_run_is_trimmed_at_the_limit_and_the_pump_pops(limited):
    q, plug, popped = limited
    q.enqueue(Entry(AMY, 0.2))
    q.enqueue(Entry(BOB, 1.0))  # Only 0.1s of volume left for this one.
    q.enqueue(Entry(AMY, 1.0))  # Dropped when the pump pops.
    started = time.monotonic()
    await wait_for(lambda: popped)
    assert time.monotonic() - started < 0.8  # Bob's run stopped at the limit, not after 1s.
    assert popped == [BOB]
    assert q.popped and not q.snapshot().accepting
    assert q.snapshot().detail == POPPED_DETAIL and q.snapshot().queue == []
    assert not plug.is_on
    with pytest.raises(Refused) as refused:
        q.enqueue(Entry(BOB, 1.0))
    assert refused.value.code == "popped"


async def test_reconnect_does_not_reopen_a_popped_pump_but_a_reset_does(limited):
    q, plug, popped = limited
    q.set_used_seconds(0.3)
    assert q.popped and not q.snapshot().accepting
    await q.halt("Lost the hub connection.")
    q.set_used_seconds(0)  # A reset while disconnected must not open the pump.
    assert not q.snapshot().accepting
    q.set_used_seconds(0.3)
    q.set_accepting(True)  # Reconnected, but still over the limit.
    assert not q.snapshot().accepting
    q.set_used_seconds(0)  # Stats reset.
    assert q.snapshot().accepting and q.snapshot().detail == ""
    assert popped == []  # Popping from the hub's totals has no one to name.


async def test_no_limit_means_no_pop():
    q = PumpQueue(StubPlug(), max_seconds=5, max_per_user=3, gap_seconds=0)
    await q.start()
    q.set_accepting(True)
    q.set_used_seconds(10_000)
    assert not q.popped and q.snapshot().accepting
    await q.close()


async def test_hub_announces_the_pop_in_the_panel_chat_and_a_reset_reopens(system):
    service, chat, client, plug, devices = system
    client.max_liters = 0.01  # 1.3 L/min in this fixture: about 0.46s of pumping.
    client.pump.volume_limit_seconds = 0.01 / 1.3 * 60
    await pair(service, client)
    assert await service.publish_panel(OWNER, CHAT) is None
    await service.press(GUEST, token_for(chat.panels["1"], "⚡ 1s"))
    await eventually(lambda: any("popped" in t for t in chat.texts))
    text = next(t for t in chat.texts if "popped" in t)
    assert text.startswith("💥 @guest has popped!") and "0.01 L" in text
    await eventually(lambda: "Max volume reached" in chat.panels["1"].text)
    toast = await service.press(GUEST, token_for(chat.panels["1"], "⚡ 1s"))
    assert "popped" in toast.text
    assert any(m["kind"] == "system" and "popped" in m["text"] for m in client.status.chat)

    service.reset_stats(OWNER)
    await eventually(lambda: client.pump.snapshot().accepting)


@pytest.fixture
async def page(tmp_path):
    ini = tmp_path / "agent.ini"
    ini.write_text(DEFAULT_INI, encoding="utf-8")
    runtime = Runtime(ini)
    await runtime.start(
        settings_from_config(
            config_from_values(
                {"HUB.url": "ws://127.0.0.1:9/agent", "PLUG.driver": "stub", "PUMP.max_volume": "2"}
            ),
            ini,
        )
    )
    client = TestClient(TestServer(build_ui(runtime)))
    await client.start_server()
    try:
        yield runtime, client
    finally:
        await client.close()
        await runtime.stop()


async def test_status_shows_volume_and_asks_about_a_reset_once(page):
    runtime, client = page
    agent = runtime.client
    agent.status.paired = True
    agent.status.stats = p.StatsUpdate(total_seconds=46.2, runs=4)
    agent.pump.set_used_seconds(46.2)
    data = await (await client.get("/status.json")).json()
    assert data["volume"]["limit"].startswith("2.00 L") and data["volume"]["used"].startswith("1.00 L")
    assert data["volume"]["popped"] is False and data["ask_reset"] is True
    resp = await client.post("/api/stats/keep", json={}, headers={"Content-Type": "application/json"})
    assert resp.status == 200
    assert (await (await client.get("/status.json")).json())["ask_reset"] is False
