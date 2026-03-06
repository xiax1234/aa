"""知识库上传错误与诊断服务。"""

from __future__ import annotations

from typing import Any


def build_knowledge_error(
    *,
    error_code: str,
    message: str,
    request_id: str,
    suggestion: str = "",
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "message": message,
        "error_code": error_code,
        "request_id": request_id,
        "suggestion": suggestion,
    }
    if extra:
        payload["extra"] = extra
    return payload

