"""Property 6: secrets never appear in settings-page responses."""
import asyncio
import json
import tempfile
from pathlib import Path

from aiohttp.test_utils import TestClient, TestServer
from hypothesis import HealthCheck, given, settings, strategies as st

from pumpomatic.agent.runtime import Runtime
from pumpomatic.agent.ui import build_ui

_ALPHABET = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
# The prefixes keep the secrets distinct from page text, so a hit means a real leak.
passwords = st.text(_ALPHABET, min_size=1, max_size=24).map(lambda s: "pw_" + s)
local_keys = st.text(_ALPHABET, min_size=1, max_size=24).map(lambda s: "lk_" + s)
tokens = st.text(_ALPHABET, min_size=1, max_size=24).map(lambda s: "tok_" + s)

_INI = """\
[HUB]
url = ws://127.0.0.1:1/agent
name = My pump
[PLUG]
driver = stub
password = {password}
local_key = {local_key}
[UI]
port = 0
"""


async def _exercise(password: str, local_key: str, token: str) -> list[tuple[str, str]]:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "agent.ini"
        path.write_text(_INI.format(password=password, local_key=local_key), encoding="utf-8")
        (Path(tmp) / "agent-state.json").write_text(json.dumps({"token": token, "device_id": "d1"}), encoding="utf-8")
        runtime = Runtime(path)
        await runtime.start(None)
        bodies: list[tuple[str, str]] = []
        try:
            async with TestClient(TestServer(build_ui(runtime))) as client:
                async def record(label: str, response) -> None:
                    bodies.append((label, await response.text()))

                await record("GET /", await client.get("/"))
                await record("GET /status.json", await client.get("/status.json"))
                await record("GET /api/settings", await client.get("/api/settings"))
                # Keep-stored secrets (null), then replace them with the same values, then an invalid edit.
                for values in (
                    {"HUB.name": "Renamed", "PLUG.password": None, "PLUG.local_key": None},
                    {"PLUG.password": password, "PLUG.local_key": local_key},
                    {"PUMP.max_seconds": "not a number", "PLUG.password": password},
                ):
                    await record("POST validate", await client.post("/api/settings/validate", json={"values": values}))
                for values in (
                    {"PUMP.max_seconds": "not a number", "PLUG.password": password},
                    {"HUB.name": "Renamed", "PLUG.password": None, "PLUG.local_key": None},
                    {"PLUG.password": password, "PLUG.local_key": local_key},
                ):
                    await record("PUT /api/settings", await client.put("/api/settings", json={"values": values}))
                # The runtime is now up with the token on disk.
                await record("GET /status.json (after save)", await client.get("/status.json"))
                await record("GET /api/settings (after save)", await client.get("/api/settings"))
        finally:
            await runtime.stop()
        return bodies


# Feature: agent-web-ui, Property 6: Secrets never appear in responses
# **Validates: Requirements 6.1, 6.7**
@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(password=passwords, local_key=local_keys, token=tokens)
def test_secrets_never_appear_in_responses(password, local_key, token):
    bodies = asyncio.run(_exercise(password, local_key, token))
    for label, body in bodies:
        for secret in (password, local_key, token):
            assert secret not in body, f"{label} leaked {secret!r}"
