"""Event bus. Every visual element in the UI is driven by one of these frames.

History is retained per task so a late-connecting client replays the full timeline
rather than joining a workflow already in progress.
"""
from __future__ import annotations

import asyncio
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from schemas.models import AppEvent

MAX_HISTORY = 500


class EventBus:
    def __init__(self) -> None:
        self._subscribers: dict[str, list[asyncio.Queue[AppEvent]]] = defaultdict(list)
        self._history: dict[str, list[AppEvent]] = defaultdict(list)

    def subscribe(self, task_id: str) -> asyncio.Queue[AppEvent]:
        queue: asyncio.Queue[AppEvent] = asyncio.Queue()
        self._subscribers[task_id].append(queue)
        return queue

    def unsubscribe(self, task_id: str, queue: asyncio.Queue[AppEvent]) -> None:
        if queue in self._subscribers.get(task_id, []):
            self._subscribers[task_id].remove(queue)

    def history(self, task_id: str) -> list[AppEvent]:
        return list(self._history.get(task_id, []))

    async def emit(
        self,
        task_id: str,
        agent_id: str,
        agent_name: str,
        event_type: str,
        message: str,
        *,
        status: str = "running",
        provider: str | None = None,
        data: dict[str, Any] | None = None,
    ) -> AppEvent:
        event = AppEvent(
            task_id=task_id,
            agent_id=agent_id,
            agent_name=agent_name,
            event_type=event_type,
            status=status,
            message=message,
            provider=provider,
            timestamp=datetime.now(timezone.utc),
            data=data or {},
        )
        hist = self._history[task_id]
        hist.append(event)
        if len(hist) > MAX_HISTORY:
            del hist[: len(hist) - MAX_HISTORY]
        for queue in list(self._subscribers.get(task_id, [])):
            queue.put_nowait(event)
        return event


bus = EventBus()
