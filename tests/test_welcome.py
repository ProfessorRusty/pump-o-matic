import re
from html.parser import HTMLParser

from pumpomatic.hub.telegram import DESCRIPTION, GROUP_START, SHORT_DESCRIPTION, welcome_text

TELEGRAM_TAGS = {"b", "code", "a"}  # The tags these texts use; all supported by Telegram's HTML mode.


class TagCheck(HTMLParser):
    def __init__(self):
        super().__init__()
        self.open: list[str] = []

    def handle_starttag(self, tag, attrs):
        assert tag in TELEGRAM_TAGS, tag
        self.open.append(tag)

    def handle_endtag(self, tag):
        assert self.open.pop() == tag


def assert_valid_html(text: str) -> None:
    checker = TagCheck()
    checker.feed(text)
    assert not checker.open
    assert not re.search(r"&(?!amp;|lt;|gt;|quot;)", text)


def test_new_user_gets_setup_steps():
    text = welcome_text([])
    assert "Professor Rusty" in text and "/pair CODE" in text and "Your equipment" not in text
    assert_valid_html(text)


def test_owner_sees_their_pumps_with_names_escaped():
    text = welcome_text([("Rusty's <pump> & co", True), ("Spare", False)])
    assert "Your equipment" in text and "/pair" not in text
    assert "&lt;pump&gt; &amp; co — 🟢 online" in text and "Spare — 🔴 offline" in text
    assert_valid_html(text)


def test_texts_fit_telegram_limits():
    assert len(DESCRIPTION) <= 512 and len(SHORT_DESCRIPTION) <= 120
    assert len(welcome_text([("x" * 64, True)] * 20)) <= 4096
    assert_valid_html(GROUP_START.format(username="some_bot"))


def test_privacy_line_survives_the_persona():
    assert "save your Telegram name and how long your runs lasted" in welcome_text([])
