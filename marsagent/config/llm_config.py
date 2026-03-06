"""LLM 模型初始化配置。"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar, Token
from functools import lru_cache
import math
import time
from typing import Any

import httpx
from chromadb.api.types import Documents, Embeddings, EmbeddingFunction
from langchain_openai import ChatOpenAI

from marsagent.config.model_registry import get_active_model_id, get_model_config, list_models
from marsagent.config.model_usage_audit_store import detect_sensitive_types, model_usage_audit_store
from marsagent.config.settings import settings
from marsagent.utils.llm_cache import llm_cache
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

_CTX_MODEL_ID: ContextVar[str | None] = ContextVar("llm_ctx_model_id", default=None)
_CTX_MULTIMODAL_REQUIRED: ContextVar[bool | None] = ContextVar("llm_ctx_multimodal_required", default=None)
_CTX_AUDIT_META: ContextVar[dict[str, Any] | None] = ContextVar("llm_ctx_audit_meta", default=None)


class LocalHashEmbeddingFunction(EmbeddingFunction[Documents]):
    """本地纯 Python Embedding 函数，避免外部网络与模型下载依赖。

    算法思路：
    - 将文本按字节遍历，做一个简单的字符频率哈希到固定维度向量
    - 最后做 L2 归一化，得到一个可以用于余弦相似度的向量
    - 完全在本地运行，不依赖 onnxruntime / tokenizers / tqdm 等包，也不会访问网络或写入用户家目录缓存
    """

    def __init__(self, dim: int = 256) -> None:
        self.dim = max(32, dim)

    def __call__(self, input: Documents) -> Embeddings:
        embeddings: Embeddings = []
        for doc in input:
            text = doc or ""
            # 统一到 bytes，按字节做简单的 bag-of-bytes
            data = text.encode("utf-8", errors="ignore")
            vec = [0.0] * self.dim
            for b in data:
                vec[b % self.dim] += 1.0
            # L2 归一化，避免长度差异影响过大
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            embeddings.append([v / norm for v in vec])
        return embeddings


@lru_cache(maxsize=1)
def get_embedding_function() -> Any:
    """获取 Embedding 函数实例（ChromaDB 格式）。

    优先使用 ChromaDB 原生的 OpenAIEmbeddingFunction，支持 DashScope 等兼容接口。
    如果未配置 API Key，则回退为本地纯 Python 的 LocalHashEmbeddingFunction，
    避免在某些环境下默认 ONNX 模型需要访问网络或写入 ~/.cache 导致的权限/连接错误。
    """
    cfg = settings.embedding
    if cfg.api_key:
        from chromadb.utils.embedding_functions import OpenAIEmbeddingFunction

        kwargs: dict[str, Any] = {
            "api_key": cfg.api_key,
            "model_name": cfg.model,
        }
        if cfg.base_url:
            kwargs["api_base"] = cfg.base_url
        return OpenAIEmbeddingFunction(**kwargs)

    # 本地降级方案：不依赖外部服务或模型下载
    return LocalHashEmbeddingFunction()


def _make_llm_http_clients() -> tuple[httpx.Client, httpx.AsyncClient]:
    """创建不继承环境代理的 httpx 客户端，与模型连通性测试行为一致，避免代理导致 Connection error。"""
    timeout = httpx.Timeout(connect=15.0, read=120.0, write=60.0, pool=60.0)
    sync_client = httpx.Client(timeout=timeout, trust_env=False)
    async_client = httpx.AsyncClient(timeout=timeout, trust_env=False)
    return sync_client, async_client


@lru_cache(maxsize=32)
def _get_llm_cached(resolved_model_id: str, temperature: float | None) -> ChatOpenAI:
    cfg = get_model_config(resolved_model_id)
    temp = temperature if temperature is not None else float(cfg.get("temperature") or settings.llm.temperature)
    http_client, http_async_client = _make_llm_http_clients()
    return ChatOpenAI(
        model=cfg.get("model") or cfg.get("model_name") or settings.llm.model,
        api_key=cfg.get("api_key") or settings.llm.api_key,
        base_url=cfg.get("base_url") or settings.llm.base_url,
        temperature=temp,
        max_tokens=int(cfg.get("max_tokens") or settings.llm.max_tokens),
        http_client=http_client,
        http_async_client=http_async_client,
    )


def _extract_text_from_messages(messages: Any) -> str:
    parts: list[str] = []
    if isinstance(messages, (list, tuple)):
        for m in messages:
            if hasattr(m, "content"):
                parts.append(str(getattr(m, "content") or ""))
            elif isinstance(m, dict):
                parts.append(str(m.get("content") or ""))
            else:
                parts.append(str(m))
    elif hasattr(messages, "content"):
        parts.append(str(getattr(messages, "content") or ""))
    elif messages is not None:
        parts.append(str(messages))
    return "\n".join(p for p in parts if p).strip()


def _extract_text_from_response(resp: Any) -> str:
    if hasattr(resp, "content"):
        return str(getattr(resp, "content") or "")
    if isinstance(resp, dict):
        return str(resp.get("content") or "")
    return str(resp or "")


def _extract_usage_tokens(resp: Any) -> tuple[int, int, int]:
    prompt = completion = total = 0
    usage_meta = getattr(resp, "usage_metadata", None)
    if isinstance(usage_meta, dict):
        prompt = int(usage_meta.get("input_tokens") or usage_meta.get("prompt_tokens") or 0)
        completion = int(usage_meta.get("output_tokens") or usage_meta.get("completion_tokens") or 0)
        total = int(usage_meta.get("total_tokens") or 0)
    response_meta = getattr(resp, "response_metadata", None)
    if isinstance(response_meta, dict):
        token_usage = response_meta.get("token_usage")
        if isinstance(token_usage, dict):
            prompt = prompt or int(token_usage.get("prompt_tokens") or 0)
            completion = completion or int(token_usage.get("completion_tokens") or 0)
            total = total or int(token_usage.get("total_tokens") or 0)
    if total <= 0:
        total = max(0, prompt + completion)
    return (prompt, completion, total)


class AuditedChatModel:
    """对 ChatOpenAI 做最小代理，统一记录模型调用审计。"""

    def __init__(self, inner: ChatOpenAI, resolved_model_id: str) -> None:
        self._inner = inner
        self._resolved_model_id = resolved_model_id

    def __getattr__(self, item: str) -> Any:
        return getattr(self._inner, item)

    def _audit(self, *, messages: Any, response: Any = None, error: Exception | None = None, latency_ms: int = 0) -> None:
        cfg = get_model_config(self._resolved_model_id)
        req_text = _extract_text_from_messages(messages)
        resp_text = _extract_text_from_response(response) if error is None else ""
        input_sensitive_types = detect_sensitive_types(req_text)
        output_sensitive_types = detect_sensitive_types(resp_text)
        prompt_tokens, completion_tokens, total_tokens = _extract_usage_tokens(response) if error is None else (0, 0, 0)
        audit_meta = _CTX_AUDIT_META.get() or {}
        sensitive_types = sorted(set(input_sensitive_types + output_sensitive_types))
        model_usage_audit_store.add(
            {
                "model_id": self._resolved_model_id,
                "model_name": str(cfg.get("model_name") or cfg.get("model") or ""),
                "provider": str(cfg.get("provider") or ""),
                "base_url": str(cfg.get("base_url") or ""),
                "session_id": str(audit_meta.get("session_id") or ""),
                "trace_id": str(audit_meta.get("trace_id") or ""),
                "channel": str(audit_meta.get("channel") or ""),
                "user_id": str(audit_meta.get("user_id") or ""),
                "username": str(audit_meta.get("username") or ""),
                "agent_name": str(audit_meta.get("agent_name") or ""),
                "success": error is None,
                "latency_ms": int(latency_ms),
                "prompt_chars": len(req_text),
                "response_chars": len(resp_text),
                "prompt_tokens": int(prompt_tokens),
                "completion_tokens": int(completion_tokens),
                "total_tokens": int(total_tokens),
                "error_code": type(error).__name__ if error else "",
                "sensitive_input": bool(input_sensitive_types),
                "sensitive_output": bool(output_sensitive_types),
                "sensitive_types": sensitive_types,
            }
        )

    async def ainvoke(self, messages: Any, *args: Any, **kwargs: Any) -> Any:
        temperature = kwargs.get("temperature", getattr(self._inner, "temperature", None))
        cache_key = ""
        if llm_cache.should_cache(temperature=temperature):
            cache_key, cached = llm_cache.get_or_none(
                model_id=self._resolved_model_id,
                messages=messages,
                temperature=temperature,
                kwargs=kwargs,
            )
            if cached is not None:
                return cached

        start = time.perf_counter()
        try:
            resp = await self._inner.ainvoke(messages, *args, **kwargs)
            self._audit(messages=messages, response=resp, latency_ms=int((time.perf_counter() - start) * 1000))
            if cache_key:
                llm_cache.set(cache_key, _extract_text_from_response(resp))
            return resp
        except Exception as e:
            self._audit(messages=messages, error=e, latency_ms=int((time.perf_counter() - start) * 1000))
            raise

    def invoke(self, messages: Any, *args: Any, **kwargs: Any) -> Any:
        temperature = kwargs.get("temperature", getattr(self._inner, "temperature", None))
        cache_key = ""
        if llm_cache.should_cache(temperature=temperature):
            cache_key, cached = llm_cache.get_or_none(
                model_id=self._resolved_model_id,
                messages=messages,
                temperature=temperature,
                kwargs=kwargs,
            )
            if cached is not None:
                return cached

        start = time.perf_counter()
        try:
            resp = self._inner.invoke(messages, *args, **kwargs)
            self._audit(messages=messages, response=resp, latency_ms=int((time.perf_counter() - start) * 1000))
            if cache_key:
                llm_cache.set(cache_key, _extract_text_from_response(resp))
            return resp
        except Exception as e:
            self._audit(messages=messages, error=e, latency_ms=int((time.perf_counter() - start) * 1000))
            raise


def _resolve_model_id_with_multimodal(model_id: str | None, multimodal_required: bool | None) -> str:
    candidate = (model_id or get_active_model_id()).strip()
    cfg = get_model_config(candidate)
    if not multimodal_required:
        return candidate
    if bool(cfg.get("supports_multimodal", True)):
        return candidate

    for item in list_models():
        if bool(item.get("supports_multimodal", True)):
            fallback = str(item.get("model_id") or "").strip()
            if fallback:
                logger.warning(
                    "llm_model_fallback_multimodal",
                    requested_model=candidate,
                    fallback_model=fallback,
                )
                return fallback
    logger.warning("llm_model_multimodal_not_supported", requested_model=candidate)
    return candidate


@contextmanager
def llm_request_context(*, model_id: str | None = None, multimodal_required: bool | None = None):
    token_model: Token[str | None] | None = None
    token_mm: Token[bool | None] | None = None
    try:
        token_model = _CTX_MODEL_ID.set((model_id or "").strip() or None)
        token_mm = _CTX_MULTIMODAL_REQUIRED.set(multimodal_required)
        yield
    finally:
        if token_model is not None:
            _CTX_MODEL_ID.reset(token_model)
        if token_mm is not None:
            _CTX_MULTIMODAL_REQUIRED.reset(token_mm)


@contextmanager
def llm_audit_context(
    *,
    user_id: str | None = None,
    username: str | None = None,
    session_id: str | None = None,
    trace_id: str | None = None,
    channel: str | None = None,
    agent_name: str | None = None,
):
    current = dict(_CTX_AUDIT_META.get() or {})
    if user_id is not None:
        current["user_id"] = str(user_id or "")
    if username is not None:
        current["username"] = str(username or "")
    if session_id is not None:
        current["session_id"] = str(session_id or "")
    if trace_id is not None:
        current["trace_id"] = str(trace_id or "")
    if channel is not None:
        current["channel"] = str(channel or "")
    if agent_name is not None:
        current["agent_name"] = str(agent_name or "")
    token = _CTX_AUDIT_META.set(current)
    try:
        yield
    finally:
        _CTX_AUDIT_META.reset(token)


def get_llm(
    temperature: float | None = None,
    model_id: str | None = None,
    multimodal_required: bool | None = None,
) -> ChatOpenAI:
    """获取 LLM 实例（支持最小版 model registry 选择）。"""
    requested_model_id = (model_id or _CTX_MODEL_ID.get() or get_active_model_id()).strip()
    requested_mm = _CTX_MULTIMODAL_REQUIRED.get() if multimodal_required is None else multimodal_required
    resolved_model_id = _resolve_model_id_with_multimodal(requested_model_id, requested_mm)
    return AuditedChatModel(_get_llm_cached(resolved_model_id, temperature), resolved_model_id)  # type: ignore[return-value]


def get_llm_uncached(
    temperature: float = 0.1,
    model_id: str | None = None,
    multimodal_required: bool | None = None,
) -> ChatOpenAI:
    """获取新的 LLM 实例（不缓存）。"""
    requested_model_id = (model_id or _CTX_MODEL_ID.get() or get_active_model_id()).strip()
    requested_mm = _CTX_MULTIMODAL_REQUIRED.get() if multimodal_required is None else multimodal_required
    resolved_model_id = _resolve_model_id_with_multimodal(requested_model_id, requested_mm)
    cfg = get_model_config(resolved_model_id)
    http_client, http_async_client = _make_llm_http_clients()
    inner = ChatOpenAI(
        model=cfg.get("model") or cfg.get("model_name") or settings.llm.model,
        api_key=cfg.get("api_key") or settings.llm.api_key,
        base_url=cfg.get("base_url") or settings.llm.base_url,
        temperature=temperature,
        max_tokens=int(cfg.get("max_tokens") or settings.llm.max_tokens),
        http_client=http_client,
        http_async_client=http_async_client,
    )
    return AuditedChatModel(inner, resolved_model_id)  # type: ignore[return-value]


def reset_llm_cache() -> None:
    _get_llm_cached.cache_clear()
