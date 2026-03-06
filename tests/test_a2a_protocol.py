"""A2A protocol tests."""

import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from marsagent.agents.base import BaseAgent
from marsagent.core.a2a_protocol import A2AEventBus
from marsagent.models.agent_models import AgentCapability, AgentResult
from marsagent.models.task_models import AgentTask


class MockTargetAgent(BaseAgent):
    name = "target_agent"
    description = "Mock target for A2A tests"

    def get_capabilities(self):
        return [AgentCapability(name="target", description="target", keywords=["target"])]

    async def _execute(self, task: AgentTask) -> AgentResult:
        return AgentResult(
            success=True,
            summary=f"Processed: {task.instruction}",
            data={"instruction": task.instruction},
        )


class TestEventBus:
    def setup_method(self):
        self.bus = A2AEventBus()

    @pytest.mark.asyncio
    async def test_subscribe_and_publish(self):
        received = []

        async def handler(event):
            received.append(event)

        self.bus.subscribe("test_channel", handler)
        await self.bus.publish("test_channel", {"type": "test", "data": 42})

        assert len(received) == 1
        assert received[0]["data"] == 42

    @pytest.mark.asyncio
    async def test_multiple_handlers(self):
        results = []

        async def h1(event):
            results.append("h1")

        async def h2(event):
            results.append("h2")

        self.bus.subscribe("ch", h1)
        self.bus.subscribe("ch", h2)
        await self.bus.publish("ch", {"type": "test"})

        assert "h1" in results
        assert "h2" in results

    @pytest.mark.asyncio
    async def test_unsubscribe(self):
        received = []

        async def handler(event):
            received.append(event)

        self.bus.subscribe("ch", handler)
        self.bus.unsubscribe("ch", handler)
        await self.bus.publish("ch", {"type": "test"})

        assert len(received) == 0

    @pytest.mark.asyncio
    async def test_publish_to_nonexistent_channel(self):
        # Should not raise
        await self.bus.publish("nonexistent", {"type": "test"})

    @pytest.mark.asyncio
    async def test_handler_error_doesnt_break_bus(self):
        results = []

        async def bad_handler(event):
            raise ValueError("oops")

        async def good_handler(event):
            results.append("ok")

        self.bus.subscribe("ch", bad_handler)
        self.bus.subscribe("ch", good_handler)
        await self.bus.publish("ch", {"type": "test"})

        assert "ok" in results


class TestDelegateTask:
    def setup_method(self):
        self.bus = A2AEventBus()

    @pytest.mark.asyncio
    async def test_delegate_to_registered_agent(self):
        agent = MockTargetAgent()
        with patch("marsagent.core.registry.agent_registry") as mock_reg:
            mock_reg.get.return_value = agent
            result = await self.bus.delegate_task(
                from_agent="source_agent",
                to_agent="target_agent",
                instruction="Process this data",
            )
        assert result.success is True
        assert "Processed" in result.summary

    @pytest.mark.asyncio
    async def test_delegate_to_nonexistent_agent(self):
        with patch("marsagent.core.registry.agent_registry") as mock_reg:
            mock_reg.get.return_value = None
            result = await self.bus.delegate_task(
                from_agent="source",
                to_agent="nonexistent",
                instruction="test",
            )
        assert result.success is False
        assert "未注册" in result.error

    @pytest.mark.asyncio
    async def test_delegate_publishes_result_event(self):
        received = []

        async def handler(event):
            received.append(event)

        self.bus.subscribe("source_agent", handler)

        agent = MockTargetAgent()
        with patch("marsagent.core.registry.agent_registry") as mock_reg:
            mock_reg.get.return_value = agent
            await self.bus.delegate_task(
                from_agent="source_agent",
                to_agent="target_agent",
                instruction="test",
            )

        assert len(received) == 1
        assert received[0]["type"] == "task_result"


class TestBroadcast:
    @pytest.mark.asyncio
    async def test_broadcast_reaches_all_channels(self):
        bus = A2AEventBus()
        results = {"a": [], "b": []}

        async def handler_a(event):
            results["a"].append(event)

        async def handler_b(event):
            results["b"].append(event)

        bus.subscribe("channel_a", handler_a)
        bus.subscribe("channel_b", handler_b)

        await bus.broadcast("sender", "hello", {"key": "value"})

        assert len(results["a"]) == 1
        assert len(results["b"]) == 1
        assert results["a"][0]["from_agent"] == "sender"
        assert results["a"][0]["message"] == "hello"
