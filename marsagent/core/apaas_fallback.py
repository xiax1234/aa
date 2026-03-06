"""aPaaS 待办降级策略。"""

from __future__ import annotations

from typing import Any

from marsagent.models.agent_models import AgentResult
from marsagent.models.task_models import Confidence, PlanStrategy, StepRole, TaskPlan, TaskStep

def _detect_todo_navigate_to(user_message: str) -> str:
    text = user_message or ""
    if "待阅" in text:
        return "我的待阅"
    if "已办" in text:
        return "我的已办"
    if "发起" in text:
        return "我发起的"
    if "流程待办管理" in text:
        return "流程待办管理"
    return "我的待办"

def _build_apaas_todo_browser_fallback_plan(
    *,
    user_message: str,
    primary_results: list[AgentResult],
) -> TaskPlan | None:
    """当 aPaaS 待办 API 不可用时，改走 browser_agent 抓取页面待办。"""
    target: AgentResult | None = None
    for r in primary_results:
        if r and (r.error_code == "APAAS_TODO_API_UNAVAILABLE"):
            target = r
            break
    if not target:
        return None

    system_id = str((target.metadata or {}).get("system_id") or "")
    navigate_to = _detect_todo_navigate_to(user_message)

    parameters: dict[str, Any] = {"navigate_to": navigate_to, "force_playwright": True}
    if system_id:
        parameters["apaas_system_id"] = system_id

    instruction = (
        "aPaaS 待办 API 不可用，改用浏览器方式执行。\n"
        f"用户原始请求：{user_message}\n"
        f"请登录系统后进入「{navigate_to}」并抓取前 50 条，按状态分组统计，"
        "输出结构化表格与简短结论。"
    )

    return TaskPlan(
        user_message=user_message,
        intent="browser_fallback_for_apaas_todo",
        strategy=PlanStrategy.SINGLE,
        steps=[
            TaskStep(
                step_id=1,
                agent_name="browser_agent",
                instruction=instruction,
                parameters=parameters,
                depends_on=[],
                result_key="step1_result",
                role=StepRole.PRIMARY,
                confidence=Confidence.HIGH,
            )
        ],
        parallel_groups=[[1]],
        summary_instruction="主路径失败后改走浏览器抓取待办数据。",
        error_code=None,
    )
