"""In-process pub/sub keyed by user id. Pushes cart and order changes to the web UI over SSE,
whichever client caused them (Genie, REST, or an external MCP client like Claude Desktop).

Single-process only; swap for Redis pub/sub when running more than one replica."""
from __future__ import annotations

import asyncio
import json
import threading
from collections import defaultdict
from typing import Any


class EventBus:
    def __init__(self) -> None:
        self._subs: dict[int, set[asyncio.Queue]] = defaultdict(set)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._lock = threading.Lock()

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self, user_id: int) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=100)
        with self._lock:
            self._subs[user_id].add(q)
        return q

    def unsubscribe(self, user_id: int, q: asyncio.Queue) -> None:
        with self._lock:
            self._subs[user_id].discard(q)

    def publish(self, user_id: int, event: str, data: Any) -> None:
        payload = {"event": event, "data": json.loads(json.dumps(data, default=str))}
        with self._lock:
            queues = list(self._subs.get(user_id, ()))
        if not queues or self._loop is None:
            return

        def _put() -> None:
            for q in queues:
                if q.full():
                    try:
                        q.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                q.put_nowait(payload)

        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is self._loop:
            _put()
        else:
            self._loop.call_soon_threadsafe(_put)


bus = EventBus()
