"""Runtime reload and agent startup, against a fake Hub over a real WebSocket."""

import asyncio
import dataclasses

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from pumpomatic.agent import __main__ as agent_main
from pumpomatic.agent import runtime as runtime_module
from pumpomatic.agent.__main__ import read_startup
from pumpomatic.agent.plug import StubPlug
from pumpomatic.agent.runtime import Runtime
from pumpomatic.agent.settings import DEFAULT_INI, TokenStore, settings_from_config, config_from_values
from pumpomatic.core import protocol as p


class FakeHub:
    def __init__(self) -> None:
        self.hellos: list[p.Hello] = []

    async def handler(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        async for msg in ws:
            hello = p.parse_agent_message(msg.data)
            if isinstance(hello, p.Hello):
                self.hellos.append(hello)
                if hello.token:
                    continue
                await ws.send_str(p.dump(p.Paired(device_id="d1", token="tok", owner="@owner")))
        return ws


class LoggedPlug(StubPlug):
    """A stub plug that writes its calls into a log shared with every other plug."""

    def __init__(self, label: str, log: list[str]) -> None:
        super().__init__()
        self.label, self.log = label, log

    async def connect(self) -> None:
        self.log.append(f"{self.label}:connect")
        await super().connect()

    async def turn_off(self) -> None:
        self.log.append(f"{self.label}:off")
        await super().turn_off()


async def eventually(condition, timeout=8.0):
    async with asyncio.timeout(timeout):
        while not condition():
            await asyncio.sleep(0.02)


@pytest.fixture
async def hub():
    fake = FakeHub()
    app = web.Application()
    app.router.add_get("/agent", fake.handler)
    server = TestServer(app)
    await server.start_server()
    fake.url = f"ws://127.0.0.1:{server.port}/agent"
    yield fake
    await server.close()


def make_settings(hub, tmp_path, **changes):
    config = config_from_values({"HUB.url": hub.url, "UI.port": "0"})
    return dataclasses.replace(settings_from_config(config, tmp_path / "agent.ini"), **changes)


@pytest.fixture
async def runtime():
    rt = Runtime()
    yield rt
    await rt.stop()


async def test_reload_switches_old_plug_off_before_new_plug_starts(hub, tmp_path, runtime, monkeypatch):
    log: list[str] = []
    labels = iter(["old", "new"])
    monkeypatch.setattr(runtime_module, "build_plug", lambda s: LoggedPlug(next(labels), log))

    settings = make_settings(hub, tmp_path)
    await runtime.start(settings)
    assert runtime.mode == "running"

    result = await runtime.reload(dataclasses.replace(settings, name="Renamed"))
    assert result.applied
    assert runtime.mode == "running"
    assert runtime.settings.name == "Renamed"
    assert log.index("old:off") < log.index("new:connect")


async def test_token_is_reused_after_reload(hub, tmp_path, runtime):
    settings = make_settings(hub, tmp_path)
    await runtime.start(settings)
    await eventually(lambda: runtime.client.status.paired)
    assert TokenStore(settings.state_path).load() == "tok"

    assert (await runtime.reload(dataclasses.replace(settings, name="Again"))).applied
    await eventually(lambda: any(h.token == "tok" for h in hub.hellos))
    assert not runtime.client.status.pairing_code
    assert TokenStore(settings.state_path).load() == "tok"


async def test_failing_plug_builder_rolls_back_to_previous_settings(hub, tmp_path, runtime, monkeypatch):
    log: list[str] = []
    calls = {"n": 0}

    def builder(s):
        calls["n"] += 1
        if s.name == "Broken":
            raise RuntimeError("no such plug")
        return LoggedPlug(f"plug{calls['n']}", log)

    monkeypatch.setattr(runtime_module, "build_plug", builder)
    settings = make_settings(hub, tmp_path)
    await runtime.start(settings)

    result = await runtime.reload(dataclasses.replace(settings, name="Broken"))
    assert not result.applied
    assert "no such plug" in result.error
    assert runtime.reload_error == result.error
    assert runtime.mode == "running"
    assert runtime.settings == settings
    assert runtime.client is not None
    # plug1 was switched off before the restored plug (plug3) started; plug2 never existed.
    assert log.index("plug1:off") < log.index("plug3:connect")
    assert "plug2:connect" not in log


async def test_first_run_writes_defaults_and_starts_nothing(hub, tmp_path, runtime, monkeypatch):
    monkeypatch.setattr(runtime_module, "build_plug", lambda s: pytest.fail("plug must not be built"))
    path = tmp_path / "agent.ini"

    startup = read_startup(path)
    assert path.read_text(encoding="utf-8") == DEFAULT_INI
    assert startup.first_run
    assert startup.settings is None
    assert startup.config_errors == {}

    await runtime.start(startup.settings, first_run=startup.first_run, config_errors=startup.config_errors)
    assert runtime.mode == "setup"
    assert runtime.first_run
    assert runtime.client is None
    await asyncio.sleep(0.1)
    assert hub.hellos == []


async def test_first_save_then_reload_starts_plug_and_hub(hub, tmp_path, runtime):
    path = tmp_path / "agent.ini"
    startup = read_startup(path)
    await runtime.start(None, first_run=startup.first_run)

    result = await runtime.reload(make_settings(hub, tmp_path))
    assert result.applied
    assert runtime.mode == "running"
    assert not runtime.first_run
    await eventually(lambda: len(hub.hellos) == 1)


async def test_invalid_file_starts_in_setup_mode_with_errors(hub, tmp_path, runtime, monkeypatch):
    monkeypatch.setattr(runtime_module, "build_plug", lambda s: pytest.fail("plug must not be built"))
    path = tmp_path / "agent.ini"
    path.write_text(
        DEFAULT_INI.replace("max_seconds = 60", "max_seconds = lots").replace("port = 8781", "port = 9000"),
        encoding="utf-8",
    )
    before = path.read_bytes()

    startup = read_startup(path)
    assert not startup.first_run
    assert startup.settings is None
    assert "PUMP.max_seconds" in startup.config_errors
    assert startup.ui_port == 9000
    assert path.read_bytes() == before

    await runtime.start(startup.settings, config_errors=startup.config_errors)
    assert runtime.mode == "setup"
    assert runtime.config_errors == startup.config_errors
    assert runtime.client is None
    await asyncio.sleep(0.1)
    assert hub.hellos == []


def test_unreadable_ui_port_falls_back_to_default(tmp_path):
    path = tmp_path / "agent.ini"
    path.write_text(DEFAULT_INI.replace("port = 8781", "port = abc"), encoding="utf-8")
    startup = read_startup(path)
    assert startup.settings is None
    assert "UI.port" in startup.config_errors
    assert startup.ui_port == agent_main.DEFAULT_UI_PORT


async def test_ui_port_zero_starts_no_ui(hub, tmp_path, monkeypatch, capsys):
    path = tmp_path / "agent.ini"
    path.write_text(
        DEFAULT_INI.replace("port = 8781", "port = 0").replace("wss://pump-o-matic.rustys-workshop.dev/agent", hub.url),
        encoding="utf-8",
    )
    startup = read_startup(path)
    assert startup.settings is not None
    assert startup.ui_port == 0

    built = []
    monkeypatch.setattr(agent_main, "build_ui", lambda rt: built.append(rt) or web.Application())
    task = asyncio.create_task(agent_main.run(path))
    await eventually(lambda: len(hub.hellos) == 1)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert built == []
    assert "Settings page" not in capsys.readouterr().out
