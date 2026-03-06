"""任务规划器：将用户请求拆解为多 Agent 协同执行的步骤。"""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, ValidationError

from marsagent.config.datasource_agent_mapping_store import (
    get_source_to_agent_mapping,
    get_source_guard,
)
from marsagent.config.llm_config import get_llm
from marsagent.config.planner_settings_store import get_planner_settings
from marsagent.core.agent_capabilities import build_agent_capability_cards
from marsagent.core.agent_main_rules import load_agent_main_rules
from marsagent.core.query_frame import build_query_frame
from marsagent.core.registry import agent_registry
from marsagent.models.task_models import Confidence, PlanStrategy, StepRole, TaskPlan, TaskStep
from marsagent.utils.helpers import generate_task_id
from marsagent.utils.logger import get_logger
from marsagent.utils.telemetry import record_planner_route, record_trace_event
from marsagent.core.planner_utils import (
    _available_sources_from_instances,
    _detect_apaas_business_line,
    _extract_structured_fields,
    _has_breakout_signal,
    _has_required_field,
    _is_analysis_only_request,
    _is_follow_up_analysis_request,
    _rule_match_score,
    _needs_conflict_clarification,
    _render_template,
    _has_session_reuse_signal,
)
from marsagent.core.semantic_guard import (
    SEMANTIC_GUARD_PARAM,
    extract_plan_terms as _extract_plan_terms,
    get_guard_prompt_snippet as _get_guard_prompt_snippet,
)
from marsagent.core.prompts.planner_prompts import (
    PLANNER_AGENT_SELECTION_PROMPT,
    PLANNER_INVALID_INSTANCE_FILTERED_CODE,
    PLANNER_JSON_INVALID_CODE,
    PLANNER_MISSING_REQUIRED_FIELDS_CODE,
    PLANNER_NO_EXECUTED_STEP_CODE,
    PLANNER_NO_EXECUTED_STEP_MESSAGE,
    PLANNER_NO_INSTANCES_CODE,
    PLANNER_NO_INSTANCES_MESSAGE,
    PLANNER_SCHEMA_INVALID_CODE,
    PLANNER_SYSTEM_PROMPT_INSTANCES_ONLY,
)


logger = get_logger(__name__)

# 仅当存在已发布实例时使用：可用智能体 = 已发布的用户智能体实例列表

# 无已发布实例时返回的说明


class PlannerStepRaw(BaseModel):
    step_id: int
    instance_id: str | None = None
    agent_name: str | None = None
    instruction: str
    parameters: dict[str, Any] = {}
    depends_on: list[int] = []
    result_key: str = ""
    role: str = "primary"
    confidence: str = "high"


class PlannerOutputRaw(BaseModel):
    intent: str = ""
    strategy: str = "single"
    steps: list[PlannerStepRaw] = []
    parallel_groups: list[list[int]] = []
    summary_instruction: str = ""


class PlannerSelectionRaw(BaseModel):
    selected_agent: str = ""
    reason: str = ""
    instruction: str = ""
    needs_clarification: bool = False
    clarification_question: str = ""
    no_dispatch: bool = False
    summary_instruction: str = ""
    is_followup: bool = False
    followup_action: str = ""


def _route_explain_snapshot(
    user_message: str,
    cards: list[dict[str, Any]],
    selected_id: str,
    selected_reason: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    text = (user_message or "").lower()
    scored: list[tuple[int, dict[str, Any]]] = []
    for c in cards:
        score = 0
        for token in (
            str(c.get("name") or ""),
            str(c.get("description") or ""),
            str(c.get("agent_type") or ""),
            " ".join([str(x) for x in (c.get("skills") or [])]),
            " ".join([str(x) for x in (c.get("typical_queries") or [])]),
            " ".join([str(x) for x in (c.get("available_menus") or [])]),
        ):
            t = token.lower()
            if not t:
                continue
            for kw in ("apaas", "开票", "预计开票", "数据库", "知识库", "mcp", "浏览器", "图", "视频", "低代码"):
                if kw in text and kw in t:
                    score += 2
            if any(x in text for x in t.split()[:3]):
                score += 1
        scored.append((score, c))
    scored.sort(key=lambda x: x[0], reverse=True)

    selected = next((x for _, x in scored if str(x.get("instance_id") or "") == selected_id), None)
    alternatives: list[dict[str, Any]] = []
    route_candidates: list[dict[str, Any]] = []
    rejected_reasons: list[dict[str, Any]] = []
    selected_score = 0
    reason_by_instance: dict[str, str] = {}
    for s, c in scored:
        cid = str(c.get("instance_id") or "")
        if cid:
            route_candidates.append(
                {
                    "instance_id": cid,
                    "name": str(c.get("name") or ""),
                    "agent_type": str(c.get("agent_type") or ""),
                    "score": s,
                }
            )
        if not cid or cid == selected_id:
            if cid == selected_id:
                selected_score = s
            continue
        reason = "相关性分数更低或能力覆盖不完整"
        agent_type = str(c.get("agent_type") or "")
        if agent_type == "apaas_agent" and not (c.get("available_menus") or []):
            reason = "未绑定可执行菜单"
        elif agent_type == "rag_agent" and not (c.get("bound_knowledge") or []):
            reason = "未绑定知识库"
        elif s <= 0:
            reason = "未匹配到有效意图线索"
        reason_by_instance[cid] = reason
        alternatives.append(
            {
                "instance_id": cid,
                "name": str(c.get("name") or ""),
                "agent_type": str(c.get("agent_type") or ""),
                "score": s,
                "not_selected_reason": reason,
            }
        )
        rejected_reasons.append({"instance_id": cid, "name": str(c.get("name") or ""), "reason": reason})
        if len(alternatives) >= 3:
            break

    route_explain = {
        "selected": {
            "instance_id": selected_id,
            "name": str((selected or {}).get("name") or ""),
            "agent_type": str((selected or {}).get("agent_type") or ""),
            "reason": selected_reason or "",
            "used_bindings": {
                "skills": (selected or {}).get("skills") or [],
                "available_menus": (selected or {}).get("available_menus") or [],
                "bound_knowledge": (selected or {}).get("bound_knowledge") or [],
            },
        },
        "alternatives": alternatives,
    }
    decision_trace = {
        "route_candidates": route_candidates[:8],
        "chosen_route": {
            "instance_id": selected_id,
            "name": str((selected or {}).get("name") or ""),
            "agent_type": str((selected or {}).get("agent_type") or ""),
            "score": selected_score,
            "reason": selected_reason or "",
        },
        "rejected_reasons": rejected_reasons[:8],
        "rejected_reason_map": reason_by_instance,
    }
    return route_explain, decision_trace


def _enrich_plan_with_semantic_guard(plan: TaskPlan) -> None:
    """为计划中每步注入口径守卫词条，供执行层做执行前后一致性校验。"""
    if not plan or not plan.steps:
        return
    for step in plan.steps:
        terms = _extract_plan_terms(step.instruction)
        if terms:
            step.parameters[SEMANTIC_GUARD_PARAM] = terms


def _log_planner_route(route: str, t0: float, trace_id: str = "", **extra: Any) -> None:
    elapsed = round(time.time() - t0, 3)
    payload = {"route": route, "elapsed": elapsed}
    payload.update(extra)
    logger.info("planner_route_selected", **payload)
    record_planner_route(route, elapsed)
    if trace_id:
        record_trace_event(
            trace_id=trace_id,
            phase="planner",
            step=f"route:{route}",
            status="done",
            elapsed_ms=int(elapsed * 1000),
            message=str(extra.get("reason") or ""),
            metadata=payload,
        )


def _fallback_plan(
    user_message: str,
    *,
    intent: str,
    summary_instruction: str,
    error_code: str,
) -> TaskPlan:
    return TaskPlan(
        user_message=user_message,
        intent=intent,
        steps=[],
        summary_instruction=summary_instruction,
        error_code=error_code,
    )


def _get_published_instances() -> list[dict[str, Any]]:
    """获取已发布智能体实例列表。"""
    try:
        from marsagent.config.agent_instance_store import agent_instance_store
        return agent_instance_store.list_instances("published", "", False)
    except Exception:
        return []


def _format_skills(skills: list[Any] | None) -> str:
    """将 skills 格式化为一行文案，供规划器参考。兼容 string 与 {name, description}。"""
    if not skills or not isinstance(skills, list):
        return ""
    parts = []
    for s in skills:
        if isinstance(s, str) and s.strip():
            parts.append(s.strip())
        elif isinstance(s, dict) and (s.get("name") or "").strip():
            name = (s.get("name") or "").strip()
            desc = (s.get("description") or "").strip()
            parts.append(f"{name}（{desc[:80]}）" if desc else name)
    return "；".join(parts[:15]) if parts else ""


def _build_instances_only_capabilities() -> str:
    """仅基于已发布实例构建「可用智能体」文案，含名称、instance_id、类型、描述、技能。"""
    items = _get_published_instances()
    if not items:
        return ""
    lines = []
    for inst in items[:25]:
        name = inst.get("name", "未命名")
        iid = inst.get("id", "")
        atype = inst.get("agent_type", "")
        desc = (inst.get("description") or "").strip() or "（无描述）"
        type_desc = ""
        agent = agent_registry.get(atype)
        if agent:
            type_desc = agent.description or atype
        config = inst.get("config") or {}
        skills_text = _format_skills(config.get("skills"))
        knowledge_list = [str(x).strip() for x in (config.get("bound_knowledge") or []) if str(x).strip()]
        resp = (inst.get("responsibility") or "").strip()[:150]
        persona = (config.get("persona") or "").strip()[:150]
        block = f"- 名称: {name}\n  instance_id: {iid}\n  类型: {atype}（{type_desc}）\n  描述: {desc[:120]}"
        if resp:
            block += f"\n  职责: {resp}"
        if persona:
            block += f"\n  人设: {persona}"
        if skills_text:
            block += f"\n  技能: {skills_text}"
        if knowledge_list:
            block += f"\n  绑定知识库: {', '.join(knowledge_list[:5])}"
        lines.append(block)
    return "\n\n".join(lines)


















def _build_rule_driven_plan(
    user_message: str,
    instances: list[dict[str, Any]],
    cards: list[dict[str, Any]] | None = None,
) -> TaskPlan | None:
    """从外置规则文件生成确定性计划。若传入 cards 则附带路由解释。"""
    text = (user_message or "").strip()
    if not text:
        return None
    planner_settings = get_planner_settings()
    rules = load_agent_main_rules()
    rules = sorted([r for r in rules if isinstance(r, dict)], key=lambda r: int(r.get("priority", 0)), reverse=True)
    for rule in rules:
        match_score = _rule_match_score(rule, text)
        if match_score <= 0:
            continue

        fields = _extract_structured_fields(text)
        required = [str(x).strip() for x in (rule.get("required_fields") or []) if str(x).strip()]
        missing: list[str] = []
        hints = rule.get("required_fields_hint") or {}
        for field in required:
            if not _has_required_field(field, text, fields):
                missing.append(str(hints.get(field) or field))
        if missing:
            msg = "为避免误派发，请先补充以下必填信息：\n- " + "\n- ".join(missing)
            return _fallback_plan(
                user_message,
                intent="clarification_required",
                summary_instruction=msg,
                error_code=PLANNER_MISSING_REQUIRED_FIELDS_CODE,
            )

        target_agent_type = str(rule.get("target_agent_type") or "").strip()
        target_instance_id = str(rule.get("target_instance_id") or "").strip()
        menu_hint = str(rule.get("menu_hint") or "")
        target = None
        if target_instance_id:
            target = next(
                (
                    inst
                    for inst in instances
                    if str(inst.get("id") or "").strip() == target_instance_id
                    and bool(inst.get("enabled", True))
                    and (
                        not target_agent_type
                        or str(inst.get("agent_type") or "").strip() == target_agent_type
                    )
                ),
                None,
            )
        if not target:
            target = _pick_instance_by_type(
                instances,
                target_agent_type,
                user_message=text,
                menu_hint=menu_hint,
                business_line=fields.get("business_line", ""),
            )
        if not target:
            continue

        start_date = fields.get("start_date", "")
        end_date = fields.get("end_date", "")
        month = fields.get("month", "")
        business_line = fields.get("business_line", "")
        datasource = fields.get("datasource", "")
        table = fields.get("table", "")
        collection = fields.get("collection", "")
        knowledge_base = fields.get("knowledge_base", "")
        system_name = fields.get("system", "")
        date_field_hint = str(rule.get("date_field_hint") or "")
        preferred_model_id = str(rule.get("preferred_model_id") or "").strip()
        multimodal_enabled = bool(rule.get("multimodal_enabled", False))
        template = str(rule.get("instruction_template") or "")
        instruction = _render_template(
            template,
            {
                "menu_hint": menu_hint,
                "date_field_hint": date_field_hint,
                "business_line": business_line,
                "start_date": start_date,
                "end_date": end_date,
                "month": month,
                "datasource": datasource,
                "table": table,
                "collection": collection,
                "knowledge_base": knowledge_base,
                "system": system_name,
                "user_message": text,
            },
        )
        params = dict(rule.get("default_parameters") or {})
        if "timeout" not in params and "timeout_sec" not in params:
            params["timeout"] = int(planner_settings.get("default_rule_timeout_sec", 60))
        if menu_hint:
            params["menu_hint"] = menu_hint
        if business_line:
            params["business_line"] = business_line
        if date_field_hint:
            params["date_field_hint"] = date_field_hint
        if start_date:
            params["start_date"] = start_date
        if end_date:
            params["end_date"] = end_date
        if month:
            params["month"] = month
        if datasource:
            params["datasource"] = datasource
        if table:
            params["table"] = table
        if collection:
            params["collection"] = collection
        if knowledge_base:
            params["knowledge_base"] = knowledge_base
        if system_name:
            params["system"] = system_name
        if preferred_model_id:
            params["llm_model_id"] = preferred_model_id
        if multimodal_enabled:
            params["llm_multimodal_enabled"] = True
        params["planner_rule_id"] = str(rule.get("id") or "")
        params["planner_rule_match_score"] = round(match_score, 4)
        params["selected_instance_name"] = str(target.get("name") or "")

        chosen_note = f"已选择智能体：{str(target.get('name') or target.get('id') or target_agent_type)}（规则：{str(rule.get('id') or '')}）"
        summary = str(rule.get("summary_instruction") or "").strip()
        summary_with_choice = f"{chosen_note}\n{summary}".strip()

        step_params: dict[str, Any] = dict(params)
        decision_trace: dict[str, Any] | None = None
        if cards:
            route_explain, decision_trace = _route_explain_snapshot(
                user_message=user_message,
                cards=cards,
                selected_id=str(target.get("id") or ""),
                selected_reason=chosen_note,
            )
            step_params["llm_route_reason"] = chosen_note
            step_params["route_explain"] = route_explain
            step_params["decision_trace"] = decision_trace

        return TaskPlan(
            plan_id=generate_task_id(),
            user_message=user_message,
            intent=str(rule.get("intent") or "deterministic_rule"),
            strategy=PlanStrategy.SINGLE,
            steps=[
                TaskStep(
                    step_id=1,
                    agent_name=target_agent_type,
                    instruction=instruction,
                    parameters=step_params,
                    depends_on=[],
                    result_key="step1_result",
                    role=StepRole.PRIMARY,
                    confidence=Confidence.HIGH,
                    instance_id=str(target.get("id") or ""),
                    decision_trace=decision_trace,
                )
            ],
            parallel_groups=[[1]],
            summary_instruction=summary_with_choice,
            error_code=None,
        )
    return None


def _planner_rule_mode() -> str:
    """规则编排模式。

    - shortcut（默认）：规则仅作快捷通道，其余走 LLM 选择
    - llm_first：完全跳过规则和 QueryFrame，直接走 LLM 选择
    """
    mode = str(os.environ.get("MARS_PLANNER_RULE_MODE", "shortcut") or "shortcut").strip().lower()
    if mode in {"shortcut", "llm_first"}:
        return mode
    return "shortcut"


def _strip_markdown_code_block(raw: str) -> str:
    text = (raw or "").strip()
    if text.startswith("```"):
        lines = text.split("\n")
        if len(lines) >= 3:
            return "\n".join(lines[1:-1]).strip()
    return text


async def _select_agent_with_llm(
    llm,
    user_message: str,
    cards: list[dict[str, Any]],
    *,
    context: dict[str, Any] | None = None,
) -> PlannerSelectionRaw | None:
    if not cards:
        return None
    system_msg = PLANNER_AGENT_SELECTION_PROMPT.format(
        agent_capability_cards=json.dumps(cards, ensure_ascii=False, indent=2)
    )
    guard_snippet = _get_guard_prompt_snippet()
    if guard_snippet:
        system_msg = system_msg.rstrip() + "\n\n" + guard_snippet
    messages = [SystemMessage(content=system_msg)]
    if context and context.get("history"):
        history_block = f"对话历史上下文:\n{context['history']}"
        last_exec = context.get("last_execution")
        if isinstance(last_exec, dict) and last_exec:
            history_block += (
                f"\n\n[上一轮执行摘要]\n"
                f"- 意图: {last_exec.get('intent', '未知')}\n"
                f"- 智能体: {last_exec.get('agent_name', '未知')}\n"
                f"- 成功: {last_exec.get('success', '未知')}\n"
            )
            schema = last_exec.get("data_schema") or {}
            if schema.get("columns"):
                history_block += f"- 返回字段: {', '.join(schema['columns'][:15])}\n"
            if schema.get("row_count") is not None:
                history_block += f"- 返回行数: {schema['row_count']}\n"
            if last_exec.get("sql"):
                history_block += f"- SQL: {str(last_exec['sql'])[:200]}\n"
            if last_exec.get("menu_name"):
                history_block += f"- aPaaS菜单: {last_exec['menu_name']}\n"
            if last_exec.get("error"):
                history_block += f"- 错误: {str(last_exec['error'])[:200]}\n"
        qf_hint = str(context.get("queryframe_hint") or "").strip()
        if qf_hint:
            history_block += f"\n[规则预判参考]\n{qf_hint}\n"
        messages.append(HumanMessage(content=history_block))
    messages.append(HumanMessage(content=user_message))
    try:
        response = await asyncio.wait_for(llm.ainvoke(messages), timeout=15.0)
    except asyncio.TimeoutError:
        logger.warning("planner_llm_selection_timeout", timeout=15)
        return None
    except Exception as e:
        logger.warning("planner_agent_selection_llm_failed", error=str(e))
        return None
    raw = _strip_markdown_code_block(str(response.content or ""))
    try:
        data = json.loads(raw)
    except Exception:
        logger.warning("planner_agent_selection_json_invalid", raw=raw[:200])
        return None
    try:
        return PlannerSelectionRaw.model_validate(data)
    except ValidationError as e:
        logger.warning("planner_agent_selection_schema_invalid", error=str(e))
        return None












def _pick_instance_by_type(
    instances: list[dict[str, Any]],
    agent_type: str,
    *,
    user_message: str = "",
    menu_hint: str = "",
    business_line: str = "",
) -> dict[str, Any] | None:
    candidates = [
        inst
        for inst in instances
        if str(inst.get("agent_type") or "").strip() == agent_type and bool(inst.get("enabled", True))
    ]
    if not candidates:
        return None
    if agent_type != "apaas_agent":
        # 非 aPaaS 类型：优先匹配职责描述和技能描述
        low = (user_message or "").lower()
        best = candidates[0]
        best_score = -10**9
        for inst in candidates:
            score = 0.0
            resp = str(inst.get("responsibility") or "").lower()
            name_desc = f"{inst.get('name') or ''} {inst.get('description') or ''}".lower()
            blob = f"{resp} {name_desc}"
            if low and any(tok and tok in blob for tok in low.split()[:12]):
                score += 2.0
            cfg = inst.get("config") or {}
            for s in (cfg.get("skills") or []):
                if isinstance(s, dict):
                    txt = f"{s.get('name') or ''} {s.get('description') or ''}".lower()
                else:
                    txt = str(s or "").lower()
                if txt and any(tok and tok in txt for tok in low.split()[:10]):
                    score += 1.0
            if score > best_score:
                best_score = score
                best = inst
        return best

    # aPaaS 实例优选：尽量选到绑定了目标菜单/业务线的实例，避免误落到工单系统。
    low = (user_message or "").lower()
    menu = (menu_hint or "").strip()
    bl = (business_line or "").strip()
    try:
        from marsagent.config.datasource_config import datasource_config
    except Exception:
        datasource_config = None

    best = candidates[0]
    best_score = -10**9
    for inst in candidates:
        score = 0.0
        cfg = inst.get("config") or {}
        iid_name = str(inst.get("name") or "")
        iid_desc = str(inst.get("description") or "")
        bound = [str(x or "").strip() for x in (cfg.get("bound_apaas") or []) if str(x or "").strip()]

        blob = f"{iid_name} {iid_desc}".lower()
        if bl and bl in f"{iid_name} {iid_desc}":
            score += 8.0
        if "业务线" in low and "业务线" in blob:
            score += 4.0
        if "规模化敏捷" in blob and menu and ("项目收入管理" in menu or "开票" in low):
            score -= 8.0

        if menu and datasource_config is not None and bound:
            for sid in bound:
                s = datasource_config.get_apaas_system(sid)
                if not s:
                    continue
                allowed = list(s.allowed_menus or [])
                names = [str(m.get("menuName") or "").strip() for m in allowed if isinstance(m, dict)]
                if any(menu == n for n in names):
                    score += 16.0
                elif any(menu in n or n in menu for n in names if n):
                    score += 8.0
        if bound and "business-line" in ",".join(bound) and "业务线" in low:
            score += 4.0

        # 同分时保持稳定顺序
        if score > best_score:
            best_score = score
            best = inst
    return best




def _build_queryframe_plan(
    user_message: str,
    instances: list[dict[str, Any]],
    context: dict[str, Any] | None = None,
    cards: list[dict[str, Any]] | None = None,
) -> TaskPlan | None:
    """轻量路由：高置信直达，低置信单次澄清。若传入 cards 则附带路由解释。"""
    text = (user_message or "").strip()
    low = text.lower()
    query_signals = (
        "查询", "查一下", "查下", "统计", "分析", "明细", "数据",
        "数据库", "sql", "表", "数据源", "apaas", "业务线", "知识库", "excel", "sheet", "打开", "单据", "详情",
        "低代码", "crm", "客户管理", "搭建系统",
    )
    # 仅在明显“数据查询/分析”意图时启用 QueryFrame，避免干扰通用问答与系统兜底测试。
    if not any(s in text or s in low for s in query_signals):
        return None

    frame = build_query_frame(
        user_message,
        context=context,
        available_sources=_available_sources_from_instances(instances),
    )
    if not frame.source or frame.source == "unknown":
        return None

    # 低置信只问一次关键问题，避免误派发
    if frame.needs_clarification:
        return _fallback_plan(
            user_message,
            intent="clarification_required",
            summary_instruction=frame.clarification_question or "请确认查询来源后继续。",
            error_code=PLANNER_MISSING_REQUIRED_FIELDS_CODE,
        )

    source_to_agent = get_source_to_agent_mapping()
    target_type = source_to_agent.get(frame.source, "")
    if not target_type:
        return None
    target = _pick_instance_by_type(
        instances,
        target_type,
        user_message=user_message,
        menu_hint=frame.menu_hint,
        business_line=_detect_apaas_business_line(user_message) or "",
    )
    if not target:
        return None

    # 仅当 queryframe 置信度足够高时启用直达；中低置信交给后续 LLM 规划
    if frame.confidence < 0.72:
        return None

    params: dict[str, Any] = {
        "query_frame_source": frame.source,
        "query_frame_confidence": frame.confidence,
    }
    if frame.datasource_hint:
        params["datasource"] = frame.datasource_hint
    if frame.table_hint:
        params["table"] = frame.table_hint
    if frame.menu_hint:
        params["menu_hint"] = frame.menu_hint

    # 强约束：避免执行时擅自换源（文案来自 datasource_agent_mapping 配置）
    source_guard = get_source_guard(frame.source)
    instruction = f"{user_message}\n{source_guard}".strip() if source_guard else user_message

    route_reason = f"来源路由: {frame.source}（confidence={frame.confidence}）"
    step_params: dict[str, Any] = dict(params)
    decision_trace: dict[str, Any] | None = None
    if cards:
        route_explain, decision_trace = _route_explain_snapshot(
            user_message=user_message,
            cards=cards,
            selected_id=str(target.get("id") or ""),
            selected_reason=route_reason,
        )
        step_params["llm_route_reason"] = route_reason
        step_params["route_explain"] = route_explain
        step_params["decision_trace"] = decision_trace

    return TaskPlan(
        plan_id=generate_task_id(),
        user_message=user_message,
        intent=f"queryframe_{frame.source}",
        strategy=PlanStrategy.SINGLE,
        steps=[
            TaskStep(
                step_id=1,
                agent_name=target_type,
                instruction=instruction,
                parameters=step_params,
                depends_on=[],
                result_key="step1_result",
                role=StepRole.PRIMARY,
                confidence=Confidence.HIGH if frame.confidence >= 0.85 else Confidence.MEDIUM,
                instance_id=str(target.get("id") or ""),
                decision_trace=decision_trace,
            )
        ],
        parallel_groups=[[1]],
        summary_instruction=route_reason,
        error_code=None,
    )


def _build_followup_reuse_plan(
    user_message: str,
    instances: list[dict[str, Any]],
    context: dict[str, Any] | None = None,
    cards: list[dict[str, Any]] | None = None,
) -> TaskPlan | None:
    """续问分析优先复用上次结果，避免误派发到 db_agent 重跑 SQL。若传入 cards 则附带路由解释。"""
    if _needs_conflict_clarification(user_message):
        return _fallback_plan(
            user_message,
            intent="clarification_required",
            summary_instruction=(
                "我识别到你既提到“基于上次结果继续分析”，又提到“切换到新系统/新数据源”。\n"
                "请确认本次要执行哪一种：\n"
                "1) 基于上一次结果直接分析（不重查）；\n"
                "2) 切换到新系统/数据源重新查询后再分析。"
            ),
            error_code=PLANNER_MISSING_REQUIRED_FIELDS_CODE,
        )

    # 明确要求查新源时，放弃“复用上次”快捷路径，交给常规规划。
    if _has_breakout_signal(user_message):
        return None

    explicit_reuse = _has_session_reuse_signal(user_message)
    if not _is_follow_up_analysis_request(user_message) and not explicit_reuse and not _is_analysis_only_request(user_message):
        return None
    prev = (context or {}).get("previous_query_data")
    # 若没有结构化缓存，但用户明确要“基于会话/查询结果分析”，优先改走 sandbox 基于会话文本分析，
    # 避免退化为“请选择 browser/excel/db”的生硬追问。
    if not isinstance(prev, dict) or not prev:
        if explicit_reuse or _is_analysis_only_request(user_message):
            history_text = str((context or {}).get("history") or "").strip()
            if history_text:
                target = _pick_instance_by_type(instances, "sandbox_agent")
                if target:
                    instruction = (
                        "请基于当前会话中的历史消息内容做数据分析与总结。"
                        "如果历史里包含表格/数据片段，请优先抽取关键字段后再做统计；"
                        "不要触发新的数据库/aPaaS/知识库查询。\n"
                        f"用户需求：{user_message}"
                    )
                    step_params: dict[str, Any] = {
                        "use_previous_query_data": True,
                        "use_conversation_history_data": True,
                    }
                    decision_trace_sandbox: dict[str, Any] | None = None
                    if cards:
                        route_reason_sandbox = "优先复用会话历史内容分析，不重查外部数据源。"
                        route_explain_s, decision_trace_sandbox = _route_explain_snapshot(
                            user_message=user_message,
                            cards=cards,
                            selected_id=str(target.get("id") or ""),
                            selected_reason=route_reason_sandbox,
                        )
                        step_params["llm_route_reason"] = route_reason_sandbox
                        step_params["route_explain"] = route_explain_s
                        step_params["decision_trace"] = decision_trace_sandbox
                    return TaskPlan(
                        plan_id=generate_task_id(),
                        user_message=user_message,
                        intent="followup_analysis_reuse_conversation_history",
                        strategy=PlanStrategy.SINGLE,
                        steps=[
                            TaskStep(
                                step_id=1,
                                agent_name="sandbox_agent",
                                instruction=instruction,
                                parameters=step_params,
                                depends_on=[],
                                result_key="step1_result",
                                role=StepRole.PRIMARY,
                                confidence=Confidence.MEDIUM,
                                instance_id=str(target.get("id") or ""),
                                decision_trace=decision_trace_sandbox,
                            )
                        ],
                        parallel_groups=[[1]],
                        summary_instruction="优先复用会话历史内容分析，不重查外部数据源。",
                        error_code=None,
                    )
        return None

    # 统计上一轮主要来源 agent
    counts: dict[str, int] = {}
    for _, item in prev.items():
        if not isinstance(item, dict):
            continue
        a = str(item.get("agent_name") or "").strip()
        if not a:
            continue
        counts[a] = counts.get(a, 0) + 1
    if not counts:
        return None
    prev_agent = sorted(counts.items(), key=lambda x: x[1], reverse=True)[0][0]

    # 上次来源是查询型智能体时，优先 sandbox 做二次分析，不重新查 DB。
    if prev_agent in {"apaas_agent", "browser_agent", "rag_agent", "file_agent", "db_agent"}:
        target = _pick_instance_by_type(instances, "sandbox_agent")
        target_type = "sandbox_agent"
        if not target:
            target = _pick_instance_by_type(instances, prev_agent)
            target_type = prev_agent
        if not target:
            return None

        if target_type == "sandbox_agent":
            instruction = (
                "请仅使用 context.previous_query_rows（优先）或 context.previous_query_data 中上一轮查询结果进行分析与可视化，"
                "不要重新查询数据库或任何外部系统。\n"
                f"用户需求：{user_message}\n"
                "若用户使用了 @上次结果 / @last，视为强约束：必须复用会话内数据。\n"
                "严禁把 total/fetched/truncated 这类元信息当作明细数据进行统计。"
            )
        else:
            instruction = (
                f"{user_message}\n"
                "（基于上一轮查询结果继续分析，不要切换到其他数据源或数据库）"
            )

        step_params_followup: dict[str, Any] = {"use_previous_query_data": True}
        decision_trace_followup: dict[str, Any] | None = None
        if cards:
            route_reason_followup = "优先复用上一轮结果进行分析，不重新拉取底层数据。"
            route_explain_f, decision_trace_followup = _route_explain_snapshot(
                user_message=user_message,
                cards=cards,
                selected_id=str(target.get("id") or ""),
                selected_reason=route_reason_followup,
            )
            step_params_followup["llm_route_reason"] = route_reason_followup
            step_params_followup["route_explain"] = route_explain_f
            step_params_followup["decision_trace"] = decision_trace_followup
        return TaskPlan(
            plan_id=generate_task_id(),
            user_message=user_message,
            intent="followup_analysis_reuse_previous_data",
            strategy=PlanStrategy.SINGLE,
            steps=[
                TaskStep(
                    step_id=1,
                    agent_name=target_type,
                    instruction=instruction,
                    parameters=step_params_followup,
                    depends_on=[],
                    result_key="step1_result",
                    role=StepRole.PRIMARY,
                    confidence=Confidence.HIGH,
                    instance_id=str(target.get("id") or ""),
                    decision_trace=decision_trace_followup,
                )
            ],
            parallel_groups=[[1]],
            summary_instruction="优先复用上一轮结果进行分析，不重新拉取底层数据。",
            error_code=None,
        )

    return None


async def plan_task(user_message: str, context: dict[str, Any] | None = None, trace_id: str = "") -> TaskPlan:
    """根据用户消息生成多 Agent 协同执行计划。仅从已发布的用户智能体实例中选用，不直接使用类型。"""
    t0 = time.time()
    planner_settings = get_planner_settings()
    instances = _get_published_instances()
    capabilities = _build_instances_only_capabilities()
    cards = build_agent_capability_cards(instances)

    if not instances or not capabilities.strip():
        plan = _fallback_plan(
            user_message,
            intent="no_published_instances",
            summary_instruction=PLANNER_NO_INSTANCES_MESSAGE,
            error_code=PLANNER_NO_INSTANCES_CODE,
        )
        _log_planner_route("no_instances", t0, trace_id=trace_id, error_code=PLANNER_NO_INSTANCES_CODE)
        return plan

    followup_plan = _build_followup_reuse_plan(user_message, instances, context=context, cards=cards)
    if followup_plan is not None:
        _enrich_plan_with_semantic_guard(followup_plan)
        logger.info(
            "planner_followup_reuse_applied",
            instance_id=(followup_plan.steps[0].instance_id if followup_plan.steps else ""),
            intent=followup_plan.intent,
        )
        _log_planner_route(
            "followup_reuse",
            t0,
            trace_id=trace_id,
            intent=followup_plan.intent,
            agent=(followup_plan.steps[0].agent_name if followup_plan.steps else ""),
        )
        return followup_plan

    rule_mode = _planner_rule_mode()
    if rule_mode == "shortcut":
        deterministic_plan = _build_rule_driven_plan(user_message, instances, cards=cards)
        if deterministic_plan is not None:
            _enrich_plan_with_semantic_guard(deterministic_plan)
            logger.info(
                "planner_deterministic_rule_applied",
                instance_id=(deterministic_plan.steps[0].instance_id if deterministic_plan.steps else ""),
                intent=deterministic_plan.intent,
            )
            _log_planner_route(
                "rule_driven",
                t0,
                trace_id=trace_id,
                intent=deterministic_plan.intent,
                agent=(deterministic_plan.steps[0].agent_name if deterministic_plan.steps else ""),
            )
            return deterministic_plan
        no_rule_mode = str(planner_settings.get("no_rule_mode") or "llm_dispatch").strip()
        if no_rule_mode == "ask_user":
            plan = _fallback_plan(
                user_message,
                intent="no_rule_clarification",
                summary_instruction=str(
                    planner_settings.get("no_rule_clarification_question")
                    or "未命中规则，请补充更多上下文。"
                ),
                error_code=PLANNER_MISSING_REQUIRED_FIELDS_CODE,
            )
            _log_planner_route("no_rule_ask_user", t0, trace_id=trace_id)
            return plan
        if no_rule_mode == "fallback_reply":
            plan = _fallback_plan(
                user_message,
                intent="no_rule_fallback_reply",
                summary_instruction=str(
                    planner_settings.get("no_rule_fallback_reply")
                    or "当前未命中规则，请补充更多上下文。"
                ),
                error_code=PLANNER_NO_EXECUTED_STEP_CODE,
            )
            _log_planner_route("no_rule_fallback_reply", t0, trace_id=trace_id)
            return plan

    llm_context = dict(context or {})
    if rule_mode != "llm_first":
        frame = build_query_frame(
            user_message,
            context=context,
            available_sources=_available_sources_from_instances(instances),
        )
        if frame and frame.source and frame.source != "unknown" and frame.confidence > 0.30:
            parts = [
                f"[规则预判参考] 规则引擎认为数据源={frame.source}",
                f"置信度={frame.confidence:.0%}",
            ]
            if frame.datasource_hint:
                parts.append(f"数据源提示={frame.datasource_hint}")
            if frame.table_hint:
                parts.append(f"表提示={frame.table_hint}")
            if frame.menu_hint:
                parts.append(f"菜单提示={frame.menu_hint}")
            llm_context["queryframe_hint"] = "，".join(parts)

    llm = get_llm()
    selection = await _select_agent_with_llm(llm, user_message, cards, context=llm_context)
    if selection is not None:
        if selection.no_dispatch:
            plan = _fallback_plan(
                user_message,
                intent="no_dispatch",
                summary_instruction=selection.summary_instruction or "该请求无需调用外部智能体。",
                error_code=PLANNER_NO_EXECUTED_STEP_CODE,
            )
            _log_planner_route("no_dispatch", t0, trace_id=trace_id, reason=(selection.reason or "")[:100])
            return plan
        if selection.needs_clarification:
            plan = _fallback_plan(
                user_message,
                intent="clarification_required",
                summary_instruction=selection.clarification_question or selection.summary_instruction or "请补充关键信息后继续。",
                error_code=PLANNER_MISSING_REQUIRED_FIELDS_CODE,
            )
            _log_planner_route("clarification_required", t0, trace_id=trace_id, reason=(selection.reason or "")[:100])
            return plan
        selected_id = (selection.selected_agent or "").strip()
        if selected_id:
            target = next((x for x in instances if str(x.get("id") or "") == selected_id and bool(x.get("enabled", True))), None)
            if target is not None:
                agent_name = str(target.get("agent_type") or "")
                if agent_name and agent_registry.get(agent_name):
                    instruction = (selection.instruction or user_message).strip()
                    if selection.is_followup and context and isinstance(context.get("last_execution"), dict):
                        last_exec = context["last_execution"]
                        followup_context_parts = ["[续问上下文 - 基于上一轮执行结果继续]"]
                        if last_exec.get("agent_name"):
                            followup_context_parts.append(f"上一轮智能体: {last_exec['agent_name']}")
                        if last_exec.get("sql"):
                            followup_context_parts.append(f"上一轮SQL: {str(last_exec['sql'])[:300]}")
                        if last_exec.get("menu_name"):
                            followup_context_parts.append(f"上一轮菜单: {last_exec['menu_name']}")
                        schema = last_exec.get("data_schema") or {}
                        if schema.get("columns"):
                            followup_context_parts.append(f"上一轮返回字段: {', '.join(schema['columns'][:15])}")
                        if schema.get("row_count") is not None:
                            followup_context_parts.append(f"上一轮返回行数: {schema['row_count']}")
                        instruction = "\n".join(followup_context_parts) + "\n\n" + instruction
                    route_explain, decision_trace = _route_explain_snapshot(
                        user_message=user_message,
                        cards=cards,
                        selected_id=selected_id,
                        selected_reason=selection.reason,
                    )
                    plan = TaskPlan(
                        plan_id=generate_task_id(),
                        user_message=user_message,
                        intent="llm_agent_selection",
                        strategy=PlanStrategy.SINGLE,
                        steps=[
                            TaskStep(
                                step_id=1,
                                agent_name=agent_name,
                                instruction=instruction,
                                parameters={
                                    "llm_route_reason": selection.reason,
                                    "is_followup": selection.is_followup,
                                    "followup_action": selection.followup_action,
                                    "route_explain": route_explain,
                                    "decision_trace": decision_trace,
                                },
                                depends_on=[],
                                result_key="step1_result",
                                role=StepRole.PRIMARY,
                                confidence=Confidence.HIGH,
                                instance_id=selected_id,
                                decision_trace=decision_trace,
                            )
                        ],
                        parallel_groups=[[1]],
                        summary_instruction=selection.reason or "已由 LLM 选择最匹配实例执行。",
                        error_code=None,
                    )
                    _enrich_plan_with_semantic_guard(plan)
                    _log_planner_route(
                        "llm_selection",
                        t0,
                        trace_id=trace_id,
                        agent=agent_name,
                        reason=(selection.reason or "")[:100],
                        is_followup=selection.is_followup,
                    )
                    return plan
    else:
        logger.info("planner_fallback_to_rules", reason="llm_selection_timeout_or_error")
        fallback_rule_plan = _build_rule_driven_plan(user_message, instances, cards=cards)
        if fallback_rule_plan is not None:
            _enrich_plan_with_semantic_guard(fallback_rule_plan)
            _log_planner_route(
                "rule_driven_fallback",
                t0,
                trace_id=trace_id,
                agent=(fallback_rule_plan.steps[0].agent_name if fallback_rule_plan.steps else ""),
            )
            return fallback_rule_plan
        fallback_qf_plan = _build_queryframe_plan(user_message, instances, context=context, cards=cards)
        if fallback_qf_plan is not None:
            _enrich_plan_with_semantic_guard(fallback_qf_plan)
            _log_planner_route(
                "queryframe_fallback",
                t0,
                trace_id=trace_id,
                source=fallback_qf_plan.intent,
            )
            return fallback_qf_plan

    # 兼容旧路径：注册中心无可用能力时，直接返回空计划
    try:
        capability_summary = (agent_registry.get_capabilities_summary() or "").strip()
    except Exception:
        capability_summary = ""
    if not capability_summary:
        plan = _fallback_plan(
            user_message,
            intent="no_agents_available",
            summary_instruction="当前没有可用智能体能力，请先配置后再试。",
            error_code="NO_AGENTS_AVAILABLE",
        )
        _log_planner_route("no_agents_available", t0, trace_id=trace_id, error_code="NO_AGENTS_AVAILABLE")
        return plan

    system_msg = PLANNER_SYSTEM_PROMPT_INSTANCES_ONLY.format(agent_capabilities=capabilities)
    guard_snippet = _get_guard_prompt_snippet()
    if guard_snippet:
        system_msg = system_msg.rstrip() + "\n\n" + guard_snippet
    messages = [SystemMessage(content=system_msg)]

    if context and context.get("history"):
        messages.append(HumanMessage(content=f"对话历史上下文:\n{context['history']}"))

    # 如果消息中包含附件信息，提醒 LLM 注意
    if "[附件]" in user_message:
        messages.append(HumanMessage(content=(
            f"{user_message}\n\n"
            "注意：用户上传了文件附件（可能是图片）。"
            "如果有图像识别相关的 MCP 服务（如百度识图），请使用 mcp_agent 来分析图片。"
            "将附件 URL 通过 parameters 传递给 mcp_agent，如 {{\"image_url\": \"附件URL\"}}"
        )))
    else:
        messages.append(HumanMessage(content=user_message))

    logger.info("task_planning_started", user_message=user_message[:100])

    try:
        response = await asyncio.wait_for(llm.ainvoke(messages), timeout=20.0)
    except asyncio.TimeoutError:
        logger.warning("planner_llm_full_plan_timeout", timeout=20)
        plan = _fallback_plan(
            user_message,
            intent="planning_timeout",
            summary_instruction="任务规划超时，请简化问题后重试。",
            error_code="PLANNER_TIMEOUT",
        )
        _log_planner_route("planner_timeout", t0, trace_id=trace_id, timeout=20)
        return plan
    except Exception as e:
        logger.error("task_planning_llm_failed", error=str(e))
        plan = _fallback_plan(
            user_message,
            intent="planning_unavailable",
            summary_instruction="规划服务暂时不可用，已回退为安全模式。请稍后重试。",
            error_code="PLANNER_LLM_UNAVAILABLE",
        )
        _log_planner_route("planner_llm_unavailable", t0, trace_id=trace_id)
        return plan
    raw = response.content.strip()

    # 清理 markdown 代码块标记
    if raw.startswith("```"):
        lines = raw.split("\n")
        raw = "\n".join(lines[1:-1])

    try:
        plan_data = json.loads(raw)
    except json.JSONDecodeError:
        logger.error("task_planning_json_parse_failed", raw=raw[:200])
        plan = _fallback_plan(
            user_message,
            intent="parse_error",
            summary_instruction="规划器返回了无效 JSON，已回退为安全模式。请重试或换一种提问方式。",
            error_code=PLANNER_JSON_INVALID_CODE,
        )
        _log_planner_route("planner_json_invalid", t0, trace_id=trace_id)
        return plan

    try:
        plan_raw = PlannerOutputRaw.model_validate(plan_data)
    except ValidationError as e:
        logger.error("task_planning_schema_invalid", error=str(e), raw=str(plan_data)[:300])
        plan = _fallback_plan(
            user_message,
            intent="schema_invalid",
            summary_instruction="规划结果结构不合法，已回退为安全模式。请重试。",
            error_code=PLANNER_SCHEMA_INVALID_CODE,
        )
        _log_planner_route("planner_schema_invalid", t0, trace_id=trace_id)
        return plan

    # 解析 strategy
    strategy_str = plan_raw.strategy
    try:
        strategy = PlanStrategy(strategy_str)
    except ValueError:
        strategy = PlanStrategy.SINGLE

    # 解析 steps：每步必须有 instance_id，agent_name 从实例解析
    try:
        from marsagent.config.agent_instance_store import agent_instance_store
    except Exception:
        agent_instance_store = None

    steps = []
    filtered_invalid_steps: list[str] = []
    for i, s in enumerate(plan_raw.steps):
        instance_id = s.instance_id or None
        if isinstance(instance_id, str):
            instance_id = instance_id.strip() or None
        agent_name = ""
        if instance_id and agent_instance_store:
            rec = agent_instance_store.get(instance_id)
            if not rec or not rec.get("enabled", True):
                logger.warning("planner_step_skipped_invalid_instance", instance_id=instance_id)
                filtered_invalid_steps.append(f"step{i + 1}: invalid instance {instance_id}")
                continue
            agent_name = rec.get("agent_type", "")
            if not agent_registry.get(agent_name):
                logger.warning("planner_step_skipped_unknown_type", instance_id=instance_id, agent_type=agent_name)
                filtered_invalid_steps.append(f"step{i + 1}: unknown agent type {agent_name}")
                continue
        elif s.agent_name:
            # 兼容旧格式：允许直接输出 agent_name（无 instance_id）
            agent_name = s.agent_name.strip()
            if not agent_name or not agent_registry.get(agent_name):
                logger.warning("planner_step_skipped_unknown_legacy_agent", agent_name=agent_name)
                filtered_invalid_steps.append(f"step{i + 1}: unknown agent {agent_name or 'empty'}")
                continue
        else:
            logger.warning("planner_step_skipped_no_agent_or_instance", step_index=i, step_id=s.step_id)
            filtered_invalid_steps.append(f"step{i + 1}: missing instance/agent")
            continue

        role_str = s.role
        try:
            role = StepRole(role_str)
        except ValueError:
            role = StepRole.PRIMARY
        conf_str = s.confidence
        try:
            confidence = Confidence(conf_str)
        except ValueError:
            confidence = Confidence.HIGH

        step_id = len(steps) + 1  # 重新编号，避免跳号
        steps.append(
            TaskStep(
                step_id=step_id,
                agent_name=agent_name,
                instruction=s.instruction,
                parameters=s.parameters,
                depends_on=s.depends_on,
                result_key=s.result_key or f"step{step_id}_result",
                role=role,
                confidence=confidence,
                instance_id=instance_id,
            )
        )

    # 按实际 steps 重新生成 parallel_groups（步骤可能已因无效 instance_id 被过滤）
    if strategy == PlanStrategy.PARALLEL_EXPLORE and steps:
        independent = [s.step_id for s in steps if not s.depends_on]
        dependent = [s.step_id for s in steps if s.depends_on]
        parallel_groups = []
        if independent:
            parallel_groups.append(independent)
        if dependent:
            parallel_groups.append(dependent)
    else:
        parallel_groups = [[s.step_id] for s in steps]

    intent = plan_raw.intent

    # 硬性规则：问候/闲聊类意图不应调度任何智能体
    _NO_DISPATCH_INTENTS = {"greeting", "chitchat", "thanks", "confirmation", "simple_qa"}
    if intent.lower() in _NO_DISPATCH_INTENTS or any(
        kw in intent.lower()
        for kw in ("问候", "打招呼", "闲聊", "感谢", "确认", "greet", "hello", "你好")
    ):
        if steps:
            logger.info("planner_force_clear_steps", intent=intent,
                        cleared_agents=[s.agent_name for s in steps])
            steps = []
            parallel_groups = []
            strategy = PlanStrategy.SINGLE

    summary_instruction = plan_raw.summary_instruction
    plan_error_code: str | None = None
    if filtered_invalid_steps:
        plan_error_code = PLANNER_INVALID_INSTANCE_FILTERED_CODE
        detail = "；".join(filtered_invalid_steps[:3])
        extra = "部分规划步骤因实例不可用已被过滤。"
        summary_instruction = f"{summary_instruction}\n\n{extra} {detail}".strip()

    # 安全收敛：无执行步骤时，不允许输出“基于返回数据/已完成查询”这类误导文案
    if not steps:
        text = (summary_instruction or "").strip()
        safe_markers = ("未执行", "无法", "请先", "缺少", "没有", "未找到", "建议", "创建", "发布")
        risky_markers = ("基于", "返回的", "已完成", "分析如下", "数据如下", "查询结果", "明细数据")
        risky = any(k in text for k in risky_markers)
        safe = any(k in text for k in safe_markers)
        if not text or (risky and not safe):
            summary_instruction = PLANNER_NO_EXECUTED_STEP_MESSAGE
            if not plan_error_code:
                plan_error_code = PLANNER_NO_EXECUTED_STEP_CODE

    plan = TaskPlan(
        plan_id=generate_task_id(),
        user_message=user_message,
        intent=intent,
        strategy=strategy,
        steps=steps,
        parallel_groups=parallel_groups,
        summary_instruction=summary_instruction,
        error_code=plan_error_code,
    )
    _enrich_plan_with_semantic_guard(plan)

    logger.info(
        "task_planning_completed",
        intent=plan.intent,
        strategy=plan.strategy.value,
        steps_count=len(plan.steps),
        agents=[f"{s.agent_name}({s.role.value})" for s in plan.steps],
    )
    _log_planner_route("llm_full_plan", t0, trace_id=trace_id, steps_count=len(plan.steps))

    return plan
