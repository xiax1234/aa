"""aPaaS auth service: system credential token exchange + OBO headers."""

from __future__ import annotations

import time
from urllib.parse import urlparse
from typing import Any

import requests

from marsagent.config.datasource_config import datasource_config
from marsagent.config.feature_flags import get_apaas_auth_mode
from marsagent.config.vault import vault
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)


class APaaSAuthService:
    def __init__(self) -> None:
        self._app_token_cache: dict[str, dict[str, Any]] = {}
        self._user_token_cache: dict[str, dict[str, Any]] = {}
        self._refresh_failures: dict[str, int] = {}

    @staticmethod
    def _secret_ref(system_id: str) -> str:
        return f"apaas_system_client_secret:{system_id}"

    def save_client_secret(self, system_id: str, secret: str) -> str:
        ref = self._secret_ref(system_id)
        vault.store_credential(ref, secret)
        return ref

    def get_client_secret(self, system_id: str, fallback: str = "") -> str:
        ref = self._secret_ref(system_id)
        if vault.has_credential(ref):
            return vault.get_credential_or_default(ref, fallback)
        return fallback

    def clear_client_secret(self, system_id: str) -> None:
        ref = self._secret_ref(system_id)
        if vault.has_credential(ref):
            vault.delete_credential(ref)

    def _resolve_token_base(self, system_id: str) -> tuple[str, str]:
        cfg = datasource_config.get_apaas_system(system_id)
        if not cfg:
            raise RuntimeError("system_not_found")
        raw = str(getattr(cfg, "token_url", "") or "").strip()
        if raw:
            if raw.endswith("/xdap-open/token"):
                return raw[:-len("/xdap-open/token")], raw
            if raw.endswith("/xdap-open"):
                return raw[:-len("/xdap-open")], f"{raw}/token"
            return raw.rsplit("/", 1)[0], raw
        system_url = str(getattr(cfg, "url", "") or "").strip()
        parsed = urlparse(system_url)
        if not parsed.scheme or not parsed.netloc:
            raise RuntimeError("invalid_system_url")
        base = f"{parsed.scheme}://{parsed.netloc}"
        return base, f"{base}/xdap-open/token"

    @staticmethod
    def _extract_access_token(resp_data: dict[str, Any]) -> tuple[str, int]:
        token = str(resp_data.get("access_token") or resp_data.get("token") or "").strip()
        if not token:
            raise RuntimeError("token_missing")
        expires_in = int(resp_data.get("expires_in") or 7200)
        return token, expires_in

    def _get_cfg_credentials(self, system_id: str) -> tuple[str, str, str, str]:
        cfg = datasource_config.get_apaas_system(system_id)
        if not cfg:
            raise RuntimeError("system_not_found")
        auth_type = str(getattr(cfg, "auth_type", "") or "").strip().lower()
        client_id = str(getattr(cfg, "client_id", "") or "").strip()
        scope = str(getattr(cfg, "scope", "") or "").strip()
        if auth_type not in {"client_credentials", "oauth2", "custom"}:
            raise RuntimeError("unsupported_auth_type")
        if not client_id:
            raise RuntimeError("client_id_missing")
        secret = self.get_client_secret(system_id)
        if not secret:
            raise RuntimeError("client_secret_missing")
        return auth_type, client_id, secret, scope

    def get_app_access_token(
        self,
        system_id: str,
        *,
        force_refresh: bool = False,
        allow_legacy: bool = False,
    ) -> str:
        mode = get_apaas_auth_mode()
        if mode == "legacy" and not allow_legacy:
            return ""

        cache = self._app_token_cache.get(system_id)
        now = time.time()
        if cache and not force_refresh and float(cache.get("expire_at") or 0) - 30 > now:
            return str(cache.get("token") or "")

        try:
            _, client_id, secret, _ = self._get_cfg_credentials(system_id)
            _, token_url = self._resolve_token_base(system_id)
            resp = requests.post(
                token_url,
                params={
                    "grant_type": "client_credentials",
                    "client_id": client_id,
                    "client_secret": secret,
                },
                headers={"Content-Type": "application/json; charset=utf-8"},
                timeout=15,
            )
            data = resp.json() if "json" in str(resp.headers.get("content-type", "")).lower() else {}
            if resp.status_code >= 400:
                raise RuntimeError(f"token_endpoint_error:{resp.status_code}:{data}")
            token, expires_in = self._extract_access_token(data if isinstance(data, dict) else {})
            self._app_token_cache[system_id] = {
                "token": token,
                "expire_at": now + max(60, min(expires_in, 24 * 3600)),
            }
            self._refresh_failures[system_id] = 0
            return token
        except Exception:
            self._refresh_failures[system_id] = int(self._refresh_failures.get(system_id, 0)) + 1
            raise

    def get_refresh_failure_count(self, system_id: str) -> int:
        return int(self._refresh_failures.get(system_id, 0))

    def get_user_access_token(
        self,
        system_id: str,
        *,
        user_id: str = "",
        account: str = "",
        force_refresh: bool = False,
    ) -> str:
        """获取用户级 access_token（文档 7.2 userToken/accountToken）。"""
        mode = get_apaas_auth_mode()
        if mode == "legacy":
            return ""
        user_id = str(user_id or "").strip()
        account = str(account or "").strip()
        if not user_id and not account:
            raise RuntimeError("user_id_or_account_required")

        cache_key = f"{system_id}|{user_id}|{account}"
        now = time.time()
        cache = self._user_token_cache.get(cache_key)
        if cache and not force_refresh and float(cache.get("expire_at") or 0) - 30 > now:
            return str(cache.get("token") or "")

        app_token = self.get_app_access_token(system_id, force_refresh=force_refresh, allow_legacy=False)
        token_base, _ = self._resolve_token_base(system_id)
        if user_id:
            url = f"{token_base}/xdap-open/token/userToken"
            params = {"token": app_token, "userId": user_id}
        else:
            url = f"{token_base}/xdap-open/token/accountToken"
            params = {"token": app_token, "account": account}

        resp = requests.get(
            url,
            params=params,
            headers={"Content-Type": "application/json; charset=utf-8"},
            timeout=15,
        )
        data = resp.json() if "json" in str(resp.headers.get("content-type", "")).lower() else {}
        if resp.status_code >= 400:
            raise RuntimeError(f"user_token_endpoint_error:{resp.status_code}:{data}")
        token, expires_in = self._extract_access_token(data if isinstance(data, dict) else {})
        self._user_token_cache[cache_key] = {
            "token": token,
            "expire_at": now + max(60, min(expires_in, 24 * 3600)),
        }
        return token

    def get_access_token(
        self,
        system_id: str,
        *,
        force_refresh: bool = False,
        allow_legacy: bool = False,
    ) -> str:
        """兼容旧调用：返回应用 token。"""
        return self.get_app_access_token(system_id, force_refresh=force_refresh, allow_legacy=allow_legacy)

    def test_credentials(self, system_id: str, *, allow_legacy: bool = True) -> dict[str, Any]:
        mode = get_apaas_auth_mode()
        token = self.get_app_access_token(system_id, force_refresh=True, allow_legacy=allow_legacy)
        return {
            "system_id": system_id,
            "ok": bool(token),
            "mode": mode,
            "token_preview": f"{token[:8]}..." if token else "",
        }

    @staticmethod
    def extract_mars_identity(payload: dict[str, Any] | None) -> dict[str, str]:
        src = payload or {}
        mars_user_id = str(
            src.get("mars_user_id")
            or src.get("user_id")
            or src.get("uid")
            or src.get("sub")
            or ""
        ).strip()
        mars_user_login = str(
            src.get("mars_user_login")
            or src.get("username")
            or src.get("user_name")
            or src.get("login")
            or ""
        ).strip()
        return {"mars_user_id": mars_user_id, "mars_user_login": mars_user_login}


apaas_auth_service = APaaSAuthService()
