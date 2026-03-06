"""统一依赖健康检查与测试入口。聚合 MCP、大模型、aPaaS、数据源等连通性与鉴权检查，并输出建议修复。"""

from __future__ import annotations

from typing import Any

from marsagent.config.datasource_config import datasource_config
from marsagent.config.llm_models_store import get_active_model_ids_by_type, test_model_connectivity
from marsagent.config.model_registry import list_models
from marsagent.services.mcp_service import run_mcp_service_test
from marsagent.utils.health_checker import check_datasources
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

DEFAULT_CHECK_TYPES = ("llm", "mcp", "apaas", "db")
SUPPORTED_TYPES = frozenset(DEFAULT_CHECK_TYPES)


def _item(id: str, ok: bool, message: str, fix_suggestion: str | None = None, detail: dict[str, Any] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"id": id, "ok": ok, "message": message}
    if fix_suggestion:
        out["fix_suggestion"] = fix_suggestion
    if detail:
        out["detail"] = detail
    return out


async def _check_llm() -> list[dict[str, Any]]:
    """检查大模型连通性与鉴权：对当前各类型活动模型执行 test_model_connectivity。"""
    results: list[dict[str, Any]] = []
    active_by_type = get_active_model_ids_by_type()
    # 若没有任何活动模型，则对 list_models 中 status=active 的取第一个做代表检查
    if not any((v or "").strip() for v in active_by_type.values()):
        models = [m for m in list_models() if str(m.get("status") or "").lower() == "active"]
        if models:
            mid = str(models[0].get("model_id") or "").strip()
            if mid:
                active_by_type = {"default": mid}
    for type_name, model_id in active_by_type.items():
        if not (model_id or "").strip():
            continue
        try:
            r = test_model_connectivity(model_id)
            ok = bool(r.get("ok"))
            msg = str(r.get("message") or "")
            suggestion = r.get("fix_suggestion") or r.get("user_message")
            results.append(_item(model_id, ok, msg, fix_suggestion=suggestion, detail={"model_type": type_name}))
        except Exception as e:
            logger.warning("dependency_health_llm_failed", model_id=model_id, error=str(e))
            results.append(_item(model_id, False, str(e), fix_suggestion="请检查模型 base_url、api_key 与网络。"))
    return results


async def _check_mcp() -> list[dict[str, Any]]:
    """检查 MCP 服务：连通性、鉴权、工具发现（含建议修复）。"""
    results: list[dict[str, Any]] = []
    services = datasource_config.list_mcp_services()
    for config in services:
        sid = (config.id or "").strip()
        if not sid:
            continue
        try:
            result = await run_mcp_service_test(config)
            ok = bool(result.ok)
            msg = result.message or ("连接成功" if ok else "测试失败")
            suggestion = (result.suggestion or "").strip() or (None if ok else "请检查 MCP 服务 URL 与鉴权参数。")
            results.append(_item(sid, ok, msg, fix_suggestion=suggestion, detail={"name": config.name}))
        except Exception as e:
            logger.warning("dependency_health_mcp_failed", service_id=sid, error=str(e))
            results.append(_item(sid, False, str(e), fix_suggestion="请检查 MCP 服务配置与网络。"))
    return results


def _load_apaas_client_cls():
    """加载 APaaSClient，与 agents.apaas.auth 保持一致。"""
    from marsagent.agents.apaas.auth import _load_apaas_client_cls as _load_cls
    return _load_cls()


async def _check_apaas() -> list[dict[str, Any]]:
    """检查 aPaaS 系统鉴权与连通性。"""
    from marsagent.config.feature_flags import get_apaas_auth_mode
    from marsagent.config.vault import vault
    from marsagent.services.apaas_auth_service import apaas_auth_service

    results: list[dict[str, Any]] = []
    mode = get_apaas_auth_mode()
    for config in datasource_config.list_apaas_systems():
        sid = (config.id or "").strip()
        if not sid:
            continue
        name = (getattr(config, "name", None) or sid)
        auth_type = str(getattr(config, "auth_type", "") or "legacy_password").strip().lower()
        token_types = {"client_credentials", "oauth2", "custom"}
        try:
            # 优先凭证鉴权
            if auth_type in token_types or mode == "sso_only":
                token_result = apaas_auth_service.test_credentials(sid, allow_legacy=True)
                ok = bool(token_result.get("ok"))
                msg = "鉴权通过" if ok else "凭证鉴权失败"
                suggestion = None if ok else "请检查 aPaaS 系统 client_id/client_secret 与授权配置。"
                results.append(_item(sid, ok, msg, fix_suggestion=suggestion, detail={"name": name, "auth": "credential"}))
                continue
            # 账号密码
            password = vault.get_apaas_password(sid, getattr(config, "password", ""))
            if not password:
                results.append(_item(sid, False, "未配置密码（legacy）", fix_suggestion="请在 Vault 或配置中填写 aPaaS 登录密码。", detail={"name": name}))
                continue
            APaaSClient = _load_apaas_client_cls()
            client = APaaSClient(config.url)
            client.login(config.username, password)
            results.append(_item(sid, True, "连接成功（账号密码）", detail={"name": name}))
        except Exception as e:
            err = str(e)
            logger.warning("dependency_health_apaas_failed", system_id=sid, error=err)
            suggestion = "请检查 aPaaS 系统地址、认证类型与凭证（client_id/client_secret 或账号密码）。"
            results.append(_item(sid, False, err, fix_suggestion=suggestion, detail={"name": name}))
    return results


async def _check_db() -> list[dict[str, Any]]:
    """检查数据源连通性。"""
    summary = await check_datasources()
    status = summary.get("status") or "ok"
    detail_str = str(summary.get("detail") or "")
    ok = status == "ok"
    if status == "warning":
        msg = f"部分数据源异常: {detail_str}"
    elif status == "error":
        msg = detail_str or "数据源检查失败"
    else:
        msg = detail_str or "数据源连通正常"
    # 返回一个汇总项；若有多个 datasource 可后续扩展为每库一条
    return [_item("datasources", ok, msg, fix_suggestion=None if ok else "请检查数据源连接串、网络与账号权限。", detail={"latency_ms": summary.get("latency_ms")})]


async def run_dependency_health_check(types: list[str] | None = None) -> dict[str, Any]:
    """
    执行统一依赖健康检查。按类型聚合 MCP、大模型、aPaaS、数据源的连通性与鉴权结果，并附带建议修复。

    Args:
        types: 要检查的类型列表，如 ["mcp", "llm", "apaas", "db"]。为 None 时检查全部。

    Returns:
        {
          "results": { "llm": [...], "mcp": [...], "apaas": [...], "db": [...] },
          "summary": { "ok_count": int, "fail_count": int }
        }
        每项为 { "id", "ok", "message", "fix_suggestion?", "detail?" }。
    """
    requested = [t.strip().lower() for t in (types or []) if (t or "").strip()]
    if not requested:
        requested = list(DEFAULT_CHECK_TYPES)
    else:
        requested = [t for t in requested if t in SUPPORTED_TYPES]

    results: dict[str, list[dict[str, Any]]] = {}
    if "llm" in requested:
        results["llm"] = await _check_llm()
    if "mcp" in requested:
        results["mcp"] = await _check_mcp()
    if "apaas" in requested:
        results["apaas"] = await _check_apaas()
    if "db" in requested:
        results["db"] = await _check_db()

    ok_count = 0
    fail_count = 0
    for items in results.values():
        for it in items:
            if it.get("ok"):
                ok_count += 1
            else:
                fail_count += 1

    return {
        "results": results,
        "summary": {"ok_count": ok_count, "fail_count": fail_count},
    }
