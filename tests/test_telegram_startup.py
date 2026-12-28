import pytest
from telegram.error import InvalidToken, TimedOut

from pumpomatic.hub import telegram as tg


async def test_retries_while_telegram_is_unreachable(monkeypatch):
    sleeps = []

    async def fake_sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(tg.asyncio, "sleep", fake_sleep)
    calls = 0

    async def flaky():
        nonlocal calls
        calls += 1
        if calls < 4:
            raise TimedOut()

    await tg.retry_network(flaky, "start up")
    assert calls == 4 and sleeps == [2, 4, 8]


async def test_rejected_token_stops_with_a_clear_message():
    async def bad_token():
        raise InvalidToken()

    with pytest.raises(tg.TelegramStartupError, match="rejected TELEGRAM.bot_token"):
        await tg.retry_network(bad_token, "start up")
