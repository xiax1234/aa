"""MarsAgent MCP Server — 将 MarsAgent 能力暴露给 Claude Desktop。

通过 stdio 传输协议，让 Claude Desktop 直接调用：
- 数据库查询（Text-to-SQL）
- 数据源管理
- 智能对话
- 知识库检索
- 系统状态查看

用法（Claude Desktop 会自动启动）:
    python mcp_servers/marsagent_server.py
"""

from __future__ import annotations

import asyncio
import json
import sys
from typing import Any

import httpx
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent

# MarsAgent 后端地址
API_BASE = "http://127.0.0.1:8000/api/v1"

server = Server("marsagent")


# ============================================================
# 工具定义
# ============================================================

TOOLS = [
    Tool(
        name="list_datasources",
        description="列出所有已配置的数据源（数据库），返回名称、类型、连接状态等信息",
        inputSchema={"type": "object", "properties": {}, "required": []},
    ),
    Tool(
        name="test_datasource",
        description="测试指定数据源的连接是否正常",
        inputSchema={
            "type": "object",
            "properties": {
                "datasource_id": {
                    "type": "string",
                    "description": "数据源 ID，如 demo_sqlite、mysql_aiagent",
                },
            },
            "required": ["datasource_id"],
        },
    ),
    Tool(
        name="get_tables",
        description="获取指定数据源中的所有表名和结构（列名、类型、注释）",
        inputSchema={
            "type": "object",
            "properties": {
                "datasource_id": {
                    "type": "string",
                    "description": "数据源 ID",
                },
            },
            "required": ["datasource_id"],
        },
    ),
    Tool(
        name="query_database",
        description="对指定数据源执行 SQL 查询，返回查询结果。支持 SELECT 查询。",
        inputSchema={
            "type": "object",
            "properties": {
                "datasource_id": {
                    "type": "string",
                    "description": "数据源 ID",
                },
                "sql": {
                    "type": "string",
                    "description": "要执行的 SQL 查询语句（仅支持 SELECT）",
                },
                "max_rows": {
                    "type": "integer",
                    "description": "最大返回行数，默认 100",
                    "default": 100,
                },
            },
            "required": ["datasource_id", "sql"],
        },
    ),
    Tool(
        name="chat",
        description="向 MarsAgent 发送消息进行智能对话，支持数据分析、报告生成等多智能体协作任务。MarsAgent 会自动调度合适的智能体来处理请求。",
        inputSchema={
            "type": "object",
            "properties": {
                "message": {
                    "type": "string",
                    "description": "用户消息，如 '帮我查一下销售数据' 或 '生成本月报告'",
                },
                "session_id": {
                    "type": "string",
                    "description": "会话 ID（可选，留空自动创建新会话）",
                    "default": "",
                },
            },
            "required": ["message"],
        },
    ),
    Tool(
        name="list_agents",
        description="列出 MarsAgent 中所有可用的智能体及其状态、能力",
        inputSchema={"type": "object", "properties": {}, "required": []},
    ),
    Tool(
        name="system_health",
        description="查看 MarsAgent 系统健康状态，包括各组件运行情况",
        inputSchema={"type": "object", "properties": {}, "required": []},
    ),
    Tool(
        name="system_metrics",
        description="查看系统指标：Agent 执行统计、LLM Token 用量、HTTP 请求统计",
        inputSchema={"type": "object", "properties": {}, "required": []},
    ),
]


# ============================================================
# 工具注册
# ============================================================

@server.list_tools()
async def handle_list_tools() -> list[Tool]:
    return TOOLS


# ============================================================
# 工具执行
# ============================================================

async def _api_get(path: str) -> dict:
    """GET 请求 MarsAgent API。"""
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(f"{API_BASE}{path}")
        resp.raise_for_status()
        return resp.json()


async def _api_post(path: str, data: dict | None = None) -> dict:
    """POST 请求 MarsAgent API。"""
    async with httpx.AsyncClient(timeout=120) as client:
        resp = await client.post(f"{API_BASE}{path}", json=data or {})
        resp.raise_for_status()
        return resp.json()


def _format_json(data: Any) -> str:
    """格式化 JSON 输出。"""
    return json.dumps(data, ensure_ascii=False, indent=2)


@server.call_tool()
async def handle_call_tool(name: str, arguments: dict) -> list[TextContent]:
    try:
        if name == "list_datasources":
            result = await _api_get("/datasources")
            return [TextContent(type="text", text=_format_json(result))]

        elif name == "test_datasource":
            ds_id = arguments["datasource_id"]
            result = await _api_post(f"/datasources/{ds_id}/test")
            return [TextContent(type="text", text=_format_json(result))]

        elif name == "get_tables":
            ds_id = arguments["datasource_id"]
            result = await _api_get(f"/datasources/{ds_id}/tables")
            return [TextContent(type="text", text=_format_json(result))]

        elif name == "query_database":
            ds_id = arguments["datasource_id"]
            sql = arguments["sql"]
            max_rows = arguments.get("max_rows", 100)
            result = await _api_post(f"/datasources/{ds_id}/query", {
                "sql": sql,
                "max_rows": max_rows,
            })
            return [TextContent(type="text", text=_format_json(result))]

        elif name == "chat":
            message = arguments["message"]
            session_id = arguments.get("session_id", "")
            payload = {"message": message}
            if session_id:
                payload["session_id"] = session_id
            result = await _api_post("/chat", payload)
            return [TextContent(type="text", text=_format_json(result))]

        elif name == "list_agents":
            result = await _api_get("/agents")
            return [TextContent(type="text", text=_format_json(result))]

        elif name == "system_health":
            result = await _api_get("/system/health")
            return [TextContent(type="text", text=_format_json(result))]

        elif name == "system_metrics":
            result = await _api_get("/system/metrics")
            return [TextContent(type="text", text=_format_json(result))]

        else:
            return [TextContent(type="text", text=f"未知工具: {name}")]

    except httpx.ConnectError:
        return [TextContent(
            type="text",
            text="❌ 无法连接 MarsAgent 后端。请确保后端已启动：\n"
                 "cd '/Users/mars/Vibe Coding/Cursor/MarsAgent' && .venv/bin/python -m uvicorn marsagent.main:app --port 8000",
        )]
    except httpx.HTTPStatusError as e:
        return [TextContent(type="text", text=f"❌ API 错误 ({e.response.status_code}): {e.response.text}")]
    except Exception as e:
        return [TextContent(type="text", text=f"❌ 执行失败: {e}")]


# ============================================================
# 入口
# ============================================================

async def main():
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(main())
