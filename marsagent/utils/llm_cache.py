"""LLM 调用缓存。"""

from __future__ import annotations

import hashlib
import json
import time
from typing import Any

from marsagent.config.settings import settings


class CachedLLMResponse:
    def __init__(self, content: str, metadata: dict[str, Any] | None = None) -> None:
        self.content = content
        self.usage_metadata = {}
        self.response_metadata = {}
        self.metadata = metadata or {"cache_hit": True}


class LLMCache:
    def __init__(self) -> None:
        self._store: dict[str, tuple[float, str]] = {}
        self._hits = 0
        self._miss = 0

    @staticmethod
    def _message_text(messages: Any) -> str:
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
        return "\n".join(parts)

    def _key(self, *, model_id: str, messages: Any, temperature: float | None, kwargs: dict[str, Any]) -> str:
        payload = {
            "model_id": model_id,
            "messages": self._message_text(messages),
            "temperature": float(temperature if temperature is not None else 0.0),
            "kwargs": {k: str(v) for k, v in sorted((kwargs or {}).items())},
        }
        raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def should_cache(self, *, temperature: float | None) -> bool:
        if not bool(settings.llm.cache_enabled):
            return False
        t = float(settings.llm.temperature if temperature is None else temperature)
        return t <= 0.0

    def get(self, key: str) -> CachedLLMResponse | None:
        item = self._store.get(key)
        if not item:
            self._miss += 1
            return None
        expire_at, content = item
        if expire_at < time.time():
            self._store.pop(key, None)
            self._miss += 1
            return None
        self._hits += 1
        return CachedLLMResponse(content=content)

    def set(self, key: str, content: str) -> None:
        ttl = max(30, int(settings.llm.cache_ttl_sec or 1800))
        self._store[key] = (time.time() + ttl, str(content or ""))
        max_items = max(100, int(settings.llm.cache_max_items or 2000))
        if len(self._store) > max_items:
            # 简单随机清理：按过期时间排序保留后半段
            items = sorted(self._store.items(), key=lambda x: x[1][0], reverse=True)[:max_items]
            self._store = dict(items)

    def get_or_none(self, *, model_id: str, messages: Any, temperature: float | None, kwargs: dict[str, Any]) -> tuple[str, CachedLLMResponse | None]:
        key = self._key(model_id=model_id, messages=messages, temperature=temperature, kwargs=kwargs)
        return key, self.get(key)

    def summary(self) -> dict[str, Any]:
        total = self._hits + self._miss
        return {
            "enabled": bool(settings.llm.cache_enabled),
            "items": len(self._store),
            "hits": self._hits,
            "miss": self._miss,
            "hit_rate": round(self._hits / total, 3) if total > 0 else 0.0,
            "ttl_sec": int(settings.llm.cache_ttl_sec or 1800),
        }

    def clear(self) -> int:
        n = len(self._store)
        self._store.clear()
        return n


llm_cache = LLMCache()
