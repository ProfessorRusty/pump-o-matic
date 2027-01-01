"""The hub words agent results from their code and data, falling back to the agent's text."""

import pytest

from pumpomatic.agent.pump import Refused
from pumpomatic.core import protocol as p
from pumpomatic.hub import wording
from pumpomatic.hub.wording import result_text


def result(**kw):
    return p.Result(request_id="r1", ok=kw.pop("ok", True), **kw)


def test_known_code_uses_the_hubs_template(monkeypatch):
    monkeypatch.setitem(wording.AGENT_RESULTS, "queued", "In line: {seconds:g}s, spot {position}.")
    r = result(message="Queued 5s at position 2.", code="queued", data={"seconds": 5.0, "position": 2})
    assert result_text(r) == "In line: 5s, spot 2."


def test_every_template_fits_what_the_agent_sends():
    samples = {
        "queued": {"seconds": 2.5, "position": 1},
        "photo_taken": {},
        "paused": {},
        "resumed": {},
        "stopped": {"cleared": 3},
        "limit_reached": {"mine": 3, "max": 3},
        "queue_full": {},
        "bad_seconds": {"max": 60.0},
        "popped": {},
        "not_accepting": {"detail": "Waiting for the hub."},
    }
    assert set(samples) == set(wording.AGENT_RESULTS)
    for code, data in samples.items():
        assert result_text(result(message="agent text", code=code, data=data)) != "agent text"


@pytest.mark.parametrize(
    "r",
    [
        result(message="Something new.", code="brand_new"),  # A code the hub doesn't know yet.
        result(message="Something new.", code="queued", data={"seconds": 5}),  # Missing position.
        result(message="Something new.", code="queued", data={"seconds": "soon", "position": 1}),  # Not a number.
        result(message="Something new."),  # An agent from before codes.
    ],
)
def test_falls_back_to_the_agents_message(r):
    assert result_text(r) == "Something new."


def test_old_agent_results_still_parse():
    old = '{"type": "result", "request_id": "r1", "ok": false, "message": "Limit reached."}'
    parsed = p.parse_agent_message(old)
    assert parsed.code is None and parsed.data == {}
    assert result_text(parsed) == "Limit reached."


def test_refused_keeps_its_plain_message_and_carries_the_code():
    exc = Refused("Limit reached: you have 3.", "limit_reached", mine=3, max=3)
    assert str(exc) == "Limit reached: you have 3." and exc.code == "limit_reached" and exc.data == {"mine": 3, "max": 3}
