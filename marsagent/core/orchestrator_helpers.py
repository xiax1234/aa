"""编排器辅助函数：纯函数工具集。"""

from __future__ import annotations

import json
import re
from typing import Any

from marsagent.config.settings import settings
from marsagent.i18n.messages import ExecutionMessages, Labels
from marsagent.models.agent_models import AgentResult
from marsagent.models.task_models import Confidence, PlanStrategy, StepRole, TaskPlan, TaskStep

ROLE_LABELS = {
    StepRole.PRIMARY: Labels.ROLE_PRIMARY,
    StepRole.SUPPLEMENT: Labels.ROLE_SUPPLEMENT,
    StepRole.FALLBACK: Labels.ROLE_FALLBACK,
}

ERROR_DEP_FAILED = "DEPENDENCY_FAILED"
ERROR_DEP_SKIPPED = "DEPENDENCY_SKIPPED"
ERROR_AGENT_TIMEOUT = "AGENT_TIMEOUT"
ERROR_AGENT_EXCEPTION = "AGENT_EXCEPTION"
ERROR_AGENT_NOT_FOUND = "AGENT_NOT_FOUND"
ERROR_INSTANCE_NOT_FOUND = "INSTANCE_NOT_FOUND"

def _normalize_tool_contract(result: AgentResult) -> AgentResult:
    """统一 Tool 输出契约：data/explanation/citations/error_code。"""
    if not result.explanation:
        if result.success:
            result.explanation = result.summary or ExecutionMessages.EXECUTION_SUCCESS
        else:
            result.explanation = result.error or ExecutionMessages.EXECUTION_FAILED

    if not isinstance(result.citations, list):
        result.citations = []
    if not result.citations:
        meta_citations = (result.metadata or {}).get("citations")
        data_citations = result.data.get("citations") if isinstance(result.data, dict) else None
        if isinstance(meta_citations, list):
            result.citations = meta_citations
        elif isinstance(data_citations, list):
            result.citations = data_citations
        else:
            result.citations = []

    if not result.success and not result.error_code:
        result.error_code = ERROR_AGENT_EXCEPTION
    return result

def _step_source(step: TaskStep | None) -> str:
    if not step:
        return "none"
    return step.role.value

def _is_retryable_error(error: str | None, error_code: str | None = None) -> bool:
    if error_code in {"APAAS_TODO_API_UNAVAILABLE", "BROWSER_JS_RUNTIME_UNAVAILABLE", "BROWSER_NOT_AUTHENTICATED"}:
        return False
    text = (error or "").lower()
    non_retryable_keywords = (
        "not found",
        "不存在",
        "未注册",
        "无权限",
        "权限",
        "认证",
        "账号或密码",
        "帐号或密码",
        "密码错误",
        "invalid",
        "参数",
        "sql syntax",
        "语法",
    )
    if error_code == ERROR_AGENT_TIMEOUT:
        return True
    if error_code == ERROR_AGENT_EXCEPTION and any(k in text for k in non_retryable_keywords):
        return False
    if error_code == ERROR_AGENT_EXCEPTION:
        return True
    return not any(k in text for k in non_retryable_keywords)

def _build_primary_direct_response(
    plan: TaskPlan,
    agent_results: dict[str, AgentResult],
) -> tuple[str, str] | None:
    # 若主路径返回的是“需先澄清/确认”消息，直接透传，避免再拼接“已完成查询”文案。
    for step in plan.steps:
        result = agent_results.get(f"step{step.step_id}")
        if not result or not result.success:
            continue
        clarification = bool((result.metadata or {}).get("clarification_required")) or bool(
            isinstance(result.data, dict) and result.data.get("clarification_required")
        )
        if clarification:
            text = (result.summary or result.explanation or "").strip()
            if text:
                return text, "primary"

    successful: list[tuple[TaskStep, AgentResult]] = []
    for step in plan.steps:
        result = agent_results.get(f"step{step.step_id}")
        if result and result.success:
            successful.append((step, result))
    if not successful:
        return None

    primary_success = [(s, r) for s, r in successful if s.role == StepRole.PRIMARY]
    supplement_success = [(s, r) for s, r in successful if s.role == StepRole.SUPPLEMENT]

    if len(plan.steps) == 1 and len(successful) == 1:
        _, one = successful[0]
        text = (one.summary or one.explanation or "").strip()
        if text:
            return text, "primary"

    if len(primary_success) == 1 and not supplement_success:
        _, primary = primary_success[0]
        text = (primary.summary or primary.explanation or "").strip()
        if text:
            return text, "primary"

    if len(primary_success) == 1 and supplement_success:
        if all(not (r.summary or "").strip() for _, r in supplement_success):
            _, primary = primary_success[0]
            text = (primary.summary or primary.explanation or "").strip()
            if text:
                return text, "primary"

    primary_blocks: list[str] = []
    supplement_blocks: list[str] = []
    for step in plan.steps:
        result = agent_results.get(f"step{step.step_id}")
        if not result or not result.success:
            continue
        line = f"- {result.agent_name}: {result.summary or ExecutionMessages.EXECUTION_SUCCESS}"
        if isinstance(result.data, dict) and result.data.get("row_count") is not None:
            line += f"（{result.data.get('row_count')} 行）"
        if step.role == StepRole.PRIMARY:
            primary_blocks.append(line)
        elif step.role == StepRole.SUPPLEMENT:
            supplement_blocks.append(line)

    if not primary_blocks:
        return None

    lines = [ExecutionMessages.PRIMARY_PATH_DONE, *primary_blocks]
    final_source = "primary"
    if supplement_blocks:
        lines.extend(["", ExecutionMessages.SUPPLEMENT_INFO, *supplement_blocks])
    return "\n".join(lines).strip(), final_source

def _looks_like_fabricated_empty_plan_summary(text: str) -> bool:
    t = (text or "").strip()
    if not t:
        return False
    risky_markers = ("基于", "返回的", "已完成", "分析如下", "数据如下", "查询结果", "明细数据")
    safe_markers = ("未执行", "无法", "请先", "缺少", "没有", "未找到", "建议", "创建", "发布")
    return any(k in t for k in risky_markers) and not any(k in t for k in safe_markers)

def _extract_json_obj(text: str) -> dict[str, Any] | None:
    raw = (text or "").strip()
    if not raw:
        return None
    try:
        return json.loads(raw)
    except Exception:
        pass
    m = re.search(r"\{[\s\S]*\}", raw)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except Exception:
        return None

def _collect_filtered_rows_from_previous_query_data(prev_data: dict[str, Any]) -> list[dict[str, Any]]:
    """从 previous_query_data 提取可直接分析的“过滤后行数据”。"""
    rows: list[dict[str, Any]] = []
    if not isinstance(prev_data, dict):
        return rows
    for _, item in prev_data.items():
        if not isinstance(item, dict):
            continue
        data = item.get("data")
        if not isinstance(data, dict):
            continue
        menus = data.get("menus")
        if isinstance(menus, list):
            for menu in menus:
                if not isinstance(menu, dict):
                    continue
                menu_rows = menu.get("rows")
                if isinstance(menu_rows, list):
                    for r in menu_rows:
                        if isinstance(r, dict):
                            rows.append(r)
        direct_rows = data.get("rows")
        if isinstance(direct_rows, list):
            for r in direct_rows:
                if isinstance(r, dict):
                    rows.append(r)
    return rows

def _looks_like_direct_query_request(text: str) -> bool:
    t = (text or "").lower()
    strong_markers = (
        "查询", "查一下", "统计", "分析", "数据库", "sql", "数据源", "报表", "开票",
        "aPaaS".lower(), "rag", "知识库", "workflow", "skill", "低代码", "crm",
    )
    return any(k in t for k in strong_markers)

def _should_run_llm_first_gate(user_message: str, attachments: list[str]) -> bool:
    if not bool(settings.orchestrator.llm_first_gate_enabled):
        return False
    msg = (user_message or "").strip()
    if not msg:
        return True
    if len(msg) <= max(20, int(settings.orchestrator.llm_first_gate_max_chars or 180)):
        return True
    if attachments:
        return True
    return not _looks_like_direct_query_request(msg)

def _has_followup_reuse_signal(user_message: str) -> bool:
    text = (user_message or "").strip().replace(" ", "").lower()
    markers = (
        "@上次结果",
        "@last",
        "上次结果",
        "上一条结果",
        "上一轮结果",
        "刚查出来",
        "查出来的数据",
        "查询出来的数据",
        "上面的数据",
        "这块数据",
        "这一块数据",
        "基于查询结果",
        "基于查询的结果",
        "查询的结果",
        "基于结果",
        "基于上次查询",
        "基于会话",
        "基于对话",
        "基于历史",
    )
    return any(m.lower() in text for m in markers)

def _build_gate_history_excerpt(history: list[dict[str, Any]] | None) -> str:
    if not history:
        return ""
    lines: list[str] = []
    for m in history[-4:]:
        role = str(m.get("role") or "unknown")
        content = str(m.get("content") or "").strip().replace("\n", " ")
        if content:
            lines.append(f"{role}: {content[:220]}")
    return "\n".join(lines)


def _render_prompt_vars(text: str, instance_config: dict[str, Any], session_id: str = "") -> str:
    """替换配置提示词中的模板变量。"""
    if not text:
        return text

    ds = [str(x) for x in (instance_config.get("bound_datasources") or []) if str(x).strip()]
    apaas = [str(x) for x in (instance_config.get("bound_apaas") or []) if str(x).strip()]
    user_mark = session_id or "当前会话用户"
    out = text
    out = out.replace("{{数据源列表}}", ", ".join(ds) if ds else "无已绑定数据源")
    out = out.replace("{{aPaaS系统}}", ", ".join(apaas) if apaas else "无已绑定aPaaS系统")
    out = out.replace("{{当前用户}}", user_mark)
    return out


def _normalize_skill_items(skills: list[Any] | None) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for s in skills or []:
        if isinstance(s, str):
            name = s.strip()
            if name:
                normalized.append(
                    {
                        "name": name,
                        "description": "",
                        "instructions": "",
                        "examples": [],
                        "bindings": [],
                    }
                )
            continue
        if not isinstance(s, dict):
            continue
        name = str(s.get("name") or "").strip()
        if not name:
            continue
        examples = s.get("examples")
        if not isinstance(examples, list):
            examples = []
        bindings = s.get("bindings")
        if not isinstance(bindings, list):
            bindings = []
        normalized.append(
            {
                "name": name,
                "description": str(s.get("description") or "").strip(),
                "instructions": str(s.get("instructions") or "").strip(),
                "examples": [
                    {"user": str(x.get("user") or "").strip(), "assistant": str(x.get("assistant") or "").strip()}
                    for x in examples
                    if isinstance(x, dict)
                ],
                "bindings": [
                    {"type": str(x.get("type") or "").strip(), "id": str(x.get("id") or "").strip()}
                    for x in bindings
                    if isinstance(x, dict)
                ],
            }
        )
    return normalized


def _pick_skill_candidates(instruction: str, skills: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not skills:
        return []
    text = (instruction or "").lower()
    scored: list[tuple[int, dict[str, Any]]] = []
    for s in skills:
        score = 0
        name = str(s.get("name") or "").lower()
        desc = str(s.get("description") or "").lower()
        if name and name in text:
            score += 3
        for token in re.findall(r"[\w\u4e00-\u9fff]{2,}", name + " " + desc):
            if len(token) >= 2 and token in text:
                score += 1
        scored.append((score, s))
    scored.sort(key=lambda x: x[0], reverse=True)
    picked = [s for score, s in scored if score > 0][:3]
    if picked:
        return picked
    return skills[: min(2, len(skills))]


def _build_skill_bindings_text(skill: dict[str, Any]) -> str:
    bindings = skill.get("bindings") or []
    if not isinstance(bindings, list) or not bindings:
        return ""
    parts = []
    for b in bindings[:8]:
        if not isinstance(b, dict):
            continue
        t = str(b.get("type") or "").strip()
        i = str(b.get("id") or "").strip()
        if t and i:
            parts.append(f"{t}:{i}")
    return "、".join(parts)


def _inject_skill_context(
    instruction: str,
    instance_config: dict[str, Any],
    *,
    session_id: str = "",
) -> tuple[str, list[str]]:
    """将命中技能的操作手册/few-shot 注入执行指令。"""
    base = _render_prompt_vars(instruction, instance_config, session_id=session_id)
    skills = _normalize_skill_items(instance_config.get("skills"))
    selected = _pick_skill_candidates(base, skills)
    if not selected:
        return base, []

    blocks: list[str] = [base]
    ds_notes = instance_config.get("datasource_notes") or {}
    if isinstance(ds_notes, dict) and ds_notes:
        blocks.extend(["", "[数据源使用说明]"])
        for ds_id, note in list(ds_notes.items())[:8]:
            txt = str(note or "").strip()
            if txt:
                blocks.append(f"- {ds_id}: {txt}")
    blocks.extend(["", "[技能执行上下文]"])
    used: list[str] = []
    for idx, s in enumerate(selected, start=1):
        name = str(s.get("name") or "").strip()
        if not name:
            continue
        used.append(name)
        blocks.append(f"{idx}. 技能: {name}")
        desc = str(s.get("description") or "").strip()
        if desc:
            blocks.append(f"   描述: {desc}")
        bind_text = _build_skill_bindings_text(s)
        if bind_text:
            blocks.append(f"   优先能力: {bind_text}")
        ins = _render_prompt_vars(str(s.get("instructions") or "").strip(), instance_config, session_id=session_id)
        if ins:
            blocks.append("   操作手册:")
            for ln in ins.splitlines():
                blocks.append(f"   {ln}")
        examples = s.get("examples") or []
        if isinstance(examples, list) and examples:
            blocks.append("   示例对话:")
            for e in examples[:3]:
                if not isinstance(e, dict):
                    continue
                u = str(e.get("user") or "").strip()
                a = str(e.get("assistant") or "").strip()
                if u:
                    blocks.append(f"   - 用户: {u}")
                if a:
                    blocks.append(f"   - 期望行为: {a}")
    blocks.append("请优先按上述技能手册和示例执行，若冲突先遵循用户当前明确要求。")
    return "\n".join(blocks).strip(), used
