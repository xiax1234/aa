"""Prompt / Skill / 能力路由优先级策略。"""

from __future__ import annotations

from typing import Any


_WRITE_OPS = {
    "create", "update", "delete", "approve", "reject", "overrule", "withdraw",
    "suspend", "activate", "terminate", "abandon", "forward", "reassign",
    "authorize", "terminate_auth", "batch_create", "add",
}

_CONFIRM_WORDS = ("确认", "请执行", "继续执行", "立即执行", "可以新增", "确认删除", "确认更新", "同意执行")


def infer_operation_mode(skill: dict[str, Any]) -> str:
    ops = {str(x).strip().lower() for x in (skill.get("operations") or []) if str(x).strip()}
    return "write" if ops & _WRITE_OPS else "read"


def normalize_skill_constraints(skill: dict[str, Any]) -> dict[str, Any]:
    out = dict(skill)
    mode = str(out.get("operation_mode") or "").strip().lower()
    if mode not in {"read", "write"}:
        mode = infer_operation_mode(out)
    out["operation_mode"] = mode
    scope = out.get("intent_scope")
    if not isinstance(scope, list) or not scope:
        ops = [str(x).strip().lower() for x in (out.get("operations") or []) if str(x).strip()]
        out["intent_scope"] = ops or (["query"] if mode == "read" else ["create"])
    if mode == "write" and out.get("requires_confirmation") is None:
        out["requires_confirmation"] = True
    return out


def _has_explicit_confirmation(user_text: str) -> bool:
    text = str(user_text or "").strip()
    return any(w in text for w in _CONFIRM_WORDS)


def select_skill_with_policy(
    *,
    skills: list[dict[str, Any]],
    intent: str,
    user_text: str,
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """按统一优先级选择 skill，并返回命中链路。"""
    explain: dict[str, Any] = {
        "intent": intent,
        "safety_gate": "",
        "selected": None,
        "ignored": [],
    }
    if not skills:
        explain["safety_gate"] = "no_skill"
        return None, explain

    normalized = [normalize_skill_constraints(s) for s in skills]
    confirm = _has_explicit_confirmation(user_text)
    safety_blocked = False

    candidates: list[tuple[int, dict[str, Any]]] = []
    for s in normalized:
        sid = str(s.get("id") or "")
        mode = str(s.get("operation_mode") or "read")
        scope = [str(x).strip().lower() for x in (s.get("intent_scope") or []) if str(x).strip()]
        score = 0
        reasons: list[str] = []

        if mode == "write" and not confirm:
            safety_blocked = True
            explain["ignored"].append({"id": sid, "reason": "write_without_confirmation"})
            continue

        if intent and intent in scope:
            score += 10
            reasons.append("intent_scope_hit")
        elif intent == "query" and mode == "read":
            score += 6
            reasons.append("query_prefers_read")
        elif intent != "query" and mode == "read":
            score -= 2
            reasons.append("intent_mismatch")

        # 稳定排序因子，避免同分随机
        score += len(str(s.get("category") or "")) % 3
        s["_routing_reasons"] = reasons
        candidates.append((score, s))

    if not candidates:
        explain["safety_gate"] = "write_confirmation_required"
        # 安全门拦截后，回退到只读技能
        read_skills = [x for x in normalized if str(x.get("operation_mode") or "") == "read"]
        if not read_skills:
            return None, explain
        selected = read_skills[0]
        explain["selected"] = {"id": selected.get("id"), "reasons": ["fallback_read_after_safety_gate"]}
        return selected, explain

    candidates.sort(key=lambda x: x[0], reverse=True)
    selected = candidates[0][1]
    explain["selected"] = {"id": selected.get("id"), "reasons": selected.get("_routing_reasons", [])}
    if not explain["safety_gate"]:
        explain["safety_gate"] = "write_confirmation_required" if safety_blocked else "passed"
    return selected, explain
