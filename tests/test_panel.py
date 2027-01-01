from pumpomatic.core import protocol as p
from pumpomatic.core.panel import REFRESH, build_controls, decode_token, encode_token, render_panel

ACTIONS = [
    p.ActionSpec(id="pump", label="⚡ {arg}s", args=["2", "5", "10"]),
    p.ActionSpec(id="photo", label="📸 Photo"),
    p.ActionSpec(id="pause", label="⏸ Pause", admin_only=True),
    p.ActionSpec(id="resume", label="▶ Resume", admin_only=True),
    p.ActionSpec(id="stop", label="⏹ Stop", admin_only=True),
]


def test_token_round_trip_fits_telegram_limit():
    token = encode_token("abcdefgh", 12)
    assert decode_token(token) == ("abcdefgh", 12)
    assert len(token.encode()) <= 64


def test_bad_tokens_are_rejected():
    for data in (None, "", "status", "p::1", "p:abc:x", "p:abc:1:2", "p:" + "a" * 40 + ":1"):
        assert decode_token(data) is None


def test_controls_follow_manifest():
    controls = build_controls(ACTIONS)
    assert [(c.action, c.arg) for c in controls] == [
        ("pump", "2"), ("pump", "5"), ("pump", "10"),
        ("photo", None), (REFRESH, None),
        ("pause", None), ("resume", None), ("stop", None),
    ]
    assert controls[0].label == "⚡ 2s"


def labels(view):
    return [[b.label for b in row] for row in view.rows]


def test_render_shows_pause_or_resume():
    controls = build_controls(ACTIONS)
    running = render_panel("x", "Pump", True, controls, p.PumpState(accepting=True))
    assert labels(running) == [["⚡ 2s", "⚡ 5s", "⚡ 10s"], ["📸 Photo", "↻ Refresh"], ["⏸ Pause", "⏹ Stop"]]
    paused = render_panel("x", "Pump", True, controls, p.PumpState(accepting=True, paused=True))
    assert labels(paused)[-1] == ["▶ Resume", "⏹ Stop"]
    assert "Experiment paused. The current run finishes" in paused.text


def test_render_online_before_first_state():
    view = render_panel("x", "Pump", True, build_controls(ACTIONS), None)
    assert "🟢 online" in view.text
    assert "stepped out" not in view.text
    assert "Connecting to the pump" in view.text


def test_render_offline():
    view = render_panel("x", "Pump", False, build_controls(ACTIONS), None)
    assert "offline" in view.text
