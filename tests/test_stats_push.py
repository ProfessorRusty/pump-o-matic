"""The hub pushes /stats totals to agents that ask for them, and the agent page shows them."""
import json

import aiohttp
from aiohttp.test_utils import TestClient, TestServer

from pumpomatic.agent.runtime import Runtime
from pumpomatic.agent.ui import build_ui, hub_stats
from pumpomatic.core import protocol as p
from pumpomatic.hub.__main__ import build_web_app
from pumpomatic.hub.devices import DeviceHub
from pumpomatic.hub.service import Service
from pumpomatic.hub.store import Store

from test_end_to_end import CHAT, GUEST, OWNER, eventually, pair, system, token_for  # noqa: F401  (fixture)


async def test_agent_gets_stats_on_connect_after_a_run_and_after_reset(system):
    service, chat, client, plug, devices = system
    await pair(service, client)
    await eventually(lambda: client.status.stats is not None)
    assert client.status.stats.runs == 0 and client.status.stats.total_seconds == 0

    assert await service.publish_panel(OWNER, CHAT) is None
    await service.press(GUEST, token_for(chat.panels["1"], "⚡ 0.2s"))
    await eventually(lambda: client.status.stats.runs == 1)
    stats = client.status.stats
    assert stats.total_seconds > 0
    assert [t.name for t in stats.top] == ["@guest"]

    service.reset_stats(OWNER)
    await eventually(lambda: client.status.stats.runs == 0)
    assert client.status.stats.top == []


async def test_agents_that_do_not_ask_for_stats_get_none(tmp_path):
    store = Store(tmp_path / "hub.db")
    devices = DeviceHub(store)
    service = Service(store, devices, press_cooldown=0)
    server = TestServer(build_web_app(devices))
    await server.start_server()
    try:
        async with aiohttp.ClientSession() as session:
            async with session.ws_connect(str(server.make_url("/agent")).replace("http", "ws")) as ws:
                hello = p.Hello(name="Old pump", actions=[])  # stats defaults to False, like an older agent.
                assert '"stats":false' in p.dump(hello).replace(" ", "")
                await ws.send_str(json.dumps({k: v for k, v in json.loads(p.dump(hello)).items() if k != "stats"}))
                code = json.loads((await ws.receive(timeout=3)).data)["code"]
                assert "is paired" in service.pair(OWNER, code)
                await ws.receive(timeout=3)  # paired
                service.reset_stats(OWNER)
                try:
                    extra = await ws.receive(timeout=0.5)
                except TimeoutError:
                    extra = None
                assert extra is None or json.loads(extra.data)["type"] != "stats"
    finally:
        await server.close()
        await service.close()
        store.close()


async def test_status_json_words_the_stats_like_the_panels(system, tmp_path):
    service, chat, client, plug, devices = system
    await pair(service, client)
    assert await service.publish_panel(OWNER, CHAT) is None
    await service.press(GUEST, token_for(chat.panels["1"], "⚡ 0.2s"))
    await eventually(lambda: client.status.stats is not None and client.status.stats.runs == 1)
    shown = hub_stats(client.status)
    assert shown["total_on"] == "0s"  # 0.2s rounds the way the panel does.
    assert shown["air_pumped"].endswith("gal)")  # liters_per_minute is set in this fixture.
    assert [(t["rank"], t["label"], t["time"]) for t in shown["top"]] == [(1, "@guest", "0s")]
    assert shown["top"][0]["volume"].endswith("gal)")


async def test_status_json_has_no_stats_before_the_hub_sends_them(tmp_path):
    runtime = Runtime(tmp_path / "agent.ini")
    client = TestClient(TestServer(build_ui(runtime)))
    await client.start_server()
    try:
        assert (await (await client.get("/status.json")).json())["stats"] is None
    finally:
        await client.close()


async def test_reset_from_the_agent_zeroes_the_hub_stats(system, tmp_path):
    service, chat, client, plug, devices = system
    await pair(service, client)
    assert await service.publish_panel(OWNER, CHAT) is None
    await service.press(GUEST, token_for(chat.panels["1"], "⚡ 0.2s"))
    await eventually(lambda: client.status.stats is not None and client.status.stats.runs == 1)
    before = client.status.stats.since

    assert await client.reset_stats() is True
    await eventually(lambda: client.status.stats.runs == 0)
    assert client.status.stats.since > before
    assert client.status.stats.top == []


async def test_reset_route_needs_confirm_and_a_paired_connection(tmp_path):
    runtime = Runtime(tmp_path / "agent.ini")
    client = TestClient(TestServer(build_ui(runtime)))
    await client.start_server()
    headers = {"Content-Type": "application/json"}
    try:
        assert (await client.post("/api/stats/reset", json={}, headers=headers)).status == 400
        assert (await client.post("/api/stats/reset", json={"confirm": False}, headers=headers)).status == 400
        assert (await client.post("/api/stats/reset", json={"confirm": True}, headers=headers)).status == 409
    finally:
        await client.close()
