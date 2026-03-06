from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from marsagent.agents.base import BaseAgent
from marsagent.agents.mcp_agent import MCPAgent
from marsagent.core.orchestrator import run_orchestrator
from marsagent.models.agent_models import AgentCapability, AgentResult
from marsagent.models.task_models import AgentTask
from marsagent.utils.telemetry import get_execution_timeline, reset_metrics


class _TraceProbeAgent(BaseAgent):
    name = "trace_probe"
    description = "trace probe"

    def get_capabilities(self):
        return [AgentCapability(name="probe", description="probe")]

    async def _execute(self, task: AgentTask) -> AgentResult:
        return AgentResult(success=True, summary="ok")


@pytest.mark.asyncio
async def test_base_agent_execution_records_trace_events() -> None:
    reset_metrics()
    agent = _TraceProbeAgent()
    task = AgentTask(task_type="trace_probe", instruction="hello", parameters={"_trace_id": "trace_agent_1"})
    result = await agent.execute(task)
    assert result.success is True
    timeline = get_execution_timeline("trace_agent_1")
    assert timeline["total"] >= 2
    steps = [str(x.get("step") or "") for x in timeline["items"]]
    assert any("trace_probe:start" in s for s in steps)
    assert any("trace_probe:end" in s for s in steps)


@pytest.mark.asyncio
async def test_mcp_agent_propagates_trace_id_to_mcp_client() -> None:
    reset_metrics()
    agent = MCPAgent()
    task = AgentTask(
        task_type="mcp_agent",
        instruction="call tool",
        parameters={
            "_trace_id": "trace_mcp_1",
            "service_id": "svc1",
            "tool_name": "tool_x",
            "arguments": {"q": "hello"},
        },
    )
    fake_service = SimpleNamespace(id="svc1", name="svc1")
    with patch("marsagent.agents.mcp_agent.mcp_client.list_services", return_value=[fake_service]), \
         patch("marsagent.agents.mcp_agent.mcp_client.call_tool", new=AsyncMock(return_value={"content": "ok"})) as mock_call:
        res = await agent.execute(task)
    assert res.success is True
    assert mock_call.await_args.kwargs.get("trace_id") == "trace_mcp_1"


@pytest.mark.asyncio
async def test_run_orchestrator_reuses_provided_trace_id() -> None:
    reset_metrics()
    out = await run_orchestrator("你好", session_id="s_trace_1", trace_id="trace_fixed_1")
    assert out.get("trace_id") == "trace_fixed_1"
    timeline = get_execution_timeline("trace_fixed_1")
    assert timeline["total"] >= 1
