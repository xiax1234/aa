"""Planner 路由路径测试。"""

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from marsagent.core.planner import PlannerSelectionRaw, _build_rule_driven_plan, plan_task
from marsagent.models.task_models import Confidence, PlanStrategy, StepRole, TaskPlan, TaskStep
from marsagent.utils.telemetry import get_metrics_summary, reset_metrics


@pytest.fixture
def fake_instances() -> list[dict]:
    return [
        {
            "id": "inst-db-001",
            "name": "DB 实例",
            "agent_type": "db_agent",
            "enabled": True,
            "config": {},
        },
        {
            "id": "inst-apaas-001",
            "name": "aPaaS 实例",
            "agent_type": "apaas_agent",
            "enabled": True,
            "config": {},
        },
    ]


@pytest.mark.asyncio
async def test_followup_route_selected(fake_instances) -> None:
    reset_metrics()
    followup = TaskPlan(
        user_message="基于上次结果分析",
        intent="followup_analysis_reuse_previous_data",
        strategy=PlanStrategy.SINGLE,
        steps=[
            TaskStep(
                step_id=1,
                agent_name="sandbox_agent",
                instruction="分析",
                parameters={"use_previous_query_data": True},
                role=StepRole.PRIMARY,
                confidence=Confidence.HIGH,
                instance_id="inst-db-001",
            )
        ],
        parallel_groups=[[1]],
    )

    with patch("marsagent.core.planner._get_published_instances", return_value=fake_instances), patch(
        "marsagent.core.planner._build_followup_reuse_plan", return_value=followup
    ):
        plan = await plan_task("基于上次结果分析", context={"previous_query_data": {"x": {}}})

    assert plan.intent == "followup_analysis_reuse_previous_data"
    assert plan.steps and plan.steps[0].agent_name == "sandbox_agent"
    metrics = get_metrics_summary()
    assert metrics["planner"]["routes"].get("followup_reuse", 0) >= 1


@pytest.mark.asyncio
async def test_rule_driven_route_selected(fake_instances) -> None:
    reset_metrics()
    rule_plan = TaskPlan(
        user_message="查开票",
        intent="deterministic_rule",
        strategy=PlanStrategy.SINGLE,
        steps=[TaskStep(step_id=1, agent_name="apaas_agent", instruction="查询", instance_id="inst-apaas-001")],
        parallel_groups=[[1]],
    )

    with patch("marsagent.core.planner._get_published_instances", return_value=fake_instances), patch(
        "marsagent.core.planner._build_followup_reuse_plan", return_value=None
    ), patch("marsagent.core.planner._build_rule_driven_plan", return_value=rule_plan):
        plan = await plan_task("查开票", context={})

    assert plan.intent == "deterministic_rule"
    assert plan.steps[0].agent_name == "apaas_agent"
    metrics = get_metrics_summary()
    assert metrics["planner"]["routes"].get("rule_driven", 0) >= 1


@pytest.mark.asyncio
async def test_llm_selection_route_selected(fake_instances) -> None:
    reset_metrics()
    selection = PlannerSelectionRaw(
        selected_agent="inst-db-001",
        reason="需要数据库查询",
        instruction="查本月订单",
    )

    with patch("marsagent.core.planner._get_published_instances", return_value=fake_instances), patch(
        "marsagent.core.planner._build_followup_reuse_plan", return_value=None
    ), patch("marsagent.core.planner._build_rule_driven_plan", return_value=None), patch(
        "marsagent.core.planner._select_agent_with_llm", new=AsyncMock(return_value=selection)
    ), patch(
        "marsagent.core.planner.get_planner_settings", return_value={"no_rule_mode": "llm_dispatch"}
    ), patch("marsagent.core.planner.agent_registry") as mock_registry:
        mock_registry.get.return_value = MagicMock(description="mock agent")
        plan = await plan_task("查本月订单", context={})

    assert plan.intent == "llm_agent_selection"
    assert plan.steps and plan.steps[0].agent_name == "db_agent"
    assert plan.steps[0].parameters.get("llm_route_reason") == "需要数据库查询"
    route_explain = plan.steps[0].parameters.get("route_explain")
    assert isinstance(route_explain, dict)
    assert (route_explain.get("selected") or {}).get("instance_id") == "inst-db-001"
    assert isinstance(route_explain.get("alternatives"), list)
    decision_trace = plan.steps[0].parameters.get("decision_trace")
    assert isinstance(decision_trace, dict)
    assert isinstance(decision_trace.get("route_candidates"), list)
    assert isinstance(decision_trace.get("chosen_route"), dict)
    assert isinstance(decision_trace.get("rejected_reasons"), list)
    metrics = get_metrics_summary()
    assert metrics["planner"]["routes"].get("llm_selection", 0) >= 1


@pytest.mark.asyncio
async def test_llm_full_plan_route_selected(fake_instances) -> None:
    reset_metrics()
    mock_resp = MagicMock()
    mock_resp.content = json.dumps(
        {
            "intent": "complex_task",
            "strategy": "single",
            "steps": [
                {
                    "step_id": 1,
                    "agent_name": "db_agent",
                    "instruction": "查询",
                    "parameters": {},
                    "depends_on": [],
                    "result_key": "step1_result",
                    "role": "primary",
                    "confidence": "high",
                }
            ],
            "parallel_groups": [[1]],
            "summary_instruction": "完成",
        },
        ensure_ascii=False,
    )

    mock_llm = MagicMock()
    mock_llm.ainvoke = AsyncMock(return_value=mock_resp)

    with patch("marsagent.core.planner._get_published_instances", return_value=fake_instances), patch(
        "marsagent.core.planner._build_followup_reuse_plan", return_value=None
    ), patch("marsagent.core.planner._build_rule_driven_plan", return_value=None), patch(
        "marsagent.core.planner._build_queryframe_plan", return_value=None
    ), patch("marsagent.core.planner._select_agent_with_llm", new=AsyncMock(return_value=None)), patch(
        "marsagent.core.planner.get_llm", return_value=mock_llm
    ), patch(
        "marsagent.core.planner.get_planner_settings", return_value={"no_rule_mode": "llm_dispatch"}
    ), patch("marsagent.core.planner.agent_registry") as mock_registry:
        mock_registry.get.return_value = MagicMock(description="mock agent")
        mock_registry.get_capabilities_summary.return_value = "caps"
        plan = await plan_task("帮我做个复杂分析", context={})

    assert plan.steps and plan.steps[0].agent_name == "db_agent"
    metrics = get_metrics_summary()
    assert metrics["planner"]["routes"].get("llm_full_plan", 0) >= 1


@pytest.mark.asyncio
async def test_llm_timeout_fallback(fake_instances) -> None:
    reset_metrics()

    async def _timeout(*_args, **_kwargs):
        raise asyncio.TimeoutError()

    mock_llm = MagicMock()
    mock_llm.ainvoke = AsyncMock(side_effect=_timeout)

    with patch("marsagent.core.planner._get_published_instances", return_value=fake_instances), patch(
        "marsagent.core.planner._build_followup_reuse_plan", return_value=None
    ), patch("marsagent.core.planner._build_rule_driven_plan", return_value=None), patch(
        "marsagent.core.planner._build_queryframe_plan", return_value=None
    ), patch("marsagent.core.planner._select_agent_with_llm", new=AsyncMock(return_value=None)), patch(
        "marsagent.core.planner.get_llm", return_value=mock_llm
    ), patch(
        "marsagent.core.planner.get_planner_settings", return_value={"no_rule_mode": "llm_dispatch"}
    ), patch("marsagent.core.planner.agent_registry") as mock_registry:
        mock_registry.get_capabilities_summary.return_value = "caps"
        plan = await plan_task("帮我分析一下", context={})

    assert plan.error_code == "PLANNER_TIMEOUT"
    assert plan.steps == []


@pytest.mark.asyncio
async def test_no_rule_mode_ask_user_short_circuit(fake_instances) -> None:
    with patch("marsagent.core.planner._get_published_instances", return_value=fake_instances), patch(
        "marsagent.core.planner._build_followup_reuse_plan", return_value=None
    ), patch("marsagent.core.planner._build_rule_driven_plan", return_value=None), patch(
        "marsagent.core.planner.get_planner_settings",
        return_value={
            "no_rule_mode": "ask_user",
            "no_rule_clarification_question": "请先确认要查哪个系统",
        },
    ), patch("marsagent.core.planner._planner_rule_mode", return_value="shortcut"):
        plan = await plan_task("帮我查一下", context={})
    assert plan.intent == "no_rule_clarification"
    assert "确认要查哪个系统" in (plan.summary_instruction or "")


def test_rule_driven_plan_prefers_target_instance_id() -> None:
    instances = [
        {"id": "inst-a", "name": "aPaaS A", "agent_type": "apaas_agent", "enabled": True, "config": {}},
        {"id": "inst-b", "name": "aPaaS B", "agent_type": "apaas_agent", "enabled": True, "config": {}},
    ]
    rules = [
        {
            "id": "r1",
            "enabled": True,
            "priority": 100,
            "intent": "apaas_test",
            "target_agent_type": "apaas_agent",
            "target_instance_id": "inst-b",
            "trigger_all_keywords": ["查询", "开票"],
            "required_fields": [],
            "required_fields_hint": {},
            "instruction_template": "查询：{user_message}",
            "summary_instruction": "输出明细",
            "default_parameters": {},
        }
    ]
    with patch("marsagent.core.planner.load_agent_main_rules", return_value=rules):
        plan = _build_rule_driven_plan("查询开票", instances)
    assert plan is not None
    assert plan.steps[0].instance_id == "inst-b"
    assert "已选择智能体" in (plan.summary_instruction or "")


# 默认规则（_default_rules）端到端：匹配到预期 agent 或澄清
_default_rule_instances = [
    {"id": "inst-apaas-1", "name": "aPaaS", "agent_type": "apaas_agent", "enabled": True, "config": {}},
    {"id": "inst-db-1", "name": "DB", "agent_type": "db_agent", "enabled": True, "config": {}},
    {"id": "inst-rag-1", "name": "RAG", "agent_type": "rag_agent", "enabled": True, "config": {}},
    {"id": "inst-lowcode-1", "name": "低代码", "agent_type": "lowcode_builder_agent", "enabled": True, "config": {}},
    {"id": "inst-browser-1", "name": "浏览器", "agent_type": "browser_agent", "enabled": True, "config": {}},
]


def test_rule_driven_plan_with_default_rules_apaas_issued() -> None:
    """项目收入管理+已开票+本月/业务线 -> apaas_agent。"""
    from marsagent.core.agent_main_rules import _default_rules

    msg = "项目收入管理本月 aPaaS业务线 已开票明细"
    with patch("marsagent.core.planner.load_agent_main_rules", return_value=_default_rules()), patch(
        "marsagent.core.planner.get_planner_settings", return_value={"default_rule_timeout_sec": 60}
    ):
        plan = _build_rule_driven_plan(msg, _default_rule_instances)
    assert plan is not None
    assert plan.steps
    assert plan.steps[0].agent_name == "apaas_agent"
    assert "项目收入管理" in (plan.steps[0].instruction or "")


def test_rule_driven_plan_with_default_rules_apaas_expected() -> None:
    """项目收入管理+预计开票+本月/业务线 -> apaas_agent。"""
    from marsagent.core.agent_main_rules import _default_rules

    msg = "查一下项目收入管理 aPaaS业务线 本月预计开票"
    with patch("marsagent.core.planner.load_agent_main_rules", return_value=_default_rules()), patch(
        "marsagent.core.planner.get_planner_settings", return_value={"default_rule_timeout_sec": 60}
    ):
        plan = _build_rule_driven_plan(msg, _default_rule_instances)
    assert plan is not None
    assert plan.steps and plan.steps[0].agent_name == "apaas_agent"


def test_rule_driven_plan_with_default_rules_opportunity() -> None:
    """商机+查询+系统 -> apaas_agent。"""
    from marsagent.core.agent_main_rules import _default_rules

    msg = "查一下 aPaaS 商机列表"
    with patch("marsagent.core.planner.load_agent_main_rules", return_value=_default_rules()), patch(
        "marsagent.core.planner.get_planner_settings", return_value={"default_rule_timeout_sec": 60}
    ):
        plan = _build_rule_driven_plan(msg, _default_rule_instances)
    assert plan is not None
    assert plan.steps and plan.steps[0].agent_name == "apaas_agent"


def test_rule_driven_plan_with_default_rules_db() -> None:
    """数据源+查询+表 -> db_agent（需带数据源与表名）。"""
    from marsagent.core.agent_main_rules import _default_rules

    msg = "使用数字员工数据库数据源查询表 employees 的明细"
    with patch("marsagent.core.planner.load_agent_main_rules", return_value=_default_rules()), patch(
        "marsagent.core.planner.get_planner_settings", return_value={"default_rule_timeout_sec": 60}
    ):
        plan = _build_rule_driven_plan(msg, _default_rule_instances)
    assert plan is not None
    assert plan.steps and plan.steps[0].agent_name == "db_agent"


def test_rule_driven_plan_with_default_rules_rag() -> None:
    """知识库+问答+知识库名 -> rag_agent。"""
    from marsagent.core.agent_main_rules import _default_rules

    msg = "在知识库 aPaaS 里做问答"
    with patch("marsagent.core.planner.load_agent_main_rules", return_value=_default_rules()), patch(
        "marsagent.core.planner.get_planner_settings", return_value={"default_rule_timeout_sec": 60}
    ):
        plan = _build_rule_driven_plan(msg, _default_rule_instances)
    assert plan is not None
    assert plan.steps and plan.steps[0].agent_name == "rag_agent"


def test_rule_driven_plan_with_default_rules_lowcode() -> None:
    """低代码+crm -> lowcode_builder_agent。"""
    from marsagent.core.agent_main_rules import _default_rules

    msg = "用低代码搭一个 CRM 示例"
    with patch("marsagent.core.planner.load_agent_main_rules", return_value=_default_rules()), patch(
        "marsagent.core.planner.get_planner_settings", return_value={"default_rule_timeout_sec": 60}
    ):
        plan = _build_rule_driven_plan(msg, _default_rule_instances)
    assert plan is not None
    assert plan.steps and plan.steps[0].agent_name == "lowcode_builder_agent"


def test_rule_driven_plan_with_default_rules_browser() -> None:
    """老系统+浏览器 -> browser_agent。"""
    from marsagent.core.agent_main_rules import _default_rules

    msg = "在老系统里用浏览器登录查一下"
    with patch("marsagent.core.planner.load_agent_main_rules", return_value=_default_rules()), patch(
        "marsagent.core.planner.get_planner_settings", return_value={"default_rule_timeout_sec": 60}
    ):
        plan = _build_rule_driven_plan(msg, _default_rule_instances)
    assert plan is not None
    assert plan.steps and plan.steps[0].agent_name == "browser_agent"


def test_rule_driven_plan_clarification_when_required_fields_missing() -> None:
    """项目收入管理+已开票但缺本月/业务线 -> 返回澄清计划。"""
    from marsagent.core.agent_main_rules import _default_rules

    from marsagent.core.planner import PLANNER_MISSING_REQUIRED_FIELDS_CODE

    msg = "项目收入管理已开票"  # 无「本月」、无「业务线」
    with patch("marsagent.core.planner.load_agent_main_rules", return_value=_default_rules()), patch(
        "marsagent.core.planner.get_planner_settings", return_value={"default_rule_timeout_sec": 60}
    ):
        plan = _build_rule_driven_plan(msg, _default_rule_instances)
    assert plan is not None
    assert plan.intent == "clarification_required"
    assert plan.error_code == PLANNER_MISSING_REQUIRED_FIELDS_CODE
    assert "必填" in (plan.summary_instruction or "")
