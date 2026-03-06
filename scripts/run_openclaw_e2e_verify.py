#!/usr/bin/env python3
"""OpenClaw x MarsAgent 端到端联调验证脚本。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx

BASE = "http://127.0.0.1:8000"
OUT = Path("reports/openclaw_e2e_report.json")


async def _request_with_retry(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    json_body: dict[str, Any] | None = None,
    timeout: int = 30,
) -> httpx.Response:
    req_headers = dict(headers or {})
    req_headers.setdefault("User-Agent", "testclient-openclaw-e2e")
    last_resp: httpx.Response | None = None
    for _ in range(3):
        resp = await client.request(method, url, headers=req_headers, json=json_body, timeout=timeout)
        last_resp = resp
        if resp.status_code != 429:
            return resp
        await asyncio.sleep(0.4)
    assert last_resp is not None
    return last_resp


async def _auth_headers(client: httpx.AsyncClient) -> dict[str, str]:
    resp = await _request_with_retry(
        client,
        "POST",
        f"{BASE}/api/v1/auth/login",
        json_body={"username": "admin", "password": "admin123"},
        timeout=20,
    )
    resp.raise_for_status()
    token = resp.json().get("access_token")
    if not token:
        raise RuntimeError("登录成功但未返回 access_token")
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


async def _ensure_openclaw_system(client: httpx.AsyncClient, headers: dict[str, str]) -> None:
    resp = await _request_with_retry(client, "GET", f"{BASE}/api/v1/openclaw-systems", headers=headers)
    resp.raise_for_status()
    systems = resp.json().get("systems") or []
    ids = {x.get("id") for x in systems if isinstance(x, dict)}
    payload = {
        "id": "openclaw-main",
        "name": "OpenClaw 主系统",
        "base_url": "http://127.0.0.1:18090",
        "api_key": "",
        "webhook_secret": "",
        "default_workflow_id": "",
        "default_skill_name": "",
        "skills_catalog": [],
        "timeout_sec": 45,
        "description": "E2E mock integration",
        "enabled": True,
    }
    if "openclaw-main" in ids:
        r = await _request_with_retry(
            client, "PUT", f"{BASE}/api/v1/openclaw-systems/openclaw-main", headers=headers, json_body=payload
        )
    else:
        r = await _request_with_retry(client, "POST", f"{BASE}/api/v1/openclaw-systems", headers=headers, json_body=payload)
    r.raise_for_status()


async def _ensure_agent_instance(client: httpx.AsyncClient, headers: dict[str, str]) -> str:
    resp = await _request_with_retry(client, "GET", f"{BASE}/api/v1/agent-instances?scope=all", headers=headers)
    resp.raise_for_status()
    items = resp.json().get("instances") or []
    for it in items:
        if it.get("name") == "OpenClaw联调助手" and it.get("agent_type") == "openclaw_agent":
            return str(it.get("id"))
    payload = {
        "name": "OpenClaw联调助手",
        "description": "用于 OpenClaw skills 联调验证",
        "agent_type": "openclaw_agent",
        "config": {"bound_openclaw": ["openclaw-main"]},
    }
    r = await _request_with_retry(client, "POST", f"{BASE}/api/v1/agent-instances", headers=headers, json_body=payload)
    r.raise_for_status()
    return str(r.json().get("id"))


async def _run_chat_case(client: httpx.AsyncClient, instance_id: str, case_name: str, message: str) -> dict[str, Any]:
    payload = {"message": message, "agent_instance_id": instance_id}
    resp = await _request_with_retry(client, "POST", f"{BASE}/api/v1/chat", json_body=payload, timeout=60)
    result = {"case": case_name, "status_code": resp.status_code}
    try:
        data = resp.json()
    except Exception:
        data = {"raw": resp.text}
    result["response"] = str(data.get("response", ""))[:500]
    result["error_code"] = data.get("error_code")
    result["trace_id"] = data.get("trace_id")
    result["ok"] = resp.status_code == 200 and not data.get("error_code")
    return result


async def main() -> None:
    report: dict[str, Any] = {"base_url": BASE, "cases": [], "skills_count": 0}
    async with httpx.AsyncClient(timeout=30, trust_env=False) as client:
        headers = await _auth_headers(client)
        await _ensure_openclaw_system(client, headers)

        sync_resp = await _request_with_retry(
            client,
            "POST",
            f"{BASE}/api/v1/openclaw-systems/openclaw-main/skills/sync",
            headers=headers,
        )
        sync_resp.raise_for_status()
        sync_data = sync_resp.json()
        report["skills_count"] = int(sync_data.get("count", 0))
        report["skills"] = sync_data.get("skills", [])

        instance_id = await _ensure_agent_instance(client, headers)
        report["agent_instance_id"] = instance_id

        cases = [
            ("query_orders", "请用 query_orders 查询本月订单和金额"),
            ("analyze_revenue_trend", "请执行 analyze_revenue_trend 做本月收入趋势分析"),
            ("approve_refund_need_confirm", "请执行 approve_refund 审批一笔退款"),
            ("approve_refund_confirmed", "请执行 approve_refund 审批一笔退款，confirmed=true"),
        ]
        for name, msg in cases:
            if name == "approve_refund_confirmed":
                payload = {"message": msg, "agent_instance_id": instance_id, "session_id": "oc-e2e-confirm"}
                # 通过描述文本让 LLM带参并不稳定；补一个直接指定实例的方式：追加约束语句
                payload["message"] = "请调用 openclaw_agent，参数 confirmed=true，system_id=openclaw-main，skill_name=approve_refund。"
                resp = await _request_with_retry(client, "POST", f"{BASE}/api/v1/chat", json_body=payload, timeout=60)
                data = resp.json()
                report["cases"].append(
                    {
                        "case": name,
                        "status_code": resp.status_code,
                        "response": str(data.get("response", ""))[:500],
                        "error_code": data.get("error_code"),
                        "trace_id": data.get("trace_id"),
                        "ok": resp.status_code == 200 and not data.get("error_code"),
                    }
                )
                continue
            report["cases"].append(await _run_chat_case(client, instance_id, name, msg))

        audit_resp = await _request_with_retry(client, "GET", f"{BASE}/api/v1/openclaw/audit?limit=30", headers=headers)
        if audit_resp.status_code == 200:
            report["audit_count"] = audit_resp.json().get("count", 0)
            report["audit_preview"] = (audit_resp.json().get("items") or [])[:10]

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"report_written={OUT}")
    print(f"skills_count={report.get('skills_count')}")
    for c in report.get("cases", []):
        print(f"- {c['case']}: ok={c['ok']} status={c['status_code']} error={c['error_code']}")


if __name__ == "__main__":
    import asyncio

    asyncio.run(main())
