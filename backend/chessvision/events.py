"""In-process publish/subscribe hub feeding the WebSocket channel."""

from __future__ import annotations

import asyncio
import logging
import time

log = logging.getLogger(__name__)


class EventHub:
    def __init__(self, queue_size: int = 256):
        self._subs: set[asyncio.Queue] = set()
        self.queue_size = queue_size
        self.published = 0

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(self.queue_size)
        self._subs.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subs.discard(q)

    @property
    def subscribers(self) -> int:
        return len(self._subs)

    def publish(self, type_: str, data: dict | None = None) -> None:
        """Non-blocking: slow subscribers lose their oldest events, never block the producer."""
        msg = {"type": type_, "ts": time.time(), "data": data or {}}
        self.published += 1
        for q in list(self._subs):
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:  # pragma: no cover
                log.debug("dropping event for slow subscriber")
