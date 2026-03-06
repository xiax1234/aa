"""MCP 测试与诊断服务。"""

from __future__ import annotations

import asyncio
from time import perf_counter
from typing import Any
from uuid import uuid4

from marsagent.models.mcp_models import MCPServiceTestResult
from marsagent.models.schemas import MCPServiceConfig
from marsagent.tools.mcp_client import mcp_client
from marsagent.utils.error_codes import (
    AUTH_INVALID,
    INVALID_ARGUMENT,
    UPSTREAM_TIMEOUT,
    classify_external_error,
)


def _is_google(config: MCPServiceConfig) -> bool:
    return (config.transport or "").lower() == "google_cse" or config.id == "google-cse"


def _is_dingtalk(config: MCPServiceConfig) -> bool:
    sid = (config.id or "").lower()
    name = (config.name or "").lower()
    return "dingtalk" in sid or "钉钉" in name


def _extract_taskgroup_root_error(message: str) -> str:
    text = str(message or "").strip()
    if "taskgroup" not in text.lower():
        return text
    parts = [p.strip() for p in text.split("|") if p.strip()]
    candidates = [p for p in parts if "taskgroup" not in p.lower() and "sub-exception" not in p.lower()]
    if candidates:
        return candidates[0]
    if ":" in text:
        tail = text.split(":")[-1].strip()
        if tail:
            return tail
    return text


def _map_error(config: MCPServiceConfig, message: str) -> tuple[str, str, str]:
    root = _extract_taskgroup_root_error(message)
    low = root.lower()

    if _is_google(config):
        if ("custom search json api" in low and "not been used" in low) or ("api not enabled" in low):
            return (
                "GOOGLE_CSE_API_DISABLED",
                "该 GCP Project 未启用 Custom Search JSON API，请先在 Google Cloud Console 启用。",
                root,
            )
        if "quota" in low or "daily limit" in low or "rate limit" in low:
            return (
                "GOOGLE_CSE_QUOTA_EXCEEDED",
                "Google CSE 配额不足或达到上限，请检查项目配额与 key 限制。",
                root,
            )

    if _is_dingtalk(config) and any(k in low for k in ("client_id", "client_secret", "access token", "invalid client")):
        return AUTH_INVALID, "钉钉鉴权失败，请检查 client_id / client_secret 或 token 配置。", root

    code = classify_external_error(None, root)
    suggestion = {
        AUTH_INVALID: "请检查鉴权参数（auth_token、URL 中密钥参数）并确认服务端已授权。",
        UPSTREAM_TIMEOUT: "请检查网络连通性、服务地址可达性和服务端负载后重试。",
        INVALID_ARGUMENT: "请检查 URL 与调用参数格式是否符合该 MCP 服务要求。",
    }.get(code, "请检查配置与服务端日志后重试。")
    return code, suggestion, root


async def run_mcp_service_test(config: MCPServiceConfig) -> MCPServiceTestResult:
    """执行 MCP 测试（connect -> discover_tools -> invoke_smoke）。"""
    mcp_client.register_service(config)
    trace_id = f"mcp_test_{uuid4().hex[:12]}"
    result = MCPServiceTestResult(
        service_id=config.id,
        service_name=config.name,
        transport=config.transport,
        trace_id=trace_id,
        ok=False,
        tools_count=0,
        tools=[],
        status="failed",
        error_code=None,
        stage="connect",
        message="测试未执行",
        suggestion="",
        raw={},
        connectivity={"ok": False, "detail": ""},
        authentication={"ok": False, "detail": ""},
        tool_discovery={"ok": False, "tools_count": 0, "detail": ""},
        sample_call={"attempted": False, "ok": False, "tool_name": "", "detail": "", "preview": ""},
        repair_actions=[],
    )

    try:
        t0 = perf_counter()
        tools = await asyncio.wait_for(mcp_client.discover_tools(config.id), timeout=15)
        elapsed_ms = int((perf_counter() - t0) * 1000)
        names = [t.get("name", "") for t in tools if t.get("name")]
        result.stage = "discover_tools"
        result.tools = names
        result.tools_count = len(names)
        result.connectivity = {"ok": True, "detail": f"连接成功，耗时 {elapsed_ms}ms"}
        result.authentication = {"ok": True, "detail": "鉴权通过"}
        result.tool_discovery = {"ok": True, "tools_count": len(names), "detail": "工具发现成功"}
    except asyncio.TimeoutError:
        result.error_code = UPSTREAM_TIMEOUT
        result.message = "测试超时：连接或工具发现超时"
        result.suggestion = "请检查 MCP 服务 URL 是否可达，确认服务端在线后重试。"
        result.raw = {"error": "timeout during discover_tools"}
        result.repair_actions = [result.suggestion]
        return result
    except Exception as e:  # noqa: BLE001
        code, suggestion, root = _map_error(config, str(e))
        result.error_code = code
        result.message = f"测试失败: {root}"
        result.suggestion = suggestion
        result.raw = {"error": str(e), "root_error": root}
        result.authentication = {"ok": False, "detail": "鉴权失败" if code == AUTH_INVALID else "鉴权结果未知"}
        result.tool_discovery = {"ok": False, "tools_count": 0, "detail": "工具发现失败"}
        result.repair_actions = [suggestion]
        return result

    if _is_google(config):
        result.stage = "invoke_smoke"
        result.sample_call = {
            "attempted": True,
            "ok": False,
            "tool_name": "google_cse_search",
            "detail": "",
            "preview": "",
        }
        try:
            call_res = await asyncio.wait_for(
                mcp_client.call_tool(config.id, "google_cse_search", {"query": "MarsAgent", "num": 1}, trace_id=trace_id),
                timeout=20,
            )
            is_error = bool(call_res.get("is_error"))
            preview = str(call_res.get("content", ""))[:240]
            result.sample_call = {
                "attempted": True,
                "ok": not is_error,
                "tool_name": "google_cse_search",
                "detail": "样例调用成功" if not is_error else "样例调用失败",
                "preview": preview,
            }
            result.sample_call_ok = not is_error
            result.sample_call_preview = preview
            if is_error:
                code, suggestion, root = _map_error(config, preview)
                result.error_code = code
                result.message = f"样例调用失败: {root}"
                result.suggestion = suggestion
                result.raw = {"error": preview, "root_error": root}
                result.repair_actions = [suggestion]
                return result
        except asyncio.TimeoutError:
            result.error_code = UPSTREAM_TIMEOUT
            result.message = "样例调用超时"
            result.suggestion = "请检查 Google CSE 网络连通性和 API 响应延迟。"
            result.raw = {"error": "timeout during invoke_smoke"}
            result.repair_actions = [result.suggestion]
            return result
        except Exception as e:  # noqa: BLE001
            code, suggestion, root = _map_error(config, str(e))
            result.error_code = code
            result.message = f"样例调用失败: {root}"
            result.suggestion = suggestion
            result.raw = {"error": str(e), "root_error": root}
            result.repair_actions = [suggestion]
            return result

    result.ok = True
    result.status = "success"
    result.error_code = None
    result.message = "MCP 服务测试成功"
    result.suggestion = "无需修复"
    result.raw = {"tools": result.tools}
    result.repair_actions = []
    if result.sample_call.get("attempted") is False:
        result.sample_call = {
            "attempted": False,
            "ok": True,
            "tool_name": "",
            "detail": "该服务未配置内置样例调用",
            "preview": "",
        }
    return result
