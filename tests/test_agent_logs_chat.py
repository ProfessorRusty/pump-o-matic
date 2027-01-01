"""The debug log ring, its endpoint, hub-traffic tracing and the live queue feed."""
import json
import logging
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

from pumpomatic.agent.logbuffer import MASK, LogBuffer, redact_json
from pumpomatic.agent.runtime import Runtime
from pumpomatic.agent.settings import DEFAULT_INI, config_from_values, settings_from_config
from pumpomatic.agent.ui import build_ui
from pumpomatic.core import protocol as p


def record(buffer: LogBuffer, text: str, level=logging.INFO, name="pumpomatic.agent"):
    buffer.emit(logging.LogRecord(name, level, __file__, 1, text, None, None))


def test_since_returns_only_newer_lines_and_caps_the_ring():
    buffer = LogBuffer(max_lines=3)
    for i in range(5):
        record(buffer, f"line {i}")
    lines, last = buffer.since(0)
    assert [l["text"] for l in lines] == ["line 2", "line 3", "line 4"]
    assert last == 5
    assert [l["text"] for l in buffer.since(4)[0]] == ["line 4"]
    assert buffer.since(5) == ([], 5)


def test_known_secrets_are_masked_on_read_even_if_logged_earlier():
    buffer = LogBuffer()
    record(buffer, "using key ABCDEF0123456789 for the plug")
    assert "ABCDEF0123456789" in buffer._lines[0].text
    assert buffer.since(0, ("ABCDEF0123456789",))[0][0]["text"] == f"using key {MASK} for the plug"
    assert buffer.since(0, ("ab",))[0][0]["text"].startswith("using key ABC")  # Too short to mask safely.


def test_hub_messages_are_redacted_by_key():
    hello = p.dump(p.Hello(token="secret-token-1", name="Pump", actions=[]))
    paired = p.dump(p.Paired(device_id="d1", token="secret-token-2", owner="@me"))
    for raw, secret in ((hello, "secret-token-1"), (paired, "secret-token-2")):
        text = redact_json(raw)
        assert secret not in text and MASK in text
    assert json.loads(redact_json(hello))["name"] == "Pump"
    assert "secret" not in redact_json(p.dump(p.Hello(token=None, name="Pump", actions=[])))


@pytest.fixture
async def env(tmp_path: Path):
    ini = tmp_path / "agent.ini"
    ini.write_text(DEFAULT_INI, encoding="utf-8")
    settings = settings_from_config(
        config_from_values({"HUB.url": "ws://127.0.0.1:9/agent", "PLUG.driver": "stub"}), ini
    )
    runtime = Runtime(ini)
    await runtime.start(settings)
    buffer = LogBuffer()
    client = TestClient(TestServer(build_ui(runtime, logs=buffer)))
    await client.start_server()
    try:
        yield runtime, client, buffer
    finally:
        await client.close()
        await runtime.stop()


async def test_logs_endpoint_is_incremental_and_masks_the_device_token(env):
    runtime, client, buffer = env
    runtime.client.tokens.save("tok-ABCDEFGH-1234", "dev1")
    record(buffer, "first")
    record(buffer, "token tok-ABCDEFGH-1234 leaked", logging.DEBUG)
    data = await (await client.get("/api/logs")).json()
    assert [l["text"] for l in data["lines"]] == ["first", f"token {MASK} leaked"]
    assert data["lines"][1]["level"] == "DEBUG"
    record(buffer, "second")
    newer = await (await client.get(f"/api/logs?after={data['last']}")).json()
    assert [l["text"] for l in newer["lines"]] == ["second"]
    assert (await client.get("/api/logs?after=abc")).status == 400


async def test_logs_endpoint_rejects_foreign_hosts(env):
    _, client, _ = env
    assert (await client.get("/api/logs", headers={"Host": "evil.example"})).status == 403


async def test_queue_feed_records_notes_and_finished_runs(env):
    runtime, client, _ = env
    agent = runtime.client
    agent.pump.set_accepting(True)  # The test hub is unreachable, which would refuse runs.
    who = p.Requester(platform="telegram", user_id="1", name="Ada")
    result = await agent._execute(p.Run(request_id="r1", action="pump", arg="0.2", requester=who, note="hi pump!"))
    assert result.ok
    await agent._execute(p.Run(request_id="r2", action="pause", requester=who))
    chat = (await (await client.get("/status.json")).json())["chat"]
    assert chat[0]["kind"] == "queued"
    assert (chat[0]["name"], chat[0]["text"], chat[0]["seconds"]) == ("Ada", "hi pump!", 0.2)
    assert chat[1]["kind"] == "system" and "Ada paused" in chat[1]["text"]
    agent._queue_report(
        p.RunReport(
            run_id="x", requester=who, requested_seconds=0.2, ran_seconds=0.2, outcome="finished", finished_at=1.0
        )
    )
    last = agent.status.chat[-1]
    assert (last["kind"], last["name"], last["text"]) == ("done", "Ada", "finished")
    assert [m["seq"] for m in agent.status.chat] == [1, 2, 3]
