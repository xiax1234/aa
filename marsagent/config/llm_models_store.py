"""大模型配置持久化存储。支持从 config_data/llm_models.json 读写，供大模型管理页与 model_registry 使用。

支持多种模型类型：
- chat: 对话模型（默认）
- vision: 视觉/图生文模型
- image: 文生图模型
- coding: 编码模型
- embedding: 向量嵌入模型
- stt: 语音转文字模型
- tts: 文字转语音模型
"""

from __future__ import annotations

import json
from pathlib import Path
from threading import Lock
from typing import Any

from marsagent.utils.logger import get_logger
from marsagent.utils.error_codes import classify_external_error, get_fix_suggestion, get_user_message

logger = get_logger(__name__)

CONFIG_DIR = Path("config_data")
STORE_FILE = CONFIG_DIR / "llm_models.json"
_DEFAULT_ACTIVE = "jiekou-opus46"

_LOCK = Lock()

# 固定内置模型类型，避免历史配置误写导致测试走错端点
_BUILTIN_MODEL_TYPE_BY_ID = {
    "qwen-dashscope": "chat",
    "jiekou-opus46": "chat",
    "jiekou-vision": "vision",
    "jiekou-image": "image",
    "jiekou-nano-banana": "image",
    "jiekou-video": "video",
    "jiekou-coding": "coding",
}

_BUILTIN_MODEL_NAME_MIGRATIONS = {
    # 历史错误模板兜底：自动修正为文档中的真实模型名
    "jiekou-nano-banana": {
        "nano-banana": "nano-banana-pro-light-t2i",
    },
}


def _infer_model_type(model_id: str, item: dict[str, Any]) -> str:
    """尽量从 model_id/名称推断模型类型，避免历史数据缺失 model_type。"""
    fixed = _BUILTIN_MODEL_TYPE_BY_ID.get((model_id or "").strip())
    if fixed:
        return fixed
    mt = str(item.get("model_type") or "").strip()
    if mt in MODEL_TYPES and mt != "chat":
        return mt
    mid = (model_id or "").lower()
    name = str(item.get("model_name") or "").lower()
    model = str(item.get("model") or "").lower()
    text = f"{mid} {name} {model}"
    if any(k in text for k in ("文生图", "image", "gpt-image")):
        return "image"
    if any(k in text for k in ("文生视频", "video", "kling")):
        return "video"
    if any(k in text for k in ("视觉", "vision", "vl")):
        return "vision"
    if any(k in text for k in ("代码", "coding", "codex")):
        return "coding"
    return "chat"

# 模型类型定义（含图文/文图/文生视频/代码等）
MODEL_TYPES = {
    "chat": {"label": "对话模型", "description": "通用对话、推理、分析", "icon": "💬"},
    "vision": {"label": "视觉模型", "description": "图片理解、OCR、图生文（图文生成）", "icon": "👁️"},
    "image": {"label": "文生图模型", "description": "根据文字描述生成图片（文图生成）", "icon": "🎨"},
    "video": {"label": "文生视频", "description": "根据文字或图片生成视频", "icon": "🎬"},
    "coding": {"label": "编码模型", "description": "代码生成、补全、审查（代码编写）", "icon": "💻"},
    "embedding": {"label": "向量模型", "description": "文本向量化、语义搜索", "icon": "🔢"},
    "stt": {"label": "语音转文字", "description": "语音识别、音频转写", "icon": "🎤"},
    "tts": {"label": "文字转语音", "description": "语音合成、朗读", "icon": "🔊"},
}

# 初始默认模型：千问（DashScope）与 Opus 4.6（接口AI）；model 为 API 请求用的模型 id
_DEFAULT_MODELS: dict[str, dict[str, Any]] = {
    "qwen-dashscope": {
        "model_id": "qwen-dashscope",
        "model_name": "通义千问 (DashScope)",
        "model": "qwen-plus",
        "provider": "openai",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "api_key": "",
        "max_tokens": 4096,
        "temperature": 0.1,
        "supports_multimodal": True,
        "model_type": "chat",
        "status": "active",
    },
    "jiekou-opus46": {
        "model_id": "jiekou-opus46",
        "model_name": "Claude Opus 4.6 (接口AI)",
        "model": "claude-opus-4-6",
        "provider": "openai",
        "base_url": "https://api.jiekou.ai/openai/v1",
        "api_key": "",
        "max_tokens": 4096,
        "temperature": 0.1,
        "supports_multimodal": True,
        "model_type": "chat",
        "status": "active",
    },
    # 接口AI 图文/文图/文生视频/代码 主流模型（鉴权：Authorization: Bearer <API Key>，见 https://docs.jiekou.ai/docs/models/reference-authentication）
    "jiekou-vision": {
        "model_id": "jiekou-vision",
        "model_name": "通义千问 VL 视觉 (接口AI)",
        "model": "qwen/qwen2.5-vl-72b-instruct",
        "provider": "openai",
        "base_url": "https://api.jiekou.ai/openai/v1",
        "api_key": "",
        "max_tokens": 4096,
        "temperature": 0.1,
        "supports_multimodal": True,
        "model_type": "vision",
        "status": "inactive",
    },
    "jiekou-image": {
        "model_id": "jiekou-image",
        "model_name": "GPT 文生图 (接口AI)",
        "model": "gpt-image-1",
        "provider": "openai",
        "base_url": "https://api.jiekou.ai/openai/v1",
        "api_key": "",
        "max_tokens": 1024,
        "temperature": 0.0,
        "supports_multimodal": False,
        "model_type": "image",
        "status": "inactive",
    },
    "jiekou-nano-banana": {
        "model_id": "jiekou-nano-banana",
        "model_name": "Nano Banana 文生图 (接口AI)",
        "model": "nano-banana-pro-light-t2i",
        "provider": "openai",
        "base_url": "https://api.jiekou.ai/v3",
        "api_key": "",
        "max_tokens": 1024,
        "temperature": 0.0,
        "supports_multimodal": False,
        "model_type": "image",
        "status": "inactive",
    },
    "jiekou-video": {
        "model_id": "jiekou-video",
        "model_name": "Kling V2.6 Pro 文生视频 (接口AI)",
        "model": "kling-v2.6-pro-t2v",
        "provider": "openai",
        "base_url": "https://api.jiekou.ai/openai/v1",
        "api_key": "",
        "max_tokens": 1024,
        "temperature": 0.0,
        "supports_multimodal": False,
        "model_type": "video",
        "status": "inactive",
    },
    "jiekou-coding": {
        "model_id": "jiekou-coding",
        "model_name": "Codex 代码 (接口AI)",
        "model": "gpt-4o",
        "provider": "openai",
        "base_url": "https://api.jiekou.ai/openai/v1",
        "api_key": "",
        "max_tokens": 8192,
        "temperature": 0.1,
        "supports_multimodal": False,
        "model_type": "coding",
        "status": "inactive",
    },
}


def _mask_api_key(key: str | None) -> str:
    if not key or len(key) < 8:
        return "***" if key else ""
    return f"{key[:6]}***{key[-4:]}" if len(key) > 10 else "***"


def _bootstrap_from_settings() -> tuple[dict[str, dict[str, Any]], str]:
    """首次无文件时，用 settings.llm / embedding 填充默认模型（千问 + Opus4.6）的 api_key。"""
    from marsagent.config.settings import settings

    models = {k: dict(v) for k, v in _DEFAULT_MODELS.items()}
    base = (settings.llm.base_url or "").strip()
    key = (settings.llm.api_key or "").strip()
    model_name = (settings.llm.model or "").strip()
    active = _DEFAULT_ACTIVE
    if "jiekou.ai" in base and key:
        jiekou_base = base or "https://api.jiekou.ai/openai/v1"
        for mid, m in models.items():
            if (m.get("base_url") or "").strip().startswith("https://api.jiekou.ai"):
                m["api_key"] = key
                m["base_url"] = jiekou_base
        models["jiekou-opus46"]["model_name"] = model_name or "Claude Opus 4.6 (接口AI)"
        active = "jiekou-opus46"
    if "dashscope" in base and key:
        models["qwen-dashscope"]["api_key"] = key
        models["qwen-dashscope"]["base_url"] = base or models["qwen-dashscope"]["base_url"]
        models["qwen-dashscope"]["model_name"] = model_name or "通义千问 (DashScope)"
        if active == _DEFAULT_ACTIVE:
            active = "qwen-dashscope"
    # 若当前 LLM 不是 dashscope，仍可用 embedding 的 key 填千问
    emb_key = (getattr(settings.embedding, "api_key", None) or "").strip()
    emb_base = (getattr(settings.embedding, "base_url", None) or "").strip()
    if emb_key and "dashscope" in emb_base and not models["qwen-dashscope"].get("api_key"):
        models["qwen-dashscope"]["api_key"] = emb_key
        models["qwen-dashscope"]["base_url"] = emb_base or models["qwen-dashscope"]["base_url"]
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    _save_raw(models, active)
    return (models, active)


def _load_raw() -> tuple[dict[str, dict[str, Any]], str]:
    """从文件加载，返回 (models_dict, active_model_id)。"""
    if not STORE_FILE.exists():
        with _LOCK:
            return _bootstrap_from_settings()
    try:
        data = json.loads(STORE_FILE.read_text(encoding="utf-8"))
    except Exception as e:
        logger.warning("llm_models_store_load_failed", path=str(STORE_FILE), error=str(e))
        return (_DEFAULT_MODELS.copy(), _DEFAULT_ACTIVE)
    models = data.get("models")
    if not isinstance(models, dict):
        return (_DEFAULT_MODELS.copy(), _DEFAULT_ACTIVE)
    # 兼容历史数据：补齐/纠正 model_type
    normalized: dict[str, dict[str, Any]] = {}
    changed = False
    for mid, raw in models.items():
        row = dict(raw or {})
        # 内置模型名迁移：仅命中已知旧值时替换，不覆盖用户自定义正确值
        mig = _BUILTIN_MODEL_NAME_MIGRATIONS.get(str(mid))
        if mig:
            old_model = str(row.get("model") or "").strip()
            new_model = mig.get(old_model)
            if new_model:
                row["model"] = new_model
                changed = True
        inferred = _infer_model_type(str(mid), row)
        if str(row.get("model_type") or "").strip() != inferred:
            changed = True
        row["model_type"] = inferred
        normalized[str(mid)] = row
    models = normalized
    active = (data.get("active_model_id") or "").strip() or _DEFAULT_ACTIVE
    if active not in models:
        active = next(iter(models.keys()), _DEFAULT_ACTIVE)
        changed = True
    if changed:
        _save_raw(models, active)
    return (models, active)


def _save_raw(models: dict[str, dict[str, Any]], active_model_id: str) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    STORE_FILE.write_text(
        json.dumps({"active_model_id": active_model_id, "models": models}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    logger.info("llm_models_store_saved", path=str(STORE_FILE), count=len(models))


def _get_active_by_type(models: dict[str, dict[str, Any]], active_model_id: str) -> dict[str, str]:
    """构造各模型类型的活动模型映射。"""
    by_type: dict[str, str] = {}
    # 先用 status=active 作为历史兼容信号
    for mid, row in models.items():
        mt = _infer_model_type(mid, row)
        if str(row.get("status") or "").strip().lower() == "active" and mt not in by_type:
            by_type[mt] = mid
    # 强制 chat 使用 active_model_id（仅当它确实是 chat）
    if active_model_id in models and _infer_model_type(active_model_id, models[active_model_id]) == "chat":
        by_type["chat"] = active_model_id
    elif "chat" not in by_type:
        for mid, row in models.items():
            if _infer_model_type(mid, row) == "chat":
                by_type["chat"] = mid
                break
    # 没有的类型补首个
    for mid, row in models.items():
        mt = _infer_model_type(mid, row)
        if mt not in by_type:
            by_type[mt] = mid
    return by_type


def list_models(include_api_key: bool = False) -> list[dict[str, Any]]:
    """列出所有模型。默认不包含 api_key 明文，仅返回脱敏。"""
    with _LOCK:
        models, active = _load_raw()
        active_by_type = _get_active_by_type(models, active)
        out = []
        for mid, m in models.items():
            row = dict(m)
            mt = _infer_model_type(str(mid), row)
            row["model_type"] = mt
            row["is_active_for_type"] = active_by_type.get(mt) == mid
            if not include_api_key and "api_key" in row and row["api_key"]:
                row["api_key_masked"] = _mask_api_key(row["api_key"])
                row["api_key"] = ""
            out.append(row)
        return out


def get_active_model_id() -> str:
    with _LOCK:
        _, active = _load_raw()
        return active


def set_active_model_id(model_id: str) -> bool:
    model_id = (model_id or "").strip()
    if not model_id:
        return False
    with _LOCK:
        models, active = _load_raw()
        if model_id not in models:
            return False
        mt = _infer_model_type(model_id, models[model_id])
        # chat 仍沿用历史 active_model_id，其他类型只更新 status 标记
        if mt == "chat":
            active = model_id
        # 清同类型 active 标记
        for mid, row in models.items():
            if _infer_model_type(mid, row) == mt:
                row["status"] = "inactive"
        models[model_id]["status"] = "active"
        _save_raw(models, active)
        return True


def get_active_model_ids_by_type() -> dict[str, str]:
    with _LOCK:
        models, active = _load_raw()
        return _get_active_by_type(models, active)


def get_model_config(model_id: str | None = None) -> dict[str, Any]:
    with _LOCK:
        models, active = _load_raw()
        # 兼容：未指定时仍取 chat 活动模型；若显式传了 model_id 则直接取
        mid = (model_id or active or _DEFAULT_ACTIVE).strip()
        if mid in models:
            return dict(models[mid])
        return dict(models.get(active) or next(iter(models.values()), {}))


def add_or_update_model(
    model_id: str,
    model_name: str,
    base_url: str,
    api_key: str = "",
    provider: str = "openai",
    model: str = "",
    max_tokens: int = 4096,
    temperature: float = 0.1,
    supports_multimodal: bool = True,
    model_type: str = "chat",
    status: str = "active",
) -> dict[str, Any]:
    """新增或更新一个模型。若 api_key 为空则保留原值。model 为 API 请求用的模型 id，缺省用 model_name。

    Args:
        model_type: 模型类型，可选值: chat, vision, image, video, coding, embedding, stt, tts。默认 chat。
    """
    model_id = (model_id or "").strip()
    model_name = (model_name or "").strip()
    base_url = (base_url or "").strip()
    if not model_id or not model_name or not base_url:
        raise ValueError("model_id、model_name、base_url 必填")
    resolved_type = (model_type or "chat").strip()
    if resolved_type not in MODEL_TYPES:
        resolved_type = "chat"
    with _LOCK:
        models, active = _load_raw()
        existing = models.get(model_id) or {}
        new_key = (api_key or "").strip() or existing.get("api_key") or ""
        api_model = (model or "").strip() or model_name
        models[model_id] = {
            "model_id": model_id,
            "model_name": model_name,
            "model": api_model,
            "provider": provider or "openai",
            "base_url": base_url,
            "api_key": new_key,
            "max_tokens": int(max_tokens) if max_tokens else 4096,
            "temperature": float(temperature) if temperature is not None else 0.1,
            "supports_multimodal": bool(supports_multimodal),
            "model_type": resolved_type,
            "status": (status or "active").strip() or "active",
        }
        if active not in models:
            active = model_id
        _save_raw(models, active)
        row = dict(models[model_id])
        row["api_key"] = ""
        row["api_key_masked"] = _mask_api_key(new_key) if new_key else ""
        return row


def delete_model(model_id: str) -> bool:
    model_id = (model_id or "").strip()
    if not model_id:
        return False
    with _LOCK:
        models, active = _load_raw()
        if model_id not in models:
            return False
        models.pop(model_id)
        if active == model_id:
            active = next(iter(models.keys()), _DEFAULT_ACTIVE)
        _save_raw(models, active)
        return True


def test_model_connectivity(model_id: str | None = None) -> dict[str, Any]:
    """测试指定模型的联通性。根据模型类型选择不同的测试端点。返回 { "ok": bool, "message": str }。"""
    def _ok(message: str) -> dict[str, Any]:
        return {"ok": True, "message": message, "error_code": None}

    def _fail(
        message: str,
        *,
        status_code: int | None = None,
        raw: str = "",
        fix_suggestion: str | None = None,
    ) -> dict[str, Any]:
        code = classify_external_error(status_code, f"{message} {raw}")
        out: dict[str, Any] = {
            "ok": False,
            "message": message,
            "error_code": code,
            "status_code": status_code,
            "raw_error": (raw or "")[:400],
        }
        user_msg = get_user_message(code)
        if user_msg != message:
            out["user_message"] = user_msg
        suggestion = fix_suggestion or get_fix_suggestion(code)
        if suggestion:
            out["fix_suggestion"] = suggestion
        return out

    cfg = get_model_config(model_id)
    base_url = (cfg.get("base_url") or "").rstrip("/")
    api_key = (cfg.get("api_key") or "").strip()
    model_name = (cfg.get("model") or cfg.get("model_name") or cfg.get("model_id") or "").strip()
    model_type = (cfg.get("model_type") or "chat").strip()
    if not base_url or not api_key:
        return _fail("缺少 base_url 或 api_key", status_code=400)

    # 根据模型类型构建测试请求
    try:
        import httpx

        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        is_v3_image = False

        if model_type == "embedding":
            # Embedding 模型测试 /embeddings 端点
            url = f"{base_url}/embeddings" if "/v1" in base_url else f"{base_url}/v1/embeddings"
            payload = {"model": model_name, "input": "test"}
        elif model_type == "image":
            # 文生图模型：兼容 OpenAI /images/generations 与接口AI /v3/{model}
            is_v3_image = ("/v3" in base_url.lower()) and ("openai" not in base_url.lower())
            if is_v3_image:
                url = f"{base_url}/{model_name}"
                nano = "nano-banana" in model_name.lower()
                payload = {"prompt": "a white dot", "size": "1x1" if nano else "2048x2048"}
            else:
                url = f"{base_url}/images/generations" if "/v1" in base_url else f"{base_url}/v1/images/generations"
                payload = {"model": model_name, "prompt": "a white dot", "n": 1, "size": "256x256"}
        elif model_type == "stt":
            # 语音转文字：仅测试端点可达性（GET /models）
            url = f"{base_url}/models" if "/v1" in base_url else f"{base_url}/v1/models"
            with httpx.Client(timeout=15.0, trust_env=False, proxy=None) as client:
                r = client.get(url, headers={"Authorization": f"Bearer {api_key}"})
            if r.status_code == 200:
                return _ok(f"连接成功（STT 端点可达，模型: {model_name}）")
            return _fail(f"HTTP {r.status_code}: {r.text[:200]}", status_code=r.status_code, raw=r.text)
        elif model_type == "tts":
            # TTS：仅测试端点可达性（GET /models）
            url = f"{base_url}/models" if "/v1" in base_url else f"{base_url}/v1/models"
            with httpx.Client(timeout=15.0, trust_env=False, proxy=None) as client:
                r = client.get(url, headers={"Authorization": f"Bearer {api_key}"})
            if r.status_code == 200:
                return _ok(f"连接成功（TTS 端点可达，模型: {model_name}）")
            return _fail(f"HTTP {r.status_code}: {r.text[:200]}", status_code=r.status_code, raw=r.text)
        elif model_type == "video":
            # 文生视频：接口AI 为异步任务，仅测试鉴权与端点可达（GET /models）
            url = f"{base_url}/models" if "/v1" in base_url else f"{base_url}/v1/models"
            with httpx.Client(timeout=15.0, trust_env=False, proxy=None) as client:
                r = client.get(url, headers={"Authorization": f"Bearer {api_key}"})
            if r.status_code == 200:
                return _ok(f"连接成功（文生视频端点可达，模型: {model_name}）")
            return _fail(f"HTTP {r.status_code}: {r.text[:200]}", status_code=r.status_code, raw=r.text)
        else:
            # chat / vision / coding 均走 chat/completions
            url = f"{base_url}/chat/completions" if "/v1" in base_url else f"{base_url}/v1/chat/completions"
            payload = {
                "model": model_name,
                "messages": [{"role": "user", "content": "Hi"}],
                "max_tokens": 5,
            }

        # 图片生成接口可能耗时较长（队列/生成/回传），给更宽松超时
        # trust_env=False + proxy=None：避免 HTTP_PROXY/HTTPS_PROXY 导致 SSL UNEXPECTED_EOF（代理拦截 HTTPS 时常见）
        timeout = httpx.Timeout(connect=10.0, read=90.0, write=30.0, pool=10.0) if model_type == "image" else 15.0
        with httpx.Client(timeout=timeout, trust_env=False, proxy=None) as client:
            r = client.post(url, headers=headers, json=payload)
            # 接口AI /v3 文生图：不同模型 size 枚举不同，若命中 size 校验失败则自动回退一次
            if model_type == "image" and is_v3_image and r.status_code == 400 and "/size" in (r.text or ""):
                payload["size"] = "1x1"
                r = client.post(url, headers=headers, json=payload)
        if r.status_code == 200:
            type_label = MODEL_TYPES.get(model_type, {}).get("label", model_type)
            return _ok(f"连接成功（{type_label}）")
        if model_type == "image" and r.status_code == 404:
            return _fail(
                (
                    f"HTTP 404: 文生图模型不可用（model={model_name}）。"
                    "该渠道通常未开通此模型或模型名不支持；请在「编辑」里改为该渠道实际可用的文生图模型。"
                ),
                status_code=404,
                raw=r.text,
            )
        return _fail(f"HTTP {r.status_code}: {r.text[:200]}", status_code=r.status_code, raw=r.text)
    except httpx.ReadTimeout:
        if model_type == "image":
            return _fail(
                "图片生成测试超时（>90s）。模型可能排队中或响应较慢，请稍后重试，或直接在对话里发起一次文生图请求验证。",
                status_code=504,
            )
        return _fail("请求超时，请稍后重试", status_code=504)
    except Exception as e:
        err_msg = str(e) or "请求失败"
        # 保留原始错误信息供用户排查（连接被拒绝、DNS 失败、SSL 等）
        ssl_hint = None
        if any(k in err_msg.lower() for k in ("ssl", "unexpected_eof", "eof occurred", "protocol", "_ssl.c")):
            ssl_hint = (
                "SSL/代理导致连接中断。请尝试：1) 关闭 VPN 或系统代理后再试；"
                "2) 启动服务前执行 unset HTTP_PROXY HTTPS_PROXY ALL_PROXY；"
                "3) 确认本机 curl 能访问目标 API。"
            )
        return _fail(err_msg, raw=err_msg, fix_suggestion=ssl_hint)


def list_models_by_type(model_type: str, include_api_key: bool = False) -> list[dict[str, Any]]:
    """按模型类型筛选模型列表。"""
    all_models = list_models(include_api_key=include_api_key)
    if not model_type or model_type == "all":
        return all_models
    return [m for m in all_models if (m.get("model_type") or "chat") == model_type]


def get_model_types() -> dict[str, dict[str, str]]:
    """返回所有支持的模型类型定义。"""
    return dict(MODEL_TYPES)


def get_registry_for_llm() -> tuple[dict[str, dict[str, Any]], str]:
    """供 model_registry 使用：返回 (models_dict, active_id)。"""
    with _LOCK:
        return _load_raw()


def ensure_bootstrap() -> None:
    """若 store 不存在则从 settings 初始化；若已存在则合并缺失的默认模型（如新增的 vision/image/video/coding），便于已有用户看到新类型。"""
    with _LOCK:
        if not STORE_FILE.exists():
            _bootstrap_from_settings()
            return
        # 合并缺失的默认模型，不覆盖已有配置
        try:
            data = json.loads(STORE_FILE.read_text(encoding="utf-8"))
            models = data.get("models")
            active = (data.get("active_model_id") or "").strip() or _DEFAULT_ACTIVE
            if not isinstance(models, dict):
                return
            merged = False
            # 若已有任意接口AI 模型的 api_key，新合并的 jiekou-* 模型直接复用，实现“直接注册”
            jiekou_key = ""
            for m in models.values():
                if (m.get("base_url") or "").strip().startswith("https://api.jiekou.ai") and (m.get("api_key") or "").strip():
                    jiekou_key = (m.get("api_key") or "").strip()
                    break
            for mid, default in _DEFAULT_MODELS.items():
                if mid not in models:
                    models[mid] = dict(default)
                    if jiekou_key and (default.get("base_url") or "").strip().startswith("https://api.jiekou.ai"):
                        models[mid]["api_key"] = jiekou_key
                    merged = True
            if merged:
                _save_raw(models, active)
        except Exception as e:
            logger.warning("llm_models_store_merge_defaults_failed", error=str(e))
