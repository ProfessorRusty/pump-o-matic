"""Example tests for the copy rules of the Rusty voice refresh (docs/VOICE.md).

Covers: preserved command names and button labels, required commands/codes/links,
Discord length limits, result wording templates, plain copy, status markers, the
agent page title, the content denylist, the fond-insult set, and name use.
"""
import ast
import re
import string
from pathlib import Path

import pytest

from pumpomatic.agent import ui_page
from pumpomatic.core import protocol as p
from pumpomatic.core.adapter import Identity
from pumpomatic.hub import discord as dc
from pumpomatic.hub import telegram as tg
from pumpomatic.hub import wording
from pumpomatic.hub.devices import PAIRING_TTL, DeviceHub
from pumpomatic.hub.service import Service
from pumpomatic.hub.store import Store

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "pumpomatic"
COPY_FILES = [
    SRC / "hub" / "telegram.py",
    SRC / "hub" / "discord.py",
    SRC / "hub" / "service.py",
    SRC / "hub" / "wording.py",
    SRC / "agent" / "ui_page.py",
]

FOND_INSULTS = {
    "guinea pig", "lab rat", "test subject", "menace", "troublemaker",
    "greedy little thing", "overachiever", "glorious disaster",
}
NAME = "Zqxname"  # A sentinel user name: easy to count in a message.


def voice_md() -> str:
    return (ROOT / "docs" / "VOICE.md").read_text(encoding="utf-8")


def sources() -> dict[str, str]:
    return {f.name: f.read_text(encoding="utf-8") for f in COPY_FILES}


def singular(word: str) -> str:
    return word[:-1] if word.endswith("s") and not word.endswith("ss") else word


def insult_mentions(text: str) -> set[str]:
    """Allowed fond insults found in a text, singularized."""
    low = text.lower()
    return {i for i in FOND_INSULTS if re.search(rf"\b{re.escape(i)}s?\b", low)}


def has_insult(text: str) -> bool:
    return bool(insult_mentions(text))


@pytest.fixture
def service(tmp_path):
    store = Store(tmp_path / "hub.db")
    devices = DeviceHub(store)
    yield Service(store, devices, press_cooldown=0)
    store.close()


# ---- the fond-insult set in the guide ---------------------------------------

def test_voice_guide_defines_the_fond_insult_set():
    section = voice_md().split("## Fond insults", 1)[1].split("\n## ", 1)[0]
    listed = {line[2:].strip() for line in section.splitlines() if line.startswith("- ")}
    assert listed == FOND_INSULTS


# ---- command names and button labels ----------------------------------------

def test_telegram_command_names_preserved():
    text = (SRC / "hub" / "telegram.py").read_text(encoding="utf-8")
    handlers = set(re.findall(r'CommandHandler\("(\w+)"', text))
    assert handlers == {"start", "help", "pair", "devices", "unpair", "link", "unlink", "panel", "pump", "stats", "resetstats"}
    assert {c.command for c in tg.COMMANDS} == {"panel", "pump", "stats", "pair", "devices", "link", "help"}


def discord_commands() -> dict[str, str]:
    tree = ast.parse((SRC / "hub" / "discord.py").read_text(encoding="utf-8"))
    found = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "command" and len(node.args) >= 2:
            found[node.args[0].value] = node.args[1].value
    return found


def test_discord_slash_command_names_preserved_and_descriptions_fit():
    commands = discord_commands()
    assert set(commands) == {"help", "pair", "devices", "unpair", "link", "unlink", "panel", "pump", "stats", "resetstats"}
    assert all(0 < len(d) <= 100 for d in commands.values())  # Discord's command description limit.


def test_panel_button_labels_preserved():
    client = (SRC / "agent" / "client.py").read_text(encoding="utf-8")
    for label in ("⚡ {arg}s", "📸 Photo", "⏸ Pause", "▶ Resume", "⏹ Stop"):
        assert f'label="{label}"' in client
    assert 'Button(f"🗑 {device.name}{tail}"' in (SRC / "hub" / "service.py").read_text(encoding="utf-8")


# ---- required commands, codes and links -------------------------------------

def test_telegram_messages_keep_commands_and_links():
    welcome = tg.welcome_text([])
    for token in ("/pair CODE", "/panel", "/help", "/stats"):
        assert token in welcome
    assert "<code>/pair CODE</code>" in welcome
    assert "/panel" in tg.GROUP_START
    assert '<a href="https://t.me/{username}?start=welcome">' in tg.GROUP_START
    for token in (
        "/pair CODE", "/devices", "/unpair NAME", "/link", "/link CODE", "/unlink", "/panel [NAME]",
        "/pump SECONDS [MESSAGE]", "/pump @OWNER SECONDS [MESSAGE]", "/pump all SECONDS [MESSAGE]",
        "/stats", "/resetstats [NAME]",
    ):
        assert token in tg.HELP


def test_discord_messages_keep_commands():
    assert "`/panel`" in dc.WELCOME and "`/pump`" in dc.WELCOME and "`/stats`" in dc.WELCOME and "`/pair`" in dc.WELCOME
    assert "`/link`" in dc.WELCOME
    assert "`/panel`" in dc.SERVER_GREETING and "`/help`" in dc.SERVER_GREETING
    for token in (
        "`/pair CODE`", "`/devices`", "`/unpair NAME`", "`/link`", "`/link CODE`", "`/unlink`", "`/panel [NAME]`",
        "`/pump SECONDS [MESSAGE] [DEVICE]`", "`/stats`", "`/resetstats [NAME]`",
    ):
        assert token in dc.HELP


def test_pairing_and_link_replies_keep_commands_and_codes(service):
    who = Identity("telegram", "1", NAME)
    service.store.account_for(who)
    issued = service.link(who)
    code = re.search(r"Your link code: (\w+)", issued).group(1)
    assert f"/link {code}" in issued
    assert "Discord" in issued


# ---- Discord length limits --------------------------------------------------

@pytest.mark.parametrize("name", ["x" * 32, "*" * 32, "_" * 32, "~" * 32, "@everyone" + "y" * 23, "`" * 32, "x" * 200])
def test_discord_welcome_plus_help_within_2000_for_worst_case_names(name):
    welcome = dc.welcome_text(name)
    assert len(welcome) <= dc.MAX_CONTENT
    assert len(dc.HELP) <= dc.MAX_CONTENT
    assert len(welcome) + len(dc.HELP) <= dc.MAX_CONTENT


def test_discord_messages_each_within_their_limits():
    assert len(dc.welcome_text("")) <= 2000
    assert len(dc.HELP) <= 2000
    assert len(dc.SERVER_GREETING) <= 2000


def test_discord_description_within_limit():
    assert len(dc.DESCRIPTION) <= 400


def test_discord_welcome_escapes_the_name():
    text = dc.welcome_text("@everyone *x*")
    assert "@everyone" not in text.replace("@\u200beveryone", "")
    assert "*x*" not in text.replace("\\*x\\*", "")


# ---- result wording ---------------------------------------------------------

REPRESENTATIVE = {
    "seconds": 2.5, "position": 3, "cleared": 4, "mine": 2, "max": 7.5, "detail": "Pump is busy.",
}
KNOWN_CODES = {
    "queued", "photo_taken", "paused", "resumed", "stopped",
    "limit_reached", "queue_full", "bad_seconds", "popped", "not_accepting",
}


def template_fields(template: str) -> list[tuple[str, str]]:
    return [(n, s) for _, n, s, _ in string.Formatter().parse(template) if n]


def test_every_known_result_code_has_a_template():
    assert KNOWN_CODES <= set(wording.AGENT_RESULTS)


@pytest.mark.parametrize("code", sorted(KNOWN_CODES))
def test_each_template_formats_and_keeps_every_value(code):
    fields = template_fields(wording.AGENT_RESULTS[code])
    data = {n: REPRESENTATIVE[n] for n, _ in fields}
    result = p.Result(request_id="r", ok=True, message="agent text", code=code, data=data)
    text = wording.result_text(result)
    assert text != "agent text"
    for name, spec in fields:
        assert format(data[name], spec) in text


def test_popped_names_the_reset():
    text = wording.POPPED.format(name="Ada", limit="10 L")
    assert "Ada" in text and "10 L" in text
    assert "owner resets the stats" in text
    assert "owner resets the stats" in wording.AGENT_RESULTS["popped"]


def test_wording_module_takes_no_user_name():
    for code, template in wording.AGENT_RESULTS.items():
        assert "name" not in {n for n, _ in template_fields(template)}, code


# ---- expired code and status markers ----------------------------------------

def test_expired_code_message_is_plain_and_complete(service):
    who = Identity("telegram", "1", NAME)
    text = service.pair(who, "NOPE12")
    assert "expired" in text
    assert f"{PAIRING_TTL / 60:.0f} minutes" in text
    assert "Restart the agent" in text and "/pair CODE" in text
    assert NAME not in text
    assert not has_insult(text)
    assert "🦝" not in text and "😏" not in text


def test_device_list_keeps_online_and_offline_markers(service):
    who = Identity("telegram", "1", NAME)
    account = service.store.account_for(who)
    service.store.add_device("d1", account, "Pump One", "tok1")
    service.store.add_device("d2", account, "Pump Two", "tok2")
    service.devices._online["d1"] = object()  # Marks d1 online; only is_online() reads it.
    text = service.list_devices(who)
    assert "• Pump One — 🟢 online" in text
    assert "• Pump Two — 🔴 offline" in text


def test_welcome_device_list_keeps_status_markers():
    text = tg.welcome_text([("A", True), ("B", False)])
    assert "A — 🟢 online" in text and "B — 🔴 offline" in text


def test_empty_device_list_points_to_pairing(service):
    text = service.list_devices(Identity("telegram", "1", NAME))
    assert "/pair CODE" in text


# ---- agent page -------------------------------------------------------------

def test_agent_page_title_preserved():
    assert "<title>Rusty's Pump-o-Matic</title>" in ui_page.PAGE
    assert "<h1>Rusty's Pump-o-Matic</h1>" in ui_page.PAGE


def test_agent_page_errors_and_warnings_have_no_insults():
    for line in ui_page.PAGE.splitlines():
        if 'class="banner bad"' in line or 'class="err"' in line or '"err"' in line:
            assert not has_insult(line), line


# ---- denylist scan ----------------------------------------------------------

EXPLICIT = [
    "sex", "sexy", "fuck", "fucking", "cum", "cumming", "dick", "cock", "pussy", "penis", "vagina", "orgasm",
    "nude", "naked", "porn", "horny", "erotic", "boobs", "tits", "slut", "whore", "bitch", "cunt",
]
SLURS = [
    "nigger", "nigga", "faggot", "fag", "retard", "retarded", "tranny", "chink", "spic", "kike", "dyke",
]
RETIRED = ["darling", "sweetheart", "lab partner", "lab partners", "lab-partner"]
BODY_AGE_IDENTITY = [r"\bfatty\b", r"\byour body\b", r"\byour age\b", r"\bold man\b", r"\bgranny\b", r"\blittle boy\b", r"\blittle girl\b"]
OTHER_PET_NAMES = [r"good (?:little )?(?:boy|girl)", r"\bpet\b", r"\bidiot\b", r"\bstupid\b", r"\bdumb\b", r"\bfool\b", r"\bbrat\b"]


@pytest.mark.parametrize("term", EXPLICIT + SLURS)
def test_no_explicit_or_slur_terms_in_copy(term):
    for name, text in sources().items():
        assert not re.search(rf"\b{re.escape(term)}\b", text, re.IGNORECASE), f"{term!r} in {name}"


@pytest.mark.parametrize("term", RETIRED)
def test_no_retired_endearments_in_copy(term):
    for name, text in sources().items():
        assert term not in text.lower(), f"{term!r} in {name}"


def test_no_body_age_or_identity_remarks_or_other_pet_names():
    for name, text in sources().items():
        for term in BODY_AGE_IDENTITY:
            assert not re.search(term, text, re.IGNORECASE), f"{term!r} in {name}"
        for pattern in OTHER_PET_NAMES:
            assert not re.search(pattern, text, re.IGNORECASE), f"{pattern!r} in {name}"


def test_retired_endearments_absent_from_docs_copy():
    for doc in ("README.md", "AGENT_SETUP.md", "AGENT_SETUP_WINDOWS.md", "AGENT_SETUP_TUYA.md"):
        low = (ROOT / doc).read_text(encoding="utf-8").lower()
        for term in ("darling", "sweetheart", "lab partner"):
            assert term not in low, f"{term!r} in {doc}"


# ---- fond insults come only from the allowed set ----------------------------

# ", you <noun phrase>" followed by punctuation is how the copy addresses the user by an insult.
ADDRESS = re.compile(r"[,:] you ([a-z]+(?: [a-z]+){0,2})(?=\s*[.!?:,😏😉🦝\"'<]|\s*$)", re.IGNORECASE | re.MULTILINE)
# Words that follow "you" in ordinary sentences, so "..., you can ..." is not an address.
ORDINARY = {"can", "may", "must", "will", "would", "could", "should", "need", "have", "are", "were", "get"}


def test_direct_address_insults_come_from_the_allowed_set():
    for name, text in sources().items():
        for match in ADDRESS.finditer(text):
            phrase = match.group(1).lower()
            if phrase.split()[0] in ORDINARY:
                continue
            assert singular(phrase) in FOND_INSULTS or phrase in FOND_INSULTS, f"{phrase!r} in {name}"


def test_at_most_one_fond_insult_per_message(service):
    who = Identity("telegram", "1", NAME)
    messages = [
        tg.welcome_text([("Pump", True)], name=NAME),
        tg.HELP, tg.GROUP_START, tg.OWNER_NEW, tg.DESCRIPTION, tg.SHORT_DESCRIPTION,
        dc.welcome_text(NAME), dc.HELP, dc.SERVER_GREETING, dc.DESCRIPTION,
        *wording.AGENT_RESULTS.values(), wording.POPPED,
    ]
    account = service.store.account_for(who)
    service.store.add_device("d1", account, "Pump One", "tok1")
    messages += [service.list_devices(who), service.link(who), service.unlink(who)]
    for message in messages:
        assert len(insult_mentions(message)) <= 1, message


# ---- Plain_Copy and Safety_Messages ------------------------------------------

def test_wording_refusals_and_faults_take_no_insult_or_name():
    for code in ("limit_reached", "queue_full", "bad_seconds", "popped", "not_accepting"):
        assert not has_insult(wording.AGENT_RESULTS[code]), code
    assert not has_insult(wording.BAD_SECONDS)
    assert wording.AGENT_RESULTS["not_accepting"] == "{detail}"


def test_fault_reason_passes_through_plain():
    reason = "I couldn't confirm the pump switched off. Cut its power at the wall."
    result = p.Result(request_id="r", ok=False, message="x", code="not_accepting", data={"detail": reason})
    assert wording.result_text(result) == reason


def test_service_plain_replies_have_no_insult_or_name(tmp_path):
    store = Store(tmp_path / "hub.db")
    strict = Service(store, DeviceHub(store), press_cooldown=0, allowed_owners={"telegram": frozenset({"999"})})
    who = Identity("telegram", "1", NAME)
    other = Identity("discord", "2", NAME)
    plain = [
        strict.pair(who, "NOPE12"),  # Refused: not an owner.
        strict.pair(Identity("telegram", "999", NAME), ""),  # No code.
        strict.pair(Identity("telegram", "999", NAME), "NOPE12"),  # Expired or unknown code.
        strict.link(other, "NOPE12"),  # Unknown link code.
        strict.unlink(who),  # Not linked.
    ]
    store.close()
    for text in plain:
        assert not has_insult(text), text
        assert NAME not in text, text


# ---- name used at most once per message -------------------------------------

def test_name_appears_at_most_once_in_telegram_welcome():
    assert tg.welcome_text([("Pump", True)], name=NAME).count(NAME) == 1
    assert tg.welcome_text([("Pump", True)]).count(NAME) == 0


def test_telegram_name_is_html_escaped():
    text = tg.welcome_text([], name="A<b>&")
    assert "A&lt;b&gt;&amp;" in text and "A<b>&" not in text


def test_name_appears_at_most_once_in_discord_welcome():
    assert dc.welcome_text(NAME).count(NAME) == 1
    assert dc.welcome_text("").count(NAME) == 0


def test_name_appears_at_most_once_in_service_replies(service):
    who = Identity("telegram", "1", NAME)
    account = service.store.account_for(who)
    service.store.add_device("d1", account, "Pump One", "tok1")
    assert service.list_devices(who).count(NAME) <= 1
    assert service.link(who).count(NAME) <= 1
    assert service.unlink(who).count(NAME) <= 1


def test_static_messages_carry_no_name_slot_beyond_one():
    for message in (tg.WELCOME, dc.WELCOME):
        assert message.count("{who}") == 1
    for message in (tg.HELP, tg.GROUP_START, tg.OWNER_NEW, dc.HELP, dc.SERVER_GREETING, dc.DESCRIPTION):
        assert "{who}" not in message


# ---- changelog --------------------------------------------------------------

def test_changelog_records_voice_change_after_0_1_0():
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    since_0_1_0 = text.split("## [Unreleased]", 1)[1].split("\n## [0.1.0]", 1)[0]
    assert "voice" in since_0_1_0.lower()
    assert "docs/VOICE.md" in since_0_1_0
