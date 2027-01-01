"""AgentClient pairing hooks, run against a small fake Hub over a real WebSocket."""

import asyncio

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from pumpomatic.agent.client import AgentClient
from pumpomatic.agent.settings import TokenStore
from pumpomatic.core import protocol as p


class FakeHub:
    """Answers each hello with whatever `reply` says; records the hellos it saw."""

    def __init__(self) -> None:
        self.hellos: list[p.Hello] = []
        self.codes = 0
        self.reply = self.pairing_code

    def pairing_code(self, hello: p.Hello) -> p.BaseModel:
        self.codes += 1
        return p.PairingCode(code=f"CODE{self.codes}", expires_in=600)

    async def handler(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        async for msg in ws:
            hello = p.parse_agent_message(msg.data)
            if isinstance(hello, p.Hello):
                self.hellos.append(hello)
                await ws.send_str(p.dump(self.reply(hello)))
        return ws


async def eventually(condition, timeout=8.0):
    async with asyncio.timeout(timeout):
        while not condition():
            await asyncio.sleep(0.02)


@pytest.fixture
async def rig(tmp_path):
    hub = FakeHub()
    app = web.Application()
    app.router.add_get("/agent", hub.handler)
    server = TestServer(app)
    await server.start_server()
    tokens = TokenStore(tmp_path / "agent-state.json")
    client = AgentClient(
        url=f"ws://127.0.0.1:{server.port}/agent",
        name="Test",
        tokens=tokens,
        pump=None,
        camera=None,
        buttons=(),
    )
    task = asyncio.create_task(client.run_forever())
    yield hub, client, tokens
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    await server.close()


async def test_reconnect_gets_a_new_code(rig):
    hub, client, _ = rig
    await eventually(lambda: client.status.pairing_code == "CODE1")
    assert client.status.pairing_expires_at > 0

    await client.reconnect()
    await eventually(lambda: client.status.pairing_code == "CODE2")
    assert len(hub.hellos) == 2
    assert client.status.pairing_expires_at > 0


async def test_paired_state_after_paired(rig):
    hub, client, tokens = rig
    hub.reply = lambda hello: p.Paired(device_id="d1", token="tok", owner="@owner")
    await eventually(lambda: client.status.paired)
    assert client.status.owner == "@owner"
    assert client.status.pairing_code == ""
    assert client.status.pairing_expires_at == 0
    assert client.status.rejected_reason == ""
    assert tokens.load() == "tok"


async def test_rejected_reason_is_kept(rig):
    hub, client, _ = rig
    hub.reply = lambda hello: p.Rejected(reason="Device was removed.", forget_token=True)
    await eventually(lambda: client.status.rejected_reason == "Device was removed.")
    assert not client.status.paired


async def test_forget_pairing_clears_token_and_asks_for_new_code(rig):
    hub, client, tokens = rig
    hub.reply = lambda hello: p.Paired(device_id="d1", token="tok", owner="@owner")
    await eventually(lambda: client.status.paired)
    assert tokens.load() == "tok"

    hub.reply = hub.pairing_code
    await client.forget_pairing()
    assert tokens.load() is None
    assert not client.status.paired
    assert client.status.owner == ""

    await eventually(lambda: client.status.pairing_code != "")
    assert hub.hellos[-1].token is None
    assert client.status.pairing_expires_at > 0


async def test_pairing_code_is_printed_to_terminal(rig, capsys):
    await eventually(lambda: client_code(rig))
    assert "/pair CODE1" in capsys.readouterr().out


def client_code(rig) -> bool:
    return rig[1].status.pairing_code == "CODE1"
