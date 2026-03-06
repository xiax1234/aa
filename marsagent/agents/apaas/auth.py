"""aPaaS Agent 认证与系统配置加载。"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from marsagent.config.feature_flags import get_apaas_auth_mode
from marsagent.services.apaas_auth_service import apaas_auth_service
from marsagent.agents.apaas.api_client import inject_obo_headers
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

# 运行时注册的 aPaaS 系统（会与 datasource_config 合并）
_apaas_systems: dict[str, dict[str, Any]] = {}


def _load_apaas_client_cls():
    """加载 APaaSClient，兼容脚本目录未加入 PYTHONPATH 的场景。"""
    try:
        from query_apaas import APaaSClient

        return APaaSClient
    except Exception as first_err:
        scripts_dir = Path(__file__).resolve().parents[3] / "apaas-data-query" / "scripts"
        scripts_dir_str = str(scripts_dir)
        if scripts_dir.exists() and scripts_dir_str not in sys.path:
            sys.path.insert(0, scripts_dir_str)
        try:
            from query_apaas import APaaSClient

            return APaaSClient
        except Exception as second_err:
            raise RuntimeError(f"query_apaas_import_failed:{second_err}") from first_err


def register_apaas_system(system_id: str, url: str, username: str, password: str, description: str = "") -> None:
    """注册 aPaaS 系统（兼容历史调用）。"""
    _apaas_systems[system_id] = {
        "url": url,
        "username": username,
        "password": password,
        "description": description,
    }
    logger.info("apaas_system_registered", system_id=system_id, url=url)


def _get_apaas_systems() -> dict[str, dict[str, Any]]:
    """获取所有 aPaaS 系统（配置中心 + 运行时注册合并）。"""
    merged = dict(_apaas_systems)
    try:
        from marsagent.config.datasource_config import datasource_config
        from marsagent.config.vault import vault

        for sys_cfg in datasource_config.list_apaas_systems():
            if not sys_cfg.enabled:
                continue
            sid = sys_cfg.id
            if sid not in merged:
                password = vault.get_apaas_password(sid, sys_cfg.password)
                merged[sid] = {
                    "url": sys_cfg.url,
                    "username": sys_cfg.username,
                    "password": password,
                    "name": sys_cfg.name,
                    "description": sys_cfg.description,
                    "allowed_menus": list(sys_cfg.allowed_menus or []),
                    "auth_type": str(getattr(sys_cfg, "auth_type", "") or ""),
                    "client_id": str(getattr(sys_cfg, "client_id", "") or ""),
                    "token_url": str(getattr(sys_cfg, "token_url", "") or ""),
                    "scope": str(getattr(sys_cfg, "scope", "") or ""),
                    "credential_active": bool(getattr(sys_cfg, "credential_active", False)),
                }
    except Exception as e:
        logger.warning("apaas_systems_load_failed", error=str(e))
    return merged


def _create_client(
    config: dict[str, Any],
    *,
    system_id: str,
    mars_user_id: str = "",
    mars_user_login: str = "",
    apaas_user_id: str = "",
    apaas_account: str = "",
):
    """创建 aPaaS 客户端实例。"""
    APaaSClient = _load_apaas_client_cls()

    client = APaaSClient(config["url"])
    username = str(config.get("username") or "")
    password = str(config.get("password") or "")
    if username and password:
        client.login(username, password)

    if get_apaas_auth_mode() in {"hybrid", "sso_only"}:
        try:
            token = apaas_auth_service.get_user_access_token(
                system_id,
                user_id=apaas_user_id,
                account=apaas_account,
            )
            if not token:
                token = apaas_auth_service.get_app_access_token(system_id)
            if token:
                client.token = token
        except Exception as e:
            if get_apaas_auth_mode() == "sso_only":
                raise RuntimeError(f"SSO token 获取失败: {e}") from e
            logger.warning("apaas_sso_token_fallback_legacy", system_id=system_id, error=str(e))

    inject_obo_headers(client, mars_user_id=mars_user_id, mars_user_login=mars_user_login)
    return client
