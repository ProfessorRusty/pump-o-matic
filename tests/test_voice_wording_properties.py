from pumpomatic.hub.wording import result_text
"""Property tests for the rusty-voice-refresh wording."""
from hypothesis import given, settings, strategies as st

from pumpomatic.core import protocol as p
from pumpomatic.hub.wording import AGENT_RESULTS, result_text

_messages = st.text(max_size=60)
# Codes whose template has placeholders. The others accept any data, so nothing can mismatch.
_WITH_FIELDS = [c for c, t in AGENT_RESULTS.items() if "{" in t]
_values = st.one_of(st.text(max_size=10), st.integers(), st.floats(allow_nan=False, allow_infinity=False))


def _expected(ok: bool, message: str) -> str:
    return message or ("Done." if ok else "Failed.")


# Feature: rusty-voice-refresh, Property 4: Unknown or mismatched results fall back to the Agent's message
@settings(max_examples=100)
@given(
    code=st.one_of(st.none(), st.text(max_size=20).filter(lambda c: c not in AGENT_RESULTS)),
    data=st.dictionaries(st.text(max_size=8), _values, max_size=4),
    ok=st.booleans(),
    message=_messages,
)
def test_property_4_unknown_code_falls_back_to_agent_message(code, data, ok, message):
    """**Validates: Requirements 5.3**"""
    r = p.Result(request_id="r1", ok=ok, message=message, code=code, data=data)
    assert result_text(r) == _expected(ok, message)


# Feature: rusty-voice-refresh, Property 4: Unknown or mismatched results fall back to the Agent's message
@settings(max_examples=100)
@given(
    code=st.sampled_from(_WITH_FIELDS),
    data=st.dictionaries(st.text(alphabet="xyz_", min_size=1, max_size=8), _values, max_size=3),
    ok=st.booleans(),
    message=_messages,
)
def test_property_4_mismatched_data_falls_back_to_agent_message(code, data, ok, message):
    """**Validates: Requirements 5.3**

    The generated keys never match a template field, so the data can't fit.
    """
    r = p.Result(request_id="r1", ok=ok, message=message, code=code, data=data)
    assert result_text(r) == _expected(ok, message)


# Feature: rusty-voice-refresh, Property 5: Fault reasons pass through unchanged
# **Validates: Requirements 5.4**
@settings(max_examples=100)
@given(detail=st.text())
def test_property_5_fault_reasons_pass_through_unchanged(detail):
    res = p.Result(request_id="r1", ok=False, code="not_accepting", data={"detail": detail}, message="agent text")
    assert result_text(res) == detail
# Feature: rusty-voice-refresh, Property 3: Result data survives wording
# **Validates: Requirements 5.2**
@settings(max_examples=100)
@given(st.data())
def test_property_3_result_data_survives_wording(data):
    from string import Formatter
    code = data.draw(st.sampled_from(sorted(AGENT_RESULTS)))
    fields = {(name, spec) for _, name, spec, _ in Formatter().parse(AGENT_RESULTS[code]) if name}
    values = {
        name: data.draw(st.floats(min_value=0, max_value=1000, allow_nan=False) if spec == "g"
                        else st.integers(min_value=0, max_value=1000) if name != "detail"
                        else st.text(max_size=20))
        for name, spec in fields
    }
    r = p.Result(request_id="r1", ok=True, message="agent text", code=code, data=values)
    text = result_text(r)
    for name, spec in fields:
        assert format(values[name], spec) in text
