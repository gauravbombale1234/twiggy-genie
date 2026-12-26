"""Process-wide sliding-window rate limiter for LLM calls (keeps us under provider RPM quotas)."""
from __future__ import annotations

import asyncio
import time
from collections import deque


class RateLimiter:
    def __init__(self, max_per_minute: int):
        self.max = max(1, max_per_minute)
        self.calls: deque[float] = deque()
        self.lock = asyncio.Lock()

    async def acquire(self) -> float:
        """Waits for a slot; returns seconds spent waiting (reported as queue time)."""
        start = time.monotonic()
        async with self.lock:
            while True:
                now = time.monotonic()
                while self.calls and now - self.calls[0] > 60:
                    self.calls.popleft()
                if len(self.calls) < self.max:
                    self.calls.append(now)
                    return time.monotonic() - start
                await asyncio.sleep(60 - (now - self.calls[0]) + 0.05)
