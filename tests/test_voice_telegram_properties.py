"""Feature: rusty-voice-refresh, Property 1: Telegram messages are valid HTML for any name.

**Validates: Requirements 3.3, 11.4**
"""
from html.parser import HTMLParser

from hypothesis import given, settings, strategies as st

from pumpomatic.hub import telegram as tg

ALLOWED_TAGS = {"b", "strong", "i", "em", "u", "ins", "s", "strike", "del", "a", "code", "pre", "tg-spoiler", "tg-emoji"}


class Checker(HTMLParser):
    """Collects text and fails on disallowed, unbalanced or mismatched tags."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[str] = []
        self.text: list[str] = []

    def handle_starttag(self, tag, attrs):
        assert tag in ALLOWED_TAGS, f"disallowed tag <{tag}>"
        self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        raise AssertionError(f"self-closing tag <{tag}/>")

    def handle_endtag(self, tag):
        assert self.stack and self.stack.pop() == tag, f"unbalanced </{tag}>"

    def handle_data(self, data):
        self.text.append(data)


def parse(message: str) -> str:
    checker = Checker()
    checker.feed(message)
    checker.close()
    assert not checker.stack, f"unclosed tags {checker.stack}"
    return "".join(checker.text)


names = st.text(max_size=64)
# Telegram usernames are letters, digits and underscores.
usernames = st.text(alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_", min_size=1, max_size=32)


devices_strategy = st.lists(st.tuples(names, st.booleans()), max_size=5)
@settings(max_examples=200)
@given(devices_strategy, names)
def test_welcome_text_is_valid_html_for_any_user_and_device_name(devices, name):
    text = parse(tg.welcome_text(devices, name=name))
    assert name in text  # the user's name arrives as text, not as markup
    for device_name, _ in devices:
        assert device_name in text
@settings(max_examples=200)
@given(devices_strategy)
def test_welcome_text_without_a_name_is_valid_html(devices):
    parse(tg.welcome_text(devices))
@settings(max_examples=200)
@given(usernames)
def test_group_start_is_valid_html_for_any_bot_username(username):
    parse(tg.GROUP_START.format(username=username))
def test_fixed_html_messages_are_valid():
    for message in (
        tg.welcome_text([]),
        tg.welcome_text([("Pump", True)], name="Ada <b>"),
        tg.OWNER_NEW,
        tg.GROUP_START.format(username="bot"),
    ):
        parse(message)
