"""老系统（Browser Systems）管理路由。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from marsagent.config.datasource_config import datasource_config
from marsagent.models.schemas import BrowserSystemConfig
from marsagent.utils.logger import get_logger

from ._deps import _mask_account, _require_admin

logger = get_logger(__name__)

router = APIRouter(tags=["browser-systems"])


class BrowserSystemRequest(BaseModel):
    id: str
    name: str
    login_url: str
    username: str = ""
    password: str = ""
    description: str = ""


@router.get("/api/v1/browser-systems")
async def list_browser_systems(request: Request):
    """获取老系统列表。"""
    _require_admin(request)
    systems = datasource_config.list_browser_systems()
    result = []
    for s in systems:
        d = s.model_dump()
        d["password"] = ""
        d["has_password"] = bool(s.password_ref or s.password)
        d["username_masked"] = _mask_account(s.username)
        result.append(d)
    return {"systems": result}


@router.post("/api/v1/browser-systems")
async def add_browser_system(auth_request: Request, request: BrowserSystemRequest):
    """添加老系统配置。"""
    _require_admin(auth_request)
    from marsagent.agents.browser_agent import register_browser_system

    config_data = request.model_dump()
    existing = datasource_config.get_browser_system(config_data.get("id", ""))
    if existing and not (config_data.get("password") or "").strip():
        config_data["password"] = existing.password
        config_data["password_ref"] = existing.password_ref
    config = BrowserSystemConfig(**config_data)
    datasource_config.add_browser_system(config)
    register_browser_system(config_data)
    datasource_config.save_to_file()
    return {"message": f"系统 {config.name} 添加成功", "id": config.id}
