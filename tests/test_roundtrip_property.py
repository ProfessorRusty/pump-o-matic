"""Property test: update_ini then load_settings round trip."""
from __future__ import annotations

import string
from pathlib import Path

from hypothesis import HealthCheck, given, settings, strategies as st

from pumpomatic.agent.ini_edit import update_ini
from pumpomatic.agent.settings import DEFAULT_INI, AgentSettings, load_settings

_WORD = st.text(alphabet=string.ascii_letters + string.digits, min_size=1, max_size=12)
# Secrets may hold any printable ASCII, but no edge whitespace (configparser strips it).
_SECRET = st.text(alphabet=string.printable[:94], min_size=1, max_size=20)
_KEY16 = st.text(alphabet=string.printable[:94], min_size=16, max_size=16)
_QUARTERS = st.integers(0, 4000).map(lambda n: n / 4)


@st.composite
def setting_values(draw):
    max_seconds = draw(st.integers(1, 1000))
    buttons = draw(st.lists(st.integers(1, max_seconds), max_size=6))
    has_account = draw(st.booleans())
    lpm = draw(_QUARTERS)
    return dict(
        hub_url=draw(st.sampled_from(["ws://", "wss://"])) + draw(_WORD) + "/agent",
        name=draw(_WORD),
        plug_driver=draw(st.sampled_from(["stub", "kasa", "tuya", "none"])),
        plug_ip=draw(st.one_of(st.just(""), _WORD)),
        kasa_username=draw(_WORD) if has_account else "",
        kasa_password=draw(_SECRET) if has_account else "",
        tuya_device_id=draw(_WORD),
        tuya_local_key=draw(_KEY16),
        tuya_version=draw(st.sampled_from(["", "3.1", "3.2", "3.3", "3.4", "3.5"])),
        buttons=tuple(str(b) for b in buttons),
        max_seconds=float(max_seconds),
        max_user_in_queue=draw(st.integers(1, 100)),
        gap_seconds=draw(_QUARTERS),
        liters_per_minute=lpm or None,
        max_volume=draw(_QUARTERS) or None,
        max_volume_unit=draw(st.sampled_from(["liters", "gallons"])),
        camera_driver=draw(st.sampled_from(["stub", "opencv", "none"])),
        camera_port=draw(st.integers(0, 10)),
        camera_width=draw(st.integers(1, 4000)),
        camera_height=draw(st.integers(1, 4000)),
        ui_port=draw(st.integers(0, 65535)),
    )


def _changes(v: dict) -> dict[tuple[str, str], str]:
    return {
        ("HUB", "url"): v["hub_url"],
        ("HUB", "name"): v["name"],
        ("PLUG", "driver"): v["plug_driver"],
        ("PLUG", "ip"): v["plug_ip"],
        ("PLUG", "username"): v["kasa_username"],
        ("PLUG", "password"): v["kasa_password"],
        ("PLUG", "device_id"): v["tuya_device_id"],
        ("PLUG", "local_key"): v["tuya_local_key"],
        ("PLUG", "version"): v["tuya_version"],
        ("PUMP", "buttons"): ", ".join(v["buttons"]),
        ("PUMP", "max_seconds"): repr(v["max_seconds"]),
        ("PUMP", "max_user_in_queue"): str(v["max_user_in_queue"]),
        ("PUMP", "gap_seconds"): repr(v["gap_seconds"]),
        ("PUMP", "liters_per_minute"): repr(v["liters_per_minute"] or 0.0),
        ("PUMP", "max_volume"): repr(v["max_volume"] or 0.0),
        ("PUMP", "max_volume_unit"): v["max_volume_unit"],
        ("WEBCAM", "driver"): v["camera_driver"],
        ("WEBCAM", "port"): str(v["camera_port"]),
        ("WEBCAM", "resolution_width"): str(v["camera_width"]),
        ("WEBCAM", "resolution_height"): str(v["camera_height"]),
        ("UI", "port"): str(v["ui_port"]),
    }


@settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(setting_values())
def test_save_then_load_round_trip(tmp_path_factory, values):
    """Feature: agent-web-ui, Property 3: Save then load round trip
    **Validates: Requirements 4.1, 4.7, 6.4**
    """
    path: Path = tmp_path_factory.mktemp("ini") / "agent.ini"
    path.write_text(update_ini(DEFAULT_INI, _changes(values)), encoding="utf-8")
    expected = AgentSettings(**values, state_path=path.with_name("agent-state.json"))
    assert load_settings(path) == expected
