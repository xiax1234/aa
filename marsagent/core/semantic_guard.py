"""查询语义偏移口径守卫：规划/路由与执行层在关键口径上的一致性校验。"""

from __future__ import annotations

from typing import Any

from marsagent.config.semantic_guard_store import get_semantic_guard_config, get_semantic_guard_terms
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

# 执行层校验时传入的参数字段名（由规划层注入）
SEMANTIC_GUARD_PARAM = "_semantic_guard_terms"


def extract_plan_terms(instruction: str) -> list[dict[str, Any]]:
    """从规划/指令文本中识别强约束口径，返回命中的词条（含 forbidden_in_execution）。

    用于规划阶段：将命中的口径注入到 step.parameters，供执行层校验。
    """
    if not (instruction or "").strip():
        return []
    cfg = get_semantic_guard_config()
    if not cfg.get("enabled", True):
        return []
    text = (instruction or "").strip()
    terms = get_semantic_guard_terms()
    hit: list[dict[str, Any]] = []
    for t in terms:
        aliases = list(t.get("aliases") or []) or [str(t.get("label") or "")]
        for a in aliases:
            if a and a in text:
                hit.append({
                    "id": t.get("id", ""),
                    "label": t.get("label", ""),
                    "aliases": aliases,
                    "forbidden_in_execution": list(t.get("forbidden_in_execution") or []),
                })
                break
    return hit


def check_execution_consistency(
    plan_terms: list[dict[str, Any]],
    execution_text: str,
    *,
    execution_type: str = "sql",
) -> tuple[bool, list[str]]:
    """执行前后一致性校验：规划层命中的口径在执行文本中不得出现禁止替换词。

    Args:
        plan_terms: 规划阶段注入的 _semantic_guard_terms（extract_plan_terms 的返回值）。
        execution_text: 执行层文本（如 SQL、aPaaS 筛选条件拼接串）。
        execution_type: 标识执行类型，用于日志。

    Returns:
        (是否一致, 不一致时的说明列表)。
    """
    if not plan_terms or not (execution_text or "").strip():
        return True, []
    text = (execution_text or "").strip()
    drift_messages: list[str] = []
    for t in plan_terms:
        forbidden = list(t.get("forbidden_in_execution") or [])
        label = str(t.get("label") or "")
        for fb in forbidden:
            if fb and fb in text:
                drift_messages.append(
                    f"口径守卫：规划/用户意图为「{label}」，执行层出现禁止口径「{fb}」（语义偏移）"
                )
    ok = len(drift_messages) == 0
    if not ok:
        logger.warning(
            "semantic_guard_drift",
            execution_type=execution_type,
            drift_messages=drift_messages,
            execution_preview=text[:300],
        )
    return ok, drift_messages


def get_guard_prompt_snippet() -> str:
    """返回注入到规划器系统提示中的口径约束文案（强约束口径词典摘要）。"""
    terms = get_semantic_guard_terms()
    if not terms:
        return ""
    lines = [
        "## 强约束口径（不得在指令中替换）",
        "以下业务口径在规划与执行中必须一致，不得互相替换：",
    ]
    for t in terms:
        label = t.get("label", "")
        forbidden = t.get("forbidden_in_execution") or []
        if label and forbidden:
            lines.append(f"- 「{label}」≠ 「{'」「'.join(forbidden[:3])}{'…' if len(forbidden) > 3 else ''}」")
    return "\n".join(lines) + "\n"
