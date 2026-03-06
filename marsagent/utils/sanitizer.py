"""脱敏工具：用于 telemetry/export 输出前处理敏感字段。"""

from __future__ import annotations

from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

SENSITIVE_KEYS = {
    "token",
    "api_key",
    "apikey",
    "secret",
    "password",
    "authorization",
    "auth",
    "client_secret",
    "key",
}


def _mask_value(value: str) -> str:
    s = str(value or "")
    if len(s) <= 6:
        return "***"
    return f"{s[:2]}***{s[-2:]}"


def _sanitize_url(text: str) -> str:
    try:
        p = urlparse(text)
        if not p.scheme or not p.netloc:
            return text
        q = dict(parse_qsl(p.query, keep_blank_values=True))
        for k in list(q.keys()):
            lk = k.lower()
            if any(x in lk for x in ("token", "key", "secret", "auth", "password")):
                q[k] = "***"
        return urlunparse((p.scheme, p.netloc, p.path, p.params, urlencode(q), p.fragment))
    except Exception:
        return text


def sanitize_payload(data: Any) -> Any:
    if isinstance(data, dict):
        out: dict[str, Any] = {}
        for k, v in data.items():
            lk = str(k).lower()
            if any(x in lk for x in SENSITIVE_KEYS):
                out[str(k)] = "***"
            else:
                out[str(k)] = sanitize_payload(v)
        return out
    if isinstance(data, list):
        return [sanitize_payload(x) for x in data]
    if isinstance(data, str):
        if data.startswith("http://") or data.startswith("https://"):
            return _sanitize_url(data)
        return data
    return data
