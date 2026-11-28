"""Async TTL cache with per-key singleflight coalescing and stale-on-error resilience."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Generic, TypeVar

T = TypeVar("T")


class AsyncTTLCache(Generic[T]):
    """In-memory TTL cache with per-key in-flight coalescing and stale-on-error fallback.

    Distinct keys load concurrently with zero head-of-line blocking; concurrent callers
    for the same key share a single upstream request.
    """

    def __init__(self, ttl_seconds: float, max_entries: int = 512) -> None:
        self._ttl = ttl_seconds
        self._max_entries = max_entries
        self._store: dict[str, tuple[T, float]] = {}
        self._inflight: dict[str, asyncio.Task[T]] = {}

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
        if key in self._store:
            # Refresh insertion order for O(1) oldest eviction
            self._store.pop(key, None)
        elif len(self._store) >= self._max_entries:
            oldest_key = next(iter(self._store))
            self._store.pop(oldest_key, None)
        self._store[key] = (value, now if now is not None else time.monotonic())

    def clear(self) -> None:
        self._store.clear()

    async def get_or_load(self, key: str, loader: Callable[[], Awaitable[T]]) -> T:
        fresh = self.get_fresh(key)
        if fresh is not None:
            return fresh

        task = self._inflight.get(key)
        if task is None:

            async def _run() -> T:
                try:
                    value = await loader()
                    self.set(key, value)
                    return value
                except Exception:
                    stale = self.get_stale(key)
                    if stale is not None:
                        return stale
                    raise
                finally:
                    self._inflight.pop(key, None)

            task = asyncio.create_task(_run())
            self._inflight[key] = task

        # Shield shared task so a single cancelled client doesn't abort fetch for peers
        return await asyncio.shield(task)
