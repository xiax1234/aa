from __future__ import annotations

import pytest

from marsagent.agents.lowcode_builder_agent import LowcodeBuilderAgent
from marsagent.models.task_models import AgentTask


@pytest.mark.asyncio
async def test_lowcode_builder_agent_generates_crm_blueprint() -> None:
    agent = LowcodeBuilderAgent()
    task = AgentTask(
        task_type="lowcode_builder_agent",
        instruction="请基于低代码搭建一个CRM系统，重点是2026年2月预计开票数据分析",
        parameters={},
        context={},
    )
    result = await agent.execute(task)
    assert result.success is True
    assert "低代码 CRM 示例系统" in (result.summary or "")
    data = result.data or {}
    assert isinstance(data.get("skills"), list)
    assert isinstance(data.get("crm_blueprint"), dict)
    assert len(data.get("learning_tasks") or []) >= 3


@pytest.mark.asyncio
async def test_lowcode_builder_agent_can_output_learning_tasks() -> None:
    agent = LowcodeBuilderAgent()
    task = AgentTask(
        task_type="lowcode_builder_agent",
        instruction="先给我低代码学习任务和开发任务",
        parameters={},
        context={},
    )
    result = await agent.execute(task)
    assert result.success is True
    assert "低代码学习任务" in (result.summary or "")
    assert "低代码开发任务" in (result.summary or "")

