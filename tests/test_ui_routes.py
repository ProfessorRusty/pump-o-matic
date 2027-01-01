"""Example tests for the agent web UI routes (self-contained)."""
import logging
import re
from pathlib import Path
from unittest.mock import patch

import pytest
from aiohttp.test_utils import TestClient, TestServer

from pumpomatic.agent import ui as ui_module
from pumpomatic.agent.runtime import ReloadResult, Runtime
from pumpomatic.agent.settings import DEFAULT_INI, TokenStore, config_from_values, settings_from_config
from pumpomatic.agent.ui import build_ui

JSON = {"Content-Type": "application/json"}
SECRET_KEY = "ABCDEF0123456789"  # 16 characters, as Tuya requires.
TOKEN = "device-token-xyz-123"


@pytest.fixture
async def env(tmp_path: Path):
    """A Runtime in running mode (stub plug, unreachable hub) behind a real test server."""
    ini = tmp_path / "agent.ini"
    ini.write_text(DEFAULT_INI, encoding="utf-8")
    config = config_from_values({"HUB.url": "ws://127.0.0.1:9/agent", "PLUG.driver": "stub"})
    settings = settings_from_config(config, ini)
    runtime = Runtime(ini)
    await runtime.start(settings)
    client = TestClient(TestServer(build_ui(runtime)))
    await client.start_server()
    try:
        yield runtime, client, ini, tmp_path
    finally:
        await client.close()
        await runtime.stop()


async def test_status_json_keeps_old_fields(env):
    _, client, *_ = env
    resp = await client.get("/status.json")
    assert resp.status == 200
    data = await resp.json()
    for key in ("connected", "paired", "owner", "pairing_code", "last_error", "pump", "log"):
        assert key in data


async def test_served_html_has_no_external_urls(env):
    _, client, *_ = env
    resp = await client.get("/")
    assert resp.status == 200
    html = await resp.text()
    # Any absolute or protocol-relative URL inside an attribute or CSS url().
    attrs = re.findall(r"""(?:src|href|action|data|poster)\s*=\s*["']?\s*([^"'\s>]+)""", html, re.I)
    attrs += re.findall(r"""url\(\s*["']?([^"')]+)""", html, re.I)
    attrs += re.findall(r"""@import\s+["']([^"']+)""", html, re.I)
    external = [u for u in attrs if re.match(r"(?:[a-z][a-z0-9+.-]*:)?//", u, re.I)]
    assert external == []


async def test_wrong_content_type_rejected(env):
    runtime, client, ini, _ = env
    before = ini.read_bytes()
    resp = await client.put("/api/settings", data='{"values": {"HUB.name": "x"}}', headers={"Content-Type": "text/plain"})
    assert resp.status == 415
    resp = await client.post("/api/settings/validate", data="{}", headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert resp.status == 415
    assert ini.read_bytes() == before
    assert runtime.mode == "running"


async def test_forget_without_confirm_keeps_token(env):
    runtime, client, _, tmp_path = env
    store = TokenStore(tmp_path / "agent-state.json")
    store.save(TOKEN, "d1")
    for body in ({}, {"confirm": False}, {"confirm": "yes"}):
        resp = await client.post("/api/pairing/forget", json=body)
        assert resp.status == 400
    assert store.path.exists()
    assert store.load() == TOKEN


async def test_write_failure_reported_and_agent_untouched(env):
    runtime, client, ini, _ = env
    before, old_client, old_settings = ini.read_bytes(), runtime.client, runtime.settings
    with patch.object(ui_module, "write_atomic", side_effect=OSError(28, "No space left on device")):
        resp = await client.put("/api/settings", json={"values": {"HUB.name": "Changed"}})
    assert resp.status == 500
    body = await resp.json()
    assert body["saved"] is False and body["applied"] is False
    assert "No space left on device" in body["error"]
    assert ini.read_bytes() == before
    assert runtime.client is old_client and runtime.settings is old_settings
    assert runtime.mode == "running"


async def test_no_secrets_in_logs_after_save(env, caplog):
    runtime, client, ini, _ = env
    values = {
        "PLUG.driver": "tuya",
        "PLUG.ip": "192.168.1.50",
        "PLUG.device_id": "abc123",
        "PLUG.local_key": SECRET_KEY,
    }
    async def fake_reload(settings):
        return ReloadResult(True)
    with caplog.at_level(logging.DEBUG), patch.object(runtime, "reload", side_effect=fake_reload):
        resp = await client.put("/api/settings", json={"values": values})
        body = await resp.json()
        assert resp.status == 200, body
        assert body["saved"] is True
    assert SECRET_KEY in ini.read_text(encoding="utf-8")  # It was really saved.
    assert "PLUG.local_key" in caplog.text  # The key name is logged, not the value.
    assert SECRET_KEY not in caplog.text
    assert SECRET_KEY not in " ".join(runtime.client.status.log)


async def test_ui_port_change_reports_restart_needed(env):
    runtime, client, *_ = env
    running_port = client.server.port
    other = running_port + 1 if running_port < 65000 else running_port - 1

    async def fake_reload(settings):
        return ReloadResult(True)

    with patch.object(runtime, "reload", side_effect=fake_reload):
        resp = await client.put("/api/settings", json={"values": {"UI.port": str(other)}})
        assert resp.status == 200
        assert (await resp.json())["restart_needed_for"] == ["UI.port"]
        resp = await client.put("/api/settings", json={"values": {"UI.port": str(running_port)}})
        assert resp.status == 200
        assert (await resp.json())["restart_needed_for"] == []
