"""执行时间线查询路由。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from marsagent.models.execution_models import ExecutionTimelineResponse
from marsagent.utils.telemetry import get_execution_timeline

router = APIRouter(tags=["execution"])


@router.get("/api/v1/execution-timeline/{trace_id}", response_model=ExecutionTimelineResponse)
async def execution_timeline(trace_id: str, page: int = 1, page_size: int = 200):
    """按 trace_id 查询执行时间线。"""
    payload = get_execution_timeline(trace_id=trace_id, page=page, page_size=page_size)
    if not payload.get("items"):
        raise HTTPException(status_code=404, detail="Trace timeline not found")
    return payload
