"""Rate limiter and resource pool tests."""

import asyncio
import time

import pytest

from marsagent.utils.rate_limiter import (
    LLMTokenTracker,
    ResourcePool,
    TokenBucketRateLimiter,
)


class TestTokenBucketRateLimiter:
    def test_allows_burst(self):
        limiter = TokenBucketRateLimiter(rate=60, burst=5)
        # First 5 requests should be allowed (burst = 5)
        for _ in range(5):
            assert limiter.is_allowed("client1") is True

    def test_blocks_after_burst(self):
        limiter = TokenBucketRateLimiter(rate=60, burst=3)
        for _ in range(3):
            limiter.is_allowed("client1")
        assert limiter.is_allowed("client1") is False

    def test_separate_clients(self):
        limiter = TokenBucketRateLimiter(rate=60, burst=2)
        limiter.is_allowed("a")
        limiter.is_allowed("a")
        assert limiter.is_allowed("a") is False
        assert limiter.is_allowed("b") is True  # different client

    def test_refills_over_time(self):
        from unittest.mock import patch

        fake_time = [1000.0]

        def mock_time():
            return fake_time[0]

        with patch("marsagent.utils.rate_limiter.time.time", side_effect=mock_time):
            limiter = TokenBucketRateLimiter(rate=60, burst=1)  # 1/sec
            # Override defaultdict defaults that were set with real time.time
            limiter._tokens["c"] = 1.0
            limiter._last_time["c"] = 1000.0

            limiter.is_allowed("c")  # uses the 1 token
            assert limiter.is_allowed("c") is False  # no tokens left

            fake_time[0] = 1002.0  # advance 2 seconds (2 tokens refill at 1/sec)
            assert limiter.is_allowed("c") is True

    def test_get_retry_after(self):
        limiter = TokenBucketRateLimiter(rate=60, burst=1)
        limiter.is_allowed("d")
        retry = limiter.get_retry_after("d")
        assert retry > 0

    def test_get_retry_after_when_allowed(self):
        limiter = TokenBucketRateLimiter(rate=60, burst=5)
        assert limiter.get_retry_after("e") == 0.0


class TestResourcePool:
    @pytest.mark.asyncio
    async def test_acquire_release(self):
        pool = ResourcePool("test", max_concurrent=2)
        assert pool.available_count == 2
        assert pool.active_count == 0

        assert await pool.acquire() is True
        assert pool.active_count == 1
        assert pool.available_count == 1

        pool.release()
        assert pool.active_count == 0
        assert pool.available_count == 2

    @pytest.mark.asyncio
    async def test_context_manager(self):
        pool = ResourcePool("test", max_concurrent=1)
        async with pool:
            assert pool.active_count == 1
        assert pool.active_count == 0

    @pytest.mark.asyncio
    async def test_timeout(self):
        pool = ResourcePool("test", max_concurrent=1)
        await pool.acquire()
        # Second acquire should timeout
        result = await pool.acquire(timeout=0.05)
        assert result is False
        pool.release()

    @pytest.mark.asyncio
    async def test_concurrent_limit(self):
        pool = ResourcePool("test", max_concurrent=2)
        await pool.acquire()
        await pool.acquire()
        assert pool.active_count == 2
        assert pool.available_count == 0
        pool.release()
        pool.release()


class TestLLMTokenTracker:
    def test_record_and_get(self):
        tracker = LLMTokenTracker(budget_per_hour=100_000)
        tracker.record_usage(500)
        tracker.record_usage(300)
        assert tracker.total_tokens == 800
        assert tracker.get_hourly_usage() == 800

    def test_within_budget(self):
        tracker = LLMTokenTracker(budget_per_hour=1000)
        tracker.record_usage(500)
        assert tracker.is_within_budget() is True
        tracker.record_usage(600)
        assert tracker.is_within_budget() is False

    def test_get_stats(self):
        tracker = LLMTokenTracker(budget_per_hour=10_000)
        tracker.record_usage(1000)
        stats = tracker.get_stats()
        assert stats["total_tokens"] == 1000
        assert stats["hourly_tokens"] == 1000
        assert stats["budget_per_hour"] == 10_000
        assert stats["budget_remaining"] == 9000
        assert stats["within_budget"] is True
