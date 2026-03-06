"""认证相关路由。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from marsagent.config.settings import settings
from marsagent.utils.logger import get_logger

from ._deps import _require_admin

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str
    password: str


class RegisterRequest(BaseModel):
    username: str
    password: str
    display_name: str = ""
    email: str | None = None


class UpdateUserRequest(BaseModel):
    display_name: str | None = None
    email: str | None = None
    password: str | None = None
    role: str | None = None
    is_active: bool | None = None


@router.post("/login")
async def login(req: LoginRequest):
    """用户登录，返回 JWT Token。无 MySQL 时在 debug 下可用 admin/admin123 开发登录。"""
    from marsagent.core.auth import DEV_USER, user_manager, create_access_token

    allow_dev_login = settings.security.allow_dev_login
    if not user_manager.is_ready():
        if allow_dev_login and req.username == "admin" and req.password == "admin123":
            token = create_access_token({"sub": "0", "username": "admin", "role": "admin"})
            return {
                "access_token": token,
                "token_type": "bearer",
                "user": {k: v for k, v in DEV_USER.items() if k in ("id", "username", "display_name", "email", "role")},
            }
        raise HTTPException(
            status_code=503,
            detail="认证服务暂不可用（MySQL 未连接，且已禁用开发兜底登录）。请启动 MySQL，或在仅开发环境设置 MARS_SECURITY_ALLOW_DEV_LOGIN=true。",
        )
    user = user_manager.authenticate(req.username, req.password)
    if not user:
        raise HTTPException(status_code=401, detail="用户名或密码错误")

    token = create_access_token({"sub": str(user["id"]), "username": user["username"], "role": user["role"]})
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": user,
    }


@router.post("/register")
async def register(req: RegisterRequest):
    """用户注册（仅管理员可操作，或者系统无用户时开放）。"""
    from marsagent.core.auth import user_manager

    if not user_manager.is_ready():
        raise HTTPException(
            status_code=503,
            detail="认证服务暂不可用（MySQL 未连接）。请先启动 MySQL 后再注册。",
        )
    user_count = user_manager.count_users()
    if user_count == 0:
        role = "admin"
    else:
        role = "user"

    try:
        user = user_manager.create_user(
            username=req.username,
            password=req.password,
            display_name=req.display_name,
            email=req.email,
            role=role,
        )
        return {"message": "注册成功", "user": user}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/me")
async def get_me():
    """获取当前用户信息（通过 Token）。"""
    return {"message": "请使用 /api/v1/auth/profile 接口（带 Authorization header）"}


@router.get("/profile")
async def get_profile(request: Request):
    """获取当前用户信息。需要 Authorization: Bearer <token>。支持无 MySQL 时的开发 Token。"""
    from marsagent.core.auth import decode_access_token, get_user_from_payload

    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="未登录")

    token = auth_header[7:]
    payload = decode_access_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Token 无效或已过期")

    user = get_user_from_payload(payload)
    if not user:
        raise HTTPException(status_code=401, detail="用户不存在")

    return {"user": user}


@router.get("/users")
async def list_users(request: Request):
    """列出所有用户（管理员权限）。无 MySQL 时返回当前开发账号列表。"""
    from marsagent.core.auth import decode_access_token, user_manager, DEV_USER

    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="未登录")

    token = auth_header[7:]
    payload = decode_access_token(token)
    if not payload or payload.get("role") != "admin":
        raise HTTPException(status_code=403, detail="需要管理员权限")

    if not user_manager.is_ready():
        dev = {**DEV_USER, "created_at": None, "last_login_at": None}
        return {"users": [dev]}
    users = user_manager.list_users()
    return {"users": users}


@router.put("/users/{user_id}")
async def update_user(user_id: int, req: UpdateUserRequest, request: Request):
    """更新用户信息（管理员权限）。"""
    from marsagent.core.auth import decode_access_token, user_manager

    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="未登录")

    token = auth_header[7:]
    payload = decode_access_token(token)
    if not payload or payload.get("role") != "admin":
        raise HTTPException(status_code=403, detail="需要管理员权限")

    if not user_manager.is_ready():
        raise HTTPException(
            status_code=503,
            detail="认证服务暂不可用（MySQL 未连接），无法修改用户。请启动 MySQL 后重试。",
        )

    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    if not updates:
        raise HTTPException(status_code=400, detail="没有要更新的字段")

    success = user_manager.update_user(user_id, **updates)
    if not success:
        raise HTTPException(status_code=404, detail="用户不存在")

    return {"message": "用户信息已更新"}


@router.delete("/users/{user_id}")
async def delete_user(user_id: int, request: Request):
    """删除用户（管理员权限）。"""
    from marsagent.core.auth import decode_access_token, user_manager

    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="未登录")

    token = auth_header[7:]
    payload = decode_access_token(token)
    if not payload or payload.get("role") != "admin":
        raise HTTPException(status_code=403, detail="需要管理员权限")

    if not user_manager.is_ready():
        raise HTTPException(
            status_code=503,
            detail="认证服务暂不可用（MySQL 未连接），无法删除用户。请启动 MySQL 后重试。",
        )

    if int(payload["sub"]) == user_id:
        raise HTTPException(status_code=400, detail="不能删除自己")

    success = user_manager.delete_user(user_id)
    if not success:
        raise HTTPException(status_code=404, detail="用户不存在")

    return {"message": "用户已删除"}
