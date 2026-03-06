"""Agent-Main 编排器：基于 LangGraph 的多 Agent 协同调度核心。"""

from __future__ import annotations

import asyncio
import json
import time
import traceback as _tb
from typing import Any, Callable
from uuid import uuid4

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph

from marsagent.config.llm_config import get_llm, llm_request_context
from marsagent.config.planner_settings_store import get_planner_settings
from marsagent.core.memory import memory_manager
from marsagent.core.planner import plan_task
from marsagent.core.registry import agent_registry
from marsagent.core.state import OrchestratorState
from marsagent.models.agent_models import AgentResult
from marsagent.models.task_models import AgentTask, Confidence, PlanStrategy, StepRole, TaskPlan, TaskStep, TaskStatus
from marsagent.utils.logger import get_logger
from marsagent.utils.telemetry import record_execution_timeline, record_orchestrator_run, record_trace_event
from marsagent.core.apaas_fallback import _build_apaas_todo_browser_fallback_plan
from marsagent.core.context_builder import build_structured_history
from marsagent.i18n.messages import ExecutionMessages, Labels
from marsagent.core.llm_gate import _llm_first_gate_response
from marsagent.core.orchestrator_helpers import (
    ERROR_AGENT_EXCEPTION,
    ERROR_AGENT_NOT_FOUND,
    ERROR_AGENT_TIMEOUT,
    ERROR_DEP_FAILED,
    ERROR_DEP_SKIPPED,
    ERROR_INSTANCE_NOT_FOUND,
    ROLE_LABELS,
    _build_gate_history_excerpt,
    _build_primary_direct_response,
    _collect_filtered_rows_from_previous_query_data,
    _inject_skill_context,
    _has_followup_reuse_signal,
    _is_retryable_error,
    _looks_like_direct_query_request,
    _looks_like_fabricated_empty_plan_summary,
    _normalize_tool_contract,
    _should_run_llm_first_gate,
    _step_source,
)
from marsagent.core.orchestrator_shortcuts import handle_capability_question, handle_instance_mode
from marsagent.core.vision_handler import _extract_image_attachments, _handle_image_with_vision


logger = get_logger(__name__)

_AGENT_TIMEOUT: dict[str, int] = {
    "db_agent": 60,
    "apaas_agent": 180,
    "browser_agent": 120,
    "sandbox_agent": 90,
    "rag_agent": 30,
    "report_agent": 120,
    "data_clean_agent": 90,
    "file_agent": 60,
    "mcp_agent": 60,
    "notification_agent": 30,
    "lowcode_builder_agent": 30,
    "image_gen_agent": 90,
    "video_gen_agent": 120,
}
_DEFAULT_TIMEOUT = 60


def _execution_policy() -> dict[str, Any]:
    cfg = get_planner_settings()
    return {
        "failure_mode": str(cfg.get("execution_failure_mode") or "notify_user").strip(),
        "retry_count": int(cfg.get("execution_retry_count") or 0),
        "global_timeout_sec": int(cfg.get("global_timeout_sec") or 120),
    }


def _dedupe_chart_blocks(charts: list[Any]) -> list[Any]:
    """按标题+数据签名去重，避免同构图表重复渲染。"""
    out: list[Any] = []
    seen: set[str] = set()
    for c in charts or []:
        if hasattr(c, "model_dump"):
            payload = c.model_dump()
        elif isinstance(c, dict):
            payload = c
        else:
            payload = {"value": str(c)}
        title = str(payload.get("title") or "")
        data_sig = json.dumps(payload.get("data", {}), ensure_ascii=False, sort_keys=True, default=str)
        key = f"{title}|{data_sig}"
        if key in seen:
            continue
        seen.add(key)
        out.append(payload if isinstance(c, dict) else c)
    return out


def _pick_alternate_instance(step: TaskStep) -> dict[str, Any] | None:
    if not step.instance_id:
        return None
    try:
        from marsagent.config.agent_instance_store import agent_instance_store
        items = agent_instance_store.list_instances("published", "", False)
    except Exception:
        return None
    for item in items:
        if (
            bool(item.get("enabled", True))
            and str(item.get("agent_type") or "").strip() == step.agent_name
            and str(item.get("id") or "").strip() != str(step.instance_id or "").strip()
        ):
            return item
    return None


async def _run_agent_with_llm_context(
    agent: Any,
    task: AgentTask,
    model_id: str | None = None,
    multimodal_required: bool | None = None,
) -> Any:
    with llm_request_context(model_id=model_id, multimodal_required=multimodal_required):
        return await agent.execute(task)


async def _safe_memory_add_message(session_id: str, role: str, content: str, **kwargs: Any) -> None:
    try:
        await memory_manager.add_message(session_id, role, content, **kwargs)
    except Exception as e:
        logger.warning(
            "memory_write_failed",
            op="add_message",
            session_id=session_id,
            role=role,
            error=str(e)[:200],
        )


async def _safe_memory_shared_put(session_id: str, key: str, value: Any, ttl: int = 1800) -> None:
    try:
        await memory_manager.shared.put(session_id, key, value, ttl=ttl)
    except Exception as e:
        logger.warning(
            "memory_write_failed",
            op="shared_put",
            session_id=session_id,
            key=key,
            error=str(e)[:200],
        )




from marsagent.core.execution_tracer import ExecutionTracer

_current_tracer: ExecutionTracer | None = None


def get_current_tracer() -> ExecutionTracer | None:
    return _current_tracer




























# ============================================================
# 节点函数
# ============================================================






async def intent_node(state: OrchestratorState) -> dict[str, Any]:
    """意图识别 & 多路协同规划节点。"""
    tracer = get_current_tracer()
    user_message = state["user_message"]
    session_id = state.get("session_id", "")
    inherited_shared_memory = dict(state.get("shared_memory", {}))

    if tracer:
        await tracer.add_step("intent", "理解用户意图", "正在分析您的请求...", "running")

    history = await memory_manager.get_messages(session_id, limit=16)
    structured_history = build_structured_history(history, max_turns=8)
    history_text = str(structured_history.get("history_text") or "")
    last_execution = structured_history.get("last_execution")

    if session_id:
        await _safe_memory_add_message(session_id, "user", user_message)

    # --- 图片检测：有图片附件时，检查是否有图像 MCP 服务可用（仅做路由判断，不在此执行 MCP）---
    # 架构：Agent-Main 只调度 Agent；此处仅为决定「走 VL 兜底」或「交给规划器选 mcp_agent」
    image_attachments = _extract_image_attachments(state)
    has_image_mcp = False

    if image_attachments:
        from marsagent.tools.mcp_client import mcp_client
        for svc in mcp_client.list_services():
            desc = (svc.description or "").lower() + (svc.name or "").lower()
            if any(kw in desc for kw in ["图像", "图片", "识图", "ocr", "image", "vision", "识别"]):
                has_image_mcp = True
                logger.info("image_mcp_detected", service=svc.name, service_id=svc.id)
                break

        if has_image_mcp:
            # 有图像 MCP → 走正常 Agent 路由，让 planner 选择 mcp_agent
            if tracer:
                await tracer.add_step("vision", "检测到图像 MCP 服务", "将通过 MCP 进行图片分析", "done")
            # 不拦截，继续走正常规划流程
        else:
            # 没有图像 MCP → 使用内置 VL 模型兜底
            if tracer:
                await tracer.add_step("vision", "识别图片内容", f"使用视觉模型分析 {len(image_attachments)} 张图片...", "running")

            vision_result = await _handle_image_with_vision(user_message, image_attachments)

            if vision_result:
                if tracer:
                    tracer.update_step(len(tracer.steps) - 1, status="done", detail=f"图片分析完成 ({len(image_attachments)} 张)")
                    tracer.update_step(0, status="done", detail="图片理解")

                if session_id:
                    await _safe_memory_add_message(session_id, "assistant", vision_result)
                return {
                    "intent": "图片理解",
                    "task_plan": TaskPlan(user_message=user_message, intent="图片理解"),
                    "current_step": 0,
                    "agent_results": {},
                    "shared_memory": {},
                    "final_response": vision_result,
                    "final_source": "none",
                    "error_code": None,
                    "charts": [],
                    "retry_count": 0,
                    "error": None,
                    "messages": [HumanMessage(content=user_message), AIMessage(content=vision_result)],
                }
            else:
                if tracer:
                    tracer.update_step(len(tracer.steps) - 1, status="warn", detail="视觉模型不可用，尝试其他方式")

    # --- 智能体实例模式：固定只跑该类型 ---
    fixed_agent_type = state.get("fixed_agent_type")
    instance_config = state.get("instance_config") or {}
    if fixed_agent_type and agent_registry.get(fixed_agent_type):
        if tracer:
            await tracer.add_step("planning", "使用智能体实例", f"固定使用 {fixed_agent_type} 执行", "done")
        # 注入实例的人设/系统提示词，供执行时 LLM 遵循
        instruction = user_message
        system_prompt = (instance_config.get("system_prompt") or "").strip()
        persona = (instance_config.get("persona") or "").strip()
        if system_prompt or persona:
            parts = []
            if system_prompt:
                parts.append(system_prompt)
            if persona:
                parts.append(f"人设与语气：{persona}")
            parts.append(f"用户请求：{user_message}")
            instruction = "\n\n".join(parts)
        one_step = TaskStep(
            step_id=1,
            agent_name=fixed_agent_type,
            instruction=instruction,
            parameters={"instance_config": instance_config},
            role=StepRole.PRIMARY,
        )
        plan = TaskPlan(
            user_message=user_message,
            intent=f"智能体实例（{fixed_agent_type}）",
            strategy=PlanStrategy.SINGLE,
            steps=[one_step],
            parallel_groups=[[1]],
        )
        return {
            "intent": plan.intent,
            "task_plan": plan,
            "current_step": 0,
            "agent_results": {},
            "shared_memory": {**inherited_shared_memory, "instance_config": instance_config},
            "error_code": plan.error_code,
            "charts": [],
            "retry_count": 0,
            "error": None,
            "messages": [HumanMessage(content=user_message)],
        }

    # --- 正常路径：多 Agent 协同规划 ---
    if tracer:
        sid = await tracer.add_step("planning", "制定协同计划", "正在规划多路执行方案...", "running")

    # 构建上一次查询数据的摘要，供 planner 知道有历史数据可复用
    shared_memory = inherited_shared_memory
    if isinstance(last_execution, dict) and last_execution:
        shared_memory["last_execution_summary"] = last_execution
    prev_data = shared_memory.get("previous_query_data", {})
    previous_data_hint = ""
    if prev_data:
        hints = []
        for key, val in prev_data.items():
            agent_name = val.get("agent_name", "unknown")
            data = val.get("data", {})
            row_count = data.get("row_count") if isinstance(data, dict) else None
            summary_text = val.get("summary", "")[:100]
            hint = f"  - {agent_name}: {summary_text}"
            if row_count is not None:
                hint += f" ({row_count} 行数据)"
            hints.append(hint)
        previous_data_hint = (
            "\n\n[上一次查询结果仍可用]\n"
            + "\n".join(hints)
            + "\n如果用户说「生成图表」「可视化」「做个分析」等，可以让 sandbox_agent 使用上次查询的数据（通过 context 传递），"
            "不需要重新查询数据库。在 instruction 中提到「使用上一次查询的数据」即可。"
        )

    plan = await plan_task(
        user_message,
        context={
            "history": history_text + previous_data_hint,
            "previous_query_data": prev_data,
            "last_execution": last_execution,
        },
        trace_id=str(state.get("trace_id") or ""),
    )

    # 更新 tracer
    if tracer:
        tracer.update_step(0, status="done", detail=plan.intent)

        if plan.steps:
            strategy_label = "多路并行探测" if plan.strategy == PlanStrategy.PARALLEL_EXPLORE else "单路执行"
            step_descs = []
            for s in plan.steps:
                role_label = ROLE_LABELS.get(s.role, s.role.value)
                step_descs.append(f"{s.step_id}. [{role_label}] {s.agent_name}: {s.instruction[:50]}")

            tracer.update_step(sid, status="done", detail=f"{strategy_label} · {len(plan.steps)} 个步骤", data={
                "strategy": plan.strategy.value,
                "steps": step_descs,
            })
        else:
            tracer.update_step(sid, status="done", detail="直接回复（无需调用智能体）")

    return {
        "intent": plan.intent,
        "task_plan": plan,
        "current_step": 0,
        "agent_results": {},
        "shared_memory": shared_memory,
        "error_code": plan.error_code,
        "charts": [],
        "retry_count": 0,
        "error": None,
        "messages": [HumanMessage(content=user_message)],
    }


async def execute_node(state: OrchestratorState) -> dict[str, Any]:
    """多 Agent 协同执行节点。

    核心逻辑：
    - parallel_explore 策略下，所有无依赖步骤并行执行
    - supplement/fallback 步骤失败时不报错，降级处理
    - 每个步骤的 role 信息传递给 tracer 供前端展示
    """
    tracer = get_current_tracer()
    plan = state.get("task_plan")
    if not plan or not plan.steps:
        return {"error": "没有可执行的任务计划"}

    agent_results: dict[str, AgentResult] = {}
    shared_memory: dict[str, Any] = dict(state.get("shared_memory", {}))
    step_states: dict[int, str] = dict(shared_memory.get("step_states", {}))
    all_charts = []
    exec_policy = _execution_policy()

    # 构建并行组
    parallel_groups = plan.parallel_groups
    if not parallel_groups:
        if plan.strategy == PlanStrategy.PARALLEL_EXPLORE:
            # 多路探测：所有无依赖步骤放同一组并行
            independent = [s.step_id for s in plan.steps if not s.depends_on]
            dependent = [s.step_id for s in plan.steps if s.depends_on]
            if independent:
                parallel_groups.append(independent)
            if dependent:
                parallel_groups.append(dependent)
        else:
            parallel_groups = [[s.step_id] for s in plan.steps]

    for group in parallel_groups:
        group_steps = [s for s in plan.steps if s.step_id in group]

        group_tasks = []
        for step in group_steps:
            dep_failed = False
            dep_skipped = False
            for dep_id in step.depends_on:
                dep_state = step_states.get(dep_id)
                if dep_state in {TaskStatus.FAILED.value, TaskStatus.CANCELLED.value}:
                    dep_failed = True
                elif dep_state == TaskStatus.SKIPPED.value:
                    dep_skipped = True

            if dep_failed or dep_skipped:
                error_code = ERROR_DEP_FAILED if dep_failed else ERROR_DEP_SKIPPED
                reason = "依赖步骤失败" if dep_failed else "依赖步骤被跳过"
                result_key = f"step{step.step_id}"
                agent_results[result_key] = AgentResult(
                    agent_name=step.agent_name,
                    success=False,
                    error=reason,
                    error_code=error_code,
                    retryable=False,
                    source=_step_source(step),
                )
                step.status = TaskStatus.SKIPPED
                step_states[step.step_id] = TaskStatus.SKIPPED.value
                if tracer:
                    await tracer.add_step(
                        "execute",
                        f"跳过 {step.agent_name}",
                        reason,
                        "warn",
                        step.agent_name,
                        data={"role": step.role.value, "status": TaskStatus.SKIPPED.value, "error_code": error_code},
                    )
                continue

            # 若步骤指定了用户智能体实例，则用该实例的类型与配置执行
            agent = None
            instance_config: dict[str, Any] = {}
            display_name = step.agent_name  # 默认用类型名，若用实例则改为实例名称
            if getattr(step, "instance_id", None):
                try:
                    from marsagent.config.agent_instance_store import agent_instance_store
                    rec = agent_instance_store.get(step.instance_id)
                    if not rec or not rec.get("enabled", True):
                        agent_results[f"step{step.step_id}"] = AgentResult(
                            agent_name=step.agent_name, success=False,
                            error="智能体实例不存在或已停用",
                            error_code=ERROR_INSTANCE_NOT_FOUND,
                            retryable=False,
                            source=_step_source(step),
                        )
                        step.status = TaskStatus.SKIPPED
                        step_states[step.step_id] = TaskStatus.SKIPPED.value
                        if tracer:
                            await tracer.add_step(
                                "execute",
                                f"❌ 实例 {step.instance_id}",
                                "实例不存在或已停用",
                                "error",
                                step.agent_name,
                                data={"role": step.role.value, "status": TaskStatus.SKIPPED.value, "error_code": ERROR_INSTANCE_NOT_FOUND},
                            )
                        continue
                    agent = agent_registry.get(rec.get("agent_type", ""))
                    instance_config = rec.get("config") or {}
                    display_name = rec.get("name", step.agent_name)
                except Exception as e:
                    logger.warning("execute_instance_load_failed", instance_id=step.instance_id, error=str(e))
                    agent = None
            if not agent:
                agent = agent_registry.get(step.agent_name)
            if not agent:
                agent_results[f"step{step.step_id}"] = AgentResult(
                    agent_name=step.agent_name,
                    success=False,
                    error=f"智能体 {step.agent_name} 未注册",
                    error_code=ERROR_AGENT_NOT_FOUND,
                    retryable=False,
                    source=_step_source(step),
                )
                step.status = TaskStatus.SKIPPED
                step_states[step.step_id] = TaskStatus.SKIPPED.value
                if tracer:
                    await tracer.add_step(
                        "execute",
                        f"❌ {step.agent_name}",
                        "智能体未注册",
                        "error",
                        step.agent_name,
                        data={"role": step.role.value, "status": TaskStatus.SKIPPED.value, "error_code": ERROR_AGENT_NOT_FOUND},
                    )
                continue

            context = {}
            for dep_id in step.depends_on:
                dep_key = f"step{dep_id}_result"
                if dep_key in shared_memory:
                    context[dep_key] = shared_memory[dep_key]

            # 注入上一次查询的数据到 context（跨请求数据复用）
            prev_data = shared_memory.get("previous_query_data")
            prev_rows: list[dict[str, Any]] = []
            if prev_data and isinstance(prev_data, dict):
                context["previous_query_data"] = prev_data
                prev_rows = _collect_filtered_rows_from_previous_query_data(prev_data)
            user_identity = shared_memory.get("user_identity")
            if isinstance(user_identity, dict) and user_identity:
                context["user_identity"] = dict(user_identity)
                context["mars_user_id"] = str(user_identity.get("mars_user_id") or user_identity.get("user_id") or "")
                context["mars_user_login"] = str(user_identity.get("mars_user_login") or user_identity.get("username") or "")
            if prev_rows:
                # 给 sandbox 一份可直接分析的数据行，避免模型误用 total/fetched 等元信息
                context["previous_query_rows"] = prev_rows[:2000]
            last_exec = shared_memory.get("last_execution_summary")
            if isinstance(last_exec, dict) and last_exec:
                context["last_execution"] = last_exec

            instruction = step.instruction
            if instance_config:
                system_prompt = (instance_config.get("system_prompt") or "").strip()
                persona = (instance_config.get("persona") or "").strip()
                if system_prompt or persona:
                    parts = []
                    if system_prompt:
                        parts.append(system_prompt)
                    if persona:
                        parts.append(f"人设与语气：{persona}")
                    parts.append(step.instruction)
                    instruction = "\n\n".join(parts)
                instruction, selected_skills = _inject_skill_context(
                    instruction,
                    instance_config,
                    session_id=str(state.get("session_id") or ""),
                )
            else:
                selected_skills = []
            params = dict(step.parameters)
            # 透传原始用户问题，避免规划指令扩写后影响下游意图判断（如表目录查询）。
            params["_user_message"] = state.get("user_message", "")
            params["_session_id"] = state.get("session_id", "")
            params["_trace_id"] = state.get("trace_id", "")
            params["_hop_count"] = int(params.get("_hop_count") or 0)
            llm_model_id = str(params.get("llm_model_id") or params.get("model_id") or "").strip()
            llm_multimodal_required = bool(params.get("llm_multimodal_enabled") or params.get("multimodal_enabled"))
            if instance_config:
                params["instance_config"] = instance_config
                llm_model_id = llm_model_id or str(instance_config.get("llm_model_id") or "").strip()
                if "llm_multimodal_enabled" in instance_config:
                    llm_multimodal_required = bool(instance_config.get("llm_multimodal_enabled"))
            if selected_skills:
                params["_selected_skills"] = selected_skills
            params["_llm_model_id"] = llm_model_id
            params["_llm_multimodal_required"] = llm_multimodal_required

            step_timeout = params.get("timeout")
            if isinstance(step_timeout, (int, float)) and 5 <= float(step_timeout) <= 600:
                timeout_s = int(step_timeout)
            else:
                timeout_s = _AGENT_TIMEOUT.get(agent.name, _DEFAULT_TIMEOUT)
            timeout_s = min(timeout_s, int(exec_policy.get("global_timeout_sec") or 120))

            task = AgentTask(
                task_type=agent.name,
                instruction=instruction,
                parameters=params,
                context=context,
                trace_id=str(state.get("trace_id") or ""),
                timeout=timeout_s,
            )
            group_tasks.append((step, agent, task, display_name))
            step.status = TaskStatus.RUNNING
            step_states[step.step_id] = TaskStatus.RUNNING.value

        if not group_tasks:
            continue

        # 为每个任务记录 tracer 步骤（含角色标签）
        step_ids = {}
        for step, agent, task, display_name in group_tasks:
            if tracer:
                role_label = ROLE_LABELS.get(step.role, "")
                title = f"调用 {display_name}"
                if role_label:
                    title = f"[{role_label}] {display_name}"
                sid = await tracer.add_step(
                    "execute", title, step.instruction[:80], "running", agent.name,
                    data={"role": step.role.value, "confidence": step.confidence.value},
                )
                step_ids[step.step_id] = sid

        # 并行执行
        coroutines = [
            asyncio.wait_for(
                _run_agent_with_llm_context(
                    agent,
                    task,
                    model_id=str(task.parameters.get("_llm_model_id") or "").strip() or None,
                    multimodal_required=bool(task.parameters.get("_llm_multimodal_required")),
                ),
                timeout=max(1, int(task.timeout)),
            )
            for _, agent, task, _ in group_tasks
        ]
        results = await asyncio.gather(*coroutines, return_exceptions=True)

        async def _exec_once(_agent: Any, _task: AgentTask) -> Any:
            try:
                return await asyncio.wait_for(
                    _run_agent_with_llm_context(
                        _agent,
                        _task,
                        model_id=str(_task.parameters.get("_llm_model_id") or "").strip() or None,
                        multimodal_required=bool(_task.parameters.get("_llm_multimodal_required")),
                    ),
                    timeout=max(1, int(_task.timeout)),
                )
            except Exception as e:
                return e

        for (step, agent, task, _), result in zip(group_tasks, results):
            sid = step_ids.get(step.step_id)
            recovery_note = ""

            need_recover = isinstance(result, Exception) or (
                isinstance(result, AgentResult) and not result.success
            )
            if need_recover and step.role == StepRole.PRIMARY:
                failure_mode = str(exec_policy.get("failure_mode") or "notify_user")
                retry_count = int(exec_policy.get("retry_count") or 0)

                if failure_mode == "degrade_other_instance":
                    alt = _pick_alternate_instance(step)
                    if alt:
                        alt_agent = agent_registry.get(str(alt.get("agent_type") or ""))
                        if alt_agent:
                            alt_cfg = alt.get("config") or {}
                            alt_params = dict(task.parameters)
                            alt_params["instance_config"] = alt_cfg
                            if not str(alt_params.get("_llm_model_id") or "").strip():
                                alt_params["_llm_model_id"] = str(alt_cfg.get("llm_model_id") or "").strip()
                            if "llm_multimodal_enabled" in alt_cfg:
                                alt_params["_llm_multimodal_required"] = bool(alt_cfg.get("llm_multimodal_enabled"))
                            alt_task = AgentTask(
                                task_type=alt_agent.name,
                                instruction=task.instruction,
                                parameters=alt_params,
                                context=task.context,
                                trace_id=str(state.get("trace_id") or ""),
                                timeout=task.timeout,
                            )
                            alt_result = await _exec_once(alt_agent, alt_task)
                            if isinstance(alt_result, AgentResult) and alt_result.success:
                                result = alt_result
                                step.instance_id = str(alt.get("id") or step.instance_id or "")
                                recovery_note = f"自动降级到实例 {alt.get('name') or step.instance_id}"

                if (
                    (isinstance(result, Exception) or (isinstance(result, AgentResult) and not result.success))
                    and retry_count > 0
                    and failure_mode in {"auto_retry", "degrade_other_instance"}
                ):
                    for _ in range(retry_count):
                        retried = await _exec_once(agent, task)
                        if isinstance(retried, AgentResult) and retried.success:
                            result = retried
                            recovery_note = "失败后自动重试成功"
                            break

            if isinstance(result, asyncio.TimeoutError):
                err_text = f"步骤超时（>{task.timeout}s）"
                timeout_result = AgentResult(
                    agent_name=agent.name,
                    success=False,
                    error=err_text,
                    error_code=ERROR_AGENT_TIMEOUT,
                    retryable=True,
                    source=_step_source(step),
                )
                agent_results[f"step{step.step_id}"] = _normalize_tool_contract(timeout_result)
                step.status = TaskStatus.FAILED
                step_states[step.step_id] = TaskStatus.FAILED.value
                if tracer and sid is not None:
                    fail_status = "warn" if step.role == StepRole.SUPPLEMENT else "error"
                    tracer.update_step(
                        sid,
                        status=fail_status,
                        detail=f"{'⚠️' if step.role == StepRole.SUPPLEMENT else '❌'} {err_text}",
                        data={"role": step.role.value, "status": TaskStatus.FAILED.value, "error_code": ERROR_AGENT_TIMEOUT},
                    )
            elif isinstance(result, Exception):
                ex_result = AgentResult(
                    agent_name=agent.name,
                    success=False,
                    error=str(result),
                    error_code=ERROR_AGENT_EXCEPTION,
                    retryable=_is_retryable_error(str(result), ERROR_AGENT_EXCEPTION),
                    source=_step_source(step),
                )
                agent_results[f"step{step.step_id}"] = _normalize_tool_contract(ex_result)
                step.status = TaskStatus.FAILED
                step_states[step.step_id] = TaskStatus.FAILED.value
                if tracer and sid is not None:
                    # supplement 失败显示为 warn，不是 error
                    fail_status = "warn" if step.role == StepRole.SUPPLEMENT else "error"
                    tracer.update_step(
                        sid,
                        status=fail_status,
                        detail=f"{'⚠️' if step.role == StepRole.SUPPLEMENT else '❌'} {str(result)[:100]}",
                        data={"role": step.role.value, "status": TaskStatus.FAILED.value, "error_code": ERROR_AGENT_EXCEPTION},
                    )
            else:
                result.source = _step_source(step)
                result = _normalize_tool_contract(result)
                if not result.success:
                    result.retryable = _is_retryable_error(result.error, result.error_code)
                agent_results[f"step{step.step_id}"] = result
                if result.success and result.data is not None:
                    shared_memory[step.result_key] = result.data
                if result.charts:
                    all_charts.extend(result.charts)
                step.status = TaskStatus.SUCCESS if result.success else TaskStatus.FAILED
                step_states[step.step_id] = step.status.value

                if tracer and sid is not None:
                    detail_parts = []
                    configured_skills = []
                    instance_cfg = task.parameters.get("instance_config") if isinstance(task.parameters, dict) else None
                    if isinstance(instance_cfg, dict):
                        for item in (instance_cfg.get("skills") or []):
                            if isinstance(item, dict):
                                n = str(item.get("name") or "").strip()
                                if n:
                                    configured_skills.append(n)
                            elif isinstance(item, str) and item.strip():
                                configured_skills.append(item.strip())
                    used_skills = []
                    meta = result.metadata or {}
                    for key in ("used_skills", "applied_skills"):
                        vals = meta.get(key)
                        if isinstance(vals, list):
                            used_skills.extend([str(v).strip() for v in vals if str(v).strip()])
                    if not used_skills:
                        used_skills = configured_skills
                    if not used_skills and isinstance(task.parameters.get("_selected_skills"), list):
                        used_skills = [str(x) for x in task.parameters.get("_selected_skills") if str(x).strip()]

                    exec_data: dict[str, Any] = {
                        "execution_time": result.execution_time,
                        "role": step.role.value,
                        "confidence": step.confidence.value,
                        "status": step.status.value,
                        "error_code": result.error_code,
                        "model_id": task.parameters.get("_llm_model_id") or "",
                        "multimodal": bool(task.parameters.get("_llm_multimodal_required")),
                    }
                    if task.parameters.get("llm_route_reason"):
                        exec_data["llm_route_reason"] = str(task.parameters.get("llm_route_reason"))
                    if isinstance(task.parameters.get("route_explain"), dict):
                        exec_data["route_explain"] = task.parameters.get("route_explain")
                    if isinstance(task.parameters.get("decision_trace"), dict):
                        exec_data["decision_trace"] = task.parameters.get("decision_trace")

                    if result.success:
                        detail_parts.append(f"✅ 成功 ({result.execution_time:.1f}s)")
                        if recovery_note:
                            detail_parts.append(recovery_note)
                    else:
                        # supplement 失败不标红
                        prefix = "⚠️" if step.role == StepRole.SUPPLEMENT else "❌"
                        detail_parts.append(f"{prefix} {result.error}")

                    if meta.get("sql"):
                        exec_data["sql"] = meta["sql"]
                        detail_parts.append(f"SQL: {meta['sql'][:60]}...")
                    if meta.get("datasource_id"):
                        exec_data["datasource"] = meta["datasource_id"]
                    if used_skills:
                        exec_data["used_skills"] = sorted(set(used_skills))
                    if isinstance(result.data, dict) and result.data.get("row_count") is not None:
                        detail_parts.append(f"{result.data['row_count']} 行")
                        exec_data["row_count"] = result.data["row_count"]
                    if result.charts:
                        detail_parts.append(f"{len(result.charts)} 图表")

                    status = "done" if result.success else ("warn" if step.role == StepRole.SUPPLEMENT else "error")
                    tracer.update_step(sid, status=status, detail=" · ".join(detail_parts), data=exec_data)

    return {
        "agent_results": agent_results,
        "shared_memory": {**shared_memory, "step_states": step_states},
        "charts": all_charts,
    }


async def merge_node(state: OrchestratorState) -> dict[str, Any]:
    """结果整合节点：按 role/confidence 权重综合多路结果。"""
    tracer = get_current_tracer()
    plan = state.get("task_plan")
    agent_results = state.get("agent_results", {})
    user_message = state.get("user_message", "")
    charts_payload = _dedupe_chart_blocks([
        c.model_dump() if hasattr(c, "model_dump") else c
        for c in (state.get("charts", []) or [])
    ])

    # 如果已有 final_response（如图片快速路径），直接返回
    existing_response = state.get("final_response", "")
    if existing_response:
        if tracer:
            await tracer.add_step("merge", "结果就绪", "直接输出", "done")
        return {
            "final_response": existing_response,
            "error_code": state.get("error_code"),
            "final_source": state.get("final_source", "none"),
            "messages": state.get("messages", []),
        }

    if tracer:
        await tracer.add_step("merge", "综合多路结果", "正在整合各智能体数据...", "running")

    # 无步骤但有说明时（如「请先创建并发布智能体」）直接返回说明
    if plan and not plan.steps and (plan.summary_instruction or "").strip():
        if tracer:
            tracer.update_step(len(tracer.steps) - 1, status="done", detail="无可用实例")
        final_text = plan.summary_instruction.strip()
        if _looks_like_fabricated_empty_plan_summary(final_text):
            final_text = "当前未执行查询，因为没有匹配到可执行的已发布智能体实例。请在「智能体中心」开启「供 Main 使用」后重试。"
        return {
            "final_response": final_text,
            "error_code": getattr(plan, "error_code", None),
            "final_source": "none",
            "messages": [AIMessage(content=final_text)],
        }

    # 无结果时直接 LLM 回复
    if not plan or not plan.steps or not agent_results:
        llm = get_llm()
        response = await llm.ainvoke([
            SystemMessage(content="你是 MarsAgent 智能助手。请友好地回复用户。"),
            HumanMessage(content=user_message),
        ])
        if tracer:
            tracer.update_step(len(tracer.steps) - 1, status="done", detail="直接回复")
        return {
            "final_response": response.content,
            "error_code": None,
            "final_source": "none",
            "messages": [AIMessage(content=response.content)],
        }

    # 构建带角色标注的结果摘要
    step_map = {s.step_id: s for s in plan.steps}
    result_sections = []

    for key, result in agent_results.items():
        # 解析 step_id
        step_id_str = key.replace("step", "")
        try:
            step_id = int(step_id_str)
        except ValueError:
            step_id = -1
        step = step_map.get(step_id)
        role = step.role.value if step else "primary"
        confidence = step.confidence.value if step else "high"

        role_label = {
            "primary": Labels.ROLE_PRIMARY,
            "supplement": Labels.ROLE_SUPPLEMENT_DATA,
            "fallback": Labels.ROLE_FALLBACK_CANDIDATE,
        }.get(role, role)

        if result.success:
            summary = result.summary or ExecutionMessages.EXECUTION_SUCCESS
            if result.data:
                data_str = json.dumps(result.data, ensure_ascii=False, default=str)
                if len(data_str) > 2000:
                    data_str = data_str[:2000] + "..."
                summary += f"\n数据: {data_str}"
            result_sections.append(f"[{result.agent_name}] (角色: {role_label}, 置信度: {confidence})\n{summary}")
        else:
            result_sections.append(f"[{result.agent_name}] (角色: {role_label}) 执行失败: {result.error}")

    results_text = "\n\n---\n\n".join(result_sections)

    # 判断 primary 是否成功
    primary_success = any(
        agent_results.get(f"step{s.step_id}", AgentResult(success=False)).success
        for s in plan.steps if s.role == StepRole.PRIMARY
    )
    supplement_success = any(
        agent_results.get(f"step{s.step_id}", AgentResult(success=False)).success
        for s in plan.steps if s.role == StepRole.SUPPLEMENT
    )

    # 主路径有成功结果时优先直接结构化输出，避免二次 LLM 放大不确定性
    direct = _build_primary_direct_response(plan, agent_results)
    if direct:
        direct_response, final_source = direct
        logger.info("merge_node_direct_output", final_source=final_source, steps=len(plan.steps))
        if tracer:
            tracer.update_step(len(tracer.steps) - 1, status="done", detail="主路径成功 · 结构化直出")
        session_id = state.get("session_id", "")
        if session_id:
            await _safe_memory_add_message(
                session_id,
                "assistant",
                direct_response,
                trace_id=state.get("trace_id"),
                final_source=final_source,
                error_code=None,
                replan_count=state.get("replan_count", 0),
                charts=charts_payload,
                execution_steps=tracer.to_list() if tracer else [],
                intent=state.get("intent", ""),
            )
            cache_data: dict[str, Any] = {}
            for key, result in agent_results.items():
                if result.success and result.data:
                    cache_data[key] = {
                        "agent_name": result.agent_name,
                        "summary": result.summary or "",
                        "data": result.data,
                        "metadata": result.metadata,
                    }
            if cache_data:
                await _safe_memory_shared_put(session_id, "last_query_result", cache_data, ttl=1800)
        return {
            "final_response": direct_response,
            "error_code": None,
            "final_source": final_source,
            "messages": [AIMessage(content=direct_response)],
        }

    # 构建整合指令
    if plan.strategy == PlanStrategy.PARALLEL_EXPLORE:
        merge_guidance = """
多路协同整合规则：
1. **主路径数据是核心**：主路径成功时以其数据为主体回复；**先给结论或关键数据**，再简短补充，抓住重点、少说废话。
2. **辅助数据是补充**：辅助路径有数据时作为补充参考（如"此外，本地数据库中也有..."），不必展开啰嗦。
3. **主路径失败时**：主路径失败但辅助路径成功时，用一两句说明"主数据源暂不可用，以下为本地数据供参考"即可。
4. **都失败时**：简短诚实告知，不编造数据。
5. 不要暴露技术细节（如角色、置信度），用自然、简洁的语言整合。
"""
    else:
        merge_guidance = "请综合以上结果，用简洁的语言直接回答用户问题：先给结论或关键数据，再简短补充；避免冗长铺垫和重复，抓住重点。"

    custom_instruction = plan.summary_instruction or ""

    # 判断是否所有 Agent 都失败了
    all_failed = not primary_success and not supplement_success

    if all_failed:
        # 所有 Agent 都失败时，使用严格的"不编造"prompt
        merge_prompt = f"""你是 MarsAgent 智能助手。用户的请求在执行时遇到了问题。

用户原始请求: {user_message}

各智能体执行结果:
{results_text}

{merge_guidance}

重要原则：
- 所有智能体执行均失败，**严禁编造任何数据或结果**
- 诚实、简短告知用户执行失败与原因（用户能理解即可，不暴露技术细节）
- 用一两句给出可行建议（如换个问法、检查配置等）；回复精简，少说废话
- 绝对不要假装成功并捏造数据

请直接输出回复内容。"""
    else:
        # 有成功结果时，展示真实数据
        primary_note = ""
        if primary_success:
            primary_note = "\n【必读】主路径已成功返回数据，你的回复**必须**基于上述成功结果（主路径、辅助路径）作答，明确给出路线/数据要点；不得声称「未能成功获取」或「各路径均未返回有效结果」。部分步骤失败时忽略失败项即可。\n"
        merge_prompt = f"""你是 MarsAgent 智能助手。请根据多个智能体的执行结果，为用户生成一份**精简、抓住重点**的回复。

用户原始请求: {user_message}

各智能体执行结果:
{results_text}
{primary_note}
{merge_guidance}
{f"特别要求: {custom_instruction}" if custom_instruction else ""}

重要原则：
- **先给结论或关键数据**，再视需要简短补充；避免冗长铺垫和重复。
- 只展示智能体**实际成功获取**到的数据，不要编造额外数据。
- 有任一步骤成功时，必须用成功步骤的数据直接回答用户，不要说「未能成功获取」或「暂未返回有效结果」。
- 有多少信息就展示多少；若某步骤失败，忽略即可，不必在回复中强调失败。
- 控制篇幅，少说废话，突出用户关心的要点。

请直接输出回复内容。"""

    llm = get_llm()
    logger.info("merge_node_llm_merge", successful_count=sum(1 for r in agent_results.values() if isinstance(r, AgentResult) and r.success))
    response = await llm.ainvoke([HumanMessage(content=merge_prompt)])
    final_response = response.content

    if tracer:
        merge_detail = []
        if primary_success:
            merge_detail.append("主路径数据就绪")
        if supplement_success:
            merge_detail.append("辅助数据已补充")
        if not primary_success and not supplement_success:
            merge_detail.append("所有路径均失败")
        tracer.update_step(len(tracer.steps) - 1, status="done", detail=" · ".join(merge_detail) + " · 回复已生成")

    final_error_code = None if not all_failed else "ALL_PATHS_FAILED"
    final_source = "supplement" if supplement_success else "none"
    session_id = state.get("session_id", "")
    if session_id:
        await _safe_memory_add_message(
            session_id,
            "assistant",
            final_response,
            trace_id=state.get("trace_id"),
            final_source=final_source,
            error_code=final_error_code,
            replan_count=state.get("replan_count", 0),
            charts=charts_payload,
            execution_steps=tracer.to_list() if tracer else [],
            intent=state.get("intent", ""),
        )

        # 将成功的 Agent 结果缓存到 session 记忆中，供下一次请求复用
        # 典型场景：用户先查询数据，再说"生成图表"，系统应能复用上次查询结果
        if primary_success or supplement_success:
            cache_data: dict[str, Any] = {}
            for key, result in agent_results.items():
                if result.success and result.data:
                    cache_data[key] = {
                        "agent_name": result.agent_name,
                        "summary": result.summary or "",
                        "data": result.data,
                        "metadata": result.metadata,
                    }
            if cache_data:
                await _safe_memory_shared_put(
                    session_id, "last_query_result", cache_data, ttl=1800,  # 30分钟过期
                )
                logger.info("orchestrator_cached_query_result", session_id=session_id, keys=list(cache_data.keys()))

    return {
        "final_response": final_response,
        "error_code": final_error_code,
        "final_source": final_source,
        "messages": [AIMessage(content=final_response)],
    }


async def quality_check_node(state: OrchestratorState) -> dict[str, Any]:
    """质量检查节点：检查执行结果是否满足要求，决定是否需要重规划。"""
    tracer = get_current_tracer()
    plan = state.get("task_plan")
    agent_results = state.get("agent_results", {})
    replan_count = state.get("replan_count", 0)
    max_replans = state.get("max_replans", 2)

    if not plan or not plan.steps:
        return {"replan_count": replan_count}

    # 检查主路径是否全部失败
    primary_steps = [s for s in plan.steps if s.role == StepRole.PRIMARY]
    primary_results = [
        agent_results.get(f"step{s.step_id}", AgentResult(success=False))
        for s in primary_steps
    ]
    all_primary_failed = all(not r.success for r in primary_results)
    retryable_failures = [r for r in primary_results if (not r.success and r.retryable)]

    # 特判：aPaaS 待办 API 未开放时，自动降级到 browser_agent，而不是直接结束。
    if all_primary_failed and replan_count < max_replans:
        browser_fallback_plan = _build_apaas_todo_browser_fallback_plan(
            user_message=state.get("user_message", ""),
            primary_results=primary_results,
        )
        if browser_fallback_plan is not None:
            if tracer:
                await tracer.add_step(
                    "quality_check",
                    "质量检查 — 自动降级",
                    "检测到 aPaaS 待办 API 不可用，改走浏览器抓取",
                    "warn",
                )
            logger.info(
                "orchestrator_browser_fallback_for_apaas_todo",
                replan_count=replan_count + 1,
            )
            return {
                "task_plan": browser_fallback_plan,
                "agent_results": {},
                "shared_memory": {},
                "charts": [],
                "replan_count": replan_count + 1,
                "force_execute": True,
                "final_response": "",
                "error_code": None,
                "final_source": "none",
                "messages": [],
            }

    should_replan_now = all_primary_failed and bool(retryable_failures) and replan_count < max_replans

    if should_replan_now:
        if tracer:
            await tracer.add_step(
                "quality_check", "质量检查 — 需要重规划",
                f"主路径全部失败，第 {replan_count + 1} 次重规划",
                "warn",
            )

        # 收集失败信息
        failure_info = []
        for s in primary_steps:
            result = agent_results.get(f"step{s.step_id}", AgentResult(success=False))
            failure_info.append(f"  - {s.agent_name}: {result.error or '未知错误'}")

        # 用 LLM 生成新的规划
        user_message = state.get("user_message", "")
        replan_context = (
            f"原始请求: {user_message}\n\n"
            f"上一次规划的主路径全部失败:\n" + "\n".join(failure_info) + "\n\n"
            f"请制定一个替代方案，避免使用同样的策略。"
        )

        new_plan = await plan_task(replan_context, trace_id=str(state.get("trace_id") or ""))

        logger.info(
            "orchestrator_replan",
            replan_count=replan_count + 1,
            new_steps=len(new_plan.steps),
        )

        return {
            "task_plan": new_plan,
            "agent_results": {},
            "shared_memory": {},
            "charts": [],
            "replan_count": replan_count + 1,
            "force_execute": True,
            "final_response": "",
            "error_code": None,
            "final_source": "none",
            "messages": [],
        }

    if tracer and plan.steps:
        success_count = sum(1 for r in agent_results.values() if isinstance(r, AgentResult) and r.success)
        total = len(agent_results)
        await tracer.add_step(
            "quality_check", "质量检查通过",
            f"{success_count}/{total} 步骤成功",
            "done",
        )

    return {"replan_count": replan_count, "force_execute": False}


def should_execute(state: OrchestratorState) -> str:
    plan = state.get("task_plan")
    if plan and plan.steps:
        return "execute"
    return "merge"


def should_replan(state: OrchestratorState) -> str:
    """判断质量检查后是否需要重新执行。架构：不满足则回到执行（带新规划），满足则结束。"""
    if state.get("force_execute"):
        return "execute"

    plan = state.get("task_plan")
    agent_results = state.get("agent_results", {})
    replan_count = state.get("replan_count", 0)
    max_replans = state.get("max_replans", 2)

    if not plan or not plan.steps:
        return "end"

    primary_steps = [s for s in plan.steps if s.role == StepRole.PRIMARY]
    primary_results = [
        agent_results.get(f"step{s.step_id}", AgentResult(success=False))
        for s in primary_steps
    ]
    all_primary_failed = all(not r.success for r in primary_results)
    retryable_failures = [r for r in primary_results if (not r.success and r.retryable)]

    if all_primary_failed and retryable_failures and replan_count < max_replans:
        return "execute"

    return "end"


# ============================================================
# 构建 LangGraph 状态图（符合架构：执行→结果整合→质量检查→输出/重规划）
# ============================================================

def build_orchestrator_graph() -> StateGraph:
    graph = StateGraph(OrchestratorState)
    graph.add_node("intent", intent_node)
    graph.add_node("execute", execute_node)
    graph.add_node("merge", merge_node)
    graph.add_node("quality_check", quality_check_node)
    graph.add_edge(START, "intent")
    graph.add_conditional_edges("intent", should_execute, {"execute": "execute", "merge": "merge"})
    graph.add_edge("execute", "merge")
    graph.add_edge("merge", "quality_check")
    graph.add_conditional_edges("quality_check", should_replan, {"execute": "execute", "end": END})
    return graph


_graph = build_orchestrator_graph()
orchestrator_app = _graph.compile()


async def run_orchestrator(
    user_message: str,
    session_id: str = "",
    trace_id: str = "",
    step_callback: Callable | None = None,
    attachments: list[str] | None = None,
    instance_agent_type: str | None = None,
    instance_config: dict[str, Any] | None = None,
    user_identity: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """运行多 Agent 协同编排器。

    Args:
        user_message: 用户输入消息。
        session_id: 会话 ID。
        step_callback: 可选的步骤回调函数（WebSocket 实时推送用）。
        attachments: 用户上传的附件 URL 列表（图片等）。
        instance_agent_type: 智能体实例模式下的固定类型（仅运行该类型）。
        instance_config: 实例配置（bound_datasources 等），供执行时过滤资源。
    """
    global _current_tracer
    trace_id = str(trace_id or "").strip() or uuid4().hex[:16]
    tracer = ExecutionTracer(callback=step_callback, trace_id=trace_id)
    _current_tracer = tracer
    record_trace_event(
        trace_id=trace_id,
        phase="orchestrator",
        step="run_orchestrator:start",
        status="running",
        session_id=session_id,
        message=user_message[:200],
    )

    def _normalize_charts(charts: list[Any] | None) -> list[dict]:
        """保证对外返回的 charts 可被 ChatResponse(charts: list[dict]) 序列化。"""
        out: list[dict] = []
        for c in charts or []:
            if c is None:
                continue
            if hasattr(c, "model_dump"):
                out.append(c.model_dump(mode="json"))
            elif isinstance(c, dict):
                out.append(c)
            else:
                # 最坏兜底：转为字典包一层，避免 Pydantic 校验失败
                out.append({"value": c})
        return out

    def _dump_agent_results(results: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for key, value in (results or {}).items():
            if isinstance(value, AgentResult):
                norm = _normalize_tool_contract(value)
                out[key] = norm.model_dump(mode="json")
            elif isinstance(value, dict):
                item = dict(value)
                item.setdefault("data", item.get("data"))
                item.setdefault("explanation", item.get("summary") or item.get("error") or "")
                citations = item.get("citations")
                if not isinstance(citations, list):
                    item["citations"] = []
                if not item.get("error_code") and item.get("success") is False:
                    item["error_code"] = ERROR_AGENT_EXCEPTION
                out[key] = item
            else:
                out[key] = {"data": value, "explanation": "", "citations": [], "error_code": None}
        return out

    cap_shortcut = await handle_capability_question(
        user_message=user_message,
        trace_id=trace_id,
        attachments=attachments or [],
        instance_agent_type=instance_agent_type,
        tracer=tracer,
        dump_agent_results=_dump_agent_results,
    )
    if cap_shortcut is not None:
        _current_tracer = None
        return cap_shortcut

    # 如果有附件，将附件信息追加到消息中供 LLM 感知
    enriched_message = user_message
    if attachments:
        attachment_lines = "\n".join(f"- [附件] {url}" for url in attachments)
        enriched_message = f"{user_message}\n\n用户上传了以下附件：\n{attachment_lines}"

    # 从 session 记忆中恢复上一次查询的数据（跨请求复用）
    previous_data: dict[str, Any] = {}
    if session_id:
        cached = await memory_manager.shared.get(session_id, "last_query_result")
        if cached and isinstance(cached, dict):
            previous_data = cached
            logger.info("orchestrator_restored_previous_data", session_id=session_id, keys=list(cached.keys()))

    initial_shared = {"user_attachments": attachments or []}
    if isinstance(user_identity, dict) and user_identity:
        initial_shared["user_identity"] = user_identity
    if previous_data:
        initial_shared["previous_query_data"] = previous_data

    # LLM 优先门控：先判断是否可直接反馈，仅在必要时进入 Agent 执行。
    followup_reuse = _has_followup_reuse_signal(user_message)
    if not instance_agent_type and (not followup_reuse) and _should_run_llm_first_gate(user_message, attachments or []):
        gate_step = await tracer.add_step("planning", "LLM 先行理解", "判断是否需要调用外部能力", status="running")
        gate_history: list[dict[str, Any]] = []
        if session_id:
            try:
                gate_history = await memory_manager.get_messages(session_id, limit=8)
            except Exception as e:
                logger.warning("llm_gate_history_load_failed", session_id=session_id, error=str(e))
        gate_structured = build_structured_history(gate_history, max_turns=6)
        gate = await _llm_first_gate_response(
            user_message,
            attachments or [],
            history_excerpt=_build_gate_history_excerpt(gate_history),
            context={"last_execution": gate_structured.get("last_execution")},
        )
        if gate and gate.get("need_agent") is False:
            response_text = str(gate.get("response") or "").strip()
            tracer.update_step(gate_step, status="done", detail=f"直答（{gate.get('reason') or '无需外部能力'}）")
            if session_id:
                await _safe_memory_add_message(
                    session_id,
                    "user",
                    user_message,
                    trace_id=trace_id,
                    attachments=attachments or [],
                    intent="LLM直答",
                )
                await _safe_memory_add_message(
                    session_id,
                    "assistant",
                    response_text,
                    trace_id=trace_id,
                    final_source="primary",
                    attachments=attachments or [],
                    intent="LLM直答",
                )
            _current_tracer = None
            return {
                "response": response_text,
                "trace_id": trace_id,
                "error_code": None,
                "replan_count": 0,
                "final_source": "primary",
                "charts": [],
                "attachments": attachments or [],
                "intent": "LLM直答",
                "execution_steps": tracer.to_list(),
                "agent_results": _dump_agent_results({
                    "step0": AgentResult(
                        success=True,
                        agent_name="llm_gate",
                        summary=response_text[:200],
                        data={"need_agent": False, "reason": gate.get("reason", "")},
                    )
                }),
            }
        tracer.update_step(gate_step, status="done", detail=f"进入智能体执行（{(gate or {}).get('reason', '需要外部能力')}）")

    instance_shortcut = await handle_instance_mode(
        user_message=user_message,
        session_id=session_id,
        trace_id=trace_id,
        attachments=attachments or [],
        instance_agent_type=instance_agent_type,
        instance_config=instance_config or {},
        previous_data=previous_data,
        tracer=tracer,
        normalize_charts=_normalize_charts,
        dump_agent_results=_dump_agent_results,
        safe_add_message=_safe_memory_add_message,
        safe_shared_put=_safe_memory_shared_put,
    )
    if instance_shortcut is not None:
        _current_tracer = None
        return instance_shortcut

    initial_state: OrchestratorState = {
        "user_message": enriched_message,
        "session_id": session_id,
        "trace_id": trace_id,
        "intent": "",
        "task_plan": None,
        "current_step": 0,
        "agent_results": {},
        "shared_memory": initial_shared,
        "final_response": "",
        "final_source": "none",
        "error_code": None,
        "charts": [],
        "attachments": attachments or [],
        "messages": [],
        "retry_count": 0,
        "replan_count": 0,
        "max_replans": 2,
        "error": None,
        "fixed_agent_type": instance_agent_type,
        "instance_config": instance_config or None,
    }

    logger.info("orchestrator_started", session_id=session_id, message=user_message[:100])
    orch_start = time.time()
    try:
        result = await orchestrator_app.ainvoke(initial_state)
    except Exception as e:
        _current_tracer = None
        logger.error(
            "orchestrator_unhandled_exception",
            session_id=session_id,
            trace_id=trace_id,
            error=str(e)[:500],
            traceback=_tb.format_exc()[-1000:],
        )
        record_trace_event(
            trace_id=trace_id,
            phase="orchestrator",
            step="run_orchestrator:end",
            status="error",
            session_id=session_id,
            error_code="ORCHESTRATOR_INTERNAL_ERROR",
            message=str(e)[:200],
        )
        record_execution_timeline(
            trace_id=trace_id,
            execution_steps=tracer.to_list(),
            session_id=session_id,
            intent="",
            error_code="ORCHESTRATOR_INTERNAL_ERROR",
        )
        return {
            "response": "系统处理异常，请稍后重试。如持续出现，请联系管理员。",
            "trace_id": trace_id,
            "error_code": "ORCHESTRATOR_INTERNAL_ERROR",
            "replan_count": 0,
            "final_source": "none",
            "charts": [],
            "attachments": attachments or [],
            "intent": "",
            "execution_steps": tracer.to_list(),
            "agent_results": {},
            "metadata": {"error": str(e)[:200], "trace_id": trace_id},
        }
    orch_elapsed = time.time() - orch_start
    _current_tracer = None

    record_orchestrator_run(
        duration_seconds=orch_elapsed,
        intent=result.get("intent", ""),
        step_count=len(tracer.steps),
    )

    logger.info(
        "orchestrator_completed",
        session_id=session_id,
        intent=result.get("intent", ""),
        steps=len(tracer.steps),
        elapsed=f"{orch_elapsed:.3f}s",
    )
    record_trace_event(
        trace_id=trace_id,
        phase="orchestrator",
        step="run_orchestrator:end",
        status="done" if not result.get("error_code") else "error",
        elapsed_ms=int(orch_elapsed * 1000),
        session_id=session_id,
        intent=str(result.get("intent") or ""),
        error_code=str(result.get("error_code") or ""),
        message="orchestrator completed",
    )
    record_execution_timeline(
        trace_id=trace_id,
        execution_steps=tracer.to_list(),
        session_id=session_id,
        intent=str(result.get("intent") or ""),
        error_code=result.get("error_code"),
    )

    return {
        "response": result.get("final_response", ""),
        "trace_id": trace_id,
        "error_code": result.get("error_code"),
        "replan_count": result.get("replan_count", 0),
        "final_source": result.get("final_source", "none"),
        "charts": [c.model_dump() if hasattr(c, "model_dump") else c for c in result.get("charts", [])],
        "attachments": result.get("attachments", []),
        "intent": result.get("intent", ""),
        "execution_steps": tracer.to_list(),
        "agent_results": _dump_agent_results(result.get("agent_results", {})),
    }
