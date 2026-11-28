"""Concurrency, singleflight coalescing, cancellation-shield, and stale-on-error tests for AsyncTTLCache."""

from __future__ import annotations

import asyncio
import time

import pytest

from app.infrastructure.cache import AsyncTTLCache


async def test_distinct_keys_load_concurrently_without_head_of_line_blocking() -> None:
    cache: AsyncTTLCache[str] = AsyncTTLCache(ttl_seconds=60.0)

    async def slow(val: str) -> str:
        await asyncio.sleep(0.08)
        return val

    t0 = time.monotonic()
    res = await asyncio.gather(
        cache.get_or_load("k1", lambda: slow("v1")),
        cache.get_or_load("k2", lambda: slow("v2")),
        cache.get_or_load("k3", lambda: slow("v3")),
    )
    elapsed = time.monotonic() - t0
    assert res == ["v1", "v2", "v3"]
    # Serialized execution would take >= 0.24s; parallel must finish close to 0.08s
    assert elapsed < 0.18


async def test_same_key_coalesces_concurrent_callers_into_single_loader_call() -> None:
    cache: AsyncTTLCache[int] = AsyncTTLCache(ttl_seconds=60.0)
    calls = 0

    async def loader() -> int:
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.05)
        return 42

    results = await asyncio.gather(*(cache.get_or_load("shared", loader) for _ in range(10)))
    assert results == [42] * 10
    assert calls == 1


async def test_stale_value_returned_when_refresh_fails() -> None:
    cache: AsyncTTLCache[str] = AsyncTTLCache(ttl_seconds=0.02)
    cache.set("feed", "cached_ok", now=time.monotonic() - 1.0)

    async def failing_loader() -> str:
        raise RuntimeError("Upstream 503")

    val = await cache.get_or_load("feed", failing_loader)
    assert val == "cached_ok"


async def test_cancelling_one_waiter_does_not_abort_peer_waiter() -> None:
    cache: AsyncTTLCache[str] = AsyncTTLCache(ttl_seconds=60.0)
    started = asyncio.Event()

    async def slow_loader() -> str:
        started.set()
        await asyncio.sleep(0.08)
        return "survived"

    t1 = asyncio.create_task(cache.get_or_load("k", slow_loader))
    t2 = asyncio.create_task(cache.get_or_load("k", slow_loader))
    await started.wait()
    t1.cancel()
    with pytest.raises(asyncio.CancelledError):
        await t1

    assert await t2 == "survived"


def test_bounded_eviction_respects_max_entries() -> None:
    cache: AsyncTTLCache[int] = AsyncTTLCache(ttl_seconds=60.0, max_entries=3)
    cache.set("a", 1)
    cache.set("b", 2)
    cache.set("c", 3)
    cache.set("d", 4)
    assert cache.get_stale("a") is None
    assert cache.get_stale("b") == 2
    assert cache.get_stale("d") == 4
