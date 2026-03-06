"""aPaaS 系统管理 + 自动接入路由。"""

from __future__ import annotations

import base64
import json
import sys
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from marsagent.core.apaas_skills import TODO_MENU_TYPES
from marsagent.config.feature_flags import get_apaas_auth_mode
from marsagent.services.apaas_auth_service import apaas_auth_service
from marsagent.services.apaas_user_binding_service import apaas_user_binding_service
from marsagent.models.apaas_models import (
    APaaSBindingSyncItem,
    APaaSManualBindingRequest,
    APaaSSystemCredentialPayload,
)
from marsagent.config.apaas_audit_store import apaas_audit_store

from marsagent.config.datasource_config import datasource_config
from marsagent.core.agent_main_rules import load_agent_main_rules, save_agent_main_rules
from marsagent.core.apaas_skills import build_apaas_skills
from marsagent.core.auto_onboarding import (
    build_apaas_onboarding_draft,
    create_apaas_onboarding_confirmation,
    extract_apaas_hints,
    get_apaas_onboarding_confirmation,
    mark_apaas_onboarding_confirmation_applied,
)
from marsagent.models.schemas import APaaSSystemConfig
from marsagent.utils.logger import get_logger

from ._deps import _mask_account, _require_admin, _require_current_user

logger = get_logger(__name__)

router = APIRouter(tags=["apaas"])


class APaaSSystemRequest(BaseModel):
    id: str
    name: str
    url: str
    auth_type: str = "legacy_password"
    client_id: str = ""
    token_url: str = ""
    scope: str = ""
    credential_active: bool = False
    username: str = ""
    password: str = ""
    description: str = ""
    enabled: bool = True
    allowed_menus: list[dict[str, Any]] = []


class APaaSAutoOnboardingRequest(BaseModel):
    """aPaaS 自动接入请求。"""
    message: str = ""
    url: str = ""
    username: str = ""
    password: str = ""
    system_id: str = ""
    system_name: str = ""
    business_line: str = ""
    # 默认不自动创建实例：仅当调用方显式传 true 时才创建
    create_instance: bool = False
    publish_instance: bool = False
    # 默认不自动创建 Agent-Main 规则：仅当调用方显式传 true 时才创建
    create_rule: bool = False
    enable_rule: bool = False
    fetch_menus: bool = True
    run_smoke_checks: bool = True
    rollback_on_smoke_fail: bool = True
    draft_id: str = ""
    confirmation_token: str = ""
    confirm_apply: bool = False


class APaaSBindingsSyncRequest(BaseModel):
    items: list[APaaSBindingSyncItem] = []


def _upsert_legacy_password(system_id: str, password: str, existing_ref: str = "") -> str:
    from marsagent.config.vault import vault

    pwd = str(password or "").strip()
    if not pwd:
        return str(existing_ref or "")
    ref = f"apaas_system:{system_id}"
    vault.store_credential(ref, pwd)
    return ref


# -- 工具函数 --


def _load_apaas_client_cls():
    """加载 APaaSClient，兼容脚本目录未加入 PYTHONPATH 的场景。"""
    try:
        from query_apaas import APaaSClient

        return APaaSClient
    except Exception as first_err:
        scripts_dir = Path(__file__).resolve().parents[2] / "apaas-data-query" / "scripts"
        scripts_dir_str = str(scripts_dir)
        if scripts_dir.exists() and scripts_dir_str not in sys.path:
            sys.path.insert(0, scripts_dir_str)
        try:
            from query_apaas import APaaSClient

            return APaaSClient
        except Exception as second_err:
            raise RuntimeError(f"query_apaas_import_failed:{second_err}") from first_err

def _flatten_apaas_menus(menus: list[Any], parent_path: str = "") -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for m in menus or []:
        if not isinstance(m, dict):
            continue
        name = str(m.get("menuName") or "").strip()
        if not name:
            continue
        path = f"{parent_path}/{name}" if parent_path else name
        out.append(
            {
                "id": str(m.get("id") or ""),
                "menuName": name,
                "menuType": str((m.get("menuType") or "")).upper(),
                "formId": str(m.get("formId") or ""),
                "path": path,
            }
        )
        for key in ("submenus", "children"):
            children = m.get(key) or []
            if children:
                out.extend(_flatten_apaas_menus(children, path))
    return out


def _pick_default_allowed_menus(flat_menus: list[dict[str, Any]], limit: int = 30) -> list[dict[str, Any]]:
    blocked = {"GROUP", "EXTERNAL_LINK"}
    out: list[dict[str, Any]] = []
    for m in flat_menus:
        menu_type = str(m.get("menuType") or "").upper()
        if menu_type in blocked:
            continue
        if not str(m.get("id") or "").strip():
            continue
        is_todo_menu = menu_type in TODO_MENU_TYPES
        if (not is_todo_menu) and (not str(m.get("formId") or "").strip()):
            continue
        out.append(m)
        if len(out) >= limit:
            break
    return out


def _merge_skills(existing: list[Any] | None, generated: list[dict[str, Any]]) -> list[Any]:
    merged: list[Any] = []
    seen_names: set[str] = set()
    for s in existing or []:
        if isinstance(s, str):
            name = s.strip()
        elif isinstance(s, dict):
            name = str(s.get("name") or "").strip()
        else:
            name = ""
        if name and name not in seen_names:
            seen_names.add(name)
            merged.append(s)
    for s in generated:
        name = str(s.get("name") or "").strip()
        if name and name not in seen_names:
            seen_names.add(name)
            merged.append(s)
    return merged


def _build_apaas_client_with_available_auth(
    system_id: str,
    cfg: APaaSSystemConfig,
    *,
    mars_user_id: str = "",
    mars_user_login: str = "",
):
    """优先用系统凭证 token，其次回退账号密码（legacy）。"""
    from marsagent.config.vault import vault
    APaaSClient = _load_apaas_client_cls()

    client = APaaSClient(cfg.url)

    def _hydrate_tenant_id_from_token(token: str) -> None:
        """部分部署下 env.tmpl.js 无 tenant_id，需从 token claim 回填。"""
        try:
            parts = str(token or "").split(".")
            if len(parts) < 2:
                return
            payload_b64 = parts[1]
            pad = "=" * ((4 - len(payload_b64) % 4) % 4)
            payload_raw = base64.urlsafe_b64decode((payload_b64 + pad).encode("utf-8")).decode("utf-8")
            payload = json.loads(payload_raw)
            tenant_id = str(
                payload.get("xdaptenantid")
                or payload.get("tenant_id")
                or payload.get("tenantId")
                or ""
            ).strip()
            if tenant_id:
                client.tenant_id = tenant_id
        except Exception:
            return
    # 先尝试 user token（最符合权限模型）
    if mars_user_id or mars_user_login:
        try:
            binding = apaas_user_binding_service.get_binding(
                tenant_id="default",
                system_id=system_id,
                mars_user_id=str(mars_user_id or "").strip(),
            )
            if binding:
                user_token = apaas_auth_service.get_user_access_token(
                    system_id,
                    user_id=str(binding.apaas_user_id or "").strip(),
                    account=str(binding.apaas_user_name or "").strip(),
                )
                if user_token:
                    client.token = user_token
                    _hydrate_tenant_id_from_token(user_token)
                    if not getattr(client, "api_base", None):
                        # 至少给出可拼接的默认后端 base，避免 None/...
                        if getattr(client, "tenant_code", "") and getattr(client, "app_code", ""):
                            client.api_base = f"{client.base_url}/apaas/backend/{client.tenant_code}/{client.app_code}"
                        else:
                            client.api_base = f"{client.base_url}/apaas/backend"
                    return client
        except Exception as e:
            logger.warning("apaas_user_token_for_menu_failed", system_id=system_id, mars_user_id=mars_user_id, error=str(e))

    def _bootstrap_api_base_with_token() -> bool:
        candidates: list[str] = []
        if getattr(client, "tenant_code", "") and getattr(client, "app_code", ""):
            candidates.append(f"{client.base_url}/apaas/backend/{client.tenant_code}/{client.app_code}")
        candidates.append(f"{client.base_url}/apaas/backend")
        candidates.append(client.base_url)
        endpoint = "/xdap-app/menu/v2/query/appMenu"
        for base in candidates:
            try:
                resp = client.session.post(
                    f"{base}{endpoint}",
                    headers=client._get_headers(),
                    json={"appId": client.app_id},
                    timeout=client.timeout,
                )
                data = resp.json() if "json" in str(resp.headers.get("content-type", "")).lower() else {}
                if isinstance(data, dict) and str(data.get("code") or "") == "ok":
                    client.api_base = base
                    return True
            except Exception:
                continue
        # 即使探测失败也给一个默认值，避免 downstream 拼接 None URL
        if not getattr(client, "api_base", None):
            client.api_base = candidates[0] if candidates else f"{client.base_url}/apaas/backend"
        return False

    # 先尝试 app token（新模式）
    try:
        token = apaas_auth_service.get_app_access_token(system_id, force_refresh=False)
        if token:
            client.token = token
            _hydrate_tenant_id_from_token(token)
            _bootstrap_api_base_with_token()
            return client
    except Exception as e:
        logger.warning("apaas_app_token_for_menu_failed", system_id=system_id, error=str(e))

    # 回退 legacy
    password = vault.get_apaas_password(system_id, cfg.password)
    if not password:
        raise HTTPException(status_code=400, detail="系统凭证不可用，且未配置 legacy 账号密码，无法拉取菜单")
    client.login(cfg.username, password)
    return client


def _fetch_menus_via_process_api(client: Any) -> list[dict[str, Any]]:
    """菜单拉取兜底：使用 7.7.18 allProcessList 构造 menu 列表。"""
    endpoint = "/xdap-app/process/api/query/allProcessList"
    try:
        resp = client.session.get(
            f"{client.base_url}{endpoint}",
            headers=client._get_headers(),
            timeout=client.timeout,
        )
        data = resp.json() if "json" in str(resp.headers.get("content-type", "")).lower() else {}
    except Exception as e:
        raise RuntimeError(f"fallback_process_api_request_failed:{e}") from e

    if not isinstance(data, dict) or str(data.get("code") or "").lower() != "ok":
        raise RuntimeError(f"fallback_process_api_not_ok:{data}")

    table = data.get("table") if isinstance(data.get("table"), list) else []
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in table:
        if not isinstance(row, dict):
            continue
        mid = str(row.get("menuId") or "").strip()
        if not mid or mid in seen:
            continue
        seen.add(mid)
        name = str(row.get("menuName") or row.get("processName") or mid).strip()
        out.append(
            {
                "id": mid,
                "menuName": name,
                "menuType": str(row.get("menuType") or "MENU").upper(),
                "formId": str(row.get("formId") or "").strip(),
                "path": name,
            }
        )
    return out


def _run_apaas_onboarding_smoke_checks(
    *, system_id: str, instance_id: str, rule_id: str,
    expect_menus: bool, expect_instance: bool, expect_published: bool, expect_rule: bool,
) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    sys_obj = datasource_config.get_apaas_system(system_id)
    checks.append({"name": "system_enabled", "ok": bool(sys_obj and getattr(sys_obj, "enabled", False)), "detail": f"system_id={system_id}"})

    if expect_menus:
        menu_count = len(getattr(sys_obj, "allowed_menus", []) or []) if sys_obj else 0
        checks.append({"name": "allowed_menus_ready", "ok": menu_count > 0, "detail": f"allowed_menus={menu_count}"})

    if expect_instance:
        from marsagent.config.agent_instance_store import agent_instance_store
        inst = agent_instance_store.get(instance_id) if instance_id else None
        checks.append({"name": "instance_exists", "ok": bool(inst), "detail": f"instance_id={instance_id}"})
        if expect_published:
            checks.append({"name": "instance_published", "ok": bool(inst and inst.get("published")), "detail": f"instance_published={bool(inst and inst.get('published'))}"})

    if expect_rule:
        rules = load_agent_main_rules()
        matched = any(str(r.get("id") or "") == rule_id for r in rules)
        checks.append({"name": "rule_exists", "ok": matched, "detail": f"rule_id={rule_id}"})

    return checks


# -- 系统 CRUD --

@router.get("/api/v1/apaas-systems")
async def list_apaas_systems(request: Request):
    """获取 aPaaS 系统列表。"""
    _require_admin(request)
    systems = datasource_config.list_apaas_systems()
    result = []
    for s in systems:
        d = s.model_dump()
        d["password"] = ""
        d["has_password"] = bool(s.password_ref or s.password)
        d["has_client_secret"] = bool(s.client_secret_ref or apaas_auth_service.get_client_secret(s.id))
        d["auth_mode"] = get_apaas_auth_mode()
        d["username_masked"] = _mask_account(s.username)
        d["suggested_skills"] = build_apaas_skills(s.name, d.get("allowed_menus") or [])
        result.append(d)
    return {"systems": result}


@router.post("/api/v1/apaas-systems")
async def add_apaas_system(auth_request: Request, request: APaaSSystemRequest):
    """添加 aPaaS 系统配置。"""
    _require_admin(auth_request)
    config_data = request.model_dump()
    config_data["username"] = str(request.username or "").strip()
    config_data["password_ref"] = _upsert_legacy_password(request.id, request.password)
    config_data["password"] = ""
    config_data["client_secret_ref"] = str(config_data.get("client_secret_ref") or "")
    mode = get_apaas_auth_mode()
    if mode == "sso_only" and config_data.get("enabled") and not bool(config_data.get("credential_active")):
        raise HTTPException(status_code=400, detail="请先完成凭证测试，测试通过后再启用系统。")

    config = APaaSSystemConfig(**config_data)
    datasource_config.add_apaas_system(config)
    datasource_config.save_to_file()
    return {"message": f"aPaaS 系统 {config.name} 添加成功", "id": config.id}


class APaaSSystemEnabledPatch(BaseModel):
    """仅更新启用状态。"""
    enabled: bool


@router.patch("/api/v1/apaas-systems/{system_id}/enabled")
async def patch_apaas_system_enabled(system_id: str, auth_request: Request, body: APaaSSystemEnabledPatch):
    """仅切换 aPaaS 系统的启用/停用状态，无需提交完整表单。"""
    _require_admin(auth_request)
    existing = datasource_config.get_apaas_system(system_id)
    if not existing:
        raise HTTPException(status_code=404, detail=f"aPaaS 系统 {system_id} 不存在")
    data = existing.model_dump()
    data["enabled"] = body.enabled
    config = APaaSSystemConfig(**data)
    datasource_config.add_apaas_system(config)
    datasource_config.save_to_file()
    return {"message": "已启用" if body.enabled else "已停用", "enabled": body.enabled}


@router.put("/api/v1/apaas-systems/{system_id}")
async def update_apaas_system(system_id: str, auth_request: Request, request: APaaSSystemRequest):
    """更新 aPaaS 系统配置。"""
    _require_admin(auth_request)
    existing = datasource_config.get_apaas_system(system_id)
    if not existing:
        raise HTTPException(status_code=404, detail=f"aPaaS 系统 {system_id} 不存在")
    config_data = request.model_dump()
    config_data["id"] = system_id
    config_data["username"] = str(request.username or "").strip() or str(existing.username or "")
    config_data["password_ref"] = _upsert_legacy_password(system_id, request.password, existing.password_ref)
    config_data["password"] = ""
    config_data["client_secret_ref"] = str(existing.client_secret_ref or "")
    mode = get_apaas_auth_mode()
    if mode == "sso_only" and config_data.get("enabled") and not bool(config_data.get("credential_active") or existing.credential_active):
        raise HTTPException(status_code=400, detail="请先完成凭证测试，测试通过后再启用系统。")

    config = APaaSSystemConfig(**config_data)
    datasource_config.add_apaas_system(config)
    datasource_config.save_to_file()
    return {"message": f"aPaaS 系统 {config.name} 更新成功"}


@router.put("/api/v1/apaas-systems/{system_id}/credentials")
async def upsert_apaas_system_credentials(system_id: str, request: APaaSSystemCredentialPayload, auth_request: Request):
    """保存/更新 aPaaS 系统凭证（不回传明文 secret）。"""
    _require_admin(auth_request)
    cfg = datasource_config.get_apaas_system(system_id)
    if not cfg:
        raise HTTPException(status_code=404, detail=f"aPaaS 系统 {system_id} 不存在")

    cfg.auth_type = str(request.auth_type or "client_credentials")
    cfg.client_id = str(request.client_id or "")
    cfg.token_url = str(request.token_url or "")
    cfg.scope = str(request.scope or "")
    cfg.credential_active = bool(request.is_active and cfg.credential_active)

    if str(request.client_secret or "").strip():
        ref = apaas_auth_service.save_client_secret(system_id, request.client_secret)
        cfg.client_secret_ref = ref

    datasource_config.add_apaas_system(cfg)
    datasource_config.save_to_file()
    return {
        "system_id": system_id,
        "saved": True,
        "credential_active": bool(cfg.credential_active),
        "has_client_secret": bool(cfg.client_secret_ref),
    }


@router.post("/api/v1/apaas-systems/{system_id}/credentials/test")
async def test_apaas_system_credentials(system_id: str, auth_request: Request):
    """测试系统级凭证并回写 credential_active。"""
    _require_admin(auth_request)
    cfg = datasource_config.get_apaas_system(system_id)
    if not cfg:
        raise HTTPException(status_code=404, detail=f"aPaaS 系统 {system_id} 不存在")

    try:
        result = apaas_auth_service.test_credentials(system_id)
        cfg.credential_active = bool(result.get("ok"))
        datasource_config.add_apaas_system(cfg)
        datasource_config.save_to_file()
        return {**result, "credential_active": cfg.credential_active}
    except Exception as e:
        cfg.credential_active = False
        datasource_config.add_apaas_system(cfg)
        datasource_config.save_to_file()
        return {"system_id": system_id, "ok": False, "credential_active": False, "error": str(e)}


@router.delete("/api/v1/apaas-systems/{system_id}")
async def delete_apaas_system(system_id: str, request: Request):
    """删除 aPaaS 系统配置。"""
    _require_admin(request)
    from marsagent.config.vault import vault

    existing = datasource_config.get_apaas_system(system_id)
    if not existing:
        raise HTTPException(status_code=404, detail=f"aPaaS 系统 {system_id} 不存在")

    if existing.password_ref:
        vault.delete_credential(existing.password_ref)
    if existing.client_secret_ref:
        vault.delete_credential(existing.client_secret_ref)

    datasource_config.remove_apaas_system(system_id)
    datasource_config.save_to_file()
    return {"message": f"aPaaS 系统 {system_id} 已删除"}


@router.post("/api/v1/apaas-systems/{system_id}/test")
async def test_apaas_system(system_id: str, request: Request):
    """测试 aPaaS 系统连接。"""
    _require_admin(request)
    from marsagent.config.vault import vault

    config = datasource_config.get_apaas_system(system_id)
    if not config:
        raise HTTPException(status_code=404, detail=f"aPaaS 系统 {system_id} 不存在")

    mode = get_apaas_auth_mode()
    auth_type = str(getattr(config, "auth_type", "") or "legacy_password").strip().lower()
    token_auth_types = {"client_credentials", "oauth2", "custom"}
    should_try_credential = auth_type in token_auth_types or mode == "sso_only"
    should_try_legacy = mode != "sso_only"

    checks: list[dict[str, Any]] = []
    failures: list[str] = []

    if should_try_credential:
        try:
            token_result = apaas_auth_service.test_credentials(system_id, allow_legacy=True)
            token_ok = bool(token_result.get("ok"))
            checks.append(
                {
                    "method": "credential",
                    "ok": token_ok,
                    "mode": str(token_result.get("mode") or mode),
                }
            )
            if token_ok:
                return {"system_id": system_id, "connected": True, "mode": mode, "checks": checks}
            failures.append("凭证测试失败: token_missing")
        except Exception as e:
            err = str(e)
            logger.warning("apaas_test_credentials_failed", system_id=system_id, error=err)
            checks.append({"method": "credential", "ok": False, "error": err})
            failures.append(f"凭证测试失败: {err}")

    if should_try_legacy:
        try:
            password = vault.get_apaas_password(system_id, config.password)
            if not password:
                raise RuntimeError("未配置密码（legacy）")
            APaaSClient = _load_apaas_client_cls()
            client = APaaSClient(config.url)
            client.login(config.username, password)
            checks.append({"method": "legacy_password", "ok": True})
            return {"system_id": system_id, "connected": True, "mode": mode, "checks": checks}
        except Exception as e:
            err = str(e)
            logger.warning("apaas_test_legacy_failed", system_id=system_id, error=err)
            checks.append({"method": "legacy_password", "ok": False, "error": err})
            failures.append(f"账号密码测试失败: {err}")
    elif not should_try_credential:
        failures.append("当前为 sso_only 模式，且未配置可测试凭证")

    if not failures:
        failures.append("未找到可用的认证方式，请检查认证类型与凭证配置")

    return {
        "system_id": system_id,
        "connected": False,
        "mode": mode,
        "checks": checks,
        "error": "；".join(failures),
    }


@router.get("/api/v1/apaas-systems/{system_id}/menus")
async def list_apaas_system_menus(system_id: str, request: Request):
    """拉取指定 aPaaS 系统的菜单树。"""
    user = _require_admin(request)

    cfg = datasource_config.get_apaas_system(system_id)
    if not cfg:
        raise HTTPException(status_code=404, detail=f"aPaaS 系统 {system_id} 不存在")
    try:
        client = _build_apaas_client_with_available_auth(
            system_id,
            cfg,
            mars_user_id=str(user.get("id") or ""),
            mars_user_login=str(user.get("username") or ""),
        )
        try:
            menus = client.get_menus()
            flat = _flatten_apaas_menus(menus)
        except Exception as primary_err:
            # 某些部署下 menu/v2 只接受特定登录态；兜底用 process 列表构造菜单。
            logger.warning("apaas_fetch_menus_primary_failed_try_fallback", system_id=system_id, error=str(primary_err))
            flat = _fetch_menus_via_process_api(client)
        if not flat:
            raise HTTPException(
                status_code=422,
                detail="登录成功但未获取到菜单。请检查：1) 系统地址是否为具体应用地址；2) 该账号是否具备应用菜单权限；3) 是否已进入正确业务应用。",
            )
        return {"system_id": system_id, "menus": flat, "suggested_skills": build_apaas_skills(cfg.name, flat)}
    except Exception as e:
        logger.warning("apaas_fetch_menus_failed", system_id=system_id, error=str(e))
        mode = get_apaas_auth_mode()
        hint = "。若在 SSO 模式，请先到 aPaaS 绑定管理完成当前用户绑定。" if mode in {"hybrid", "sso_only"} else ""
        raise HTTPException(status_code=502, detail=f"拉取菜单失败：{e}{hint}")


@router.post("/api/v1/apaas-systems/preview-menus")
async def preview_apaas_system_menus(req: APaaSSystemRequest, request: Request):
    """用表单输入临时拉取菜单（不落库）。"""
    user = _require_admin(request)
    if not (req.id or "").strip():
        raise HTTPException(status_code=400, detail="请先填写系统 ID 并保存后，再拉取菜单")
    existing = datasource_config.get_apaas_system(req.id)
    try:
        if existing:
            client = _build_apaas_client_with_available_auth(
                req.id,
                existing,
                mars_user_id=str(user.get("id") or ""),
                mars_user_login=str(user.get("username") or ""),
            )
            system_name = existing.name or req.id or "aPaaS系统"
        else:
            # 兼容旧流程：未保存时允许直接用表单信息预览菜单（仅临时，不落库）。
            APaaSClient = _load_apaas_client_cls()

            if not str(req.url or "").strip():
                raise HTTPException(status_code=400, detail="请先填写系统地址")
            if not str(req.username or "").strip() or not str(req.password or "").strip():
                raise HTTPException(status_code=400, detail="请先填写账号与密码，或先保存系统凭证")
            client = APaaSClient(req.url)
            client.login(req.username, req.password)
            system_name = req.name or req.id or "aPaaS系统"
        try:
            menus = client.get_menus()
            flat = _flatten_apaas_menus(menus)
        except Exception as primary_err:
            logger.warning("apaas_preview_menus_primary_failed_try_fallback", system_id=req.id, error=str(primary_err))
            flat = _fetch_menus_via_process_api(client)
        if not flat:
            raise HTTPException(
                status_code=422,
                detail="登录成功但未获取到菜单。请检查系统地址、账号权限和业务应用。",
            )
        return {"menus": flat, "suggested_skills": build_apaas_skills(system_name, flat)}
    except Exception as e:
        logger.warning("apaas_preview_menus_failed", system_id=req.id, error=str(e))
        raise HTTPException(status_code=502, detail=f"拉取菜单失败：{e}")


# -- 用户绑定 --

@router.get("/api/v1/apaas/bindings/me")
async def get_my_apaas_binding(system_id: str, request: Request):
    user = _require_current_user(request)
    mars_user_id = str(user.get("id") or user.get("username") or "").strip()
    if not mars_user_id:
        raise HTTPException(status_code=401, detail="用户身份缺失")
    binding = apaas_user_binding_service.get_binding(
        tenant_id="default",
        system_id=system_id,
        mars_user_id=mars_user_id,
    )
    return {
        "system_id": system_id,
        "mars_user_id": mars_user_id,
        "binding": binding.model_dump() if binding else None,
        "bound": bool(binding),
    }


@router.post("/api/v1/apaas/bindings/sync")
async def sync_apaas_bindings(req: APaaSBindingsSyncRequest, request: Request):
    _require_admin(request)
    result = apaas_user_binding_service.sync_bindings(req.items or [])
    return result


@router.post("/api/v1/apaas/bindings/manual")
async def manual_bind_apaas(req: APaaSManualBindingRequest, request: Request):
    _require_admin(request)
    binding = apaas_user_binding_service.manual_bind(req)
    return {"binding": binding.model_dump()}


@router.get("/api/v1/apaas/bindings")
async def list_apaas_bindings(
    request: Request,
    tenant_id: str = "",
    system_id: str = "",
    mars_user_id: str = "",
    limit: int = 200,
):
    _require_admin(request)
    items = apaas_user_binding_service.list_bindings(
        tenant_id=tenant_id,
        system_id=system_id,
        mars_user_id=mars_user_id,
        limit=limit,
    )
    return {"items": [x.model_dump() for x in items]}


@router.get("/api/v1/apaas/audit")
async def list_apaas_audit(request: Request, limit: int = 100, system_id: str = "", trace_id: str = ""):
    _require_admin(request)
    return {"items": apaas_audit_store.list(limit=limit, system_id=system_id, trace_id=trace_id)}


@router.get("/api/v1/apaas/audit/summary")
async def apaas_audit_summary(request: Request):
    _require_admin(request)
    return apaas_audit_store.summary_24h()


# -- 自动接入 --

@router.post("/api/v1/onboarding/apaas/preview")
async def preview_apaas_onboarding(req: APaaSAutoOnboardingRequest, request: Request):
    """生成 aPaaS 自动接入草案（不落库）并签发一次确认令牌。"""
    user = _require_admin(request)
    username = user.get("username") or "admin"
    is_admin = (user.get("role") == "admin")
    from marsagent.config.vault import vault

    draft = build_apaas_onboarding_draft(req.model_dump())
    missing = []
    if not draft["system"].get("url"):
        missing.append("系统地址 URL")
    if not draft["system"].get("username"):
        missing.append("用户名")
    hints = extract_apaas_hints(req.message or "")
    password = str(req.password or "").strip() or str(hints.get("password") or "").strip()
    if not password:
        missing.append("密码")

    options = {
        "create_instance": bool(req.create_instance),
        "publish_instance": bool(req.publish_instance),
        "create_rule": bool(req.create_rule),
        "enable_rule": bool(req.enable_rule),
        "fetch_menus": bool(req.fetch_menus),
        "run_smoke_checks": bool(req.run_smoke_checks),
        "rollback_on_smoke_fail": bool(req.rollback_on_smoke_fail),
    }
    confirmation = create_apaas_onboarding_confirmation(created_by=username, draft=draft, options=options)
    draft_id = str(confirmation.get("draft_id") or "")

    if password and draft_id:
        vault.store_credential(f"onboarding_draft:{draft_id}", password)

    return {
        "draft": draft,
        "missing_required": missing,
        "ready_to_apply": len(missing) == 0,
        "requires_confirmation": True,
        "draft_id": confirmation["draft_id"],
        "confirmation_token": confirmation["confirmation_token"],
        "expires_at": confirmation["expires_at"],
        "created_by": username if is_admin else "self",
        "apply_hint": "调用 /api/v1/onboarding/apaas/apply 并携带 draft_id + confirmation_token + confirm_apply=true 以提交",
    }


@router.post("/api/v1/onboarding/apaas/apply")
async def apply_apaas_onboarding(req: APaaSAutoOnboardingRequest, request: Request):
    """应用 aPaaS 自动接入草案：需一次确认，支持 smoke 校验与失败回滚。"""
    user = _require_admin(request)
    username = user.get("username") or "admin"
    is_admin = (user.get("role") == "admin")
    from marsagent.config.vault import vault
    from marsagent.config.agent_instance_store import agent_instance_store

    options = {
        "create_instance": bool(req.create_instance),
        "publish_instance": bool(req.publish_instance),
        "create_rule": bool(req.create_rule),
        "enable_rule": bool(req.enable_rule),
        "fetch_menus": bool(req.fetch_menus),
        "run_smoke_checks": bool(req.run_smoke_checks),
        "rollback_on_smoke_fail": bool(req.rollback_on_smoke_fail),
    }
    draft_id = str(req.draft_id or "").strip()
    token = str(req.confirmation_token or "").strip()
    draft: dict[str, Any]
    if draft_id:
        try:
            rec = get_apaas_onboarding_confirmation(
                draft_id=draft_id, confirmation_token=token, current_user=username, is_admin=is_admin,
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        if not req.confirm_apply:
            raise HTTPException(status_code=409, detail="请设置 confirm_apply=true 后再提交")
        draft = dict(rec.get("draft") or {})
        stored_options = rec.get("options") or {}
        if isinstance(stored_options, dict):
            options.update({k: v for k, v in stored_options.items() if k in options})
    else:
        draft = build_apaas_onboarding_draft(req.model_dump())
        if not req.confirm_apply:
            confirmation = create_apaas_onboarding_confirmation(created_by=username, draft=draft, options=options)
            hints = extract_apaas_hints(req.message or "")
            password = str(req.password or "").strip() or str(hints.get("password") or "").strip()
            if password:
                vault.store_credential(f"onboarding_draft:{confirmation['draft_id']}", password)
            return JSONResponse(
                status_code=202,
                content={
                    "ok": False, "requires_confirmation": True, "draft": draft,
                    "draft_id": confirmation["draft_id"], "confirmation_token": confirmation["confirmation_token"],
                    "expires_at": confirmation["expires_at"], "message": "已生成待确认草案，请确认后提交",
                },
            )

    sys_cfg = draft["system"]
    sid = str(sys_cfg.get("id") or "").strip()
    url = str(sys_cfg.get("url") or "").strip()
    account = str(sys_cfg.get("username") or "").strip()
    hints = extract_apaas_hints(req.message or "")
    password = str(req.password or "").strip() or str(hints.get("password") or "").strip()
    if not password and draft_id:
        password = vault.get_credential_or_default(f"onboarding_draft:{draft_id}", "")

    if not sid or not url or not account or not password:
        raise HTTPException(status_code=400, detail="自动接入缺少必填信息：系统ID/URL/用户名/密码")

    warnings: list[str] = []
    created_instance_id = ""
    created_rule_id = ""
    menus_count = 0
    allowed_menus_count = 0

    old_system = datasource_config.get_apaas_system(sid)
    old_rules = load_agent_main_rules() if options["create_rule"] else []
    old_cred_name = f"apaas_system:{sid}"
    old_cred_exists = vault.has_credential(old_cred_name)

    def _rollback(reason: str) -> dict[str, Any]:
        if created_instance_id:
            try:
                agent_instance_store.delete(created_instance_id, username, True)
            except Exception:
                pass
        try:
            if old_system:
                datasource_config.add_apaas_system(old_system)
            else:
                datasource_config.remove_apaas_system(sid)
            datasource_config.save_to_file()
        except Exception:
            pass
        if options["create_rule"]:
            try:
                save_agent_main_rules(old_rules)
            except Exception:
                pass
        try:
            if not old_cred_exists and vault.has_credential(old_cred_name):
                vault.delete_credential(old_cred_name)
        except Exception:
            pass
        return {"ok": False, "rolled_back": True, "reason": reason}

    try:
        cred_name = f"apaas_system:{sid}"
        vault.store_credential(cred_name, password)
        config = APaaSSystemConfig(
            id=sid, name=str(sys_cfg.get("name") or sid), url=url, username=account,
            password="", password_ref=cred_name, description=f"auto-onboarding by {username}",
            enabled=True, allowed_menus=[],
        )
        datasource_config.add_apaas_system(config)

        if options["fetch_menus"]:
            try:
                APaaSClient = _load_apaas_client_cls()
                client = APaaSClient(url)
                client.login(account, password)
                menus = client.get_menus()
                flat = _flatten_apaas_menus(menus)
                menus_count = len(flat)
                config.allowed_menus = _pick_default_allowed_menus(flat, limit=30)
                allowed_menus_count = len(config.allowed_menus)
                datasource_config.add_apaas_system(config)
                if menus_count == 0:
                    warnings.append("登录成功但菜单为空，请确认应用 URL 是否为具体应用路径")
            except Exception as e:
                warnings.append(f"菜单拉取失败: {e}")

        datasource_config.save_to_file()

        if options["create_instance"]:
            draft_config = dict(draft["instance_draft"]["config"] or {})
            generated_skills = build_apaas_skills(config.name, config.allowed_menus)
            draft_config["skills"] = _merge_skills(draft_config.get("skills"), generated_skills)
            inst = agent_instance_store.create(
                name=draft["instance_draft"]["name"],
                description=draft["instance_draft"]["description"],
                agent_type="apaas_agent",
                created_by=username,
                config=draft_config,
            )
            created_instance_id = str(inst.get("id") or "")
            if options["publish_instance"] and created_instance_id:
                updated = agent_instance_store.update(created_instance_id, username, True, published=True, enabled=True)
                if not updated:
                    warnings.append("实例创建成功，但自动发布失败")

        if options["create_rule"]:
            rule = dict(draft["rule_draft"])
            rule["enabled"] = bool(options["enable_rule"])
            created_rule_id = str(rule.get("id") or "")
            rules = load_agent_main_rules()
            exists = False
            for i, r in enumerate(rules):
                if str(r.get("id") or "") == created_rule_id:
                    rules[i] = rule
                    exists = True
                    break
            if not exists:
                rules.append(rule)
            save_agent_main_rules(rules)

        checks = []
        smoke_passed = True
        if options["run_smoke_checks"]:
            checks = _run_apaas_onboarding_smoke_checks(
                system_id=sid, instance_id=created_instance_id, rule_id=created_rule_id,
                expect_menus=options["fetch_menus"], expect_instance=options["create_instance"],
                expect_published=options["publish_instance"], expect_rule=options["create_rule"],
            )
            smoke_passed = all(bool(c.get("ok")) for c in checks)
            if not smoke_passed and options["rollback_on_smoke_fail"]:
                rb = _rollback("smoke_checks_failed")
                rb.update({
                    "system_id": sid, "instance_id": created_instance_id, "rule_id": created_rule_id,
                    "smoke_checks": checks, "warnings": warnings,
                })
                return rb

        if draft_id:
            mark_apaas_onboarding_confirmation_applied(draft_id)
            vault.delete_credential(f"onboarding_draft:{draft_id}")

        return {
            "ok": True, "system_id": sid, "instance_id": created_instance_id, "rule_id": created_rule_id,
            "menus_count": menus_count, "allowed_menus_count": allowed_menus_count,
            "warnings": warnings, "smoke_checks": checks, "smoke_passed": smoke_passed,
            "message": "aPaaS 自动接入已完成",
        }
    except Exception as e:
        logger.error("apaas_onboarding_apply_failed", error=str(e), system_id=sid)
        rb = _rollback(str(e))
        if draft_id:
            try:
                vault.delete_credential(f"onboarding_draft:{draft_id}")
            except Exception:
                pass
        rb.update({"system_id": sid, "message": "aPaaS 自动接入失败，已回滚"})
        return rb
