"""Centralized Telegram admin notifications."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from telegram.ext import Application

logger = logging.getLogger(__name__)

_application: Application | None = None
_admin_chat_ids: list[int] = []
_warned_no_ids = False


def init(application: Application, admin_chat_ids: list[int]) -> None:
    global _application, _admin_chat_ids, _warned_no_ids
    _application = application
    _admin_chat_ids = list(admin_chat_ids)
    _warned_no_ids = False
    if not _admin_chat_ids:
        _warn_no_ids()


def _warn_no_ids() -> None:
    global _warned_no_ids
    if not _warned_no_ids:
        _warned_no_ids = True
        logger.warning("TELEGRAM_ADMIN_CHAT_IDS vazio: avisos aos admins desligados")


async def notify_admins(message: str) -> bool:
    """Send a message to all configured admin chats via Telegram.

    Returns True if at least one message was sent successfully.
    """
    if not _application:
        return False
    if not _admin_chat_ids:
        _warn_no_ids()
        return False

    sent = False
    for chat_id in _admin_chat_ids:
        try:
            await _application.bot.send_message(chat_id=chat_id, text=message)
            sent = True
        except Exception as exc:
            logger.warning("Failed to notify admin chat %s: %s", chat_id, exc)
    return sent


def send_admin_notification(message: str) -> None:
    """Fire-and-forget wrapper that schedules the async notification."""
    if not _application or not _admin_chat_ids:
        return
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(notify_admins(message))
    except RuntimeError:
        pass
