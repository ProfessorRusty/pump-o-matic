import pytest

from pumpomatic.agent.settings import load_settings as load_agent
from pumpomatic.hub.settings import load_settings as load_hub


def test_hub_first_run_creates_private_config(tmp_path):
    path = tmp_path / "hub.ini"
    with pytest.raises(SystemExit, match="Created"):
        load_hub(path)
    assert path.stat().st_mode & 0o777 == 0o600


def test_hub_without_token_exits_with_a_clear_message(tmp_path):
    path = tmp_path / "hub.ini"
    path.write_text("[TELEGRAM]\nbot_token =\n")
    with pytest.raises(SystemExit, match="bot_token"):
        load_hub(path)
    assert load_hub(path, require_chat=False).port == 8780


def test_agent_defaults_are_runnable(tmp_path):
    path = tmp_path / "agent.ini"
    with pytest.raises(SystemExit):
        load_agent(path)
    settings = load_agent(path)
    assert settings.plug_driver == "stub" and settings.buttons == ("2", "5", "10")
    assert settings.hub_url == "wss://pump-o-matic.rustys-workshop.dev/agent"


def test_agent_rejects_buttons_over_the_cap(tmp_path):
    path = tmp_path / "agent.ini"
    path.write_text("[PUMP]\nbuttons = 2, 90\nmax_seconds = 60\n")
    with pytest.raises(SystemExit, match="PUMP.buttons"):
        load_agent(path)


def test_hub_owner_ids(tmp_path):
    path = tmp_path / "hub.ini"
    path.write_text("[TELEGRAM]\nbot_token = x\nowner_ids = 123, 456\n")
    assert load_hub(path).telegram_owner_ids == {"123", "456"}
    path.write_text("[TELEGRAM]\nbot_token = x\nowner_ids = @someone\n")
    with pytest.raises(SystemExit, match="owner_ids"):
        load_hub(path)
