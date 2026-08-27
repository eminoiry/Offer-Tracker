"""Centralized Telegram admin notifications."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from telegram.ext import Application

logger = logging.getLogger(__name__)

_application: Application | None = None
_admin_usernames: list[str] = []


def init(application: Application, admin_usernames: list[str]) -> None:
    global _application, _admin_usernames
    _application = application
    _admin_usernames = list(admin_usernames)


async def notify_admins(message: str) -> bool:
    """Send a message to all configured admin users via Telegram.

    Returns True if at least one message was sent successfully.
    """
    if not _application or not _admin_usernames:
        return False

    sent = False
    for username in _admin_usernames:
        try:
            chat = await _application.bot.get_chat(f"@{username}")
            await _application.bot.send_message(chat_id=chat.id, text=message)
            sent = True
        except Exception as exc:
            logger.warning("Failed to notify admin @%s: %s", username, exc)
    return sent


def send_admin_notification(message: str) -> None:
    """Fire-and-forget wrapper that schedules the async notification."""
    if not _application or not _admin_usernames:
        return
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(notify_admins(message))
    except RuntimeError:
        pass
