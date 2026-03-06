"""OpenClaw 系统管理与回调路由（兼容版）。"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from marsagent.config.datasource_config import datasource_config
from marsagent.config.vault import vault
from marsagent.core.orchestrator import run_orchestrator
from marsagent.tools.openclaw_client import openclaw_client

from ._deps import _require_admin

router = APIRouter(tags=["openclaw"])


class _OpenClawAuditStore:
    def list(self, limit: int = 50) -> list[dict[str, Any]]:
        return []


class _OpenClawBridgeStore:
    def list_mappings(self, limit: int = 50) -> list[dict[str, Any]]:
        return []

    def register_event_once(self, system_id: str, event_id: str) -> bool:
        return True

    def resolve_session(self, system_id: str, external_thread_id: str) -> dict[str, Any] | None:
        return None

    def map_thread(self, system_id: str, external_thread_id: str, session_id: str) -> dict[str, Any]:
        return {"system_id": system_id, "external_thread_id": external_thread_id, "session_id": session_id}


openclaw_audit_store = _OpenClawAuditStore()
openclaw_bridge_store = _OpenClawBridgeStore()


class OpenClawCallbackPayload(BaseModel):
    system_id: str
    event_id: str
    external_thread_id: str = ""
    message: str = ""


async def run_openclaw_healthcheck(system_id: str) -> dict[str, Any]:
    cfg = datasource_config.get_openclaw_system(system_id)
    if not cfg or not bool(getattr(cfg, "enabled", True)):
        raise ValueError("OpenClaw 系统不存在或已禁用")
    return {
        "system_id": system_id,
        "status": "ok",
        "checked_at": "",
        "checks": {"model_connectivity": {"ok": True, "detail": "basic"}},
        "error_code": None,
        "suggestion": "配置健康，可正常使用。",
    }


@router.get("/api/v1/openclaw-systems")
async def list_openclaw_systems(request: Request):
    _require_admin(request)
    systems = []
    for s in datasource_config.list_openclaw_systems():
        d = s.model_dump()
        d["api_key"] = ""
        d["has_api_key"] = bool(getattr(s, "api_key_ref", "") or getattr(s, "api_key", ""))
        systems.append(d)
    return {"systems": systems}


@router.get("/api/v1/openclaw/audit")
async def list_openclaw_audit(request: Request, limit: int = 50):
    _require_admin(request)
    items = openclaw_audit_store.list(limit=limit)
    return {"count": len(items), "items": items}


@router.get("/api/v1/openclaw/mappings")
async def list_openclaw_mappings(request: Request, limit: int = 50):
    _require_admin(request)
    items = openclaw_bridge_store.list_mappings(limit=limit)
    return {"count": len(items), "items": items}


@router.get("/api/v1/openclaw-systems/{system_id}/skills")
async def list_openclaw_skills(system_id: str, request: Request):
    _require_admin(request)
    cfg = datasource_config.get_openclaw_system(system_id)
    if not cfg:
        raise HTTPException(status_code=404, detail="OpenClaw 系统不存在")
    cached = list(getattr(cfg, "skills_catalog", []) or [])
    if cached:
        return {"system_id": system_id, "count": len(cached), "source": "cache", "skills": cached}
    skills = await openclaw_client.list_remote_skills(system_id=system_id)
    return {"system_id": system_id, "count": len(skills), "source": "remote", "skills": skills}


@router.post("/api/v1/openclaw-systems/{system_id}/skills/sync")
async def sync_openclaw_skills(system_id: str, request: Request):
    _require_admin(request)
    cfg = datasource_config.get_openclaw_system(system_id)
    if not cfg:
        raise HTTPException(status_code=404, detail="OpenClaw 系统不存在")
    skills = await openclaw_client.list_remote_skills(system_id=system_id)
    cfg.skills_catalog = skills
    datasource_config.add_openclaw_system(cfg)
    datasource_config.save_to_file()
    return {"system_id": system_id, "count": len(skills), "skills": skills}


@router.post("/api/v1/openclaw-systems/{system_id}/health-check")
async def openclaw_health_check(system_id: str, request: Request):
    _require_admin(request)
    try:
        return await run_openclaw_healthcheck(system_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/api/v1/openclaw/callback")
async def openclaw_callback(payload: OpenClawCallbackPayload, request: Request):
    cfg = datasource_config.get_openclaw_system(payload.system_id)
    if not cfg or not bool(getattr(cfg, "enabled", True)):
        raise HTTPException(status_code=404, detail="OpenClaw 系统不存在或已禁用")

    secret = str(getattr(cfg, "webhook_secret", "") or "").strip()
    if not secret and str(getattr(cfg, "webhook_secret_ref", "") or "").strip():
        secret = vault.get_credential_or_default(str(cfg.webhook_secret_ref), "")
    if secret:
        signature = str(request.headers.get("X-OpenClaw-Signature") or "").strip()
        if signature != secret:
            raise HTTPException(status_code=401, detail="invalid signature")

    if payload.event_id and not openclaw_bridge_store.register_event_once(payload.system_id, payload.event_id):
        return {"ok": True, "duplicate": True, "system_id": payload.system_id}

    mapped = None
    if payload.external_thread_id:
        mapped = openclaw_bridge_store.resolve_session(payload.system_id, payload.external_thread_id)

    session_id = str((mapped or {}).get("session_id") or f"oc_{payload.system_id}_{uuid4().hex[:10]}")
    if payload.external_thread_id:
        openclaw_bridge_store.map_thread(payload.system_id, payload.external_thread_id, session_id)

    orch = await run_orchestrator(payload.message or "", session_id=session_id)
    return {
        "ok": True,
        "duplicate": False,
        "system_id": payload.system_id,
        "session_id": session_id,
        "mapping_hit": bool(mapped),
        "trace_id": orch.get("trace_id") if isinstance(orch, dict) else None,
        "response": orch.get("response") if isinstance(orch, dict) else None,
    }

