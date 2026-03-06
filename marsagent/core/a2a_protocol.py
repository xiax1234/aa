"""Agent-to-Agent (A2A) 协议：智能体间直接通信与任务委派。

支持：
- 事件总线机制（内存模式 / Redis Pub/Sub）
- Agent 间直接任务委派
- 结果回调
"""

from __future__ import annotations

import asyncio
import json
from typing import Any, Callable, Awaitable

from marsagent.models.agent_models import AgentResult
from marsagent.models.task_models import AgentTask
from marsagent.utils.helpers import generate_task_id
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

# 类型定义
EventHandler = Callable[[dict[str, Any]], Awaitable[None]]


class A2AEventBus:
    """Agent-to-Agent 事件总线。

    支持两种模式：
    1. 内存模式（asyncio.Queue）：单进程内通信
    2. Redis Pub/Sub 模式：跨进程通信

    事件类型：
    - delegate_task: Agent A 请求 Agent B 执行子任务
    - task_result: 子任务执行结果回传
    - broadcast: 广播消息（所有订阅者收到）
    """

    def __init__(self) -> None:
        # channel -> list of handlers
        self._handlers: dict[str, list[EventHandler]] = {}
        # 待处理的委派任务结果
        self._pending_results: dict[str, asyncio.Future] = {}
        self._redis = None
        self._pubsub_task: asyncio.Task | None = None

    async def init_redis(self, redis_client: Any) -> None:
        """初始化 Redis Pub/Sub 后端。"""
        self._redis = redis_client
        logger.info("a2a_redis_pubsub_initialized")

    def subscribe(self, channel: str, handler: EventHandler) -> None:
        """订阅事件频道。

        Args:
            channel: 频道名称（通常是 agent 名称，如 "db_agent"）
            handler: 异步事件处理函数
        """
        if channel not in self._handlers:
            self._handlers[channel] = []
        self._handlers[channel].append(handler)
        logger.debug("a2a_subscribed", channel=channel)

    def unsubscribe(self, channel: str, handler: EventHandler) -> None:
        """取消订阅。"""
        if channel in self._handlers:
            self._handlers[channel] = [h for h in self._handlers[channel] if h is not handler]

    async def publish(self, channel: str, event: dict[str, Any]) -> None:
        """发布事件到指定频道。"""
        if self._redis:
            await self._redis.publish(
                f"a2a:{channel}",
                json.dumps(event, ensure_ascii=False, default=str),
            )
        else:
            # 内存模式：直接调用 handlers
            handlers = self._handlers.get(channel, [])
            for handler in handlers:
                try:
                    await handler(event)
                except Exception as e:
                    logger.error("a2a_handler_error", channel=channel, error=str(e))

    async def delegate_task(
        self,
        from_agent: str,
        to_agent: str,
        instruction: str,
        parameters: dict[str, Any] | None = None,
        context: dict[str, Any] | None = None,
        timeout: int = 120,
    ) -> AgentResult:
        """Agent A 委派任务给 Agent B，等待结果返回。

        Args:
            from_agent: 发起委派的 Agent 名称
            to_agent: 目标 Agent 名称
            instruction: 任务指令
            parameters: 任务参数
            context: 上下文数据
            timeout: 超时时间（秒）

        Returns:
            目标 Agent 的执行结果
        """
        from marsagent.core.registry import agent_registry

        task_id = generate_task_id()

        # 检查目标 Agent 是否存在
        target_agent = agent_registry.get(to_agent)
        if not target_agent:
            return AgentResult(
                task_id=task_id,
                agent_name=to_agent,
                success=False,
                error=f"目标智能体 {to_agent} 未注册",
            )

        logger.info(
            "a2a_delegate_task",
            from_agent=from_agent,
            to_agent=to_agent,
            task_id=task_id,
            instruction=instruction[:100],
        )

        # 构建任务
        task = AgentTask(
            task_id=task_id,
            task_type=to_agent,
            instruction=instruction,
            parameters=parameters or {},
            context=context or {},
            timeout=timeout,
        )

        # 直接执行目标 Agent
        try:
            result = await asyncio.wait_for(
                target_agent.execute(task),
                timeout=timeout,
            )
            logger.info(
                "a2a_delegate_completed",
                from_agent=from_agent,
                to_agent=to_agent,
                task_id=task_id,
                success=result.success,
            )

            # 发布结果事件
            await self.publish(from_agent, {
                "type": "task_result",
                "task_id": task_id,
                "from_agent": to_agent,
                "result": result.model_dump(mode="json"),
            })

            return result

        except asyncio.TimeoutError:
            return AgentResult(
                task_id=task_id,
                agent_name=to_agent,
                success=False,
                error=f"委派任务超时 ({timeout}s)",
            )
        except Exception as e:
            return AgentResult(
                task_id=task_id,
                agent_name=to_agent,
                success=False,
                error=f"委派任务执行失败: {e}",
            )

    async def broadcast(self, from_agent: str, message: str, data: dict[str, Any] | None = None) -> None:
        """广播消息到所有订阅者。"""
        event = {
            "type": "broadcast",
            "from_agent": from_agent,
            "message": message,
            "data": data or {},
        }
        for channel in self._handlers:
            await self.publish(channel, event)


# 全局单例
a2a_bus = A2AEventBus()
