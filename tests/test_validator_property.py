"""Property tests: the UI validator and startup loading agree."""
import tempfile
from pathlib import Path

import pytest
from hypothesis import given, settings, strategies as st

from pumpomatic.agent.settings import collect_errors, config_from_values, load_settings

# Plain single-line text with no surrounding whitespace, so the file round-trips unchanged.
_text = st.text(alphabet=st.characters(min_codepoint=33, max_codepoint=126), max_size=12)
_num_text = st.one_of(
    st.integers(-5, 5000).map(str),
    st.floats(-5, 5000, allow_nan=False).map(lambda f: f"{f:.3f}"),
    st.sampled_from(["", "abc", "1e2", "nan", "inf", "-1", "0", "1.5"]),
    _text,
)
_url = st.one_of(
    st.builds(lambda p, r: p + r, st.sampled_from(["ws://", "wss://", "http://", ""]), _text),
)
_driver = st.one_of(st.sampled_from(["stub", "kasa", "tuya", "none", "STUB", "Tuya", "opencv", "bogus", ""]), _text)
_cam_driver = st.one_of(st.sampled_from(["stub", "opencv", "none", "OpenCV", "tuya", ""]), _text)
_version = st.one_of(st.sampled_from(["", "3.1", "3.3", "3.5", "3.0", "3.6", "4"]), _text)
_key16 = st.one_of(st.text(alphabet="abcdef0123456789", min_size=16, max_size=16), _text)
_buttons = st.one_of(
    st.lists(st.integers(-2, 90).map(str), max_size=4).map(", ".join),
    st.lists(_text, max_size=3).map(",".join),
)

ANY_VALUES = st.fixed_dictionaries({
    "HUB.url": _url,
    "PLUG.driver": _driver,
    "PLUG.username": st.one_of(st.just(""), _text),
    "PLUG.password": st.one_of(st.just(""), _text),
    "PLUG.device_id": st.one_of(st.just(""), _text),
    "PLUG.local_key": _key16,
    "PLUG.version": _version,
    "WEBCAM.driver": _cam_driver,
    "PUMP.buttons": _buttons,
    "PUMP.max_seconds": _num_text,
    "PUMP.max_user_in_queue": _num_text,
    "PUMP.gap_seconds": _num_text,
    "PUMP.liters_per_minute": _num_text,
    "PUMP.max_volume": st.one_of(st.just(""), _num_text),
    "PUMP.max_volume_unit": st.sampled_from(["liters", "gallons", "cups", ""]),
    "WEBCAM.port": _num_text,
    "WEBCAM.resolution_width": _num_text,
    "WEBCAM.resolution_height": _num_text,
    "UI.port": _num_text,
})


def _write_ini(directory: str, values: dict[str, str]) -> Path:
    sections: dict[str, list[str]] = {}
    for name, value in values.items():
        section, _, key = name.partition(".")
        sections.setdefault(section, []).append(f"{key} = {value}")
    text = "".join(f"[{s}]\n" + "\n".join(lines) + "\n" for s, lines in sections.items())
    path = Path(directory) / "agent.ini"
    path.write_text(text, encoding="utf-8")
    return path


def _loader_accepts(values: dict[str, str]) -> bool:
    with tempfile.TemporaryDirectory() as directory:
        path = _write_ini(directory, values)
        try:
            load_settings(path)
        except SystemExit:
            return False
        return True


# Feature: agent-web-ui, Property 2: Validator agrees with startup loading
# **Validates: Requirements 3.2, 3.3, 3.5**
@settings(max_examples=200, deadline=None)
@given(ANY_VALUES)
def test_collect_errors_empty_iff_load_settings_accepts(values):
    errors = collect_errors(config_from_values(values))
    assert (not errors) == _loader_accepts(values)


# Valid baseline; each independently invalid field swaps in a bad value.
_VALID = {
    "HUB.url": "wss://hub.example/agent",
    "PLUG.driver": "stub",
    "WEBCAM.driver": "stub",
    "PUMP.buttons": "2, 5, 10",
    "PUMP.max_seconds": "60",
    "PUMP.max_user_in_queue": "3",
    "PUMP.gap_seconds": "3",
    "PUMP.liters_per_minute": "1.3",
    "PUMP.max_volume": "5",
    "PUMP.max_volume_unit": "gallons",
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
    "PUMP.max_volume": ["abc", "-1"],
    "PUMP.max_volume_unit": ["cups", ""],
    "WEBCAM.port": ["abc", "-1", "1.5"],
    "WEBCAM.resolution_width": ["abc", "0", ""],
    "WEBCAM.resolution_height": ["abc", "0", ""],
    "UI.port": ["abc", "-1", "80.5"],
}


@st.composite
def _independent_invalid(draw):
    bad_fields = draw(st.sets(st.sampled_from(sorted(_BAD)), min_size=1))
    values = dict(_VALID)
    for field in bad_fields:
        values[field] = draw(st.sampled_from(_BAD[field]))
    return values, bad_fields


# Feature: agent-web-ui, Property 2: Validator agrees with startup loading
# **Validates: Requirements 3.2, 3.3, 3.5**
@settings(max_examples=150, deadline=None)
@given(_independent_invalid())
def test_every_independently_invalid_field_is_reported(case):
    values, bad_fields = case
    errors = collect_errors(config_from_values(values))
    assert bad_fields <= set(errors)
    assert set(errors) == bad_fields
    assert all(name in message for name, message in errors.items())
    assert not _loader_accepts(values)


# Feature: agent-web-ui, Property 2: Validator agrees with startup loading
# **Validates: Requirements 3.2, 3.3, 3.5**
@settings(max_examples=100, deadline=None)
@given(st.sampled_from(sorted(_BAD)), st.data())
def test_single_invalid_field_is_named_and_baseline_is_valid(field, data):
    assert collect_errors(config_from_values(_VALID)) == {}
    assert _loader_accepts(_VALID)
    values = {**_VALID, field: data.draw(st.sampled_from(_BAD[field]))}
    assert field in collect_errors(config_from_values(values))
