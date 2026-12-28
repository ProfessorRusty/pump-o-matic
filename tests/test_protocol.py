import pytest
from pydantic import ValidationError

from pumpomatic.core import protocol as p

WHO = p.Requester(platform="telegram", user_id="42", name="@amy")


@pytest.mark.parametrize(
    "message",
    [
        p.Hello(token=None, name="Pump", actions=[p.ActionSpec(id="pump", label="⚡ {arg}s", args=["2", "5"])]),
        p.Result(request_id="r1", ok=True, message="Photo taken.", photo_b64="aGk="),
        p.Result(request_id="r2", ok=True, message="Queued 5s at position 2.", code="queued",
                 data={"seconds": 5.0, "position": 2}),
        p.State(state=p.PumpState(plug="on", accepting=True, running=p.QueueItem(requester=WHO, seconds=5))),
    ],
)
def test_agent_messages_round_trip(message):
    assert p.parse_agent_message(p.dump(message)) == message


@pytest.mark.parametrize(
    "message",
    [
        p.PairingCode(code="ABC234", expires_in=600),
        p.Paired(device_id="d1", token="t", owner="@amy"),
        p.Welcome(device_id="d1", owner="@amy"),
        p.Rejected(reason="nope", forget_token=True),
        p.Run(request_id="r1", action="pump", arg="5", requester=WHO,
              contributors=[p.Contributor(requester=WHO, seconds=5)]),
    ],
)
def test_hub_messages_round_trip(message):
    assert p.parse_hub_message(p.dump(message)) == message


def test_direction_is_enforced():
    with pytest.raises(ValidationError):
        p.parse_agent_message(p.dump(p.Welcome(device_id="d1", owner="x")))
    with pytest.raises(ValidationError):
        p.parse_hub_message('{"type": "launch_missiles"}')


def test_action_ids_stay_short_and_safe():
    with pytest.raises(ValidationError):
        p.ActionSpec(id="Has Spaces", label="x")
