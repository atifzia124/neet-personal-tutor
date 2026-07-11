"""Edge rate limiting (biology-beta 10.3).

Protects against burst abuse and runaway cost, on top of the per-tier daily AI
caps. `InMemoryRateLimiter` (default) needs no infrastructure — good for dev/beta
on a single instance. `RedisRateLimiter` is the multi-instance production path.
Both share the fixed-window `hit(key, limit, window)` interface.
"""

from __future__ import annotations

import time
from collections import defaultdict
from typing import Protocol


class RateLimiter(Protocol):
    async def hit(self, key: str, *, limit: int, window_seconds: int) -> bool:
        """Return True if allowed, False if the limit is exceeded."""
        ...


class InMemoryRateLimiter:
    name = "memory"

    def __init__(self) -> None:
        # key -> (window_start_epoch, count)
        self._buckets: dict[str, tuple[int, int]] = defaultdict(lambda: (0, 0))

    async def hit(self, key: str, *, limit: int, window_seconds: int) -> bool:
        now = int(time.time())
        window_start = now - (now % window_seconds)
        start, count = self._buckets[key]
        if start != window_start:
            self._buckets[key] = (window_start, 1)
            return True
        if count >= limit:
            return False
        self._buckets[key] = (window_start, count + 1)
        return True


class RedisRateLimiter:
    name = "redis"

    def __init__(self, redis_client) -> None:  # type: ignore[no-untyped-def]
        self._redis = redis_client

    async def hit(self, key: str, *, limit: int, window_seconds: int) -> bool:
        now = int(time.time())
        window_start = now - (now % window_seconds)
        redis_key = f"rl:{key}:{window_start}"
        count = await self._redis.incr(redis_key)
        if count == 1:
            await self._redis.expire(redis_key, window_seconds)
        return count <= limit
