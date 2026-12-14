"""Admin notifications go to numeric chat ids (Telegram rejects @username for people)."""

import asyncio
from unittest.mock import AsyncMock, MagicMock

import notifications


def _app(send):
    app = MagicMock()
    app.bot.send_message = send
    return app


def test_sends_to_each_chat_id():
    send = AsyncMock()
    notifications.init(_app(send), [111, 222])
    assert asyncio.run(notifications.notify_admins("oi")) is True
    assert [c.kwargs["chat_id"] for c in send.call_args_list] == [111, 222]


def test_one_failure_does_not_stop_others():
    send = AsyncMock(side_effect=[RuntimeError("Chat not found"), None])
    notifications.init(_app(send), [111, 222])
    assert asyncio.run(notifications.notify_admins("oi")) is True


def test_empty_ids_returns_false_and_warns_once(caplog):
    send = AsyncMock()
    with caplog.at_level("WARNING"):
        notifications.init(_app(send), [])
        assert asyncio.run(notifications.notify_admins("oi")) is False
    send.assert_not_called()
    assert sum("TELEGRAM_ADMIN_CHAT_IDS" in r.message for r in caplog.records) == 1
