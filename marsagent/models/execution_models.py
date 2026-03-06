"""执行时间线相关数据模型。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ExecutionTimelineItem(BaseModel):
    ts: str
    trace_id: str
    phase: str = ""
    step: str = ""
    status: str = ""
    elapsed_ms: int = 0
    error_code: str = ""
    session_id: str = ""
    intent: str = ""
    agent_name: str = ""
    service_id: str = ""
    tool_name: str = ""
    message: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


class ExecutionTimelineResponse(BaseModel):
    trace_id: str
    total: int
    page: int
    page_size: int
    items: list[ExecutionTimelineItem] = Field(default_factory=list)
    summary: dict[str, Any] | None = None
