"""Property test: submitting null for secret fields keeps the stored secrets."""
from __future__ import annotations
import asyncio
import string
import tempfile
from configparser import ConfigParser
from pathlib import Path
from aiohttp.test_utils import TestClient, TestServer
from hypothesis import HealthCheck, given, settings, strategies as st
from pumpomatic.agent.ini_edit import update_ini
from pumpomatic.agent.runtime import ReloadResult, Runtime
from pumpomatic.agent.settings import DEFAULT_INI
from pumpomatic.agent.ui import build_ui
_WORD = st.text(alphabet=string.ascii_letters + string.digits, min_size=1, max_size=12)
# Printable ASCII with no edge whitespace (configparser strips it).
_SECRET = st.text(alphabet=string.printable[:94], min_size=1, max_size=20)
class _NoReloadRuntime(Runtime):
    """Real Runtime state; reload does not start a plug or Hub connection."""
    async def reload(self, settings) -> ReloadResult:
        return ReloadResult(applied=True)
def _read_secrets(path: Path) -> tuple[str, str]:
    config = ConfigParser(interpolation=None)
    config.read_string(path.read_text(encoding="utf-8"))
    return config.get("PLUG", "password"), config.get("PLUG", "local_key")
async def _put(path: Path, values: dict) -> int:
    runtime = _NoReloadRuntime(path)
    async with TestClient(TestServer(build_ui(runtime))) as client:
        resp = await client.put("/api/settings", json={"values": values})
        return resp.status
@st.composite
def _scenario(draw):
    max_seconds = draw(st.integers(1, 1000))
    buttons = draw(st.lists(st.integers(1, max_seconds), min_size=1, max_size=5))
    return dict(
        password=draw(_SECRET),
        local_key=draw(_SECRET),
        name=draw(_WORD),
        driver=draw(st.sampled_from(["stub", "none"])),
        max_seconds=max_seconds,
        buttons=buttons,
    )


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(_scenario())
def test_unchanged_secrets_are_kept(s):
    """Feature: agent-web-ui, Property 7: Unchanged secrets are kept

    **Validates: Requirements 6.3**
    """
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "agent.ini"
        path.write_text(
            update_ini(DEFAULT_INI, {("PLUG", "username"): "user", ("PLUG", "password"): s["password"], ("PLUG", "local_key"): s["local_key"]}),
            encoding="utf-8",
        )
        values = {
            "HUB.name": s["name"],
            "PLUG.driver": s["driver"],
            "PUMP.max_seconds": str(s["max_seconds"]),
            "PUMP.buttons": ", ".join(str(b) for b in s["buttons"]),
            "PLUG.password": None,
            "PLUG.local_key": None,
        }
        assert asyncio.run(_put(path, values)) == 200
        assert _read_secrets(path) == (s["password"], s["local_key"])
