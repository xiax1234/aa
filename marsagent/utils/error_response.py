"""标准错误响应构建器。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from marsagent.i18n.messages import ErrorMessages
from marsagent.utils.error_codes import get_fix_suggestion, get_user_message
from marsagent.utils.exceptions import MarsAgentError


def build_error_response(
    error: MarsAgentError,
    *,
    error_code: str | None = None,
    user_message: str | None = None,
    fix_suggestion: str | None = None,
) -> dict[str, Any]:
    code = error_code or getattr(error, "error_code", None) or type(error).__name__
    msg = error.message or "请求失败"
    if user_message is None and code:
        mapped = get_user_message(code)
        if mapped != msg:
            user_message = mapped
    if fix_suggestion is None and code:
        fix_suggestion = get_fix_suggestion(code)
    payload: dict[str, Any] = {
        "success": False,
        "error_code": code,
        "message": msg,
        "detail": error.detail,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    if user_message is not None:
        payload["user_message"] = user_message
    if fix_suggestion is not None:
        payload["fix_suggestion"] = fix_suggestion
    return payload


def build_generic_error_response(
    message: str = ErrorMessages.INTERNAL_ERROR,
    *,
    error_code: str = "InternalServerError",
    fix_suggestion: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "success": False,
        "error_code": error_code,
        "message": message,
        "detail": None,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    suggestion = get_fix_suggestion(error_code) if error_code else None
    if suggestion is not None:
        payload["fix_suggestion"] = suggestion
    if fix_suggestion is not None:
        payload["fix_suggestion"] = fix_suggestion
    return payload
