"""Telemetry 导出路由。"""

from __future__ import annotations

from fastapi import APIRouter, Response

from marsagent.utils.telemetry import export_telemetry, set_sampling_config

router = APIRouter(tags=["telemetry"])


@router.get("/api/v1/telemetry/export")
async def telemetry_export(
    format: str = "json",
    sample_rate: float | None = None,
    max_items: int = 5000,
    keep_errors: bool = True,
):
    set_sampling_config(keep_errors=keep_errors)
    payload = export_telemetry(format=format, sample_rate=sample_rate, max_items=max_items, sanitize=True)
    if isinstance(payload, str):
        return Response(content=payload, media_type="text/plain; version=0.0.4; charset=utf-8")
    return payload
