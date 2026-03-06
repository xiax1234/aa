"""Planner/Orchestrator 可配置策略存储。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from marsagent.utils.json_store import SafeJsonStore

SETTINGS_FILE = Path("config_data/planner_settings.json")
JSON_STORE = SafeJsonStore(SETTINGS_FILE)


def _defaults() -> dict[str, Any]:
    return {
        "no_rule_mode": "llm_dispatch",  # llm_dispatch | ask_user | fallback_reply
        "no_rule_fallback_reply": "当前未命中确定性规则，请补充更多上下文或切换到智能体自由分派。",
        "no_rule_clarification_question": (
            "未命中确定性规则。请选择下一步：\n"
            "1) 让我自动分派智能体；\n"
            "2) 指定数据源/系统后再执行。"
        ),
        "execution_failure_mode": "auto_retry",  # auto_retry | degrade_other_instance | notify_user
        "execution_retry_count": 1,
        "global_timeout_sec": 120,
        "default_rule_timeout_sec": 60,
    }


def get_planner_settings() -> dict[str, Any]:
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    defaults = _defaults()
    if not SETTINGS_FILE.exists():
        JSON_STORE.write(defaults)
        return defaults
    data = JSON_STORE.read(default={})
    if not isinstance(data, dict):
        data = {}
    merged = {**defaults, **data}
    return normalize_planner_settings(merged)


def normalize_planner_settings(payload: dict[str, Any]) -> dict[str, Any]:
    out = dict(_defaults())
    src = payload or {}
    no_rule_mode = str(src.get("no_rule_mode") or out["no_rule_mode"]).strip()
    if no_rule_mode in {"llm_dispatch", "ask_user", "fallback_reply"}:
        out["no_rule_mode"] = no_rule_mode
    out["no_rule_fallback_reply"] = str(src.get("no_rule_fallback_reply") or out["no_rule_fallback_reply"]).strip()
    out["no_rule_clarification_question"] = str(
        src.get("no_rule_clarification_question") or out["no_rule_clarification_question"]
    ).strip()

    failure_mode = str(src.get("execution_failure_mode") or out["execution_failure_mode"]).strip()
    if failure_mode in {"auto_retry", "degrade_other_instance", "notify_user"}:
        out["execution_failure_mode"] = failure_mode
    try:
        out["execution_retry_count"] = max(0, min(int(src.get("execution_retry_count", out["execution_retry_count"])), 2))
    except Exception:
        pass
    try:
        out["global_timeout_sec"] = max(15, min(int(src.get("global_timeout_sec", out["global_timeout_sec"])), 600))
    except Exception:
        pass
    try:
        out["default_rule_timeout_sec"] = max(
            15, min(int(src.get("default_rule_timeout_sec", out["default_rule_timeout_sec"])), 300)
        )
    except Exception:
        pass
    return out


def set_planner_settings(payload: dict[str, Any]) -> dict[str, Any]:
    normalized = normalize_planner_settings(payload or {})
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    JSON_STORE.write(normalized)
    return normalized
