"""MCP 测试与诊断模型。"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel


MCPTestStage = Literal["connect", "discover_tools", "invoke_smoke"]
MCPTestStatus = Literal["success", "failed"]


class MCPDiagnosticEnvelope(BaseModel):
    """统一诊断信封（任务 43）。"""

    status: MCPTestStatus
    error_code: str | None = None
    stage: MCPTestStage
    message: str
    suggestion: str = ""
    raw: dict[str, Any] | None = None


class MCPServiceTestResult(BaseModel):
    """MCP 服务测试结果（兼容历史字段 + 新诊断字段）。"""

    service_id: str
    service_name: str
    transport: str
    trace_id: str
    ok: bool
    tools_count: int
    tools: list[str]

    # 统一诊断字段
    status: MCPTestStatus
    error_code: str | None = None
    stage: MCPTestStage
    message: str
    suggestion: str = ""
    raw: dict[str, Any] | None = None

    # 历史兼容字段
    connectivity: dict[str, Any] = {}
    authentication: dict[str, Any] = {}
    tool_discovery: dict[str, Any] = {}
    sample_call: dict[str, Any] = {}
    repair_actions: list[str] = []
    sample_call_ok: bool | None = None
    sample_call_preview: str | None = None

