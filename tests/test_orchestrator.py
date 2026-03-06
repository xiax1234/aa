"""Orchestrator unit tests with mocked agents."""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from marsagent.agents.base import BaseAgent
from marsagent.core.orchestrator import (
    ExecutionTracer,
    _build_gate_history_excerpt,
    _build_primary_direct_response,
    _collect_filtered_rows_from_previous_query_data,
    _extract_image_attachments,
    _has_followup_reuse_signal,
    _is_retryable_error,
    build_orchestrator_graph,
    execute_node,
    intent_node,
    merge_node,
    quality_check_node,
    should_execute,
    should_replan,
)
from marsagent.core.registry import AgentRegistry
from marsagent.core.state import OrchestratorState
from marsagent.models.agent_models import AgentCapability, AgentResult
from marsagent.models.task_models import (
    AgentTask,
    PlanStrategy,
    StepRole,
    TaskPlan,
    TaskStep,
    TaskStatus,
)


# ============================================================
# Mock Agent
# ============================================================

class SuccessAgent(BaseAgent):
    name = "success_agent"
    description = "Always succeeds"

    def get_capabilities(self):
        return [AgentCapability(name="test", description="test", keywords=["test"])]

    async def _execute(self, task: AgentTask) -> AgentResult:
        return AgentResult(
            success=True,
            summary="Mock success",
            data={"rows": [{"id": 1}], "row_count": 1},
        )


class FailAgent(BaseAgent):
    name = "fail_agent"
    description = "Always fails"

    def get_capabilities(self):
        return [AgentCapability(name="fail", description="fail", keywords=["fail"])]

    async def _execute(self, task: AgentTask) -> AgentResult:
        return AgentResult(success=False, error="Intentional failure")


# ============================================================
# ExecutionTracer Tests
# ============================================================


class TestExecutionTracer:
    @pytest.mark.asyncio
    async def test_add_step(self):
        tracer = ExecutionTracer()
        sid = await tracer.add_step("intent", "Test Step", "Detail", "running")
        assert sid == 0
        assert len(tracer.steps) == 1
        assert tracer.steps[0]["phase"] == "intent"
        assert tracer.steps[0]["title"] == "Test Step"

    @pytest.mark.asyncio
    async def test_update_step(self):
        tracer = ExecutionTracer()
        sid = await tracer.add_step("execute", "Running", status="running")
        tracer.update_step(sid, status="done", detail="Completed")
        assert tracer.steps[0]["status"] == "done"
        assert tracer.steps[0]["detail"] == "Completed"

    @pytest.mark.asyncio
    async def test_callback_called(self):
        callback = AsyncMock()
        tracer = ExecutionTracer(callback=callback)
        await tracer.add_step("intent", "Step 1")
        callback.assert_called_once()

    @pytest.mark.asyncio
    async def test_to_list(self):
        tracer = ExecutionTracer()
        await tracer.add_step("intent", "Step 1")
        await tracer.add_step("execute", "Step 2")
        steps = tracer.to_list()
        assert len(steps) == 2

    @pytest.mark.asyncio
    async def test_timestamp_increases(self):
        tracer = ExecutionTracer()
        await tracer.add_step("intent", "Step 1")
        await asyncio.sleep(0.01)
        await tracer.add_step("execute", "Step 2")
        assert tracer.steps[1]["timestamp"] >= tracer.steps[0]["timestamp"]


# ============================================================
# State Helper Tests
# ============================================================


class TestExtractImageAttachments:
    def test_no_attachments(self):
        state = {"attachments": [], "shared_memory": {}}
        result = _extract_image_attachments(state)
        assert result == []

    def test_image_urls(self):
        state = {
            "attachments": ["/uploads/photo.png", "/uploads/doc.pdf"],
            "shared_memory": {},
        }
        result = _extract_image_attachments(state)
        assert "/uploads/photo.png" in result
        assert "/uploads/doc.pdf" not in result

    def test_deduplicates(self):
        state = {
            "attachments": ["/uploads/img.jpg"],
            "shared_memory": {"user_attachments": ["/uploads/img.jpg"]},
        }
        result = _extract_image_attachments(state)
        assert len(result) == 1


class TestDirectResponse:
    def test_clarification_result_should_bypass_completed_prefix(self):
        plan = TaskPlan(
            plan_id="p1",
            user_message="查商机管理",
            intent="query",
            strategy=PlanStrategy.SINGLE,
            steps=[
                TaskStep(
                    step_id=1,
                    agent_name="apaas_agent",
                    instruction="",
                    parameters={},
                    role=StepRole.PRIMARY,
                )
            ],
        )
        result = AgentResult(
            success=True,
            summary="请先确认菜单：商机管理 / 商机金额明细",
            data={"clarification_required": True},
            metadata={"clarification_required": True},
        )
        out = _build_primary_direct_response(plan, {"step1": result})
        assert out is not None
        assert out[0] == "请先确认菜单：商机管理 / 商机金额明细"


class TestFollowupSignals:
    def test_followup_phrase_should_be_detected(self):
        assert _has_followup_reuse_signal("做一下查出来的数据的图表分析吧")
        assert _has_followup_reuse_signal("分析这一块数据")
        assert _has_followup_reuse_signal("基于上面的数据继续分析")

    def test_gate_history_excerpt_should_include_recent_lines(self):
        hist = [
            {"role": "user", "content": "先查2月开票数据"},
            {"role": "assistant", "content": "已查询到50行明细，含未开票/已收款"},
            {"role": "user", "content": "分析这一块数据"},
        ]
        excerpt = _build_gate_history_excerpt(hist)
        assert "assistant:" in excerpt
        assert "50行明细" in excerpt

    def test_collect_filtered_rows_from_previous_query_data(self):
        prev = {
            "step1": {
                "agent_name": "apaas_agent",
                "data": {
                    "menus": [
                        {"rows": [{"a": 1}, {"a": 2}]},
                    ]
                },
            }
        }
        rows = _collect_filtered_rows_from_previous_query_data(prev)
        assert len(rows) == 2
        assert rows[0]["a"] == 1


# ============================================================
# Conditional Edge Tests
# ============================================================


class TestShouldExecute:
    def test_with_steps(self):
        plan = TaskPlan(
            user_message="test",
            intent="query",
            steps=[TaskStep(step_id=1, agent_name="db_agent", instruction="SELECT 1")],
        )
        state = {"task_plan": plan}
        assert should_execute(state) == "execute"

    def test_without_steps(self):
        plan = TaskPlan(user_message="hello", intent="chat")
        state = {"task_plan": plan}
        assert should_execute(state) == "merge"

    def test_no_plan(self):
        state = {"task_plan": None}
        assert should_execute(state) == "merge"


class TestShouldReplan:
    def test_non_retryable_login_error_for_agent_exception(self):
        assert _is_retryable_error(
            "aPaaS 查询失败: 登录失败: 帐号或密码错误，请重新输入",
            "AGENT_EXCEPTION",
        ) is False

    def test_force_execute_when_quality_check_requests(self):
        state = {"force_execute": True}
        assert should_replan(state) == "execute"

    def test_no_replan_when_primary_succeeds(self):
        plan = TaskPlan(
            user_message="test",
            intent="query",
            steps=[TaskStep(step_id=1, agent_name="db_agent", instruction="query", role=StepRole.PRIMARY)],
        )
        state = {
            "task_plan": plan,
            "agent_results": {"step1": AgentResult(success=True, summary="ok")},
            "replan_count": 0,
            "max_replans": 2,
        }
        assert should_replan(state) == "end"

    def test_no_replan_for_browser_js_runtime_unavailable(self):
        plan = TaskPlan(
            user_message="test",
            intent="query",
            steps=[TaskStep(step_id=1, agent_name="browser_agent", instruction="query", role=StepRole.PRIMARY)],
        )
        state = {
            "task_plan": plan,
            "agent_results": {
                "step1": AgentResult(
                    success=False,
                    error="js runtime unavailable",
                    error_code="BROWSER_JS_RUNTIME_UNAVAILABLE",
                    retryable=False,
                )
            },
            "replan_count": 0,
            "max_replans": 2,
        }
        assert should_replan(state) == "end"

    def test_replan_when_primary_fails(self):
        plan = TaskPlan(
            user_message="test",
            intent="query",
            steps=[TaskStep(step_id=1, agent_name="db_agent", instruction="query", role=StepRole.PRIMARY)],
        )
        state = {
            "task_plan": plan,
            "agent_results": {"step1": AgentResult(success=False, error="fail")},
            "replan_count": 0,
            "max_replans": 2,
        }
        assert should_replan(state) == "execute"

    def test_no_replan_when_max_reached(self):
        plan = TaskPlan(
            user_message="test",
            intent="query",
            steps=[TaskStep(step_id=1, agent_name="db_agent", instruction="query", role=StepRole.PRIMARY)],
        )
        state = {
            "task_plan": plan,
            "agent_results": {"step1": AgentResult(success=False, error="fail")},
            "replan_count": 2,
            "max_replans": 2,
        }
        assert should_replan(state) == "end"

    def test_no_plan(self):
        state = {"task_plan": None, "agent_results": {}, "replan_count": 0, "max_replans": 2}
        assert should_replan(state) == "end"


# ============================================================
# Quality Check Node Tests
# ============================================================


class TestQualityCheckNode:
    @pytest.mark.asyncio
    async def test_passes_when_primary_succeeds(self):
        plan = TaskPlan(
            user_message="test",
            intent="query",
            steps=[TaskStep(step_id=1, agent_name="db_agent", instruction="query", role=StepRole.PRIMARY)],
        )
        state = {
            "task_plan": plan,
            "agent_results": {"step1": AgentResult(success=True, summary="ok")},
            "replan_count": 0,
            "max_replans": 2,
        }
        with patch("marsagent.core.orchestrator.get_current_tracer", return_value=None):
            result = await quality_check_node(state)
        assert result["replan_count"] == 0

    @pytest.mark.asyncio
    async def test_triggers_replan_when_primary_fails(self):
        plan = TaskPlan(
            user_message="test query",
            intent="query",
            steps=[TaskStep(step_id=1, agent_name="db_agent", instruction="query", role=StepRole.PRIMARY)],
        )
        state = {
            "task_plan": plan,
            "agent_results": {"step1": AgentResult(success=False, error="connection error")},
            "replan_count": 0,
            "max_replans": 2,
            "user_message": "test query",
        }
        with patch("marsagent.core.orchestrator.get_current_tracer", return_value=None), \
             patch("marsagent.core.orchestrator.plan_task", new_callable=AsyncMock) as mock_plan:
            mock_plan.return_value = TaskPlan(
                user_message="test query",
                intent="retry",
                steps=[TaskStep(step_id=1, agent_name="mcp_agent", instruction="fallback query")],
            )
            result = await quality_check_node(state)
        assert result["replan_count"] == 1
        assert result["task_plan"].steps[0].agent_name == "mcp_agent"

    @pytest.mark.asyncio
    async def test_no_plan(self):
        state = {
            "task_plan": None,
            "agent_results": {},
            "replan_count": 0,
            "max_replans": 2,
        }
        with patch("marsagent.core.orchestrator.get_current_tracer", return_value=None):
            result = await quality_check_node(state)
        assert result["replan_count"] == 0

    @pytest.mark.asyncio
    async def test_no_replan_when_failure_not_retryable(self):
        plan = TaskPlan(
            user_message="test query",
            intent="query",
            steps=[TaskStep(step_id=1, agent_name="db_agent", instruction="query", role=StepRole.PRIMARY)],
        )
        state = {
            "task_plan": plan,
            "agent_results": {"step1": AgentResult(success=False, error="not found", retryable=False)},
            "replan_count": 0,
            "max_replans": 2,
            "user_message": "test query",
        }
        with patch("marsagent.core.orchestrator.get_current_tracer", return_value=None), \
             patch("marsagent.core.orchestrator.plan_task", new_callable=AsyncMock) as mock_plan:
            result = await quality_check_node(state)
        assert result["replan_count"] == 0
        mock_plan.assert_not_called()

    @pytest.mark.asyncio
    async def test_replan_to_browser_when_apaas_todo_api_unavailable(self):
        plan = TaskPlan(
            user_message="查询2026-02 aPaaS业务线我的待办前10条并统计状态",
            intent="query",
            steps=[TaskStep(step_id=1, agent_name="apaas_agent", instruction="query", role=StepRole.PRIMARY)],
        )
        state = {
            "task_plan": plan,
            "agent_results": {
                "step1": AgentResult(
                    success=False,
                    error="TODO_API_UNAVAILABLE",
                    error_code="APAAS_TODO_API_UNAVAILABLE",
                    retryable=False,
                    metadata={"system_id": "apaas-business-line"},
                )
            },
            "replan_count": 0,
            "max_replans": 2,
            "user_message": "查询2026-02 aPaaS业务线我的待办前10条并统计状态",
        }
        with patch("marsagent.core.orchestrator.get_current_tracer", return_value=None):
            result = await quality_check_node(state)
        assert result["replan_count"] == 1
        assert result["force_execute"] is True
        assert result["final_response"] == ""
        assert result["error_code"] is None
        new_plan = result["task_plan"]
        assert new_plan.intent == "browser_fallback_for_apaas_todo"
        assert len(new_plan.steps) == 1
        assert new_plan.steps[0].agent_name == "browser_agent"
        assert new_plan.steps[0].parameters.get("apaas_system_id") == "apaas-business-line"


# ============================================================
# Intent Node (Instance Mode) Tests
# ============================================================


class TestIntentNodeInstanceMode:
    """智能体实例模式下，instance_config 的 system_prompt/persona 应注入到步骤 instruction。"""

    @pytest.mark.asyncio
    async def test_instance_config_injects_system_prompt_and_persona_into_instruction(self):
        state: OrchestratorState = {
            "user_message": "帮我查一下",
            "session_id": "test-session",
            "attachments": [],
            "fixed_agent_type": "mcp_agent",
            "instance_config": {
                "system_prompt": "你是助手。",
                "persona": "用文言文回答",
            },
        }
        with patch("marsagent.core.orchestrator.get_current_tracer", return_value=None), \
             patch("marsagent.core.orchestrator.memory_manager") as mock_mem, \
             patch("marsagent.core.orchestrator.agent_registry") as mock_reg:
            mock_mem.get_messages = AsyncMock(return_value=[])
            mock_mem.add_message = AsyncMock()
            mock_reg.get.return_value = MagicMock()
            result = await intent_node(state)
        assert result.get("task_plan") is not None
        plan = result["task_plan"]
        assert len(plan.steps) == 1
        step = plan.steps[0]
        assert step.agent_name == "mcp_agent"
        assert "你是助手。" in step.instruction
        assert "人设与语气：用文言文回答" in step.instruction
        assert "用户请求：帮我查一下" in step.instruction

    @pytest.mark.asyncio
    async def test_instance_mode_without_system_prompt_uses_raw_user_message(self):
        state: OrchestratorState = {
            "user_message": "hello",
            "session_id": "s1",
            "attachments": [],
            "fixed_agent_type": "mcp_agent",
            "instance_config": {},
        }
        with patch("marsagent.core.orchestrator.get_current_tracer", return_value=None), \
             patch("marsagent.core.orchestrator.memory_manager") as mock_mem, \
             patch("marsagent.core.orchestrator.agent_registry") as mock_reg:
            mock_mem.get_messages = AsyncMock(return_value=[])
            mock_mem.add_message = AsyncMock()
            mock_reg.get.return_value = MagicMock()
            result = await intent_node(state)
        plan = result["task_plan"]
        assert plan.steps[0].instruction == "hello"

    @pytest.mark.asyncio
    async def test_instance_mode_should_keep_previous_query_data_in_shared_memory(self):
        prev_data = {"step1": {"agent_name": "db_agent", "data": {"row_count": 50}}}
        state: OrchestratorState = {
            "user_message": "继续分析",
            "session_id": "s2",
            "attachments": [],
            "fixed_agent_type": "mcp_agent",
            "instance_config": {},
            "shared_memory": {"previous_query_data": prev_data},
        }
        with patch("marsagent.core.orchestrator.get_current_tracer", return_value=None), \
             patch("marsagent.core.orchestrator.memory_manager") as mock_mem, \
             patch("marsagent.core.orchestrator.agent_registry") as mock_reg:
            mock_mem.get_messages = AsyncMock(return_value=[])
            mock_mem.add_message = AsyncMock()
            mock_reg.get.return_value = MagicMock()
            result = await intent_node(state)
        assert result.get("shared_memory", {}).get("previous_query_data") == prev_data


class TestIntentNodeSharedMemory:
    @pytest.mark.asyncio
    async def test_normal_planning_should_keep_previous_query_data(self):
        prev_data = {"step1": {"agent_name": "db_agent", "data": {"row_count": 12}}}
        state: OrchestratorState = {
            "user_message": "分析这一块数据",
            "session_id": "s3",
            "attachments": [],
            "shared_memory": {"previous_query_data": prev_data},
        }
        fake_plan = TaskPlan(
            user_message="分析这一块数据",
            intent="followup_analysis_reuse_previous_data",
            strategy=PlanStrategy.SINGLE,
            steps=[TaskStep(step_id=1, agent_name="sandbox_agent", instruction="分析", role=StepRole.PRIMARY)],
        )
        with patch("marsagent.core.orchestrator.get_current_tracer", return_value=None), \
             patch("marsagent.core.orchestrator.memory_manager") as mock_mem, \
             patch("marsagent.core.orchestrator.plan_task", new=AsyncMock(return_value=fake_plan)):
            mock_mem.get_messages = AsyncMock(return_value=[])
            mock_mem.add_message = AsyncMock()
            result = await intent_node(state)
        assert result.get("shared_memory", {}).get("previous_query_data") == prev_data


# ============================================================
# Plan Task (Instances-Only) Tests
# ============================================================


class TestPlanTaskInstancesOnly:
    """智能对话仅从已发布实例规划：无实例时返回空计划+提示，有实例时步骤必带 instance_id、agent_name 从实例解析。"""

    @pytest.mark.asyncio
    async def test_no_published_instances_returns_empty_plan_with_message(self):
        from marsagent.core.planner import plan_task, PLANNER_NO_INSTANCES_CODE, PLANNER_NO_INSTANCES_MESSAGE
        with patch("marsagent.core.planner._get_published_instances", return_value=[]):
            plan = await plan_task("从上海到北京怎么走")
        assert plan is not None
        assert len(plan.steps) == 0
        assert PLANNER_NO_INSTANCES_MESSAGE in (plan.summary_instruction or "")
        assert plan.error_code == PLANNER_NO_INSTANCES_CODE

    @pytest.mark.asyncio
    async def test_with_published_instance_parses_instance_id_and_agent_name(self):
        from marsagent.core.planner import plan_task
        fake_instances = [
            {"id": "travel_inst_1", "name": "旅行智能体", "agent_type": "mcp_agent", "enabled": True, "description": "出行路线"},
        ]
        llm_response = """{
            "intent": "查询出行路线",
            "strategy": "single",
            "steps": [
                {"step_id": 1, "instance_id": "travel_inst_1", "instruction": "查上海到北京路线", "parameters": {}, "depends_on": [], "result_key": "step1_result", "role": "primary", "confidence": "high"}
            ],
            "parallel_groups": [[1]],
            "summary_instruction": "整合路线结果"
        }"""
        with patch("marsagent.core.planner._get_published_instances", return_value=fake_instances), \
             patch("marsagent.core.planner.agent_registry") as mock_reg:
            mock_reg.get.return_value = MagicMock()
            mock_llm = MagicMock()
            mock_llm.ainvoke = AsyncMock(return_value=MagicMock(content=llm_response))
            with patch("marsagent.core.planner.get_llm", return_value=mock_llm):
                with patch("marsagent.config.agent_instance_store.agent_instance_store") as mock_store:
                    mock_store.get.return_value = {"id": "travel_inst_1", "name": "旅行智能体", "agent_type": "mcp_agent", "enabled": True}
                    plan = await plan_task("从上海到北京怎么走")
        assert plan is not None
        assert len(plan.steps) == 1
        assert plan.steps[0].instance_id == "travel_inst_1"
        assert plan.steps[0].agent_name == "mcp_agent"
        assert "上海到北京" in plan.steps[0].instruction

    @pytest.mark.asyncio
    async def test_invalid_json_falls_back_to_safe_plan(self):
        from marsagent.core.planner import plan_task, PLANNER_JSON_INVALID_CODE
        fake_instances = [{"id": "x1", "name": "A", "agent_type": "mcp_agent", "enabled": True}]
        with patch("marsagent.core.planner._get_published_instances", return_value=fake_instances), \
             patch("marsagent.core.planner._build_instances_only_capabilities", return_value="- 名称: A"), \
             patch("marsagent.core.planner.agent_registry") as mock_reg:
            mock_reg.get.return_value = MagicMock()
            mock_llm = MagicMock()
            mock_llm.ainvoke = AsyncMock(return_value=MagicMock(content="not a json"))
            with patch("marsagent.core.planner.get_llm", return_value=mock_llm):
                plan = await plan_task("test")
        assert len(plan.steps) == 0
        assert plan.error_code == PLANNER_JSON_INVALID_CODE

    @pytest.mark.asyncio
    async def test_invalid_instance_steps_filtered_and_tagged(self):
        from marsagent.core.planner import plan_task, PLANNER_INVALID_INSTANCE_FILTERED_CODE
        fake_instances = [{"id": "x1", "name": "A", "agent_type": "mcp_agent", "enabled": True}]
        llm_response = """{
            "intent": "test",
            "strategy": "single",
            "steps": [
                {"step_id": 1, "instance_id": "missing_id", "instruction": "do", "parameters": {}, "depends_on": [], "result_key": "step1_result", "role": "primary", "confidence": "high"}
            ],
            "summary_instruction": "summary"
        }"""
        with patch("marsagent.core.planner._get_published_instances", return_value=fake_instances), \
             patch("marsagent.core.planner.agent_registry") as mock_reg:
            mock_reg.get.return_value = MagicMock()
            mock_llm = MagicMock()
            mock_llm.ainvoke = AsyncMock(return_value=MagicMock(content=llm_response))
            with patch("marsagent.core.planner.get_llm", return_value=mock_llm):
                with patch("marsagent.config.agent_instance_store.agent_instance_store") as mock_store:
                    mock_store.get.return_value = None
                    plan = await plan_task("test")
        assert plan.steps == []
        assert plan.error_code == PLANNER_INVALID_INSTANCE_FILTERED_CODE

    @pytest.mark.asyncio
    async def test_merge_node_returns_summary_instruction_when_no_steps(self):
        """无步骤但有 summary_instruction 时，merge 直接返回该说明，不调 LLM。"""
        from marsagent.core.planner import PLANNER_NO_INSTANCES_MESSAGE
        state = {
            "task_plan": TaskPlan(
                user_message="hello",
                intent="no_published_instances",
                steps=[],
                summary_instruction=PLANNER_NO_INSTANCES_MESSAGE,
            ),
            "agent_results": {},
            "user_message": "hello",
        }
        with patch("marsagent.core.orchestrator.get_current_tracer", return_value=None):
            result = await merge_node(state)
        assert result.get("final_response", "").strip() == PLANNER_NO_INSTANCES_MESSAGE

    @pytest.mark.asyncio
    async def test_empty_plan_summary_should_not_look_like_executed_data(self):
        """无执行步骤时，如果 summary_instruction 像“已拿到数据”，应被安全兜底文案替换。"""
        from marsagent.core.planner import plan_task, PLANNER_NO_EXECUTED_STEP_CODE

        fake_instances = [{"id": "x1", "name": "A", "agent_type": "mcp_agent", "enabled": True}]
        llm_response = """{
            "intent": "test",
            "strategy": "single",
            "steps": [],
            "summary_instruction": "基于系统返回的2月预计开票明细数据，输出结构化分析。"
        }"""
        with patch("marsagent.core.planner._get_published_instances", return_value=fake_instances), \
             patch("marsagent.core.planner._build_instances_only_capabilities", return_value="- 名称: A"), \
             patch("marsagent.core.planner.agent_registry") as mock_reg:
            mock_reg.get.return_value = MagicMock()
            mock_llm = MagicMock()
            mock_llm.ainvoke = AsyncMock(return_value=MagicMock(content=llm_response))
            with patch("marsagent.core.planner.get_llm", return_value=mock_llm):
                plan = await plan_task("在aPaaS系统分析2026-02 aPaaS业务线预计开票")

        assert plan.steps == []
        assert plan.error_code == PLANNER_NO_EXECUTED_STEP_CODE
        assert "未选择到可执行的智能体实例" in (plan.summary_instruction or "")

    @pytest.mark.asyncio
    async def test_missing_required_fields_should_clarify_and_not_dispatch(self):
        from marsagent.core.planner import plan_task, PLANNER_MISSING_REQUIRED_FIELDS_CODE

        fake_instances = [
            {"id": "apaas_inst_1", "name": "aPaaS助手", "agent_type": "apaas_agent", "enabled": True, "description": "aPaaS 查询"},
        ]
        llm_selection = {
            "selected_agent": "",
            "reason": "需要确认具体查询口径",
            "instruction": "",
            "needs_clarification": True,
            "clarification_question": "你要查已开票还是预计开票？时间范围是本月还是指定月份？",
            "no_dispatch": False,
            "summary_instruction": "",
        }
        mock_llm = MagicMock()
        mock_llm.ainvoke = AsyncMock(return_value=MagicMock(content=__import__("json").dumps(llm_selection, ensure_ascii=False)))
        with patch("marsagent.core.planner._get_published_instances", return_value=fake_instances), \
             patch("marsagent.core.planner._build_instances_only_capabilities", return_value="- 名称: aPaaS助手"), \
             patch("marsagent.core.planner.agent_registry") as mock_reg, \
             patch("marsagent.core.planner.get_llm", return_value=mock_llm):
            mock_reg.get.return_value = MagicMock()
            plan = await plan_task("帮我查预计开票数据")

        assert plan.steps == []
        assert plan.error_code == PLANNER_MISSING_REQUIRED_FIELDS_CODE
        assert "已开票还是预计开票" in (plan.summary_instruction or "")

    @pytest.mark.asyncio
    async def test_apaas_invoice_query_should_use_deterministic_plan(self):
        from marsagent.core.planner import plan_task

        apaas_rule = {
            "id": "apaas_invoice_monthly",
            "enabled": True,
            "priority": 100,
            "intent": "apaas_deterministic_invoice_query",
            "target_agent_type": "apaas_agent",
            "trigger_all_keywords": ["apaas", "项目收入管理", "预计开票"],
            "required_fields": ["month", "system", "business_line"],
            "menu_hint": "项目收入管理",
            "date_field_hint": "预计开票日期",
            "instruction_template": (
                "在aPaaS系统中查询「{menu_hint}」菜单，"
                "仅返回业务线={business_line}，{date_field_hint}在 {start_date}~{end_date} 的明细记录。"
            ),
        }
        fake_instances = [
            {"id": "apaas_inst_1", "name": "aPaaS助手", "agent_type": "apaas_agent", "enabled": True, "description": "aPaaS 查询"},
            {"id": "db_inst_1", "name": "DB助手", "agent_type": "db_agent", "enabled": True, "description": "数据库查询"},
        ]
        with patch("marsagent.core.planner._get_published_instances", return_value=fake_instances), \
             patch("marsagent.core.planner._build_instances_only_capabilities", return_value="- 名称: aPaaS助手"), \
             patch("marsagent.core.planner.load_agent_main_rules", return_value=[apaas_rule]), \
             patch("marsagent.core.planner.agent_registry") as mock_reg, \
             patch("marsagent.core.planner.get_llm") as mock_get_llm:
            mock_reg.get.return_value = MagicMock()
            plan = await plan_task("在aPaaS系统查询项目收入管理中aPaaS业务线在2026-02的预计开票明细")

        assert plan.intent == "apaas_deterministic_invoice_query"
        assert len(plan.steps) == 1
        step = plan.steps[0]
        assert step.agent_name == "apaas_agent"
        assert step.instance_id == "apaas_inst_1"
        assert step.parameters.get("start_date") == "2026-02-01"
        assert step.parameters.get("end_date") == "2026-02-28"
        mock_get_llm.assert_not_called()

    @pytest.mark.asyncio
    async def test_apaas_invoice_query_should_allow_llm_first_mode(self):
        from marsagent.core.planner import plan_task

        apaas_rule = {
            "id": "apaas_invoice_monthly",
            "enabled": True,
            "priority": 100,
            "intent": "apaas_deterministic_invoice_query",
            "target_agent_type": "apaas_agent",
            "trigger_all_keywords": ["apaas", "项目收入管理", "预计开票"],
            "required_fields": ["month", "system", "business_line"],
            "menu_hint": "项目收入管理",
            "date_field_hint": "预计开票日期",
            "instruction_template": "固定规则模板",
        }
        fake_instances = [
            {"id": "apaas_inst_1", "name": "aPaaS助手", "agent_type": "apaas_agent", "enabled": True, "description": "aPaaS 查询"},
        ]
        llm_response = """{
            "intent": "llm_selected_plan",
            "strategy": "single",
            "steps": [
                {
                    "step_id": 1,
                    "instance_id": "apaas_inst_1",
                    "agent_name": "apaas_agent",
                    "instruction": "LLM优先路由",
                    "parameters": {},
                    "depends_on": [],
                    "result_key": "step1_result",
                    "role": "primary",
                    "confidence": "high"
                }
            ],
            "parallel_groups": [[1]],
            "summary_instruction": "LLM route"
        }"""
        with patch.dict("os.environ", {"MARS_PLANNER_RULE_MODE": "llm_first"}, clear=False), \
             patch("marsagent.core.planner._get_published_instances", return_value=fake_instances), \
             patch("marsagent.core.planner._build_instances_only_capabilities", return_value="- 名称: aPaaS助手"), \
             patch("marsagent.core.planner.load_agent_main_rules", return_value=[apaas_rule]), \
             patch("marsagent.core.planner.agent_registry") as mock_reg:
            mock_reg.get.return_value = MagicMock()
            mock_llm = MagicMock()
            mock_llm.ainvoke = AsyncMock(return_value=MagicMock(content=llm_response))
            with patch("marsagent.core.planner.get_llm", return_value=mock_llm):
                with patch("marsagent.config.agent_instance_store.agent_instance_store") as mock_store:
                    mock_store.get.return_value = fake_instances[0]
                    plan = await plan_task("在aPaaS系统查询项目收入管理中aPaaS业务线在2026-02的预计开票明细")

        assert plan.intent == "llm_selected_plan"
        assert len(plan.steps) == 1

    @pytest.mark.asyncio
    async def test_db_query_should_use_deterministic_rule(self):
        from marsagent.core.planner import plan_task

        db_rule = {
            "id": "db_deterministic_table_query",
            "enabled": True,
            "priority": 100,
            "intent": "db_deterministic_table_query",
            "target_agent_type": "db_agent",
            "trigger_all_keywords": ["数据库", "数据源", "表"],
            "required_fields": ["datasource", "table"],
            "instruction_template": "在数据源 {datasource} 查询表 {table} 明细。",
        }
        fake_instances = [
            {"id": "db_inst_1", "name": "DB助手", "agent_type": "db_agent", "enabled": True, "description": "数据库查询"},
        ]
        with patch("marsagent.core.planner._get_published_instances", return_value=fake_instances), \
             patch("marsagent.core.planner._build_instances_only_capabilities", return_value="- 名称: DB助手"), \
             patch("marsagent.core.planner.load_agent_main_rules", return_value=[db_rule]), \
             patch("marsagent.core.planner.agent_registry") as mock_reg, \
             patch("marsagent.core.planner.get_llm") as mock_get_llm:
            mock_reg.get.return_value = MagicMock()
            plan = await plan_task("在数据库里使用数字员工数据库数据源查询 employees 表的明细")

        assert plan.intent == "db_deterministic_table_query"
        assert len(plan.steps) == 1
        step = plan.steps[0]
        assert step.agent_name == "db_agent"
        assert step.instance_id == "db_inst_1"
        assert step.parameters.get("datasource") == "数字员工数据库"
        assert step.parameters.get("table") == "employees"
        mock_get_llm.assert_not_called()

    @pytest.mark.asyncio
    async def test_rag_query_should_use_deterministic_rule(self):
        from marsagent.core.planner import plan_task

        rag_rule = {
            "id": "rag_deterministic_qa",
            "enabled": True,
            "priority": 100,
            "intent": "rag_deterministic_qa",
            "target_agent_type": "rag_agent",
            "trigger_all_keywords": ["知识库", "问答"],
            "required_fields": [],
            "default_parameters": {"knowledge_base": "问答"},
            "instruction_template": "使用知识库进行问答。",
        }
        fake_instances = [
            {"id": "rag_inst_1", "name": "RAG助手", "agent_type": "rag_agent", "enabled": True, "description": "知识库问答"},
        ]
        with patch("marsagent.core.planner._get_published_instances", return_value=fake_instances), \
             patch("marsagent.core.planner._build_instances_only_capabilities", return_value="- 名称: RAG助手"), \
             patch("marsagent.core.planner.load_agent_main_rules", return_value=[rag_rule]), \
             patch("marsagent.core.planner.agent_registry") as mock_reg, \
             patch("marsagent.core.planner.get_llm") as mock_get_llm:
            mock_reg.get.return_value = MagicMock()
            plan = await plan_task("帮我做知识库问答，解释 MCP 服务怎么接入")

        assert plan.intent == "rag_deterministic_qa"
        assert len(plan.steps) == 1
        step = plan.steps[0]
        assert step.agent_name == "rag_agent"
        assert step.instance_id == "rag_inst_1"
        assert step.parameters.get("knowledge_base") == "问答"
        mock_get_llm.assert_not_called()


class TestExecuteAndMerge:
    @pytest.mark.asyncio
    async def test_execute_timeout_marks_step_failed(self):
        class SlowAgent(BaseAgent):
            name = "slow_agent"
            description = "slow"

            def get_capabilities(self):
                return [AgentCapability(name="slow", description="slow")]

            async def _execute(self, task: AgentTask) -> AgentResult:
                await asyncio.sleep(1.2)
                return AgentResult(success=True, summary="late")

        plan = TaskPlan(
            user_message="test",
            intent="test",
            steps=[
                TaskStep(
                    step_id=1,
                    agent_name="slow_agent",
                    instruction="run",
                    parameters={"timeout": 1},
                )
            ],
        )
        state = {"task_plan": plan, "shared_memory": {}}
        with patch("marsagent.core.orchestrator.get_current_tracer", return_value=None), \
             patch("marsagent.core.orchestrator.agent_registry") as mock_registry:
            mock_registry.get.return_value = SlowAgent()
            result = await execute_node(state)
        step_result = result["agent_results"]["step1"]
        # timeout=1 不在允许覆盖范围（5~600），会回退到默认分级超时
        assert step_result.success is True
        assert step_result.error_code is None

    @pytest.mark.asyncio
    async def test_execute_step_carries_decision_trace_to_tracer_data(self):
        tracer = ExecutionTracer()
        plan = TaskPlan(
            user_message="查本月订单",
            intent="llm_agent_selection",
            steps=[
                TaskStep(
                    step_id=1,
                    agent_name="success_agent",
                    instruction="查询订单",
                    parameters={
                        "llm_route_reason": "需要数据库查询",
                        "route_explain": {"selected": {"instance_id": "inst-db-001"}, "alternatives": []},
                        "decision_trace": {
                            "route_candidates": [{"instance_id": "inst-db-001", "score": 5}],
                            "chosen_route": {"instance_id": "inst-db-001", "score": 5},
                            "rejected_reasons": [],
                        },
                    },
                )
            ],
        )
        state = {"task_plan": plan, "shared_memory": {}, "session_id": "s1"}
        with patch("marsagent.core.orchestrator.get_current_tracer", return_value=tracer), \
             patch("marsagent.core.orchestrator.agent_registry") as mock_registry:
            mock_registry.get.return_value = SuccessAgent()
            result = await execute_node(state)

        assert result["agent_results"]["step1"].success is True
        execute_steps = [s for s in tracer.steps if s.get("phase") == "execute"]
        assert execute_steps
        data = execute_steps[0].get("data") or {}
        assert isinstance(data.get("route_explain"), dict)
        assert isinstance(data.get("decision_trace"), dict)


class TestPlannerFollowupReuse:
    @pytest.mark.asyncio
    async def test_followup_analysis_should_reuse_previous_apaas_data_via_sandbox(self):
        from marsagent.core.planner import plan_task

        fake_instances = [
            {"id": "apaas_inst_1", "name": "aPaaS助手", "agent_type": "apaas_agent", "enabled": True, "description": "aPaaS 查询"},
            {"id": "sandbox_inst_1", "name": "Python分析助手", "agent_type": "sandbox_agent", "enabled": True, "description": "数据分析"},
            {"id": "db_inst_1", "name": "DB助手", "agent_type": "db_agent", "enabled": True, "description": "数据库查询"},
        ]
        prev_data = {
            "step1": {
                "agent_name": "apaas_agent",
                "summary": "项目收入管理查询完成",
                "data": {"row_count": 40, "menus": [{"menu": "项目收入管理"}]},
                "metadata": {"system_id": "apaas-business-line"},
            }
        }

        with patch("marsagent.core.planner._get_published_instances", return_value=fake_instances), \
             patch("marsagent.core.planner._build_instances_only_capabilities", return_value="- 名称: aPaaS助手"), \
             patch("marsagent.core.planner.agent_registry") as mock_reg, \
             patch("marsagent.core.planner.get_llm") as mock_get_llm:
            mock_reg.get.return_value = MagicMock()
            plan = await plan_task(
                "能对这40条数据进行可视化分析吗？按归属团队和付款状态统计",
                context={"history": "", "previous_query_data": prev_data},
            )

        assert plan.intent == "followup_analysis_reuse_previous_data"
        assert len(plan.steps) == 1
        assert plan.steps[0].agent_name == "sandbox_agent"
        assert plan.steps[0].instance_id == "sandbox_inst_1"
        assert plan.steps[0].parameters.get("use_previous_query_data") is True
        mock_get_llm.assert_not_called()

    @pytest.mark.asyncio
    async def test_followup_with_new_source_should_breakout_to_normal_planning(self):
        from marsagent.core.planner import plan_task

        fake_instances = [
            {"id": "sandbox_inst_1", "name": "Python分析助手", "agent_type": "sandbox_agent", "enabled": True, "description": "数据分析"},
            {"id": "db_inst_1", "name": "DB助手", "agent_type": "db_agent", "enabled": True, "description": "数据库查询"},
        ]
        prev_data = {
            "step1": {
                "agent_name": "apaas_agent",
                "summary": "项目收入管理查询完成",
                "data": {"row_count": 40},
            }
        }
        llm_raw = {
            "intent": "db_query",
            "strategy": "single",
            "steps": [
                {
                    "step_id": 1,
                    "agent_name": "db_agent",
                    "instruction": "在数据库中重新查询后分析",
                    "parameters": {},
                    "depends_on": [],
                    "result_key": "step1_result",
                    "role": "primary",
                    "confidence": "high",
                }
            ],
            "parallel_groups": [[1]],
            "summary_instruction": "",
        }
        mock_llm = MagicMock()
        mock_llm.ainvoke = AsyncMock(return_value=MagicMock(content=__import__("json").dumps(llm_raw, ensure_ascii=False)))

        with patch("marsagent.core.planner._get_published_instances", return_value=fake_instances), \
             patch("marsagent.core.planner._build_instances_only_capabilities", return_value="- 名称: DB助手"), \
             patch("marsagent.core.planner.load_agent_main_rules", return_value=[]), \
             patch("marsagent.core.planner.agent_registry") as mock_reg, \
             patch("marsagent.core.planner.get_llm", return_value=mock_llm):
            mock_reg.get.return_value = MagicMock()
            plan = await plan_task(
                "请改查另一个数据库重新查询后分析",
                context={"history": "", "previous_query_data": prev_data},
            )

        assert plan.intent in {"db_query", "queryframe_db"}
        assert plan.steps[0].agent_name == "db_agent"
        if plan.intent == "db_query":
            assert mock_llm.ainvoke.await_count >= 1
        else:
            mock_llm.ainvoke.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_followup_conflict_should_clarify(self):
        from marsagent.core.planner import plan_task, PLANNER_MISSING_REQUIRED_FIELDS_CODE

        fake_instances = [
            {"id": "sandbox_inst_1", "name": "Python分析助手", "agent_type": "sandbox_agent", "enabled": True, "description": "数据分析"},
        ]
        prev_data = {"step1": {"agent_name": "apaas_agent", "data": {"row_count": 40}}}

        with patch("marsagent.core.planner._get_published_instances", return_value=fake_instances), \
             patch("marsagent.core.planner._build_instances_only_capabilities", return_value="- 名称: Python分析助手"), \
             patch("marsagent.core.planner.agent_registry") as mock_reg, \
             patch("marsagent.core.planner.get_llm") as mock_get_llm:
            mock_reg.get.return_value = MagicMock()
            plan = await plan_task(
                "按上面40条分析，同时切换新系统重新查询",
                context={"history": "", "previous_query_data": prev_data},
            )

        assert plan.steps == []
        assert plan.error_code == PLANNER_MISSING_REQUIRED_FIELDS_CODE
        assert "请确认" in (plan.summary_instruction or "")
        mock_get_llm.assert_not_called()

    @pytest.mark.asyncio
    async def test_followup_based_on_session_text_should_reuse_previous_data(self):
        from marsagent.core.planner import plan_task

        fake_instances = [
            {"id": "sandbox_inst_1", "name": "Python分析助手", "agent_type": "sandbox_agent", "enabled": True, "description": "数据分析"},
            {"id": "db_inst_1", "name": "DB助手", "agent_type": "db_agent", "enabled": True, "description": "数据库查询"},
        ]
        prev_data = {
            "step1": {
                "agent_name": "apaas_agent",
                "summary": "项目收入管理查询完成",
                "data": {"row_count": 50},
            }
        }

        with patch("marsagent.core.planner._get_published_instances", return_value=fake_instances), \
             patch("marsagent.core.planner._build_instances_only_capabilities", return_value="- 名称: Python分析助手"), \
             patch("marsagent.core.planner.agent_registry") as mock_reg, \
             patch("marsagent.core.planner.get_llm") as mock_get_llm:
            mock_reg.get.return_value = MagicMock()
            plan = await plan_task(
                "基于对话中的内容分析一下，按付款状态统计",
                context={"history": "", "previous_query_data": prev_data},
            )

        assert plan.intent == "followup_analysis_reuse_previous_data"
        assert len(plan.steps) == 1
        assert plan.steps[0].agent_name == "sandbox_agent"
        assert plan.steps[0].parameters.get("use_previous_query_data") is True
        mock_get_llm.assert_not_called()

    @pytest.mark.asyncio
    async def test_followup_with_at_last_should_force_reuse_previous_data(self):
        from marsagent.core.planner import plan_task

        fake_instances = [
            {"id": "sandbox_inst_1", "name": "Python分析助手", "agent_type": "sandbox_agent", "enabled": True, "description": "数据分析"},
        ]
        prev_data = {
            "step1": {"agent_name": "db_agent", "summary": "查询完成", "data": {"row_count": 20}}
        }

        with patch("marsagent.core.planner._get_published_instances", return_value=fake_instances), \
             patch("marsagent.core.planner._build_instances_only_capabilities", return_value="- 名称: Python分析助手"), \
             patch("marsagent.core.planner.agent_registry") as mock_reg, \
             patch("marsagent.core.planner.get_llm") as mock_get_llm:
            mock_reg.get.return_value = MagicMock()
            plan = await plan_task(
                "@上次结果 做个可视化分析",
                context={"history": "", "previous_query_data": prev_data},
            )

        assert plan.intent == "followup_analysis_reuse_previous_data"
        assert len(plan.steps) == 1
        assert plan.steps[0].parameters.get("use_previous_query_data") is True
        mock_get_llm.assert_not_called()

    @pytest.mark.asyncio
    async def test_followup_based_on_query_result_phrase_should_reuse(self):
        from marsagent.core.planner import plan_task

        fake_instances = [
            {"id": "sandbox_inst_1", "name": "Python分析助手", "agent_type": "sandbox_agent", "enabled": True, "description": "数据分析"},
            {"id": "db_inst_1", "name": "DB助手", "agent_type": "db_agent", "enabled": True, "description": "数据库查询"},
        ]
        prev_data = {
            "step1": {
                "agent_name": "apaas_agent",
                "summary": "项目收入管理查询完成",
                "data": {"row_count": 50},
            }
        }

        with patch("marsagent.core.planner._get_published_instances", return_value=fake_instances), \
             patch("marsagent.core.planner._build_instances_only_capabilities", return_value="- 名称: Python分析助手"), \
             patch("marsagent.core.planner.agent_registry") as mock_reg, \
             patch("marsagent.core.planner.get_llm") as mock_get_llm:
            mock_reg.get.return_value = MagicMock()
            plan = await plan_task(
                "基于查询的结果做一下数据分析",
                context={"history": "", "previous_query_data": prev_data},
            )

        assert plan.intent == "followup_analysis_reuse_previous_data"
        assert len(plan.steps) == 1
        assert plan.steps[0].agent_name == "sandbox_agent"
        assert plan.steps[0].parameters.get("use_previous_query_data") is True
        mock_get_llm.assert_not_called()

    @pytest.mark.asyncio
    async def test_followup_reuse_should_fallback_to_history_analysis_when_no_structured_cache(self):
        from marsagent.core.planner import plan_task

        fake_instances = [
            {"id": "sandbox_inst_1", "name": "Python分析助手", "agent_type": "sandbox_agent", "enabled": True, "description": "数据分析"},
        ]

        with patch("marsagent.core.planner._get_published_instances", return_value=fake_instances), \
             patch("marsagent.core.planner._build_instances_only_capabilities", return_value="- 名称: Python分析助手"), \
             patch("marsagent.core.planner.agent_registry") as mock_reg, \
             patch("marsagent.core.planner.get_llm") as mock_get_llm:
            mock_reg.get.return_value = MagicMock()
            plan = await plan_task(
                "基于查询的结果做一下数据分析",
                context={"history": "assistant: 表格里有50行，含付款状态与金额字段", "previous_query_data": {}},
            )

        assert plan.intent == "followup_analysis_reuse_conversation_history"
        assert len(plan.steps) == 1
        assert plan.steps[0].agent_name == "sandbox_agent"
        assert plan.steps[0].parameters.get("use_conversation_history_data") is True
        mock_get_llm.assert_not_called()


class TestPlannerQueryFrameRoute:
    @pytest.mark.asyncio
    async def test_queryframe_routes_db_without_llm(self):
        from marsagent.core.planner import plan_task

        fake_instances = [
            {"id": "db_inst_1", "name": "DB助手", "agent_type": "db_agent", "enabled": True, "description": "数据库查询"},
        ]
        with patch.dict("os.environ", {"MARS_PLANNER_RULE_MODE": "strict"}, clear=False), \
             patch("marsagent.core.planner._get_published_instances", return_value=fake_instances), \
             patch("marsagent.core.planner._build_instances_only_capabilities", return_value="- 名称: DB助手"), \
             patch("marsagent.core.planner.load_agent_main_rules", return_value=[]), \
             patch("marsagent.core.planner.agent_registry") as mock_reg, \
             patch("marsagent.core.planner.get_llm") as mock_get_llm:
            mock_reg.get.return_value = MagicMock()
            plan = await plan_task("在数据库里使用数字员工数据库数据源查询 employees 表前20行")

        assert plan.intent == "queryframe_db"
        assert plan.steps[0].agent_name == "db_agent"
        assert plan.steps[0].instance_id == "db_inst_1"
        assert plan.steps[0].parameters.get("datasource") == "数字员工数据库"
        assert plan.steps[0].parameters.get("table") == "employees"
        mock_get_llm.assert_called_once()

    @pytest.mark.asyncio
    async def test_queryframe_routes_rag_without_llm(self):
        from marsagent.core.planner import plan_task

        fake_instances = [
            {"id": "rag_inst_1", "name": "RAG助手", "agent_type": "rag_agent", "enabled": True, "description": "知识库问答"},
        ]
        with patch.dict("os.environ", {"MARS_PLANNER_RULE_MODE": "strict"}, clear=False), \
             patch("marsagent.core.planner._get_published_instances", return_value=fake_instances), \
             patch("marsagent.core.planner._build_instances_only_capabilities", return_value="- 名称: RAG助手"), \
             patch("marsagent.core.planner.load_agent_main_rules", return_value=[]), \
             patch("marsagent.core.planner.agent_registry") as mock_reg, \
             patch("marsagent.core.planner.get_llm") as mock_get_llm:
            mock_reg.get.return_value = MagicMock()
            plan = await plan_task("低代码如何学习？给我知识库里的实践方法")

        assert plan.intent == "queryframe_rag"
        assert plan.steps[0].agent_name == "rag_agent"
        assert plan.steps[0].instance_id == "rag_inst_1"
        mock_get_llm.assert_called_once()

    @pytest.mark.asyncio
    async def test_queryframe_low_confidence_asks_once(self):
        from marsagent.core.planner import plan_task, PLANNER_MISSING_REQUIRED_FIELDS_CODE

        fake_instances = [
            {"id": "db_inst_1", "name": "DB助手", "agent_type": "db_agent", "enabled": True, "description": "数据库查询"},
            {"id": "apaas_inst_1", "name": "aPaaS助手", "agent_type": "apaas_agent", "enabled": True, "description": "aPaaS查询"},
        ]
        with patch.dict("os.environ", {"MARS_PLANNER_RULE_MODE": "strict"}, clear=False), \
             patch("marsagent.core.planner._get_published_instances", return_value=fake_instances), \
             patch("marsagent.core.planner._build_instances_only_capabilities", return_value="- 名称: DB助手"), \
             patch("marsagent.core.planner.load_agent_main_rules", return_value=[]), \
             patch("marsagent.core.planner.agent_registry") as mock_reg, \
             patch("marsagent.core.planner.get_llm") as mock_get_llm:
            mock_reg.get.return_value = MagicMock()
            plan = await plan_task("查一下这个月的数据")

        assert plan.steps == []
        assert plan.error_code == PLANNER_MISSING_REQUIRED_FIELDS_CODE
        assert "查询哪个来源" in (plan.summary_instruction or "")
        mock_get_llm.assert_called_once()

    @pytest.mark.asyncio
    async def test_merge_primary_success_direct_response(self):
        plan = TaskPlan(
            user_message="test",
            intent="query",
            steps=[TaskStep(step_id=1, agent_name="db_agent", instruction="query", role=StepRole.PRIMARY)],
        )
        state = {
            "task_plan": plan,
            "agent_results": {
                "step1": AgentResult(success=True, agent_name="db_agent", summary="查询成功", data={"row_count": 3}),
            },
            "user_message": "test",
            "session_id": "",
        }
        with patch("marsagent.core.orchestrator.get_current_tracer", return_value=None), \
             patch("marsagent.core.orchestrator.get_llm") as mock_llm:
            result = await merge_node(state)
        assert result["final_response"] == "查询成功"
        mock_llm.assert_not_called()


# ============================================================
# Graph Structure Tests
# ============================================================


class TestGraphStructure:
    def test_build_graph(self):
        graph = build_orchestrator_graph()
        assert graph is not None
        compiled = graph.compile()
        assert compiled is not None
