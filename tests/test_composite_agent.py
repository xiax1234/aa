from __future__ import annotations

import json
from unittest.mock import AsyncMock, patch

import pytest

from marsagent.agents.composite_agent import CompositeAgent
from marsagent.models.agent_models import AgentResult
from marsagent.models.task_models import AgentTask


class _FakeLLM:
    def __init__(self, outputs: list[dict[str, object]]) -> None:
        self._outputs = outputs
        self._idx = 0

    async def ainvoke(self, _messages):
        payload = self._outputs[min(self._idx, len(self._outputs) - 1)]
        self._idx += 1
        return type("R", (), {"content": json.dumps(payload, ensure_ascii=False)})()


class _FakeAgent:
    def __init__(self, result: AgentResult) -> None:
        self._result = result

    async def execute(self, _task: AgentTask) -> AgentResult:
        return self._result


@pytest.mark.asyncio
async def test_composite_agent_skips_duplicate_tool_call_and_outputs_trace():
    llm = _FakeLLM(
        [
            {"action": "tool", "tool_name": "query_apaas", "tool_args": {}},
            {"action": "tool", "tool_name": "query_apaas", "tool_args": {}},
            {"action": "final", "final_answer": "done"},
        ]
    )
    apaas_fail = _FakeAgent(AgentResult(success=False, error="x", error_code="INVALID_ARGUMENT"))
    db_ok = _FakeAgent(AgentResult(success=True, summary="db ok", data={"rows": [1]}))

    def _get_agent(name: str):
        if name == "apaas_agent":
            return apaas_fail
        if name == "db_agent":
            return db_ok
        return None

    task = AgentTask(
        task_type="composite_agent",
        instruction="查询",
        parameters={"instance_config": {"bound_apaas": ["a1"], "bound_datasources": ["d1"]}},
    )
    with patch("marsagent.agents.composite_agent.get_llm", return_value=llm), patch(
        "marsagent.agents.composite_agent.agent_registry.get", side_effect=_get_agent
    ):
        out = await CompositeAgent().execute(task)

    assert out.success is True
    assert isinstance(out.metadata.get("tool_trace"), list)
    trace = out.metadata.get("tool_trace") or []
    assert any(t.get("fallback_from") == "query_apaas" for t in trace)
    assert any(t.get("error") == "duplicate_call_skipped" for t in trace)
