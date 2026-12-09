"""A small TTL cache with single flight: identical concurrent requests share
one computation instead of each starting a render."""

from __future__ import annotations

import asyncio
import time
from collections import OrderedDict
from typing import Any, Awaitable, Callable


class TTLCache:
    def __init__(self, size: int = 256, max_bytes: int | None = None, weigh: Callable[[Any], int] | None = None):
        """size: entries at most; max_bytes: their total weight at most (weigh(value), e.g. a tile's length)."""
        self.size, self.max_bytes, self.weigh = size, max_bytes, weigh or (lambda v: 0)
        self.bytes = 0
        self.items: OrderedDict[Any, tuple[float, Any]] = OrderedDict()
        self.inflight: dict[Any, asyncio.Future] = {}

    def _drop(self, key) -> None:
        hit = self.items.pop(key, None)
        if hit is not None:
            self.bytes -= self.weigh(hit[1])

    def get(self, key):
        hit = self.items.get(key)
        if hit is None:
            return None
        if hit[0] < time.time():
            self._drop(key)
            return None
        self.items.move_to_end(key)
        return hit[1]

    def put(self, key, value, ttl: float):
        if ttl <= 0:
            return
        self._drop(key)
        self.items[key] = (time.time() + ttl, value)
        self.bytes += self.weigh(value)
        while len(self.items) > self.size or (self.max_bytes is not None and self.bytes > self.max_bytes
                                              and len(self.items) > 1):
            self._drop(next(iter(self.items)))

    async def get_or_compute(self, key, compute: Callable[[], Awaitable[tuple[Any, float]]]) -> tuple[Any, bool]:
        """(value, cached). compute() returns (value, ttl)."""
        hit = self.get(key)
        if hit is not None:
            return hit, True
        if key in self.inflight:
            return await asyncio.shield(self.inflight[key]), True
        fut = asyncio.get_running_loop().create_future()
        self.inflight[key] = fut
        try:
            value, ttl = await compute()
            self.put(key, value, ttl)
            fut.set_result(value)
            return value, False
        except BaseException as e:
            fut.set_exception(e)
            fut.exception()   # mark retrieved
            raise
        finally:
            self.inflight.pop(key, None)

    def clear(self):
        self.items.clear()
        self.bytes = 0
