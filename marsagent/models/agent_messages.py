"""Agent 间类型安全消息协议。"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class QueryResultPayload(BaseModel):
    columns: list[str] = Field(default_factory=list)
    rows: list[dict[str, Any]] = Field(default_factory=list)
    row_count: int = 0
    sql: str | None = None
    datasource: str | None = None


class ChartPayload(BaseModel):
    chart_type: str
    image_path: str | None = None
    image_base64: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)


class DocumentPayload(BaseModel):
    chunks: list[dict[str, Any]] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    relevance_scores: list[float] = Field(default_factory=list)


PayloadType = Literal["query_result", "chart", "document", "custom"]


class AgentMessage(BaseModel):
    source_agent: str
    target_agent: str | None = None
    payload_type: PayloadType = "custom"
    payload: QueryResultPayload | ChartPayload | DocumentPayload | dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)
