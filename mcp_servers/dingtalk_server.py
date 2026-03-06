"""钉钉 MCP 代理服务：将钉钉 REST API 封装为本地 MCP 工具。

用法:
    python mcp_servers/dingtalk_server.py

环境变量:
    DINGTALK_APP_KEY - 钉钉应用 AppKey
    DINGTALK_APP_SECRET - 钉钉应用 AppSecret
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from typing import Any

import httpx
from mcp.server import Server
from mcp.server.sse import SseServerTransport
from mcp.types import Tool, TextContent
from starlette.applications import Starlette
from starlette.routing import Mount, Route
from starlette.responses import JSONResponse

# ============================================================
# 钉钉 API 客户端
# ============================================================

APP_KEY = os.environ.get("DINGTALK_APP_KEY", "dingqb2izyy95csm1myp")
APP_SECRET = os.environ.get("DINGTALK_APP_SECRET", "QmeLS6VM9xVRKrR33DJn_eWAewngq52Y3B10PgsJTiXUVblaO8ui7fiOJrCoMB7c")

_token_cache: dict[str, Any] = {"token": "", "expires_at": 0}


async def get_access_token() -> str:
    """获取钉钉 access_token（带缓存）。"""
    if _token_cache["token"] and time.time() < _token_cache["expires_at"] - 60:
        return _token_cache["token"]

    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.post(
            "https://api.dingtalk.com/v1.0/oauth2/accessToken",
            json={"appKey": APP_KEY, "appSecret": APP_SECRET},
        )
        data = resp.json()
        if "accessToken" not in data:
            raise RuntimeError(f"钉钉认证失败: {data}")

        _token_cache["token"] = data["accessToken"]
        _token_cache["expires_at"] = time.time() + data.get("expireIn", 7200)
        return _token_cache["token"]


async def dingtalk_api(method: str, path: str, body: dict | None = None) -> dict:
    """调用钉钉 REST API。"""
    token = await get_access_token()
    headers = {"x-acs-dingtalk-access-token": token, "Content-Type": "application/json"}
    url = f"https://api.dingtalk.com{path}"

    async with httpx.AsyncClient(timeout=30) as client:
        if method.upper() == "GET":
            resp = await client.get(url, headers=headers, params=body)
        else:
            resp = await client.post(url, headers=headers, json=body or {})

        if resp.status_code >= 400:
            return {"error": resp.text, "status_code": resp.status_code}
        return resp.json()


# ============================================================
# MCP 工具定义
# ============================================================

TOOLS = [
    Tool(
        name="dingtalk_send_message",
        description="通过钉钉发送工作通知消息给指定用户（通过手机号或邮箱查找用户）",
        inputSchema={
            "type": "object",
            "properties": {
                "content": {"type": "string", "description": "消息内容（文本）"},
                "user_id": {"type": "string", "description": "钉钉用户 userId（如已知）"},
                "mobile": {"type": "string", "description": "手机号（通过手机号查找用户）"},
            },
            "required": ["content"],
        },
    ),
    Tool(
        name="dingtalk_get_user_by_mobile",
        description="通过手机号查找钉钉用户信息",
        inputSchema={
            "type": "object",
            "properties": {
                "mobile": {"type": "string", "description": "手机号"},
            },
            "required": ["mobile"],
        },
    ),
    Tool(
        name="dingtalk_search_user",
        description="在钉钉通讯录中搜索用户（按邮箱或姓名）",
        inputSchema={
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "搜索关键词（邮箱、姓名等）"},
            },
            "required": ["keyword"],
        },
    ),
    Tool(
        name="dingtalk_get_department_list",
        description="获取钉钉组织架构的部门列表",
        inputSchema={
            "type": "object",
            "properties": {
                "dept_id": {"type": "integer", "description": "父部门 ID，默认 1（根部门）", "default": 1},
            },
        },
    ),
    Tool(
        name="dingtalk_get_department_users",
        description="获取指定部门下的用户列表",
        inputSchema={
            "type": "object",
            "properties": {
                "dept_id": {"type": "integer", "description": "部门 ID"},
                "cursor": {"type": "integer", "description": "分页游标，从 0 开始", "default": 0},
                "size": {"type": "integer", "description": "每页大小", "default": 50},
            },
            "required": ["dept_id"],
        },
    ),
    Tool(
        name="dingtalk_get_attendance",
        description="获取用户考勤记录",
        inputSchema={
            "type": "object",
            "properties": {
                "user_id": {"type": "string", "description": "用户 userId"},
                "work_date_from": {"type": "string", "description": "开始日期 yyyy-MM-dd"},
                "work_date_to": {"type": "string", "description": "结束日期 yyyy-MM-dd"},
            },
            "required": ["user_id", "work_date_from", "work_date_to"],
        },
    ),
    Tool(
        name="dingtalk_create_todo",
        description="创建钉钉待办任务",
        inputSchema={
            "type": "object",
            "properties": {
                "creator_id": {"type": "string", "description": "创建者 userId"},
                "subject": {"type": "string", "description": "待办标题"},
                "description": {"type": "string", "description": "待办描述"},
                "due_time": {"type": "integer", "description": "截止时间（毫秒时间戳）"},
            },
            "required": ["creator_id", "subject"],
        },
    ),
]


# ============================================================
# 工具执行逻辑
# ============================================================

async def execute_tool(name: str, arguments: dict) -> str:
    """执行钉钉 MCP 工具。"""
    try:
        if name == "dingtalk_get_user_by_mobile":
            result = await dingtalk_api("POST", "/v1.0/contact/users/getByMobile", {
                "mobile": arguments["mobile"],
            })

        elif name == "dingtalk_search_user":
            keyword = arguments["keyword"]
            # 如果像邮箱，通过邮箱查
            if "@" in keyword:
                # 先获取部门用户列表来搜索
                result = await dingtalk_api("POST", "/v1.0/contact/users/getByMobile", {
                    "mobile": keyword,
                })
                if "error" in result:
                    result = {"message": f"未找到匹配 '{keyword}' 的用户，请尝试使用手机号查找"}
            else:
                result = {"message": f"搜索功能建议使用手机号查找（dingtalk_get_user_by_mobile）"}

        elif name == "dingtalk_send_message":
            user_id = arguments.get("user_id", "")
            mobile = arguments.get("mobile", "")

            # 如果没有 user_id 但有手机号，先查用户
            if not user_id and mobile:
                user_data = await dingtalk_api("POST", "/v1.0/contact/users/getByMobile", {
                    "mobile": mobile,
                })
                user_id = user_data.get("userid", "")

            if not user_id:
                return json.dumps({"error": "需要提供 user_id 或 mobile 来确定接收人"}, ensure_ascii=False)

            # 发送工作通知
            token = await get_access_token()
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.post(
                    "https://oapi.dingtalk.com/topapi/message/corpconversation/asyncsend_v2",
                    params={"access_token": token},
                    json={
                        "agent_id": APP_KEY,
                        "userid_list": user_id,
                        "msg": {"msgtype": "text", "text": {"content": arguments["content"]}},
                    },
                )
                result = resp.json()

        elif name == "dingtalk_get_department_list":
            dept_id = arguments.get("dept_id", 1)
            # 用旧版接口（更稳定）
            token = await get_access_token()
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(
                    "https://oapi.dingtalk.com/department/list",
                    params={"access_token": token, "id": dept_id},
                )
                result = resp.json()

        elif name == "dingtalk_get_department_users":
            dept_id = arguments["dept_id"]
            token = await get_access_token()
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(
                    "https://oapi.dingtalk.com/user/simplelist",
                    params={"access_token": token, "department_id": dept_id, "offset": arguments.get("cursor", 0), "size": arguments.get("size", 50)},
                )
                result = resp.json()

        elif name == "dingtalk_get_attendance":
            result = await dingtalk_api("POST", "/v1.0/attendance/results", {
                "userId": arguments["user_id"],
                "checkDateFrom": arguments["work_date_from"],
                "checkDateTo": arguments["work_date_to"],
            })

        elif name == "dingtalk_create_todo":
            result = await dingtalk_api("POST", f"/v1.0/todo/users/{arguments['creator_id']}/tasks", {
                "subject": arguments["subject"],
                "description": arguments.get("description", ""),
                "dueTime": arguments.get("due_time"),
            })

        else:
            result = {"error": f"未知工具: {name}"}

        return json.dumps(result, ensure_ascii=False, default=str)

    except Exception as e:
        return json.dumps({"error": str(e)}, ensure_ascii=False)


# ============================================================
# MCP Server
# ============================================================

app_mcp = Server("dingtalk-mcp")


@app_mcp.list_tools()
async def list_tools() -> list[Tool]:
    return TOOLS


@app_mcp.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    result = await execute_tool(name, arguments)
    return [TextContent(type="text", text=result)]


# ============================================================
# HTTP Server (Starlette + SSE)
# ============================================================

sse_transport = SseServerTransport("/messages/")


async def handle_sse(request):
    """处理 SSE 连接。"""
    async with sse_transport.connect_sse(
        request.scope, request.receive, request._send
    ) as (read_stream, write_stream):
        await app_mcp.run(
            read_stream, write_stream, app_mcp.create_initialization_options()
        )


async def health(request):
    try:
        token = await get_access_token()
        return JSONResponse({"status": "ok", "token_preview": token[:10] + "..."})
    except Exception as e:
        return JSONResponse({"status": "error", "error": str(e)}, status_code=500)


starlette_app = Starlette(
    debug=True,
    routes=[
        Route("/health", health),
        Route("/sse", handle_sse),
        Mount("/messages/", app=sse_transport.handle_post_message),
    ],
)

if __name__ == "__main__":
    import uvicorn
    print("=" * 50)
    print("钉钉 MCP 代理服务")
    print(f"AppKey: {APP_KEY}")
    print(f"SSE Endpoint: http://localhost:9100/sse")
    print("=" * 50)
    uvicorn.run(starlette_app, host="0.0.0.0", port=9100)
