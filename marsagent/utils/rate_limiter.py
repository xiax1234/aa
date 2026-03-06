"""速率限制和并发控制。"""

from __future__ import annotations

import asyncio
import time
from collections import defaultdict
from typing import Any

from marsagent.utils.logger import get_logger

logger = get_logger(__name__)


class TokenBucketRateLimiter:
    """基于令牌桶算法的速率限制器。

    每个 client 独立计数，支持：
    - 每分钟最大请求数
    - 突发请求容忍（burst）
    """

    def __init__(self, rate: float = 30.0, burst: int = 10) -> None:
        """
        Args:
            rate: 每分钟允许的请求数
            burst: 突发容忍的最大请求数
        """
        self._rate = rate / 60.0  # 转为每秒
        self._burst = burst
        self._tokens: dict[str, float] = defaultdict(lambda: float(burst))
        self._last_time: dict[str, float] = defaultdict(time.time)

    def is_allowed(self, client_id: str) -> bool:
        """检查是否允许请求。"""
        now = time.time()
        elapsed = now - self._last_time[client_id]
        self._last_time[client_id] = now

        # 添加新令牌
        self._tokens[client_id] = min(
            self._burst,
            self._tokens[client_id] + elapsed * self._rate,
        )

        if self._tokens[client_id] >= 1.0:
            self._tokens[client_id] -= 1.0
            return True
        return False

    def get_retry_after(self, client_id: str) -> float:
        """获取需要等待的秒数。"""
        if self._tokens[client_id] >= 1.0:
            return 0.0
        needed = 1.0 - self._tokens[client_id]
        return needed / self._rate


class ResourcePool:
    """资源池：限制特定资源的并发使用数。

    用于限制 Browser Agent、Sandbox Agent 等资源密集型操作的并发数。
    """

    def __init__(self, name: str, max_concurrent: int = 3) -> None:
        self.name = name
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._max = max_concurrent
        self._active = 0

    @property
    def active_count(self) -> int:
        return self._active

    @property
    def available_count(self) -> int:
        return self._max - self._active

    async def acquire(self, timeout: float = 60.0) -> bool:
        """获取资源，超时返回 False。"""
        try:
            await asyncio.wait_for(self._semaphore.acquire(), timeout=timeout)
            self._active += 1
            logger.debug("resource_acquired", pool=self.name, active=self._active)
            return True
        except asyncio.TimeoutError:
            logger.warning("resource_pool_timeout", pool=self.name, active=self._active)
            return False

    def release(self) -> None:
        """释放资源。"""
        self._semaphore.release()
        self._active = max(0, self._active - 1)
        logger.debug("resource_released", pool=self.name, active=self._active)

    async def __aenter__(self):
        acquired = await self.acquire()
        if not acquired:
            raise RuntimeError(f"资源池 {self.name} 繁忙，请稍后重试")
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        self.release()


class LLMTokenTracker:
    """LLM Token 用量跟踪器。"""

    def __init__(self, budget_per_hour: int = 500_000) -> None:
        self._budget_per_hour = budget_per_hour
        self._usage: list[tuple[float, int]] = []  # (timestamp, tokens)
        self._total_tokens = 0

    def record_usage(self, tokens: int, model: str = "") -> None:
        """记录 token 使用量。"""
        now = time.time()
        self._usage.append((now, tokens))
        self._total_tokens += tokens
        # 清理 1 小时前的记录
        cutoff = now - 3600
        self._usage = [(t, n) for t, n in self._usage if t > cutoff]

    def get_hourly_usage(self) -> int:
        """获取最近 1 小时的 token 用量。"""
        cutoff = time.time() - 3600
        return sum(n for t, n in self._usage if t > cutoff)

    def is_within_budget(self) -> bool:
        """检查是否在预算范围内。"""
        return self.get_hourly_usage() < self._budget_per_hour

    @property
    def total_tokens(self) -> int:
        return self._total_tokens

    def get_stats(self) -> dict[str, Any]:
        """获取统计信息。"""
        hourly = self.get_hourly_usage()
        return {
            "total_tokens": self._total_tokens,
            "hourly_tokens": hourly,
            "budget_per_hour": self._budget_per_hour,
            "budget_remaining": max(0, self._budget_per_hour - hourly),
            "within_budget": hourly < self._budget_per_hour,
        }


# 全局实例
api_rate_limiter = TokenBucketRateLimiter(rate=60, burst=20)
browser_pool = ResourcePool("browser", max_concurrent=3)
sandbox_pool = ResourcePool("sandbox", max_concurrent=5)
llm_tracker = LLMTokenTracker(budget_per_hour=500_000)
