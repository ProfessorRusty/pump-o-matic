"""Feature: rusty-voice-refresh, Property 2: Discord messages stay within length limits for any name.
**Validates: Requirements 4.2, 11.2**
"""
from hypothesis import given, settings, strategies as st
from pumpomatic.hub import discord as dc

MAX_DESCRIPTION = 400  # The app profile description limit.
MAX_MESSAGE = dc.MAX_CONTENT  # Discord's message limit: 2000.
# Arbitrary Unicode, biased towards characters that escaping expands.
specials = st.sampled_from(list("*_~`|>#-\\@<>:[]()") + ["@everyone", "@here", "<@123>", "<@&1>", "<#2>", "||", "**", "```"])
names = st.lists(st.one_of(st.text(max_size=8), specials), max_size=40).map("".join)
# Long names too, to prove the cut to the display name limit.
long_names = st.text(min_size=33, max_size=200)


@settings(max_examples=200)
@given(st.one_of(names, long_names))
def test_welcome_text_stays_within_message_limit_for_any_name(name):
    assert len(dc.welcome_text(name)) <= MAX_MESSAGE


@settings(max_examples=200)
@given(st.one_of(names, long_names))
def test_welcome_text_with_a_name_is_only_slightly_longer_than_without(name):
    # The name is cut to MAX_NAME first; escaping at most doubles it.
    extra = len(dc.welcome_text(name)) - len(dc.welcome_text(""))
    assert extra <= 2 + 2 * dc.MAX_NAME * 3  # ", " plus worst-case escaping of each character


def test_static_messages_stay_within_limits():
    assert len(dc.DESCRIPTION) <= MAX_DESCRIPTION
    assert len(dc.SERVER_GREETING) <= MAX_MESSAGE
    assert len(dc.HELP) <= MAX_MESSAGE
    assert len(dc.welcome_text("")) <= MAX_MESSAGE
