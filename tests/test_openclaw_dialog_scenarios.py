from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from marsagent.models.task_models import AgentTask


def _task(instruction: str, parameters: dict | None = None, context: dict | None = None) -> AgentTask:
    return AgentTask(
        task_type="openclaw_agent",
        instruction=instruction,
        parameters=parameters or {},
        context=context or {},
    )


@pytest.mark.asyncio
async def test_dialog_query_by_skill_name():
    from marsagent.agents.openclaw_agent import OpenClawAgent

    agent = OpenClawAgent()
    system = SimpleNamespace(
        id="oc1",
        name="OpenClaw",
        enabled=True,
        skills_catalog=[{"name": "query_orders", "description": "查询订单"}],
    )
    with patch("marsagent.agents.openclaw_agent.openclaw_client.list_systems", return_value=[system]), \
         patch("marsagent.agents.openclaw_agent.openclaw_client.get_system", return_value=system), \
         patch("marsagent.agents.openclaw_agent.openclaw_client.call", new_callable=AsyncMock) as mock_call:
        mock_call.return_value = {
            "status_code": 200,
            "request_path": "/api/v1/skills/query_orders/invoke",
            "data": {"rows": [{"month": "2026-02", "orders": 108}]},
        }
        result = await agent.execute(_task("请调用 query_orders 查询本月订单数量", {"system_id": "oc1"}))
    assert result.success is True
    assert (result.metadata or {}).get("skill_name") == "query_orders"


@pytest.mark.asyncio
async def test_dialog_analysis_by_skill_name():
    from marsagent.agents.openclaw_agent import OpenClawAgent

    agent = OpenClawAgent()
    system = SimpleNamespace(
        id="oc1",
        name="OpenClaw",
        enabled=True,
        skills_catalog=[{"name": "analyze_revenue_trend", "description": "收入趋势分析"}],
    )
    with patch("marsagent.agents.openclaw_agent.openclaw_client.list_systems", return_value=[system]), \
         patch("marsagent.agents.openclaw_agent.openclaw_client.get_system", return_value=system), \
         patch("marsagent.agents.openclaw_agent.openclaw_client.call", new_callable=AsyncMock) as mock_call:
        mock_call.return_value = {
            "status_code": 200,
            "request_path": "/api/v1/skills/analyze_revenue_trend/invoke",
            "data": {"summary": "华东区收入环比上升 12%"},
        }
        result = await agent.execute(_task("请执行 analyze_revenue_trend 并输出结论", {"system_id": "oc1"}))
    assert result.success is True
    assert "OpenClaw 系统 oc1" in (result.summary or "")


@pytest.mark.asyncio
async def test_dialog_high_risk_skill_needs_confirmation():
    from marsagent.agents.openclaw_agent import OpenClawAgent

    agent = OpenClawAgent()
    system = SimpleNamespace(
        id="oc1",
        name="OpenClaw",
        enabled=True,
        skills_catalog=[{"name": "approve_refund", "description": "退款审批", "requires_confirmation": True}],
    )
    with patch("marsagent.agents.openclaw_agent.openclaw_client.list_systems", return_value=[system]), \
         patch("marsagent.agents.openclaw_agent.openclaw_client.get_system", return_value=system):
        result = await agent.execute(_task("执行 approve_refund", {"system_id": "oc1"}))
    assert result.success is True
    assert "需要人工确认" in (result.summary or "")
    assert bool((result.metadata or {}).get("requires_confirmation")) is True


@pytest.mark.asyncio
async def test_dialog_high_risk_skill_with_confirmation_executes():
    from marsagent.agents.openclaw_agent import OpenClawAgent

    agent = OpenClawAgent()
    system = SimpleNamespace(
        id="oc1",
        name="OpenClaw",
        enabled=True,
        skills_catalog=[{"name": "approve_refund", "description": "退款审批", "requires_confirmation": True}],
    )
    with patch("marsagent.agents.openclaw_agent.openclaw_client.list_systems", return_value=[system]), \
         patch("marsagent.agents.openclaw_agent.openclaw_client.get_system", return_value=system), \
         patch("marsagent.agents.openclaw_agent.openclaw_client.call", new_callable=AsyncMock) as mock_call:
        mock_call.return_value = {"status_code": 200, "request_path": "/api/v1/skills/approve_refund/invoke", "data": {"ok": True}}
        result = await agent.execute(_task("执行 approve_refund", {"system_id": "oc1", "confirmed": True}))
    assert result.success is True


@pytest.mark.asyncio
async def test_dialog_fallback_when_no_systems():
    from marsagent.agents.openclaw_agent import OpenClawAgent

    agent = OpenClawAgent()
    with patch("marsagent.agents.openclaw_agent.openclaw_client.list_systems", return_value=[]):
        result = await agent.execute(_task("帮我查询订单"))
    assert result.success is False
    assert "没有可用的 OpenClaw 系统" in (result.error or "")
