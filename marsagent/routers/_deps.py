"""路由共享依赖：认证校验、通用工具函数。"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Request


def _require_current_user(request: Request) -> dict[str, Any]:
    """校验登录并返回当前用户。"""
    from marsagent.core.auth import decode_access_token, get_user_from_payload

    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="未登录")

    payload = decode_access_token(auth_header[7:])
    if not payload:
        raise HTTPException(status_code=401, detail="Token 无效或已过期")

    user = get_user_from_payload(payload)
    if not user:
        raise HTTPException(status_code=401, detail="用户不存在")
    return user


def _require_admin(request: Request) -> dict[str, Any]:
    """校验管理员权限并返回当前用户。"""
    user = _require_current_user(request)
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="需要管理员权限")
    return user


def _get_current_username_and_admin(request: Request) -> tuple[str, bool]:
    """从 Authorization 取当前用户名与是否管理员。未登录抛 401。"""
    user = _require_current_user(request)
    return (user.get("username") or user.get("display_name") or "unknown", user.get("role") == "admin")


def _mask_account(account: str) -> str:
    """账号脱敏展示。"""
    account = (account or "").strip()
    if not account:
        return ""
    if len(account) <= 2:
        return account[0] + "*"
    if len(account) <= 6:
        return f"{account[:1]}***{account[-1:]}"
    return f"{account[:3]}***{account[-2:]}"
