"""Skills 中台路由。"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from marsagent.config.agent_config_store import load_all as load_agent_configs
from marsagent.config.agent_instance_store import agent_instance_store
from marsagent.config.datasource_config import datasource_config
from marsagent.config.skill_center_store import skill_center_store
from marsagent.services.skill_center_migration_service import (
    deduplicate_skills,
    migrate_existing_skills,
)

from ._deps import _require_admin

router = APIRouter(tags=["skills"])


class SkillCreateRequest(BaseModel):
    id: str = ""
    name: str
    description: str = ""
    category: str = ""
    tags: list[str] = Field(default_factory=list)
    agent_types: list[str] = Field(default_factory=list)
    operations: list[str] = Field(default_factory=list)
    intent_scope: list[str] = Field(default_factory=list)
    operation_mode: Literal["read", "write"] = "read"
    requires_confirmation: bool = False
    risk_level: str = ""
    bindings: list[dict[str, Any]] = Field(default_factory=list)
    enabled: bool = True
    meta: dict[str, Any] = Field(default_factory=dict)


class SkillUpdateRequest(BaseModel):
    name: str | None = None
    description: str | None = None
    category: str | None = None
    tags: list[str] | None = None
    agent_types: list[str] | None = None
    operations: list[str] | None = None
    intent_scope: list[str] | None = None
    operation_mode: Literal["read", "write"] | None = None
    requires_confirmation: bool | None = None
    risk_level: str | None = None
    bindings: list[dict[str, Any]] | None = None
    enabled: bool | None = None
    meta: dict[str, Any] | None = None


class SkillMigrateRequest(BaseModel):
    dry_run: bool = False
    overwrite: bool = False


class SkillDeduplicateRequest(BaseModel):
    dry_run: bool = False


def _extract_skill_refs(skills: Any) -> set[str]:
    refs: set[str] = set()
    if not isinstance(skills, list):
        return refs
    for item in skills:
        if isinstance(item, str):
            text = item.strip()
            if text:
                refs.add(text)
        elif isinstance(item, dict):
            sid = str(item.get("id") or "").strip()
            name = str(item.get("name") or "").strip()
            if sid:
                refs.add(f"id:{sid}")
            if name:
                refs.add(f"name:{name}")
    return refs


def _build_ref_index(catalog: list[dict[str, Any]]) -> dict[str, set[str]]:
    idx: dict[str, set[str]] = defaultdict(set)
    for item in catalog:
        sid = str(item.get("id") or "").strip()
        name = str(item.get("name") or "").strip()
        if not sid:
            continue
        sid_key = sid.lower()
        idx[sid_key].add(sid)
        idx[f"id:{sid_key}"].add(sid)
        if name:
            name_key = name.lower()
            idx[name_key].add(sid)
            idx[f"name:{name_key}"].add(sid)
    return idx


def _to_ref_keys(refs: set[str]) -> set[str]:
    keys: set[str] = set()
    for raw in refs:
        text = str(raw or "").strip()
        if not text:
            continue
        low = text.lower()
        keys.add(low)
        if low.startswith("id:") or low.startswith("name:"):
            keys.add(low)
            continue
        keys.add(f"id:{low}")
        keys.add(f"name:{low}")
    return keys


@router.get("/api/v1/skills")
async def list_skills(
    request: Request,
    q: str = "",
    category: str = "",
    enabled: bool | None = None,
):
    _require_admin(request)
    items = skill_center_store.list_skills(q=q, category=category, enabled=enabled)
    return {"count": len(items), "items": items}


@router.get("/api/v1/skills/usage")
async def list_skill_usage(request: Request):
    _require_admin(request)

    catalog = skill_center_store.list_skills()
    index = _build_ref_index(catalog)
    config_counts: dict[str, int] = defaultdict(int)
    instance_counts: dict[str, int] = defaultdict(int)

    # Agent 级编排配置引用
    try:
        all_cfg = load_agent_configs()
        if isinstance(all_cfg, dict):
            for cfg in all_cfg.values():
                refs = _extract_skill_refs((cfg or {}).get("skills"))
                keys = _to_ref_keys(refs)
                hit: set[str] = set()
                for k in keys:
                    hit.update(index.get(k, set()))
                for sid in hit:
                    config_counts[sid] += 1
    except Exception:
        pass

    # OpenClaw 系统技能目录引用（作为配置引用统计）
    try:
        for system in datasource_config.list_openclaw_systems():
            system_catalog = list(getattr(system, "skills_catalog", []) or [])
            refs: set[str] = set()
            for entry in system_catalog:
                if isinstance(entry, str):
                    text = entry.strip()
                    if text:
                        refs.add(text)
                    continue
                if not isinstance(entry, dict):
                    continue
                sid = str(entry.get("id") or "").strip()
                name = str(entry.get("name") or "").strip()
                if sid:
                    refs.add(f"id:{sid}")
                if name:
                    refs.add(f"name:{name}")
            keys = _to_ref_keys(refs)
            hit: set[str] = set()
            for k in keys:
                hit.update(index.get(k, set()))
            for sid in hit:
                config_counts[sid] += 1
    except Exception:
        pass

    # 智能体实例引用
    try:
        instances = agent_instance_store.list_instances("all", "", True)
        for inst in instances:
            cfg = (inst or {}).get("config") or {}
            refs = _extract_skill_refs(cfg.get("skills"))
            keys = _to_ref_keys(refs)
            hit: set[str] = set()
            for k in keys:
                hit.update(index.get(k, set()))
            for sid in hit:
                instance_counts[sid] += 1
    except Exception:
        pass

    items: list[dict[str, Any]] = []
    used_skills = 0
    for item in catalog:
        sid = str(item.get("id") or "")
        conf = int(config_counts.get(sid, 0))
        inst = int(instance_counts.get(sid, 0))
        total = conf + inst
        if total > 0:
            used_skills += 1
        items.append(
            {
                "id": sid,
                "name": item.get("name", ""),
                "enabled": bool(item.get("enabled", True)),
                "agent_configs_ref_count": conf,
                "agent_instances_ref_count": inst,
                "total_ref_count": total,
            }
        )
    items.sort(key=lambda x: x["total_ref_count"], reverse=True)
    return {
        "count": len(items),
        "items": items,
        "summary": {
            "skills": len(items),
            "used_skills": used_skills,
        },
    }


@router.post("/api/v1/skills")
async def create_skill(request: Request, req: SkillCreateRequest):
    user = _require_admin(request)
    try:
        rec = skill_center_store.create_skill(req.model_dump(), created_by=str(user.get("username") or "admin"))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return rec


@router.post("/api/v1/skills/migrate-existing")
async def migrate_existing_skill_entries(request: Request, req: SkillMigrateRequest):
    user = _require_admin(request)
    result = migrate_existing_skills(
        actor=str(user.get("username") or "admin"),
        dry_run=bool(req.dry_run),
        overwrite=bool(req.overwrite),
    )
    return result


@router.post("/api/v1/skills/deduplicate")
async def deduplicate_skill_entries(request: Request, req: SkillDeduplicateRequest):
    user = _require_admin(request)
    result = deduplicate_skills(
        actor=str(user.get("username") or "admin"),
        dry_run=bool(req.dry_run),
    )
    return result


@router.get("/api/v1/skills/{skill_id}")
async def get_skill(request: Request, skill_id: str):
    _require_admin(request)
    rec = skill_center_store.get_skill(skill_id)
    if not rec:
        raise HTTPException(status_code=404, detail="Skill 不存在")
    return rec


@router.put("/api/v1/skills/{skill_id}")
async def update_skill(request: Request, skill_id: str, req: SkillUpdateRequest):
    user = _require_admin(request)
    payload = req.model_dump(exclude_none=True)
    try:
        rec = skill_center_store.update_skill(skill_id, payload, updated_by=str(user.get("username") or "admin"))
    except KeyError:
        raise HTTPException(status_code=404, detail="Skill 不存在")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return rec


@router.delete("/api/v1/skills/{skill_id}")
async def delete_skill(request: Request, skill_id: str):
    _require_admin(request)
    ok = skill_center_store.delete_skill(skill_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Skill 不存在")
    return {"ok": True, "skill_id": skill_id}
