"""MCP (Model Context Protocol) 客户端工具 — 支持 SSE 和 HTTP 传输。"""

from __future__ import annotations

import asyncio
import json
from time import perf_counter
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
from typing import Any

from marsagent.models.schemas import MCPServiceConfig
from marsagent.utils.error_codes import classify_external_error
from marsagent.utils.exceptions import MCPError
from marsagent.utils.logger import get_logger
from marsagent.utils.telemetry import record_mcp_call

logger = get_logger(__name__)

_proxy_disabled = False


def _disable_proxy() -> None:
    """全局禁用 HTTP 代理（MCP SSE 连接需要直连）。"""
    import os
    global _proxy_disabled
    if _proxy_disabled:
        return
    for key in ["http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"]:
        os.environ.pop(key, None)
    os.environ["NO_PROXY"] = "*"
    os.environ["no_proxy"] = "*"
    _proxy_disabled = True


class MCPClient:
    """MCP 协议客户端，使用官方 SDK 连接 MCP Server。"""

    def __init__(self) -> None:
        self._services: dict[str, MCPServiceConfig] = {}
        self._capabilities_cache: dict[str, list[dict[str, Any]]] = {}

    def register_service(self, config: MCPServiceConfig) -> None:
        """注册 MCP 服务。"""
        self._services[config.id] = config
        # 清除旧的能力缓存
        self._capabilities_cache.pop(config.id, None)
        logger.info("mcp_service_registered", service_id=config.id, name=config.name, url=config.url)

    def remove_service(self, service_id: str) -> None:
        """移除 MCP 服务。"""
        self._services.pop(service_id, None)
        self._capabilities_cache.pop(service_id, None)

    def list_services(self) -> list[MCPServiceConfig]:
        """列出所有注册的 MCP 服务。"""
        return list(self._services.values())

    async def discover_tools(self, service_id: str) -> list[dict[str, Any]]:
        """通过 MCP 协议探测服务提供的工具列表。"""
        config = self._services.get(service_id)
        if not config:
            raise MCPError(f"MCP 服务 {service_id} 未注册")

        if service_id in self._capabilities_cache:
            return self._capabilities_cache[service_id]

        started = perf_counter()
        try:
            tools = await self._discover_via_sdk(config)
            self._capabilities_cache[service_id] = tools
            logger.info("mcp_tools_discovered", service_id=service_id, tool_count=len(tools))
            record_mcp_call(
                service_id=service_id,
                tool_name="__discover__",
                success=True,
                elapsed_ms=int((perf_counter() - started) * 1000),
            )
            return tools
        except Exception as e:
            err = self._normalize_exception_message(e)
            logger.error("mcp_discover_failed", service_id=service_id, error=err)
            record_mcp_call(
                service_id=service_id,
                tool_name="__discover__",
                success=False,
                elapsed_ms=int((perf_counter() - started) * 1000),
                error_code=classify_external_error(None, err),
            )
            raise MCPError(f"MCP 工具发现失败: {err}") from e

    async def _discover_via_sdk(self, config: MCPServiceConfig) -> list[dict[str, Any]]:
        """使用 MCP SDK 的 SSE 客户端发现工具。"""
        if self._is_google_cse(config):
            return self._discover_google_cse_tools()

        import httpx
        from mcp import ClientSession
        from mcp.client.sse import sse_client

        # 预检：很多错误是 URL 指向普通页面（HTML）而不是 SSE 端点，给出更可读提示。
        try:
            async with httpx.AsyncClient(timeout=8.0, follow_redirects=True, trust_env=False) as hc:
                r = await hc.get(config.url)
                ctype = (r.headers.get("content-type") or "").lower()
                if "text/html" in ctype:
                    raise MCPError("服务地址返回 HTML 页面，不是 MCP/SSE 端点，请检查 URL 或鉴权参数。")
        except MCPError:
            raise
        except Exception:
            # 预检失败不阻断，继续走 MCP SDK 连接。
            pass

        # 禁用代理，避免本地 MCP 服务被代理拦截
        _disable_proxy()
        async with sse_client(url=config.url) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                result = await session.list_tools()
                tools = []
                for tool in result.tools:
                    tools.append({
                        "name": tool.name,
                        "description": tool.description or "",
                        "input_schema": tool.inputSchema if hasattr(tool, "inputSchema") else {},
                    })
                return tools

    async def call_tool(
        self,
        service_id: str,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        trace_id: str = "",
    ) -> dict[str, Any]:
        """调用 MCP 工具。"""
        config = self._services.get(service_id)
        if not config:
            raise MCPError(f"MCP 服务 {service_id} 未注册")

        started = perf_counter()
        try:
            result = await self._call_via_sdk(config, tool_name, arguments or {})
            logger.info("mcp_tool_called", service_id=service_id, tool=tool_name, success=True)
            record_mcp_call(
                service_id=service_id,
                tool_name=tool_name,
                success=True,
                elapsed_ms=int((perf_counter() - started) * 1000),
                trace_id=trace_id,
            )
            return result
        except Exception as e:
            err = self._normalize_exception_message(e)
            logger.error("mcp_tool_call_failed", service_id=service_id, tool=tool_name, error=err)
            record_mcp_call(
                service_id=service_id,
                tool_name=tool_name,
                success=False,
                elapsed_ms=int((perf_counter() - started) * 1000),
                error_code=classify_external_error(None, err),
                trace_id=trace_id,
            )
            raise MCPError(f"MCP 工具调用失败: {err}") from e

    async def _call_via_sdk(
        self, config: MCPServiceConfig, tool_name: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        """使用 MCP SDK 调用工具。"""
        if self._is_google_cse(config):
            return await self._call_google_cse_tool(config, tool_name, arguments)

        import os
        from mcp import ClientSession
        from mcp.client.sse import sse_client

        _disable_proxy()
        async with sse_client(url=config.url) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                result = await session.call_tool(tool_name, arguments)

                content_parts = []
                for block in result.content:
                    if hasattr(block, "text"):
                        content_parts.append(block.text)
                    elif hasattr(block, "data"):
                        content_parts.append(str(block.data))
                    else:
                        content_parts.append(str(block))

                return {
                    "content": "\n".join(content_parts),
                    "is_error": getattr(result, "isError", False),
                }

    def _is_google_cse(self, config: MCPServiceConfig) -> bool:
        url = (config.url or "").lower()
        transport = (config.transport or "").lower()
        return transport == "google_cse" or "customsearch.googleapis.com/customsearch/v1" in url

    def _discover_google_cse_tools(self) -> list[dict[str, Any]]:
        schema = {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "搜索关键词"},
                "num": {"type": "integer", "description": "返回条数（1-10）", "minimum": 1, "maximum": 10},
                "start": {"type": "integer", "description": "分页起始序号（>=1）", "minimum": 1},
                "site_search": {"type": "string", "description": "限定站点域名，如 example.com"},
                "date_restrict": {"type": "string", "description": "时间范围，如 d7/w2/m1/y1"},
                "search_type": {
                    "type": "string",
                    "description": "搜索类型：web 或 image",
                    "enum": ["web", "image"],
                },
                "safe": {"type": "string", "description": "安全搜索级别", "enum": ["off", "active"]},
                "language": {"type": "string", "description": "语言限制，如 lang_zh-CN / lang_en"},
            },
            "required": ["query"],
        }
        return [
            {
                "name": "google_cse_search",
                "description": "使用 Google Custom Search Engine 进行网页/图片搜索，返回标题、链接、摘要。",
                "input_schema": schema,
            }
        ]

    async def _call_google_cse_tool(
        self, config: MCPServiceConfig, tool_name: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        if tool_name != "google_cse_search":
            raise MCPError(f"Google CSE 仅支持工具 google_cse_search，当前请求：{tool_name}")

        query = str(arguments.get("query") or arguments.get("q") or "").strip()
        if not query:
            raise MCPError("Google CSE 搜索缺少 query 参数")

        try:
            import httpx
        except Exception as e:
            raise MCPError(f"缺少 httpx 依赖: {e}") from e

        base = (config.url or "").strip()
        if not base:
            raise MCPError("Google CSE URL 未配置")

        parsed = urlparse(base)
        url_params = dict(parse_qsl(parsed.query, keep_blank_values=True))
        base_url = urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))

        key = str(url_params.get("key") or config.auth_token or "").strip()
        cx = str(url_params.get("cx") or "").strip()
        if not key:
            raise MCPError("Google CSE 缺少 key（请在 URL 查询参数或 auth_token 中配置）")
        if not cx:
            raise MCPError("Google CSE 缺少 cx（请在 URL 查询参数中配置）")

        num = int(arguments.get("num") or 5)
        num = max(1, min(num, 10))
        req_params: dict[str, Any] = {
            "key": key,
            "cx": cx,
            "q": query,
            "num": num,
        }
        if arguments.get("start"):
            req_params["start"] = int(arguments.get("start") or 1)
        if arguments.get("site_search"):
            req_params["siteSearch"] = str(arguments.get("site_search"))
        if arguments.get("date_restrict"):
            req_params["dateRestrict"] = str(arguments.get("date_restrict"))
        if arguments.get("safe"):
            req_params["safe"] = str(arguments.get("safe"))
        if arguments.get("language"):
            req_params["lr"] = str(arguments.get("language"))
        search_type = str(arguments.get("search_type") or "web").lower()
        if search_type == "image":
            req_params["searchType"] = "image"

        async with httpx.AsyncClient(timeout=25.0, trust_env=False) as client:
            resp = await client.get(base_url, params=req_params)
            if resp.status_code >= 400:
                detail = resp.text[:600]
                hint = ""
                if resp.status_code == 403 and "Custom Search JSON API" in detail:
                    hint = "（请在 Google Cloud 为该 key 所属项目启用 Custom Search JSON API，并检查 API key 限制）"
                raise MCPError(f"Google CSE 请求失败: HTTP {resp.status_code} {detail}{hint}")
            payload = resp.json()

        items = payload.get("items") or []
        simplified = [
            {
                "title": item.get("title", ""),
                "link": item.get("link", ""),
                "snippet": item.get("snippet", ""),
                "displayLink": item.get("displayLink", ""),
            }
            for item in items
        ]
        result_obj = {
            "query": query,
            "total_results": int(str(payload.get("searchInformation", {}).get("totalResults", "0") or "0")),
            "results": simplified,
            "raw_next_page": payload.get("queries", {}).get("nextPage", []),
        }
        return {"content": json.dumps(result_obj, ensure_ascii=False), "is_error": False}

    @staticmethod
    def _normalize_exception_message(err: Exception) -> str:
        # Python 3.11 ExceptionGroup
        if hasattr(err, "exceptions"):
            try:
                parts: list[str] = []
                for sub in getattr(err, "exceptions", [])[:3]:
                    if isinstance(sub, Exception):
                        parts.append(MCPClient._normalize_exception_message(sub))
                    else:
                        parts.append(str(sub))
                if parts:
                    return " | ".join([p for p in parts if p]) or str(err)
            except Exception:
                pass
        text = str(err or "").strip()
        if text:
            return text
        cause = getattr(err, "__cause__", None) or getattr(err, "__context__", None)
        if isinstance(cause, Exception):
            return MCPClient._normalize_exception_message(cause)
        return err.__class__.__name__

    async def call_tools_parallel(
        self,
        calls: list[dict[str, Any]],
        trace_id: str = "",
    ) -> list[dict[str, Any]]:
        """并行调用多个 MCP 工具。"""
        tasks = [
            self.call_tool(c["service_id"], c["tool_name"], c.get("arguments"), trace_id=trace_id)
            for c in calls
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        processed = []
        for i, r in enumerate(results):
            if isinstance(r, Exception):
                processed.append({"error": str(r), "call": calls[i]})
            else:
                processed.append(r)
        return processed

    def get_tools_summary(self, service_ids: list[str] | None = None) -> str:
        """获取 MCP 服务及工具的文本摘要（供 LLM 使用）。service_ids 为空则返回全部，否则只包含指定 ID 的服务。"""
        lines = []
        for sid, tools in self._capabilities_cache.items():
            if service_ids is not None and sid not in service_ids:
                continue
            config = self._services.get(sid)
            name = config.name if config else sid
            lines.append(f"MCP 服务: {name} (ID: {sid})")
            for tool in tools:
                desc = tool.get("description", "")
                lines.append(f"  - {tool.get('name', '?')}: {desc}")
            lines.append("")
        return "\n".join(lines)


# 全局单例
mcp_client = MCPClient()
