"""In-memory monitoring state and event bus for the WebUI."""

from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum


class LogLevel(str, Enum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    SUCCESS = "success"


@dataclass
class LogEvent:
    timestamp: datetime
    level: LogLevel
    message: str
    source: str = "system"

    @property
    def formatted(self) -> str:
        ts = self.timestamp.strftime("%H:%M:%S")
        return f"[{ts}] [{self.level.value.upper()}] [{self.source}] {self.message}"


@dataclass
class MonitorState:
    telegram_connected: bool = False
    active_scraping_jobs: int = 0
    success_count: int = 0
    failure_count: int = 0
    ml_session_active: bool = False
    ml_pending_manual_review: int = 0
    ml_session_expires_warning_at: datetime | None = None
    ml_metadata_blocked_warning_at: datetime | None = None
    logs: deque[LogEvent] = field(default_factory=lambda: deque(maxlen=200))

    def to_dict(self) -> dict:
        return {
            "telegram_connected": self.telegram_connected,
            "active_scraping_jobs": self.active_scraping_jobs,
            "success_count": self.success_count,
            "failure_count": self.failure_count,
            "ml_session_active": self.ml_session_active,
            "ml_pending_manual_review": self.ml_pending_manual_review,
        }


class EventBus:
    def __init__(self) -> None:
        self.state = MonitorState()
        self._subscribers: list[asyncio.Queue[LogEvent]] = []

    def log(
        self,
        message: str,
        *,
        level: LogLevel = LogLevel.INFO,
        source: str = "system",
    ) -> LogEvent:
        event = LogEvent(
            timestamp=datetime.now(timezone.utc),
            level=level,
            message=message,
            source=source,
        )
        self.state.logs.appendleft(event)
        for queue in self._subscribers:
            queue.put_nowait(event)
        return event

    def subscribe(self) -> asyncio.Queue[LogEvent]:
        queue: asyncio.Queue[LogEvent] = asyncio.Queue()
        self._subscribers.append(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[LogEvent]) -> None:
        if queue in self._subscribers:
            self._subscribers.remove(queue)


event_bus = EventBus()
