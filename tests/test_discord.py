"""The Discord adapter's translation layer. No network: nothing here logs in."""

from types import SimpleNamespace

import discord
import pytest

from pumpomatic.core.panel import Button, PanelView
from pumpomatic.hub import discord as dc


class FakeService:
    def __init__(self):
        self.adapters = {}

    def add_adapter(self, adapter):
        self.adapters[adapter.platform] = adapter


async def test_panel_buttons_keep_their_tokens_and_colours():
    view = PanelView(
        "🎛 my_pump — 🟢 online",
        [[Button("⚡ 2s", "p:abc:0", "arg"), Button("⚡ 5s", "p:abc:1", "arg")], [Button("⏹ Stop", "p:abc:4", "admin")]],
    )
    ui = dc.build_view(view)
    assert ui.is_finished()  # Stopped, so discord.py won't track it; presses come via on_interaction.
    buttons = [(b.custom_id, b.row, b.style) for b in ui.children]
    assert buttons == [
        ("p:abc:0", 0, discord.ButtonStyle.primary),
        ("p:abc:1", 0, discord.ButtonStyle.primary),
        ("p:abc:4", 1, discord.ButtonStyle.danger),
    ]
    assert dc.panel_content(view) == "🎛 my\\_pump — 🟢 online"  # Names can't turn into markdown.


async def test_panels_over_discords_row_limit_are_cut():
    view = PanelView("x", [[Button(str(i), f"p:abc:{i}")] for i in range(7)])
    assert len(dc.build_view(view).children) == dc.MAX_ROWS


def test_long_panel_text_fits_one_message():
    assert len(dc.panel_content(PanelView("a" * 5000, []))) == dc.MAX_CONTENT


def test_photo_file_name_follows_the_format():
    assert dc.photo_file(b"\x89PNG\r\n").filename == "photo.png"
    assert dc.photo_file(b"\xff\xd8\xff").filename == "photo.jpg"


def test_identity_uses_the_account_wide_name():
    user = SimpleNamespace(id=42, global_name="Amy", name="amy_handle")
    assert dc.identity(user) == dc.Identity("discord", "42", "Amy")
    assert dc.identity(SimpleNamespace(id=42, global_name=None, name="amy_handle")).name == "amy_handle"


def test_autocomplete_filters_by_label():
    pairs = [("all", "All pumps here"), ("d1", "Pump (@amy)"), ("d2", "Hose (@bob)")]
    assert [c.value for c in dc.choices(pairs, "pump")] == ["all", "d1"]
    assert len(dc.choices([(str(i), str(i)) for i in range(40)], "")) == dc.MAX_CHOICES


async def test_commands_match_telegrams_and_work_in_servers_and_dms():
    adapter = dc.DiscordAdapter("token", FakeService())
    commands = {c.name: c for c in adapter.tree.get_commands()}
    assert set(commands) == {
        "help", "pair", "devices", "unpair", "link", "unlink", "panel", "pump", "stats", "resetstats",
    }
    pump = commands["pump"].to_dict(adapter.tree)
    assert [o["name"] for o in pump["options"]] == ["seconds", "message", "device"]
    assert pump["contexts"] == [0, 1] and pump["integration_types"] == [0]  # Guild and bot DM; server installs.
    await adapter.client.close()


async def test_a_rejected_token_stops_with_a_clear_message():
    async def bad_token():
        raise discord.LoginFailure("Improper token")

    with pytest.raises(dc.DiscordStartupError, match="rejected DISCORD.bot_token"):
        await dc.retry_network(bad_token, "log in")


async def test_retries_while_discord_is_unreachable(monkeypatch):
    sleeps = []

    async def fake_sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(dc.asyncio, "sleep", fake_sleep)
    calls = 0

    async def flaky():
        nonlocal calls
        calls += 1
        if calls < 3:
            raise OSError("unreachable")

    await dc.retry_network(flaky, "log in")
    assert calls == 3 and sleeps == [2, 4]


def test_copy_fits_discords_limits():
    assert len(dc.DESCRIPTION) <= 400  # App description.
    for text in (dc.WELCOME, dc.HELP, dc.SERVER_GREETING):
        assert len(text) <= dc.MAX_CONTENT
