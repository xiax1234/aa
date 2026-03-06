"""智能体编排配置存储（按智能体维度：人设、绑定数据/知识/技能）。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from marsagent.utils.json_store import SafeJsonStore
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

CONFIG_FILE = Path("config_data/agent_configs.json")
JSON_STORE = SafeJsonStore(CONFIG_FILE)


def _ensure_dir() -> None:
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)


def load_all() -> dict[str, dict[str, Any]]:
    """加载所有智能体配置。"""
    _ensure_dir()
    data = JSON_STORE.read(default={})
    if isinstance(data, dict):
        return data
    return {}


def save_all(configs: dict[str, dict[str, Any]]) -> None:
    """保存所有智能体配置。"""
    _ensure_dir()
    JSON_STORE.write(configs)


def get_config(agent_name: str) -> dict[str, Any]:
    """获取单个智能体的配置，不存在则返回默认空配置。"""
    all_c = load_all()
    return all_c.get(agent_name) or _default_config()


def set_config(agent_name: str, config: dict[str, Any]) -> dict[str, Any]:
    """设置单个智能体配置，返回合并后的配置。"""
    all_c = load_all()
    merged = _default_config()
    merged.update(all_c.get(agent_name) or {})
    merged.update({k: v for k, v in config.items() if k in merged})
    all_c[agent_name] = merged
    save_all(all_c)
    return merged


def _default_config() -> dict[str, Any]:
    return {
        "system_prompt": "",
        "llm_model_id": "",
        "llm_multimodal_enabled": False,
        "skills": [],
        "datasource_notes": {},
        "bound_datasources": [],
        "bound_apaas": [],
        "bound_mcp": [],
        "bound_browser": [],
        "bound_knowledge": [],
    }
