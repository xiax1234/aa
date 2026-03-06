"""数据源→Agent 类型映射配置存储（QueryFrame 直达路由）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from marsagent.utils.json_store import SafeJsonStore
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

MAPPING_FILE = Path("config_data/datasource_agent_mapping.json")
JSON_STORE = SafeJsonStore(MAPPING_FILE)

# 默认映射：与智能体类型枚举、QueryFrame source 一致；扩展时仅需改配置。
DEFAULT_SOURCE_TO_AGENT: dict[str, str] = {
    "db": "db_agent",
    "excel": "db_agent",
    "apaas": "apaas_agent",
    "rag": "rag_agent",
    "browser": "browser_agent",
    "lowcode": "lowcode_builder_agent",
}

# 执行时约束文案，避免执行阶段擅自换源；可按 source 在配置中覆盖。
DEFAULT_SOURCE_GUARD: dict[str, str] = {
    "db": "仅使用数据库数据源执行，不得改为 aPaaS/知识库/浏览器路径。",
    "excel": "仅使用 Excel 导入生成的数据源表执行（数据库路径），不得切换到其他来源。",
    "apaas": "仅使用 aPaaS 系统执行，不得改为本地数据库查询。",
    "rag": "仅使用知识库检索执行，不得改为数据库/aPaaS。",
    "browser": "仅使用浏览器/老系统路径执行，不得改为数据库。",
    "lowcode": "仅使用低代码构建路径执行，优先输出 CRM 搭建步骤与技能化结果。",
}


def _default_payload() -> dict[str, Any]:
    """返回默认配置结构。"""
    return {
        "source_to_agent": dict(DEFAULT_SOURCE_TO_AGENT),
        "source_guard": dict(DEFAULT_SOURCE_GUARD),
    }


def get_source_to_agent_mapping() -> dict[str, str]:
    """返回数据源 → agent_type 映射（配置覆盖默认，未配置的 key 保留默认）。"""
    payload = _read_payload()
    base = dict(DEFAULT_SOURCE_TO_AGENT)
    custom = payload.get("source_to_agent")
    if isinstance(custom, dict):
        for k, v in custom.items():
            if isinstance(k, str) and isinstance(v, str) and k.strip() and v.strip():
                base[k.strip()] = v.strip()
    return base


def get_source_guard(source: str) -> str:
    """返回指定 source 的执行约束文案；无配置时用默认。"""
    payload = _read_payload()
    guards = payload.get("source_guard")
    if isinstance(guards, dict) and isinstance(source, str):
        t = source.strip()
        if t and t in guards and isinstance(guards[t], str):
            return guards[t].strip()
    return DEFAULT_SOURCE_GUARD.get(source.strip(), "").strip()


def get_datasource_agent_mapping_payload() -> dict[str, Any]:
    """返回完整配置（source_to_agent + source_guard），供 API 读取。"""
    payload = _read_payload()
    return {
        "source_to_agent": get_source_to_agent_mapping(),
        "source_guard": payload.get("source_guard") or dict(DEFAULT_SOURCE_GUARD),
    }


def _read_payload() -> dict[str, Any]:
    """读取并合并配置（缺失或非法时回退默认）。"""
    MAPPING_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not MAPPING_FILE.exists():
        return _default_payload()
    try:
        data = JSON_STORE.read(default={})
        if not isinstance(data, dict):
            return _default_payload()
        defaults = _default_payload()
        merged: dict[str, Any] = {
            "source_to_agent": {**defaults["source_to_agent"], **(data.get("source_to_agent") or {})},
            "source_guard": {**defaults["source_guard"], **(data.get("source_guard") or {})},
        }
        return merged
    except Exception as e:
        logger.warning("datasource_agent_mapping_read_failed", path=str(MAPPING_FILE), error=str(e))
        return _default_payload()


def set_datasource_agent_mapping(payload: dict[str, Any]) -> dict[str, Any]:
    """写入数据源→Agent 映射配置；仅持久化 source_to_agent / source_guard；部分更新时保留未传字段。"""
    current = _read_payload()
    out: dict[str, Any] = {
        "source_to_agent": dict(current.get("source_to_agent") or _default_payload()["source_to_agent"]),
        "source_guard": dict(current.get("source_guard") or _default_payload()["source_guard"]),
    }
    src = payload or {}
    if isinstance(src.get("source_to_agent"), dict):
        for k, v in src["source_to_agent"].items():
            if isinstance(k, str) and isinstance(v, str) and k.strip() and v.strip():
                out["source_to_agent"][k.strip()] = v.strip()
    if isinstance(src.get("source_guard"), dict):
        for k, v in src["source_guard"].items():
            if isinstance(k, str) and isinstance(v, str) and k.strip():
                out["source_guard"][k.strip()] = str(v).strip()
    MAPPING_FILE.parent.mkdir(parents=True, exist_ok=True)
    JSON_STORE.write(out)
    return out
