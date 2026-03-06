"""智能体注册中心测试。"""

import pytest

from marsagent.agents.base import BaseAgent
from marsagent.core.registry import AgentRegistry
from marsagent.models.agent_models import AgentCapability, AgentResult
from marsagent.models.task_models import AgentTask


class MockAgent(BaseAgent):
    name = "mock_agent"
    description = "测试用智能体"

    def get_capabilities(self):
        return [
            AgentCapability(
                name="mock",
                description="mock capability",
                keywords=["test"],
            )
        ]

    async def _execute(self, task: AgentTask) -> AgentResult:
        return AgentResult(success=True, summary="mock result", data={"test": True})


class TestAgentRegistry:
    def setup_method(self):
        self.registry = AgentRegistry()

    def test_register_instance(self):
        agent = MockAgent()
        self.registry.register(agent)
        assert "mock_agent" in self.registry.list_names()

    def test_register_class(self):
        self.registry.register(MockAgent)
        assert "mock_agent" in self.registry.list_names()

    def test_get_agent(self):
        agent = MockAgent()
        self.registry.register(agent)
        retrieved = self.registry.get("mock_agent")
        assert retrieved is agent

    def test_get_nonexistent(self):
        assert self.registry.get("nonexistent") is None

    def test_list_info(self):
        self.registry.register(MockAgent())
        infos = self.registry.list_info()
        assert len(infos) == 1
        assert infos[0].name == "mock_agent"

    def test_capabilities_summary(self):
        self.registry.register(MockAgent())
        summary = self.registry.get_capabilities_summary()
        assert "mock_agent" in summary

    def test_unregister(self):
        self.registry.register(MockAgent())
        assert self.registry.unregister("mock_agent") is True
        assert self.registry.get("mock_agent") is None

    @pytest.mark.asyncio
    async def test_execute_agent(self):
        agent = MockAgent()
        self.registry.register(agent)
        task = AgentTask(instruction="test")
        result = await agent.execute(task)
        assert result.success is True
        assert result.data == {"test": True}

    @pytest.mark.asyncio
    async def test_health_check_all(self):
        self.registry.register(MockAgent())
        results = await self.registry.health_check_all()
        assert results["mock_agent"] is True
