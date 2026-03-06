"""系统管理路由（健康检查、指标、模型管理、规则、回归、Trace）。"""

from __future__ import annotations

import json
import subprocess
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel

from marsagent.config.datasource_config import datasource_config
from marsagent.config.config_audit_store import config_audit_store
from marsagent.config.model_registry import get_active_model_id, list_models, set_active_model_id
from marsagent.config.llm_config import reset_llm_cache
from marsagent.config.trace_store import trace_store
from marsagent.config.apaas_audit_store import apaas_audit_store
from marsagent.config.model_usage_audit_store import model_usage_audit_store
from marsagent.core.agent_main_rules import (
    check_agent_main_rules,
    load_agent_main_rules,
    normalize_agent_main_rules,
    rules_file_path,
    save_agent_main_rules,
    validate_agent_main_rules,
)
from marsagent.core.orchestrator import run_orchestrator
from marsagent.core.registry import agent_registry
from marsagent.tools.mcp_client import mcp_client
from marsagent.tools.db_tools import db_manager
from marsagent.utils.health_checker import run_deep_checks
from marsagent.utils.llm_cache import llm_cache
from marsagent.utils.logger import get_logger
from marsagent.utils.telemetry import get_metrics_summary
from marsagent.utils.pool_monitor import pool_monitor

from ._deps import _require_admin

logger = get_logger(__name__)

router = APIRouter(tags=["system"])


# -- 请求模型 --

class AgentMainRulesUpdateRequest(BaseModel):
    rules: list[dict[str, Any]]

class PlannerSettingsUpdateRequest(BaseModel):
    no_rule_mode: str | None = None
    no_rule_fallback_reply: str | None = None
    no_rule_clarification_question: str | None = None
    execution_failure_mode: str | None = None
    execution_retry_count: int | None = None
    global_timeout_sec: int | None = None
    default_rule_timeout_sec: int | None = None


class DatasourceAgentMappingUpdateRequest(BaseModel):
    """数据源→Agent 类型映射与执行约束文案（部分更新即可）。"""
    source_to_agent: dict[str, str] | None = None
    source_guard: dict[str, str] | None = None


class ActiveModelRequest(BaseModel):
    model_id: str


class LLMModelCreateRequest(BaseModel):
    model_id: str
    model_name: str
    base_url: str
    api_key: str = ""
    provider: str = "openai"
    model: str = ""
    max_tokens: int = 4096
    temperature: float = 0.1
    supports_multimodal: bool = True
    model_type: str = "chat"
    status: str = "active"


class LLMModelTestRequest(BaseModel):
    model_id: str


class RegressionRunRequest(BaseModel):
    base_url: str = "http://127.0.0.1:8000"
    timeout: int = 45
    cases: str = "tests/regression_cases_50.json"


class ConfigRollbackRequest(BaseModel):
    dry_run: bool = False


class DependencyHealthRequest(BaseModel):
    """统一依赖健康检查请求，可选指定检查类型。"""
    types: list[str] | None = None  # 如 ["mcp", "llm", "apaas", "db"]，空则全部


# -- 健康 / 指标 --

@router.get("/api/v1/system/health")
async def system_health(deep: bool = False):
    """系统健康检查。"""
    health_results = await agent_registry.health_check_all()
    payload = {
        "status": "healthy",
        "agents": health_results,
        "agent_count": len(agent_registry.list_names()),
    }
    if deep:
        deps = await run_deep_checks()
        payload["dependencies"] = deps
        has_error = any(str(v.get("status") or "") == "error" for v in deps.values() if isinstance(v, dict))
        has_warn = any(str(v.get("status") or "") == "warning" for v in deps.values() if isinstance(v, dict))
        if has_error:
            payload["status"] = "degraded"
        elif has_warn:
            payload["status"] = "warning"
    return payload


@router.get("/api/v1/system/token-usage")
async def token_usage():
    """获取 LLM Token 用量统计。"""
    from marsagent.utils.rate_limiter import llm_tracker
    return llm_tracker.get_stats()


@router.get("/api/v1/system/resource-pools")
async def resource_pools():
    """获取资源池状态。"""
    from marsagent.utils.rate_limiter import browser_pool, sandbox_pool
    return {
        "browser": {"active": browser_pool.active_count, "available": browser_pool.available_count},
        "sandbox": {"active": sandbox_pool.active_count, "available": sandbox_pool.available_count},
        "db": db_manager.pool_metrics(),
    }


@router.get("/api/v1/system/db-pools")
async def db_pool_metrics():
    """数据库连接池实时指标。"""
    return {"pools": db_manager.pool_metrics()}


@router.get("/api/v1/system/metrics")
async def system_metrics():
    """获取系统可观测性指标汇总。"""
    metrics = get_metrics_summary()
    metrics["apaas_audit"] = apaas_audit_store.summary_24h()
    metrics["db_pools"] = db_manager.pool_metrics()
    metrics["llm_cache"] = llm_cache.summary()
    return metrics


@router.post("/api/v1/system/cache/flush")
async def flush_system_cache(request: Request):
    _require_admin(request)
    cleared = llm_cache.clear()
    return {"ok": True, "llm_cache_cleared": cleared}


@router.get("/metrics")
async def prometheus_metrics():
    """Prometheus text format metrics."""
    from marsagent.utils.telemetry import export_telemetry

    base = str(export_telemetry(format="prometheus", sample_rate=1.0, max_items=5000, sanitize=True))
    lines = [base.rstrip("\n")]
    lines.extend(pool_monitor.to_prometheus_lines())
    return Response(content="\n".join(lines) + "\n", media_type="text/plain; version=0.0.4; charset=utf-8")


@router.post("/api/v1/system/dependency-health")
async def dependency_health_check(req: DependencyHealthRequest, request: Request):
    """
    统一依赖健康检查与测试入口。覆盖 MCP、大模型、aPaaS、数据源的连通性与鉴权检查，
    返回每项状态与建议修复（可与 task-002 错误码/修复建议联动）。
    """
    _require_admin(request)
    from marsagent.services.dependency_health import run_dependency_health_check

    result = await run_dependency_health_check(types=req.types)
    return result


@router.get("/api/v1/system/health-board")
async def system_health_board():
    """能力健康看板（模型/MCP/数据源/知识库）。"""
    models = list_models()
    total_models = len(models)
    active_models = sum(1 for m in models if str(m.get("status") or "").lower() == "active")
    mcp_services = datasource_config.list_mcp_services()
    enabled_mcp = sum(1 for x in mcp_services if bool(getattr(x, "enabled", True)))
    datasources = datasource_config.list_datasources()
    enabled_ds = sum(1 for x in datasources if bool(getattr(x, "enabled", True))) if datasources else 0
    if datasources and enabled_ds == 0:
        enabled_ds = len(datasources)
    try:
        from marsagent.agents.rag_agent import vector_store

        kb_count = len(vector_store.list_collections() or [])
    except Exception:
        kb_count = 0

    def _score(enabled: int, total: int) -> int:
        if total <= 0:
            return 0
        return max(0, min(100, int(round((enabled / total) * 100))))

    board = [
        {"category": "models", "total": total_models, "healthy": active_models, "score": _score(active_models, total_models)},
        {"category": "mcp_services", "total": len(mcp_services), "healthy": enabled_mcp, "score": _score(enabled_mcp, len(mcp_services))},
        {"category": "datasources", "total": len(datasources), "healthy": enabled_ds, "score": _score(enabled_ds, len(datasources))},
        {"category": "knowledge_bases", "total": kb_count, "healthy": kb_count, "score": 100 if kb_count > 0 else 0},
    ]
    overall = int(round(sum(x["score"] for x in board) / max(1, len(board))))
    return {
        "overall_score": overall,
        "status": "healthy" if overall >= 80 else ("degraded" if overall >= 50 else "down"),
        "board": board,
    }


@router.get("/api/v1/system/capabilities")
async def system_capabilities():
    """获取系统当前所有已接入的能力概览。"""
    ds_list = []
    for ds in datasource_config.list_datasources():
        try:
            excel_imported = (
                str(getattr(ds, "id", "")).startswith("excel_")
                or str(getattr(ds, "description", "")).startswith("Excel 导入:")
            )
        except Exception:
            excel_imported = False
        ds_list.append({"id": ds.id, "name": ds.name, "type": ds.type, "excel_imported": excel_imported})

    mcp_list = [{"id": s.id, "name": s.name, "description": s.description} for s in datasource_config.list_mcp_services()]
    browser_list = [{"id": s.id, "name": s.name} for s in datasource_config.list_browser_systems()]
    apaas_list = [{"id": s.id, "name": s.name, "enabled": s.enabled} for s in datasource_config.list_apaas_systems()]
    openclaw_list = [{"id": s.id, "name": s.name, "enabled": s.enabled} for s in datasource_config.list_openclaw_systems()]

    knowledge_list = []
    try:
        from marsagent.agents.rag_agent import vector_store
        knowledge_list = [{"name": c} for c in vector_store.list_collections()]
    except Exception:
        pass

    return {
        "datasources": ds_list,
        "mcp_services": mcp_list,
        "browser_systems": browser_list,
        "openclaw_systems": openclaw_list,
        "apaas_systems": apaas_list,
        "knowledge_bases": knowledge_list,
    }


# -- 模型管理 --

@router.get("/api/v1/system/models")
async def system_models():
    """列出可用模型和当前活动模型。"""
    from marsagent.config.llm_models_store import get_active_model_ids_by_type

    return {
        "active_model_id": get_active_model_id(),
        "active_model_ids_by_type": get_active_model_ids_by_type(),
        "models": list_models(),
    }


@router.post("/api/v1/system/models/active")
async def set_system_active_model(req: ActiveModelRequest):
    """切换活动模型。"""
    from marsagent.config.llm_models_store import get_active_model_ids_by_type

    if not set_active_model_id(req.model_id):
        raise HTTPException(status_code=400, detail="model_id 不存在")
    reset_llm_cache()
    return {
        "active_model_id": get_active_model_id(),
        "active_model_ids_by_type": get_active_model_ids_by_type(),
    }


@router.post("/api/v1/system/models")
async def add_or_update_llm_model(req: LLMModelCreateRequest):
    """添加或更新大模型配置。"""
    from marsagent.config.llm_models_store import add_or_update_model
    try:
        row = add_or_update_model(
            model_id=req.model_id, model_name=req.model_name, base_url=req.base_url,
            api_key=req.api_key, provider=req.provider, model=req.model,
            max_tokens=req.max_tokens, temperature=req.temperature,
            supports_multimodal=req.supports_multimodal, model_type=req.model_type,
            status=req.status,
        )
        reset_llm_cache()
        return row
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.delete("/api/v1/system/models/{model_id}")
async def delete_llm_model(model_id: str):
    """删除大模型配置。"""
    from marsagent.config.llm_models_store import delete_model
    if not delete_model(model_id):
        raise HTTPException(status_code=404, detail="model_id 不存在")
    reset_llm_cache()
    return {"message": f"模型 {model_id} 已删除"}


@router.post("/api/v1/system/models/test")
async def test_llm_model(req: LLMModelTestRequest):
    """测试大模型联通性。"""
    from marsagent.config.llm_models_store import test_model_connectivity
    result = test_model_connectivity(req.model_id)
    return result


@router.get("/api/v1/system/model-types")
async def get_model_types():
    """获取所有支持的模型类型定义。"""
    from marsagent.config.llm_models_store import get_model_types as _get_types
    return {"model_types": _get_types()}


@router.get("/api/v1/system/model-usage")
async def get_model_usage(
    request: Request,
    limit: int = 100,
    model_id: str = "",
    username: str = "",
    trace_id: str = "",
    session_id: str = "",
    sensitive_only: bool = False,
    success: str = "",
):
    """查询大模型调用审计记录（管理员）。"""
    _require_admin(request)
    items = model_usage_audit_store.list(
        limit=limit,
        model_id=model_id,
        username=username,
        trace_id=trace_id,
        session_id=session_id,
        sensitive_only=sensitive_only,
        success=success,
    )
    return {"items": items}


@router.get("/api/v1/system/model-usage/summary")
async def get_model_usage_summary(request: Request, hours: int = 24, model_id: str = ""):
    """查询大模型调用审计汇总（管理员）。"""
    _require_admin(request)
    return model_usage_audit_store.summary(hours=hours, model_id=model_id)


# -- Agent-Main 规则 --

@router.get("/api/v1/system/agent-main-rules")
async def get_agent_main_rules():
    """查看 Agent-Main 外置规则。"""
    return {"rules_file": rules_file_path(), "rules": load_agent_main_rules()}


@router.put("/api/v1/system/agent-main-rules")
async def update_agent_main_rules(req: AgentMainRulesUpdateRequest, request: Request):
    """更新 Agent-Main 外置规则。"""
    admin_user = _require_admin(request)
    before = load_agent_main_rules()
    try:
        validate_agent_main_rules(req.rules)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"规则冲突：{e}")
    normalized = normalize_agent_main_rules(req.rules)
    save_agent_main_rules(normalized)
    after = load_agent_main_rules()
    config_audit_store.add(
        entity_type="agent_main_rules",
        entity_id="global",
        action="update",
        changed_by=str(admin_user.get("username") or admin_user.get("display_name") or "admin"),
        before=before,
        after=after,
        metadata={"rule_count_before": len(before), "rule_count_after": len(after)},
    )
    return {"rules_file": rules_file_path(), "rules": after}


@router.get("/api/v1/system/agent-main-rules/check")
async def check_agent_main_rules_api():
    """对当前 Agent-Main 规则做健康检查，返回 warnings 列表（不阻断保存）。"""
    rules = load_agent_main_rules()
    warnings = check_agent_main_rules(rules)
    return {
        "rule_count": len(rules),
        "enabled_count": sum(1 for r in rules if r.get("enabled", True)),
        "warning_count": len(warnings),
        "warnings": warnings,
    }


@router.get("/api/v1/system/planner-settings")
async def get_planner_settings_api():
    from marsagent.config.planner_settings_store import get_planner_settings

    return {"settings": get_planner_settings()}


@router.put("/api/v1/system/planner-settings")
async def update_planner_settings_api(req: PlannerSettingsUpdateRequest, request: Request):
    _require_admin(request)
    from marsagent.config.planner_settings_store import get_planner_settings, set_planner_settings

    current = get_planner_settings()
    merged = {**current, **req.model_dump(exclude_none=True)}
    return {"settings": set_planner_settings(merged)}


@router.get("/api/v1/system/datasource-agent-mapping")
async def get_datasource_agent_mapping_api():
    """返回数据源→Agent 类型映射配置（QueryFrame 直达路由用）。"""
    from marsagent.config.datasource_agent_mapping_store import get_datasource_agent_mapping_payload

    return get_datasource_agent_mapping_payload()


@router.put("/api/v1/system/datasource-agent-mapping")
async def update_datasource_agent_mapping_api(req: DatasourceAgentMappingUpdateRequest, request: Request):
    """更新数据源→Agent 类型映射或执行约束文案（仅改配置即生效）。"""
    _require_admin(request)
    from marsagent.config.datasource_agent_mapping_store import set_datasource_agent_mapping

    payload: dict[str, Any] = {}
    if req.source_to_agent is not None:
        payload["source_to_agent"] = req.source_to_agent
    if req.source_guard is not None:
        payload["source_guard"] = req.source_guard
    return {"mapping": set_datasource_agent_mapping(payload)}


# -- 回归测试 --

@router.post("/api/v1/regression/run")
async def run_regression_suite(req: RegressionRunRequest, request: Request):
    """执行回归用例并返回报告。"""
    _require_admin(request)
    cmd = [
        ".venv/bin/python", "scripts/run_regression_50.py",
        "--base-url", req.base_url, "--cases", req.cases,
        "--timeout", str(max(5, min(int(req.timeout), 180))),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=1800, check=False)
    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=504, detail="回归执行超时")
    if proc.returncode != 0:
        raise HTTPException(status_code=500, detail=f"回归执行失败: {(proc.stderr or proc.stdout or '').strip()[:500]}")
    try:
        payload = json.loads((proc.stdout or "").strip().splitlines()[-1])
    except Exception:
        payload = {"raw": (proc.stdout or "").strip()}
    return {"ok": True, "result": payload}


# -- Trace 回放 --

@router.get("/api/v1/traces/{trace_id}/replay")
async def replay_trace(trace_id: str, rerun: bool = False):
    """按 trace_id 查看历史执行，并可选择一键重放。"""
    record = trace_store.get(trace_id)
    if not record:
        raise HTTPException(status_code=404, detail="Trace 不存在")

    replay_result: dict[str, Any] | None = None
    compare: dict[str, Any] | None = None

    if rerun:
        req = record.get("request") or {}
        msg = (req.get("message") or "").strip()
        if not msg:
            raise HTTPException(status_code=400, detail="该 trace 缺少原始请求，无法重放")
        old_result = record.get("result") or {}
        replay_result = await run_orchestrator(
            msg, session_id=f"{record.get('session_id') or 'replay'}__replay",
            attachments=req.get("attachments") or [],
        )
        old_steps = old_result.get("execution_steps") or []
        new_steps = replay_result.get("execution_steps") or []
        old_err = old_result.get("error_code")
        new_err = replay_result.get("error_code")
        compare = {
            "old_trace_id": record.get("trace_id"),
            "new_trace_id": replay_result.get("trace_id"),
            "old_error_code": old_err, "new_error_code": new_err,
            "same_error_code": old_err == new_err,
            "same_intent": old_result.get("intent") == replay_result.get("intent"),
            "old_response_preview": str(old_result.get("response") or "")[:180],
            "new_response_preview": str(replay_result.get("response") or "")[:180],
            "old_step_count": len(old_steps), "new_step_count": len(new_steps),
            "old_failed_steps": sum(1 for s in old_steps if isinstance(s, dict) and s.get("status") in ("error", "failed")),
            "new_failed_steps": sum(1 for s in new_steps if isinstance(s, dict) and s.get("status") in ("error", "failed")),
        }

    return {"trace": record, "replay": replay_result, "compare": compare}


@router.get("/api/v1/traces")
async def list_traces(
    limit: int = 50,
    session_id: str | None = None,
    instance_id: str | None = None,
):
    """列出最近 trace；每条含 replay_url 便于跳转一键回放。"""
    items = trace_store.list(limit=limit, session_id=session_id)
    if instance_id:
        iid = str(instance_id).strip()
        items = [
            x
            for x in items
            if isinstance(x, dict)
            and str(((x.get("request") or {}).get("agent_instance_id") or "")).strip() == iid
        ]
    out = []
    for x in items:
        rec = dict(x) if isinstance(x, dict) else {}
        tid = (rec.get("trace_id") or "").strip()
        if tid:
            rec["replay_url"] = f"/api/v1/traces/{tid}/replay"
        out.append(rec)
    return {"traces": out}


@router.get("/api/v1/system/config-audit")
async def list_config_audit(request: Request, limit: int = 100, entity_type: str = "", entity_id: str = ""):
    _require_admin(request)
    items = config_audit_store.list(limit=limit, entity_type=entity_type, entity_id=entity_id)
    return {"count": len(items), "items": items}


@router.post("/api/v1/system/config-audit/{event_id}/rollback")
async def rollback_config_audit(event_id: str, req: ConfigRollbackRequest, request: Request):
    admin_user = _require_admin(request)
    item = config_audit_store.get(event_id)
    if not item:
        raise HTTPException(status_code=404, detail="审计记录不存在")
    entity_type = str(item.get("entity_type") or "")
    before = item.get("before")
    if req.dry_run:
        return {"ok": True, "dry_run": True, "entity_type": entity_type, "entity_id": item.get("entity_id", "")}

    if entity_type == "agent_main_rules":
        if not isinstance(before, list):
            raise HTTPException(status_code=400, detail="回滚快照无效")
        save_agent_main_rules(normalize_agent_main_rules(before))
    elif entity_type == "agent_instance":
        if not isinstance(before, dict):
            raise HTTPException(status_code=400, detail="回滚快照无效")
        from marsagent.config.agent_instance_store import agent_instance_store

        instance_id = str(item.get("entity_id") or "")
        rec = agent_instance_store.get(instance_id)
        if not rec:
            raise HTTPException(status_code=404, detail="实例不存在，无法回滚")
        updated = agent_instance_store.update(
            instance_id,
            str(admin_user.get("username") or "admin"),
            True,
            name=before.get("name"),
            description=before.get("description"),
            responsibility=before.get("responsibility"),
            config=before.get("config"),
            published=before.get("published"),
            enabled=before.get("enabled"),
        )
        if not updated:
            raise HTTPException(status_code=500, detail="实例回滚失败")
    else:
        raise HTTPException(status_code=400, detail=f"暂不支持回滚该实体类型: {entity_type}")

    config_audit_store.add(
        entity_type=entity_type,
        entity_id=str(item.get("entity_id") or ""),
        action="rollback",
        changed_by=str(admin_user.get("username") or admin_user.get("display_name") or "admin"),
        before=item.get("after"),
        after=item.get("before"),
        metadata={"source_event_id": event_id},
    )
    return {"ok": True, "rolled_back_event_id": event_id, "entity_type": entity_type, "entity_id": item.get("entity_id", "")}
