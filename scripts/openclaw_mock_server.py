#!/usr/bin/env python3
"""本地 OpenClaw Mock 服务（用于 MarsAgent 联调）。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="OpenClaw Mock", version="0.1.0")


SKILLS: list[dict[str, Any]] = [
    {"name": "query_orders", "description": "查询订单数据", "risk_level": "low", "requires_confirmation": False},
    {"name": "analyze_revenue_trend", "description": "收入趋势分析", "risk_level": "low", "requires_confirmation": False},
    {"name": "approve_refund", "description": "退款审批", "risk_level": "high", "requires_confirmation": True},
    {"name": "channel_dispatch", "description": "渠道任务分发", "risk_level": "medium", "requires_confirmation": False},
]


class InvokeRequest(BaseModel):
    input: dict[str, Any] | None = None


@app.get("/api/v1/health")
async def health() -> dict[str, Any]:
    return {"ok": True, "service": "openclaw-mock"}


@app.get("/api/v1/skills")
async def list_skills() -> dict[str, Any]:
    return {"skills": SKILLS}


@app.post("/api/v1/skills/{skill_name}/invoke")
async def invoke_skill(skill_name: str, req: InvokeRequest) -> dict[str, Any]:
    payload = req.input or {}
    now = datetime.now(timezone.utc).isoformat()
    if skill_name == "query_orders":
        return {
            "external_thread_id": "oc-thread-orders",
            "skill": skill_name,
            "summary": "订单查询完成",
            "rows": [{"month": "2026-02", "orders": 108, "amount": 893200}],
            "input_echo": payload,
            "ts": now,
        }
    if skill_name == "analyze_revenue_trend":
        return {
            "external_thread_id": "oc-thread-revenue",
            "skill": skill_name,
            "summary": "收入趋势分析完成",
            "analysis": {"trend": "up", "mom_growth_pct": 12.3, "key_region": "华东"},
            "input_echo": payload,
            "ts": now,
        }
    if skill_name == "approve_refund":
        return {
            "external_thread_id": "oc-thread-approve",
            "skill": skill_name,
            "summary": "退款审批已提交",
            "status": "approved",
            "input_echo": payload,
            "ts": now,
        }
    if skill_name == "channel_dispatch":
        return {
            "external_thread_id": "oc-thread-channel",
            "skill": skill_name,
            "summary": "渠道分发完成",
            "result": {"channels": ["wechat", "dingtalk"], "dispatched": True},
            "input_echo": payload,
            "ts": now,
        }
    return {
        "external_thread_id": "oc-thread-generic",
        "skill": skill_name,
        "summary": "技能执行完成",
        "input_echo": payload,
        "ts": now,
    }


@app.post("/api/v1/workflows/{workflow_id}/run")
async def run_workflow(workflow_id: str, req: InvokeRequest) -> dict[str, Any]:
    return {
        "external_thread_id": f"oc-wf-{workflow_id}",
        "workflow_id": workflow_id,
        "summary": "workflow 执行完成",
        "input_echo": req.input or {},
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=18090)
