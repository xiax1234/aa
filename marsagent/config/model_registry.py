"""最小版模型注册中心。优先从大模型管理 store (config_data/llm_models.json) 读取，否则回退到环境变量。"""

from __future__ import annotations

import json
import os
from pathlib import Path
from threading import Lock
from typing import Any

from marsagent.config.settings import settings

_LOCK = Lock()
_DEFAULT_MODEL_ID = "default"
_ENV_REGISTRY = "MARS_MODEL_REGISTRY_JSON"
_ENV_ACTIVE = "MARS_LLM_ACTIVE_MODEL_ID"
_STORE_FILE = Path("config_data/llm_models.json")


def _load_registry_from_env() -> dict[str, dict[str, Any]]:
    raw = (os.environ.get(_ENV_REGISTRY) or "").strip()
    if not raw:
        return _default_registry()
    try:
        data = json.loads(raw)
    except Exception:
        return _default_registry()
    if not isinstance(data, list):
        return _default_registry()
    result: dict[str, dict[str, Any]] = {}
    for item in data:
        if not isinstance(item, dict):
            continue
        model_id = str(item.get("model_id") or "").strip()
        model_name = str(item.get("model_name") or "").strip()
        if not model_id or not model_name:
            continue
        result[model_id] = {
            "model_id": model_id,
            "provider": item.get("provider") or "openai",
            "model_name": model_name,
            "model": item.get("model") or model_name,
            "api_key": item.get("api_key") or settings.llm.api_key,
            "base_url": item.get("base_url") or settings.llm.base_url,
            "max_tokens": int(item.get("max_tokens") or settings.llm.max_tokens),
            "temperature": float(item.get("temperature") or settings.llm.temperature),
            "supports_multimodal": bool(item.get("supports_multimodal", True)),
            "status": item.get("status") or "active",
        }
    return result or _default_registry()


def _use_store() -> bool:
    return _STORE_FILE.exists()


def _default_registry() -> dict[str, dict[str, Any]]:
    return {
        _DEFAULT_MODEL_ID: {
            "model_id": _DEFAULT_MODEL_ID,
            "provider": settings.llm.provider or "openai",
            "model_name": settings.llm.model,
            "model": settings.llm.model,
            "api_key": settings.llm.api_key,
            "base_url": settings.llm.base_url,
            "max_tokens": settings.llm.max_tokens,
            "temperature": settings.llm.temperature,
            "supports_multimodal": True,
            "status": "active",
        }
    }


# 非 store 时使用的内存状态（仅 env 回退路径）
_REGISTRY = _load_registry_from_env()
_ACTIVE_MODEL_ID = (os.environ.get(_ENV_ACTIVE) or _DEFAULT_MODEL_ID).strip() or _DEFAULT_MODEL_ID
if _ACTIVE_MODEL_ID not in _REGISTRY:
    _ACTIVE_MODEL_ID = next(iter(_REGISTRY.keys()))


def list_models() -> list[dict[str, Any]]:
    if _use_store():
        from marsagent.config.llm_models_store import list_models as store_list

        return store_list(include_api_key=False)
    with _LOCK:
        return [dict(v) for v in _REGISTRY.values()]


def get_active_model_id() -> str:
    if _use_store():
        from marsagent.config.llm_models_store import get_active_model_id as store_active

        return store_active()
    with _LOCK:
        return _ACTIVE_MODEL_ID


def set_active_model_id(model_id: str) -> bool:
    if _use_store():
        from marsagent.config.llm_models_store import set_active_model_id as store_set_active

        return store_set_active(model_id)
    model_id = (model_id or "").strip()
    if not model_id:
        return False
    with _LOCK:
        if model_id not in _REGISTRY:
            return False
        global _ACTIVE_MODEL_ID
        _ACTIVE_MODEL_ID = model_id
        return True


def get_model_config(model_id: str | None = None) -> dict[str, Any]:
    if _use_store():
        from marsagent.config.llm_models_store import get_model_config as store_config

        return store_config(model_id)
    with _LOCK:
        mid = (model_id or _ACTIVE_MODEL_ID or _DEFAULT_MODEL_ID).strip()
        if mid in _REGISTRY:
            return dict(_REGISTRY[mid])
        return dict(_REGISTRY.get(_DEFAULT_MODEL_ID) or next(iter(_REGISTRY.values())))
