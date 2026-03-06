from __future__ import annotations

import pytest

from marsagent.core import planner


@pytest.mark.asyncio
async def test_plan_task_routes_to_lowcode_builder_rule(monkeypatch: pytest.MonkeyPatch) -> None:
    instances = [
        {
            "id": "inst_lowcode_1",
            "name": "低代码CRM搭建助手",
            "description": "用于低代码CRM搭建",
            "agent_type": "lowcode_builder_agent",
            "enabled": True,
            "config": {},
        }
    ]
    monkeypatch.setattr(planner, "_get_published_instances", lambda: instances)

    plan = await planner.plan_task("请用低代码搭建一个CRM系统")
    assert plan.steps
    assert plan.steps[0].agent_name == "lowcode_builder_agent"
    assert plan.steps[0].instance_id == "inst_lowcode_1"

