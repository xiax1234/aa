"""智能体注册中心，管理所有子智能体的注册、发现和路由。"""

from __future__ import annotations

from typing import Any

from marsagent.agents.base import BaseAgent
from marsagent.models.agent_models import AgentInfo
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)


class AgentRegistry:
    """智能体注册中心。

    所有子智能体通过此注册中心注册后，才能被 Agent-Main 发现和调度。
    """

    def __init__(self) -> None:
        self._agents: dict[str, BaseAgent] = {}

    def register(self, agent_or_cls: Any) -> Any:
        """注册智能体，支持作为装饰器或直接调用。

        用法1 - 装饰器:
            @agent_registry.register
            class DBAgent(BaseAgent): ...

        用法2 - 直接注册实例:
            agent_registry.register(db_agent)
        """
        if isinstance(agent_or_cls, type) and issubclass(agent_or_cls, BaseAgent):
            # 作为类装饰器
            instance = agent_or_cls()
            self._agents[instance.name] = instance
            logger.info("agent_registered", agent=instance.name, description=instance.description)
            return agent_or_cls
        elif isinstance(agent_or_cls, BaseAgent):
            # 直接注册实例
            self._agents[agent_or_cls.name] = agent_or_cls
            logger.info("agent_registered", agent=agent_or_cls.name, description=agent_or_cls.description)
            return agent_or_cls
        else:
            raise TypeError(f"无法注册: {type(agent_or_cls)}，需要 BaseAgent 的子类或实例")

    def get(self, name: str) -> BaseAgent | None:
        """按名称获取智能体。"""
        return self._agents.get(name)

    def get_all(self) -> dict[str, BaseAgent]:
        """获取所有已注册的智能体。"""
        return dict(self._agents)

    def list_names(self) -> list[str]:
        """获取所有已注册智能体的名称列表。"""
        return list(self._agents.keys())

    def list_info(self) -> list[AgentInfo]:
        """获取所有智能体的信息。"""
        return [agent.get_info() for agent in self._agents.values()]

    def get_capabilities_summary(self) -> str:
        """获取所有智能体能力的汇总文本，用于 Agent-Main 的 LLM 决策。"""
        summaries = []
        for agent in self._agents.values():
            summaries.append(agent.get_capabilities_text())
        return "\n\n".join(summaries)

    async def health_check_all(self) -> dict[str, bool]:
        """对所有智能体进行健康检查。"""
        results = {}
        for name, agent in self._agents.items():
            try:
                results[name] = await agent.health_check()
            except Exception:
                results[name] = False
        return results

    def unregister(self, name: str) -> bool:
        """注销智能体。"""
        if name in self._agents:
            del self._agents[name]
            logger.info("agent_unregistered", agent=name)
            return True
        return False


# 全局单例
agent_registry = AgentRegistry()
