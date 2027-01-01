"""Property test: invalid submissions to PUT /api/settings leave the file unchanged."""
import asyncio
import tempfile
from pathlib import Path

from aiohttp.test_utils import TestClient, TestServer
from hypothesis import given, settings, strategies as st

from pumpomatic.agent.runtime import Runtime
from pumpomatic.agent.ui import build_ui

_INITIAL = """# my agent settings
[HUB]
url = wss://hub.example/agent
name = Garden pump

# plug section
[PLUG]
driver = stub

[PUMP]
buttons = 2, 5, 10
max_seconds = 60
"""

_VALID = {
    "HUB.url": "wss://hub.example/agent",
    "PLUG.driver": "stub",
    "WEBCAM.driver": "stub",
    "PUMP.buttons": "2, 5, 10",
    "PUMP.max_seconds": "60",
    "PUMP.max_user_in_queue": "3",
    "PUMP.gap_seconds": "3",
    "PUMP.liters_per_minute": "1.3",
    "WEBCAM.port": "0",
    "WEBCAM.resolution_width": "1920",
    "WEBCAM.resolution_height": "1080",
    "UI.port": "8781",
}
_BAD = {
    "HUB.url": ["http://x", "", "hub"],
    "PLUG.driver": ["bogus", "", "plug"],
    "WEBCAM.driver": ["bogus", "", "tuya"],
    "PUMP.max_seconds": ["abc", "0", "-3", ""],
    "PUMP.max_user_in_queue": ["abc", "0", "1.5", ""],
    "PUMP.gap_seconds": ["abc", "-1", ""],
    "PUMP.liters_per_minute": ["abc", "-0.5", ""],
    "WEBCAM.port": ["abc", "-1", "1.5"],
    "WEBCAM.resolution_width": ["abc", "0", ""],
    "WEBCAM.resolution_height": ["abc", "0", ""],
    "UI.port": ["abc", "-1", "80.5"],
}


@st.composite
def invalid_values(draw):
    bad_fields = draw(st.sets(st.sampled_from(sorted(_BAD)), min_size=1))
    values = dict(_VALID)
    for field in bad_fields:
        values[field] = draw(st.sampled_from(_BAD[field]))
    # Only send a random subset of the valid fields, but always every bad one.
    keep = draw(st.sets(st.sampled_from(sorted(_VALID)))) | bad_fields
    return {k: v for k, v in values.items() if k in keep}


async def _put(path: Path, values: dict[str, str]) -> tuple[int, dict]:
    runtime = Runtime(path)
    async with TestClient(TestServer(build_ui(runtime))) as client:
        resp = await client.put("/api/settings", json={"values": values})
        return resp.status, await resp.json()


# Feature: agent-web-ui, Property 5: Invalid submissions leave the file unchanged
# **Validates: Requirements 4.5**
@settings(max_examples=100, deadline=None)
@given(invalid_values())
def test_invalid_submission_is_422_and_file_unchanged(values):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "agent.ini"
        path.write_bytes(_INITIAL.encode("utf-8"))
        before = path.read_bytes()
        status, body = asyncio.run(_put(path, values))
        assert status == 422
        assert body["errors"]
        assert path.read_bytes() == before
        assert sorted(p.name for p in Path(directory).iterdir()) == ["agent.ini"]
