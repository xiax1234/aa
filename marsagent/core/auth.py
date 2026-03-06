"""用户认证与权限管理模块。

提供：
- 用户注册/登录
- JWT Token 签发与验证
- RBAC 权限控制（admin / user / viewer）
- FastAPI 依赖注入
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
import pymysql
from jose import JWTError, jwt

from marsagent.config.settings import settings
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)


def _hash_password(password: str) -> str:
    """使用 bcrypt 哈希密码。"""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def _verify_password(password: str, hashed: str) -> bool:
    """验证密码。"""
    return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))

# 角色权限层级
ROLE_HIERARCHY = {"admin": 3, "user": 2, "viewer": 1}

# 开发环境无 MySQL 时的虚拟管理员（仅 debug 且未连接 MySQL 时使用）
DEV_USER = {
    "id": 0,
    "username": "admin",
    "display_name": "管理员",
    "email": None,
    "role": "admin",
    "is_active": True,
}


# ============================================================
# 用户管理
# ============================================================


class UserManager:
    """MySQL 用户管理。"""

    def __init__(self) -> None:
        self._pool = None

    def init(self, pool: Any) -> None:
        """使用现有的 MySQL 连接池。"""
        self._pool = pool

    def is_ready(self) -> bool:
        """认证服务是否已初始化（MySQL 连接池可用）。"""
        return self._pool is not None

    def _get_conn(self) -> pymysql.Connection:
        if not self._pool:
            raise RuntimeError("UserManager 未初始化")
        return self._pool.connection()

    def create_user(
        self,
        username: str,
        password: str,
        display_name: str = "",
        email: str | None = None,
        role: str = "user",
    ) -> dict[str, Any]:
        """创建用户。"""
        password_hash = _hash_password(password)
        if not display_name:
            display_name = username

        conn = self._get_conn()
        try:
            with conn.cursor() as cursor:
                # 检查用户名是否已存在
                cursor.execute("SELECT id FROM users WHERE username = %s", (username,))
                if cursor.fetchone():
                    raise ValueError(f"用户名 '{username}' 已存在")

                cursor.execute(
                    "INSERT INTO users (username, password_hash, display_name, email, role) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (username, password_hash, display_name, email, role),
                )
                user_id = cursor.lastrowid
            conn.commit()
            logger.info("user_created", username=username, role=role, user_id=user_id)
            return {
                "id": user_id,
                "username": username,
                "display_name": display_name,
                "email": email,
                "role": role,
            }
        except pymysql.err.IntegrityError:
            conn.rollback()
            raise ValueError(f"用户名 '{username}' 已存在")
        finally:
            conn.close()

    def authenticate(self, username: str, password: str) -> dict[str, Any] | None:
        """验证用户名密码，返回用户信息或 None。"""
        conn = self._get_conn()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT id, username, password_hash, display_name, email, role, is_active "
                    "FROM users WHERE username = %s",
                    (username,),
                )
                user = cursor.fetchone()

            if not user:
                return None

            if not user["is_active"]:
                logger.warning("auth_inactive_user", username=username)
                return None

            if not _verify_password(password, user["password_hash"]):
                logger.warning("auth_wrong_password", username=username)
                return None

            # 更新最后登录时间
            with conn.cursor() as cursor:
                cursor.execute(
                    "UPDATE users SET last_login_at = NOW(3) WHERE id = %s", (user["id"],)
                )
            conn.commit()

            logger.info("user_authenticated", username=username)
            return {
                "id": user["id"],
                "username": user["username"],
                "display_name": user["display_name"],
                "email": user["email"],
                "role": user["role"],
            }
        finally:
            conn.close()

    def get_user_by_id(self, user_id: int) -> dict[str, Any] | None:
        """按 ID 获取用户。"""
        conn = self._get_conn()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT id, username, display_name, email, role, is_active, "
                    "created_at, last_login_at FROM users WHERE id = %s",
                    (user_id,),
                )
                user = cursor.fetchone()
            if user:
                for k in ("created_at", "last_login_at"):
                    if user.get(k) and hasattr(user[k], "isoformat"):
                        user[k] = user[k].isoformat()
            return user
        finally:
            conn.close()

    def get_user_by_username(self, username: str) -> dict[str, Any] | None:
        """按用户名获取用户。"""
        conn = self._get_conn()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT id, username, display_name, email, role, is_active, "
                    "created_at, last_login_at FROM users WHERE username = %s",
                    (username,),
                )
                user = cursor.fetchone()
            if user:
                for k in ("created_at", "last_login_at"):
                    if user.get(k) and hasattr(user[k], "isoformat"):
                        user[k] = user[k].isoformat()
            return user
        finally:
            conn.close()

    def list_users(self) -> list[dict[str, Any]]:
        """列出所有用户。"""
        conn = self._get_conn()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT id, username, display_name, email, role, is_active, "
                    "created_at, last_login_at FROM users ORDER BY id"
                )
                users = cursor.fetchall()
            for u in users:
                for k in ("created_at", "last_login_at"):
                    if u.get(k) and hasattr(u[k], "isoformat"):
                        u[k] = u[k].isoformat()
            return users
        finally:
            conn.close()

    def update_user(self, user_id: int, **kwargs: Any) -> bool:
        """更新用户信息。支持 display_name, email, role, is_active, password。"""
        updates = []
        values = []
        for key in ("display_name", "email", "role", "is_active"):
            if key in kwargs:
                updates.append(f"{key} = %s")
                values.append(kwargs[key])
        if "password" in kwargs:
            updates.append("password_hash = %s")
            values.append(_hash_password(kwargs["password"]))

        if not updates:
            return False

        values.append(user_id)
        conn = self._get_conn()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    f"UPDATE users SET {', '.join(updates)} WHERE id = %s",
                    tuple(values),
                )
                affected = cursor.rowcount
            conn.commit()
            return affected > 0
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def delete_user(self, user_id: int) -> bool:
        """删除用户。"""
        conn = self._get_conn()
        try:
            with conn.cursor() as cursor:
                cursor.execute("DELETE FROM users WHERE id = %s", (user_id,))
                affected = cursor.rowcount
            conn.commit()
            return affected > 0
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def count_users(self) -> int:
        """统计用户数量。"""
        conn = self._get_conn()
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT COUNT(*) AS cnt FROM users")
                return cursor.fetchone()["cnt"]
        finally:
            conn.close()

    def ensure_admin_exists(self) -> None:
        """确保至少有一个管理员账户，如果没有则创建默认管理员。"""
        conn = self._get_conn()
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT COUNT(*) AS cnt FROM users WHERE role = 'admin'")
                count = cursor.fetchone()["cnt"]
        finally:
            conn.close()

        if count == 0:
            self.create_user(
                username="admin",
                password="admin123",
                display_name="管理员",
                role="admin",
            )
            logger.info("default_admin_created", username="admin",
                        hint="请尽快修改默认密码！")


# ============================================================
# JWT Token 管理
# ============================================================


def create_access_token(data: dict[str, Any], expires_delta: timedelta | None = None) -> str:
    """生成 JWT Access Token。"""
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=settings.security.jwt_expire_minutes)
    )
    to_encode.update({"exp": expire})
    return jwt.encode(
        to_encode,
        settings.security.secret_key,
        algorithm=settings.security.jwt_algorithm,
    )


def decode_access_token(token: str) -> dict[str, Any] | None:
    """解码并验证 JWT Token。返回 payload 或 None。"""
    try:
        payload = jwt.decode(
            token,
            settings.security.secret_key,
            algorithms=[settings.security.jwt_algorithm],
        )
        return payload
    except JWTError:
        return None


def get_user_from_payload(payload: dict[str, Any] | None) -> dict[str, Any] | None:
    """根据 JWT payload 获取用户信息。无 MySQL 时支持开发用虚拟管理员（sub=0）。"""
    if not payload:
        return None
    sub = payload.get("sub")
    if sub is None:
        return None
    if str(sub) == "0" and payload.get("username") == "admin" and not user_manager.is_ready():
        return DEV_USER
    user = user_manager.get_user_by_id(int(sub))
    if user is None or not user.get("is_active"):
        return None
    return user


# ============================================================
# FastAPI 依赖注入
# ============================================================

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

# Bearer Token 认证方案
security_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security_scheme),
) -> dict[str, Any] | None:
    """获取当前登录用户。如果未认证返回 None（允许匿名访问）。"""
    if credentials is None:
        return None

    payload = decode_access_token(credentials.credentials)
    if payload is None:
        return None

    user = get_user_from_payload(payload)
    return user


async def require_user(
    user: dict[str, Any] | None = Depends(get_current_user),
) -> dict[str, Any]:
    """要求用户必须登录。"""
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="未登录或 Token 已过期",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


async def require_admin(
    user: dict[str, Any] = Depends(require_user),
) -> dict[str, Any]:
    """要求管理员权限。"""
    if user.get("role") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="需要管理员权限",
        )
    return user


def require_role(min_role: str):
    """要求最低角色权限。"""
    min_level = ROLE_HIERARCHY.get(min_role, 0)

    async def _check(user: dict[str, Any] = Depends(require_user)) -> dict[str, Any]:
        user_level = ROLE_HIERARCHY.get(user.get("role", ""), 0)
        if user_level < min_level:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"需要 {min_role} 或更高权限",
            )
        return user

    return _check


# 全局单例
user_manager = UserManager()


def init_auth(pool: Any) -> None:
    """初始化认证模块。使用 SessionStore 的连接池。"""
    user_manager.init(pool)
    # 确保有管理员账户
    user_manager.ensure_admin_exists()
    logger.info("auth_module_initialized")
