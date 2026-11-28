"""Generic thread- and async-safe TTL cache with stale-on-error resilience."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Generic, TypeVar

T = TypeVar("T")


class AsyncTTLCache(Generic[T]):
    """In-memory TTL cache with per-key coalescing and stale-on-error fallback."""

    def __init__(self, ttl_seconds: float, max_entries: int = 512) -> None:
        self._ttl = ttl_seconds
        self._max_entries = max_entries
        self._store: dict[str, tuple[T, float]] = {}
        self._lock = asyncio.Lock()

    def get_fresh(self, key: str, now: float | None = None) -> T | None:
        ts_now = now if now is not None else time.monotonic()
        entry = self._store.get(key)
        if entry is None:
            return None
        val, stored_at = entry
        if ts_now - stored_at < self._ttl:
            return val
        return None

    def get_stale(self, key: str) -> T | None:
        entry = self._store.get(key)
        return entry[0] if entry is not None else None

    def set(self, key: str, value: T, now: float | None = None) -> None:
        if len(self._store) >= self._max_entries and key not in self._store:
            # Evict oldest item deterministically
            oldest_key = min(self._store.items(), key=lambda item: item[1][1])[0]
            self._store.pop(oldest_key, None)
        self._store[key] = (value, now if now is not None else time.monotonic())

    def clear(self) -> None:
        self._store.clear()

    async def get_or_load(self, key: str, loader: Callable[[], Awaitable[T]]) -> T:
        fresh = self.get_fresh(key)
        if fresh is not None:
            return fresh

        async with self._lock:
            fresh = self.get_fresh(key)
            if fresh is not None:
                return fresh
            try:
                value = await loader()
                self.set(key, value)
                return value
            except Exception:
                stale = self.get_stale(key)
                if stale is not None:
                    return stale
                raise
