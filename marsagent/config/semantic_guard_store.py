"""强约束口径词典存储：供规划/路由与执行层语义守卫使用。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from marsagent.utils.json_store import SafeJsonStore
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

TERMS_FILE = Path("config_data/semantic_guard_terms.json")
JSON_STORE = SafeJsonStore(TERMS_FILE)


def _default_terms_config() -> dict[str, Any]:
    """默认口径配置：已开票/预计开票等业务口径与禁止替换关系。"""
    return {
        "enabled": True,
        "reject_on_drift": False,
        "terms": [
            {
                "id": "invoice_status_confirmed",
                "label": "已开票",
                "aliases": ["已开票", "实际开票", "开票完成"],
                "forbidden_in_execution": ["预计开票", "计划开票", "待开票", "预计开票日期"],
                "description": "用户问「已开票」时，执行层不得使用「预计开票」等口径",
            },
            {
                "id": "invoice_status_planned",
                "label": "预计开票",
                "aliases": ["预计开票", "计划开票", "待开票", "预计开票日期"],
                "forbidden_in_execution": ["已开票", "实际开票", "开票完成", "开票日期"],
                "description": "用户问「预计开票」时，执行层不得使用「已开票」口径",
            },
        ],
    }


def get_semantic_guard_config() -> dict[str, Any]:
    """读取口径守卫配置；文件不存在时写入默认并返回。"""
    TERMS_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not TERMS_FILE.exists():
        default = _default_terms_config()
        JSON_STORE.write(default)
        return default
    data = JSON_STORE.read(default={})
    if not isinstance(data, dict):
        data = {}
    defaults = _default_terms_config()
    merged = {**defaults, **data}
    if "terms" not in merged or not isinstance(merged["terms"], list):
        merged["terms"] = defaults["terms"]
    merged["enabled"] = bool(merged.get("enabled", True))
    merged["reject_on_drift"] = bool(merged.get("reject_on_drift", False))
    return merged


def get_semantic_guard_terms() -> list[dict[str, Any]]:
    """返回已启用的口径词条列表（含 label、aliases、forbidden_in_execution）。"""
    cfg = get_semantic_guard_config()
    if not cfg.get("enabled", True):
        return []
    terms = cfg.get("terms") or []
    return [t for t in terms if isinstance(t, dict) and (t.get("label") or t.get("aliases"))]
