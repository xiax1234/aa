"""外部依赖错误码归一化与用户可读文案、修复建议映射。"""

from __future__ import annotations

from typing import Final

AUTH_INVALID: Final[str] = "AUTH_INVALID"
MODEL_NOT_FOUND: Final[str] = "MODEL_NOT_FOUND"
INSUFFICIENT_BALANCE: Final[str] = "INSUFFICIENT_BALANCE"
UPSTREAM_TIMEOUT: Final[str] = "UPSTREAM_TIMEOUT"
INVALID_ARGUMENT: Final[str] = "INVALID_ARGUMENT"

# 错误码 -> 用户可见简短说明
ERROR_CODE_USER_MESSAGE: dict[str, str] = {
    AUTH_INVALID: "鉴权失败或 API Key 无效",
    MODEL_NOT_FOUND: "模型不存在或未开通",
    INSUFFICIENT_BALANCE: "余额或额度不足",
    UPSTREAM_TIMEOUT: "上游服务超时或不可用",
    INVALID_ARGUMENT: "请求参数错误",
}

# 错误码 -> 可执行修复建议（供前端展示）
ERROR_CODE_FIX_SUGGESTION: dict[str, str] = {
    AUTH_INVALID: "请在大模型管理中检查 Base URL 与 API Key 是否正确、是否已过期；必要时重新申请密钥。",
    MODEL_NOT_FOUND: "请在大模型管理中确认「API 模型名」与厂商文档一致，或到厂商控制台开通该模型。",
    INSUFFICIENT_BALANCE: "请到厂商控制台充值或检查用量/配额限制。",
    UPSTREAM_TIMEOUT: "请检查网络与代理设置，或稍后重试；若为厂商侧故障可查看厂商状态页。",
    INVALID_ARGUMENT: "请检查请求参数（如模型名、max_tokens 等）是否符合厂商 API 文档。",
}


def get_user_message(error_code: str) -> str:
    """根据统一错误码返回用户可读简短说明。"""
    return ERROR_CODE_USER_MESSAGE.get(error_code, "请求失败")


def get_fix_suggestion(error_code: str) -> str | None:
    """根据统一错误码返回可执行修复建议，未知码返回 None。"""
    return ERROR_CODE_FIX_SUGGESTION.get(error_code)


def classify_external_error(status_code: int | None, message: str | None = None) -> str:
    text = str(message or "").lower()

    if status_code in (401, 403):
        return AUTH_INVALID
    if status_code == 404:
        return MODEL_NOT_FOUND
    if status_code == 402:
        return INSUFFICIENT_BALANCE
    if status_code in (408, 429, 499, 502, 503, 504, 524):
        return UPSTREAM_TIMEOUT
    if status_code in (400, 422):
        return INVALID_ARGUMENT

    if any(k in text for k in ("invalid api key", "unauthorized", "authentication", "forbidden", "鉴权", "认证", "无权限")):
        return AUTH_INVALID
    if any(k in text for k in ("model not found", "unknown model", "不存在模型", "未找到模型")):
        return MODEL_NOT_FOUND
    if any(k in text for k in ("insufficient", "quota", "余额不足", "额度不足", "payment required")):
        return INSUFFICIENT_BALANCE
    if any(k in text for k in ("timeout", "timed out", "超时", "upstream")):
        return UPSTREAM_TIMEOUT
    # SSL/TLS 握手失败（多为代理或环境变量导致）
    if any(k in text for k in ("ssl", "unexpected_eof", "eof occurred", "protocol", "_ssl.c", "ssleoferror")):
        return UPSTREAM_TIMEOUT
    # 网络不可达：连接被拒绝、DNS 解析失败等
    if any(k in text for k in ("connection refused", "connection reset", "connection error", "name or service not known", "network unreachable", "dns", "无法连接")):
        return UPSTREAM_TIMEOUT
    if any(k in text for k in ("invalid", "bad request", "参数", "schema", "格式错误")):
        return INVALID_ARGUMENT

    if isinstance(status_code, int) and status_code >= 500:
        return UPSTREAM_TIMEOUT
    return INVALID_ARGUMENT
