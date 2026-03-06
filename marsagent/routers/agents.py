"""智能体管理 + 智能体实例路由。"""

from __future__ import annotations

from typing import Any
import os
import subprocess

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from marsagent.config.config_audit_store import config_audit_store
from marsagent.core.registry import agent_registry
from marsagent.utils.logger import get_logger

from ._deps import _get_current_username_and_admin, _require_admin

logger = get_logger(__name__)

router = APIRouter(tags=["agents"])


# -- 智能体类型 --

@router.get("/api/v1/agents")
async def list_agents():
    """获取所有智能体信息。"""
    agents_info = agent_registry.list_info()
    return {"agents": [a.model_dump() for a in agents_info]}


@router.get("/api/v1/agents/{name}/health")
async def agent_health(name: str):
    """检查智能体健康状态。"""
    agent = agent_registry.get(name)
    if not agent:
        raise HTTPException(status_code=404, detail=f"智能体 {name} 不存在")
    healthy = await agent.health_check()
    return {"agent": name, "healthy": healthy}


@router.get("/api/v1/agent-types/{agent_type}/allowed-bindings")
async def get_agent_type_allowed_bindings(agent_type: str):
    """返回该 agent_type 允许绑定的能力字段，供前端动态渲染。"""
    from marsagent.config.agent_instance_store import (
        AGENT_TYPE_ALLOWED_BINDINGS,
        _normalize_agent_type,
    )

    normalized = _normalize_agent_type(agent_type)
    allowed = AGENT_TYPE_ALLOWED_BINDINGS.get(normalized)
    if allowed is None:
        raise HTTPException(status_code=404, detail=f"未知的 agent_type: {agent_type}")
    return {
        "agent_type": normalized,
        "allowed_bindings": sorted(allowed),
        "supports_composite": normalized == "composite_agent",
    }


class AgentConfigRequest(BaseModel):
    system_prompt: str | None = None
    llm_model_id: str | None = None
    llm_multimodal_enabled: bool | None = None
    bound_datasources: list[str] | None = None
    bound_apaas: list[str] | None = None
    bound_mcp: list[str] | None = None
    bound_browser: list[str] | None = None
    bound_knowledge: list[str] | None = None


@router.get("/api/v1/agents/{name}/config")
async def get_agent_config(name: str):
    """获取智能体编排配置。"""
    if agent_registry.get(name) is None:
        raise HTTPException(status_code=404, detail=f"智能体 {name} 不存在")
    from marsagent.config.agent_config_store import get_config
    return get_config(name)


@router.put("/api/v1/agents/{name}/config")
async def update_agent_config(name: str, req: AgentConfigRequest):
    """更新智能体编排配置。"""
    if agent_registry.get(name) is None:
        raise HTTPException(status_code=404, detail=f"智能体 {name} 不存在")
    from marsagent.config.agent_config_store import set_config
    payload = req.model_dump(exclude_none=True)
    return set_config(name, payload)


# -- 智能体实例 --

class AgentInstanceCreate(BaseModel):
    name: str
    description: str = ""
    responsibility: str = ""
    agent_type: str
    config: dict[str, Any] | None = None


class AgentInstanceUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    responsibility: str | None = None
    config: dict[str, Any] | None = None
    published: bool | None = None
    enabled: bool | None = None


def _run_publish_gate() -> dict[str, Any]:
    """发布到 Main 前的门禁检查。"""
    gate_skip = str(os.getenv("MARSAGENT_PUBLISH_GATE_SKIP", "0")).strip() == "1"
    if gate_skip:
        return {"ok": True, "skipped": True, "message": "publish gate skipped by env"}

    smoke_cmd = ["./scripts/run_p0_smoke.sh"]
    env = {**os.environ, "SKIP_HTTP": "1"}
    proc = subprocess.run(smoke_cmd, capture_output=True, text=True, timeout=900, check=False, env=env)
    if proc.returncode != 0:
        return {
            "ok": False,
            "stage": "smoke",
            "message": (proc.stderr or proc.stdout or "").strip()[:600],
        }

    if str(os.getenv("MARSAGENT_PUBLISH_GATE_REQUIRE_REGRESSION", "0")).strip() == "1":
        reg_cmd = [".venv/bin/python", "scripts/run_regression_50.py", "--base-url", "http://127.0.0.1:8000"]
        reg = subprocess.run(reg_cmd, capture_output=True, text=True, timeout=3600, check=False)
        if reg.returncode != 0:
            return {
                "ok": False,
                "stage": "regression",
                "message": (reg.stderr or reg.stdout or "").strip()[:600],
            }
    return {"ok": True, "skipped": False, "message": "gate passed"}


@router.get("/api/v1/agent-instances")
async def list_agent_instances(request: Request, scope: str = "my"):
    """列表。scope=my | published | all(仅管理员)。"""
    username, is_admin = _get_current_username_and_admin(request)
    if scope not in ("my", "published", "all"):
        scope = "my"
    if scope == "all" and not is_admin:
        raise HTTPException(status_code=403, detail="需要管理员权限")
    from marsagent.config.agent_instance_store import agent_instance_store
    items = agent_instance_store.list_instances(scope, username, is_admin)
    return {"instances": items}


@router.get("/api/v1/embed-default-instance")
async def get_embed_default_instance():
    """返回会话悬浮窗默认打开的实例 id，供 embed 脚本使用；无则返回 null。无需鉴权，不依赖 agent-instances 路径避免被 {instance_id} 匹配。"""
    from marsagent.config.agent_instance_store import agent_instance_store
    instance_id = agent_instance_store.get_embed_default_instance_id()
    return {"instance_id": instance_id}


@router.post("/api/v1/agent-instances")
async def create_agent_instance(request: Request, req: AgentInstanceCreate):
    """创建智能体实例。"""
    username, _ = _get_current_username_and_admin(request)
    from marsagent.config.agent_instance_store import agent_instance_store
    try:
        rec = agent_instance_store.create(
            name=req.name, agent_type=req.agent_type, created_by=username,
            description=req.description or "", responsibility=req.responsibility or "", config=req.config,
        )
        return rec
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/api/v1/agent-instances/{instance_id}")
async def get_agent_instance(request: Request, instance_id: str):
    """获取单个实例。"""
    username, is_admin = _get_current_username_and_admin(request)
    from marsagent.config.agent_instance_store import agent_instance_store
    rec = agent_instance_store.get(instance_id)
    if not rec:
        raise HTTPException(status_code=404, detail="智能体实例不存在")
    if rec.get("created_by") != username and not rec.get("published") and not is_admin:
        raise HTTPException(status_code=403, detail="无权限查看")
    return rec


@router.put("/api/v1/agent-instances/{instance_id}")
async def update_agent_instance(request: Request, instance_id: str, req: AgentInstanceUpdate):
    """更新实例。"""
    username, is_admin = _get_current_username_and_admin(request)
    from marsagent.config.agent_instance_store import agent_instance_store
    payload = req.model_dump(exclude_none=True)
    before = agent_instance_store.get(instance_id)
    if not before:
        raise HTTPException(status_code=404, detail="实例不存在或无权限")
    publish_transition = ("published" in payload) and bool(payload.get("published")) and (not bool(before.get("published")))
    if publish_transition:
        gate = _run_publish_gate()
        if not gate.get("ok"):
            raise HTTPException(status_code=400, detail=f"发布门禁未通过（{gate.get('stage', 'unknown')}）: {gate.get('message', '')}")
    try:
        rec = agent_instance_store.update(instance_id, username, is_admin, **payload)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if rec is None:
        raise HTTPException(status_code=404, detail="实例不存在或无权限")
    config_audit_store.add(
        entity_type="agent_instance",
        entity_id=instance_id,
        action="update",
        changed_by=username,
        before=before,
        after=rec,
        metadata={
            "publish_transition": publish_transition,
            "fields": sorted(payload.keys()),
        },
    )
    return rec


@router.delete("/api/v1/agent-instances/{instance_id}")
async def delete_agent_instance(request: Request, instance_id: str):
    """删除实例。"""
    username, is_admin = _get_current_username_and_admin(request)
    from marsagent.config.agent_instance_store import agent_instance_store
    ok = agent_instance_store.delete(instance_id, username, is_admin)
    if not ok:
        raise HTTPException(status_code=404, detail="实例不存在或无权限")
    return {"message": "已删除"}
