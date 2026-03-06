"""MCP 服务管理路由。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from marsagent.config.datasource_config import datasource_config
from marsagent.config.mcp_catalog import get_catalog, get_categories
from marsagent.models.mcp_models import MCPServiceTestResult
from marsagent.models.schemas import MCPServiceConfig
from marsagent.services.mcp_service import run_mcp_service_test
from marsagent.tools.mcp_client import mcp_client
from marsagent.utils.logger import get_logger

from ._deps import _require_admin

logger = get_logger(__name__)

router = APIRouter(tags=["mcp"])


class MCPServiceRequest(BaseModel):
    id: str
    name: str
    url: str
    transport: str = "http"
    description: str = ""
    auth_token: str = ""


@router.get("/api/v1/mcp-catalog")
async def list_mcp_catalog():
    """获取 MCP 服务市场目录。"""
    return {"catalog": get_catalog(), "categories": get_categories()}


@router.get("/api/v1/mcp-services")
async def list_mcp_services(request: Request):
    """获取 MCP 服务列表。"""
    _require_admin(request)
    return {"services": [s.model_dump() for s in datasource_config.list_mcp_services()]}


@router.post("/api/v1/mcp-services")
async def add_mcp_service(auth_request: Request, request: MCPServiceRequest):
    """添加 MCP 服务。"""
    _require_admin(auth_request)
    config = MCPServiceConfig(**request.model_dump())
    datasource_config.add_mcp_service(config)
    mcp_client.register_service(config)
    datasource_config.save_to_file()

    tools_count = 0
    try:
        tools = await mcp_client.discover_tools(config.id)
        tools_count = len(tools)
    except Exception as e:
        logger.warning("mcp_auto_discover_failed", service_id=config.id, error=str(e))

    return {
        "message": f"MCP 服务 {config.name} 添加成功",
        "id": config.id,
        "tools_discovered": tools_count,
    }


@router.put("/api/v1/mcp-services/{service_id}")
async def update_mcp_service(service_id: str, auth_request: Request, request: MCPServiceRequest):
    """更新 MCP 服务。"""
    _require_admin(auth_request)
    mcp_client.remove_service(service_id)
    datasource_config.remove_mcp_service(service_id)
    config = MCPServiceConfig(**request.model_dump())
    datasource_config.add_mcp_service(config)
    mcp_client.register_service(config)
    datasource_config.save_to_file()
    return {"message": f"MCP 服务 {config.name} 更新成功"}


@router.delete("/api/v1/mcp-services/{service_id}")
async def remove_mcp_service(service_id: str, request: Request):
    """删除 MCP 服务。"""
    _require_admin(request)
    mcp_client.remove_service(service_id)
    datasource_config.remove_mcp_service(service_id)
    datasource_config.save_to_file()
    return {"message": f"MCP 服务 {service_id} 已删除"}


@router.post("/api/v1/mcp-services/{service_id}/test")
async def test_mcp_service(service_id: str, request: Request):
    """测试 MCP 服务连通性与工具可用性。"""
    _require_admin(request)
    config = datasource_config.get_mcp_service(service_id)
    if not config:
        raise HTTPException(status_code=404, detail=f"MCP 服务 {service_id} 不存在")

    # 确保运行时客户端已注册该服务（应对热更新或启动后新增）
    mcp_client.register_service(config)

    result: MCPServiceTestResult = await run_mcp_service_test(config)
    return result.model_dump()
