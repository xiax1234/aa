#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import requests

from bootstrap_agent_matrix import AGENT_BLUEPRINTS, AUTO_TAG_PREFIX, ensure_agent_matrix


API_URL = os.environ.get("MARS_API_URL", "http://127.0.0.1:8000").rstrip("/")
USERNAME = os.environ.get("MARS_USERNAME", "admin")
PASSWORD = os.environ.get("MARS_PASSWORD", "admin123")
OUT_DIR = Path(os.environ.get("MARS_AGENT_MATRIX_OUT", "reports/agent-matrix"))

CHAT_TIMEOUT_SEC = {
    "db_agent": 45,
    "browser_agent": 45,
    "mcp_agent": 45,
    "rag_agent": 45,
    "file_agent": 30,
    "api_agent": 30,
    "data_clean_agent": 30,
    "notification_agent": 30,
    "apaas_agent": 45,
}

CHAT_PROMPTS = {
    "db_agent": "请说明你可以做哪些数据库分析，不执行真实大查询。",
    "browser_agent": "请说明你支持哪些浏览器自动化能力。",
    "mcp_agent": "请说明你支持哪些 MCP 工具调用能力。",
    "rag_agent": "请说明你如何基于知识库回答问题。",
    "file_agent": "请说明你支持哪些文件类型和处理流程。",
    "api_agent": "请说明你支持的 API 调用方式。",
    "data_clean_agent": "请说明你支持的数据清洗能力。",
    "notification_agent": "请说明你支持的通知渠道。",
    "apaas_agent": "请说明你支持的 aPaaS 查询能力。",
}

CHAT_MULTI_TURN_FOLLOWUPS = [
    "你能做什么？列出功能列表。",
    "/help",
]

def _is_capability_answer(agent_type: str, text: str) -> bool:
    t = (text or "").strip()
    if not t:
        return False
    # 统一能力清单返回格式来自 BaseAgent.get_capabilities_text()
    return (f"智能体: {agent_type}" in t) and ("能力清单" in t)


def _login(session: requests.Session) -> tuple[str, dict[str, Any]]:
    resp = session.post(
        f"{API_URL}/api/v1/auth/login",
        json={"username": USERNAME, "password": PASSWORD},
        timeout=30,
    )
    resp.raise_for_status()
    payload = resp.json()
    return payload["access_token"], payload.get("user", {})


def _api(session: requests.Session, method: str, path: str, token: str, **kwargs: Any) -> requests.Response:
    headers = kwargs.pop("headers", {})
    headers["Authorization"] = f"Bearer {token}"
    return session.request(method, f"{API_URL}{path}", headers=headers, timeout=30, **kwargs)


def run_api_suite(skip_chat: bool = False) -> dict[str, Any]:
    suite = ensure_agent_matrix(cleanup_tmp=False)
    session = requests.Session()
    session.trust_env = False
    # 标记为测试客户端，绕过后端 rate limit middleware（避免多轮探测触发 429）。
    session.headers.update({"User-Agent": "testclient-agent-matrix"})
    token, user = _login(session)

    report: dict[str, Any] = {
        "ok": True,
        "timestamp": datetime.now().isoformat(),
        "api_url": API_URL,
        "user": user.get("username", ""),
        "bootstrap_summary": suite.get("summary", {}),
        "hard_failures": [],
        "warnings": [],
        "checks": {
            "instances": [],
            "health": [],
            "chat_probe": [],
            "chart_serialization": [],
        },
    }

    list_resp = _api(session, "GET", "/api/v1/agent-instances?scope=my", token)
    list_resp.raise_for_status()
    instances = list_resp.json().get("instances", [])

    by_type: dict[str, dict[str, Any]] = {}
    for bp in AGENT_BLUEPRINTS:
        tag = f"{AUTO_TAG_PREFIX}{bp.agent_type}"
        match = next(
            (
                x for x in instances
                if x.get("agent_type") == bp.agent_type
                and tag in (x.get("description") or "")
            ),
            None,
        )
        if not match:
            report["hard_failures"].append(f"缺少自动维护实例: {bp.agent_type}")
            continue
        if not match.get("enabled"):
            report["hard_failures"].append(f"实例未启用: {bp.agent_type}")
        if not match.get("published"):
            report["hard_failures"].append(f"实例未开启供 Main 使用: {bp.agent_type}")

        by_type[bp.agent_type] = match
        report["checks"]["instances"].append({
            "agent_type": bp.agent_type,
            "instance_id": match.get("id", ""),
            "name": match.get("name", ""),
            "enabled": bool(match.get("enabled")),
            "published": bool(match.get("published")),
        })

    for bp in AGENT_BLUEPRINTS:
        resp = _api(session, "GET", f"/api/v1/agents/{bp.agent_type}/health", token)
        ok = resp.status_code == 200 and bool(resp.json().get("healthy", False))
        report["checks"]["health"].append({"agent_type": bp.agent_type, "status_code": resp.status_code, "healthy": ok})
        if not ok:
            report["hard_failures"].append(f"健康检查失败: {bp.agent_type}")

    if skip_chat:
        report["warnings"].append("已跳过 chat probe（--skip-chat）")
    else:
        for bp in AGENT_BLUEPRINTS:
            if bp.agent_type not in CHAT_PROMPTS:
                report["checks"]["chat_probe"].append({
                    "agent_type": bp.agent_type,
                    "status": "skipped",
                    "reason": "此类型改由 pytest 覆盖执行入口",
                })
                continue
            ins = by_type.get(bp.agent_type)
            if not ins:
                report["checks"]["chat_probe"].append({
                    "agent_type": bp.agent_type,
                    "status": "skipped",
                    "reason": "实例不存在",
                })
                continue

            # 多轮对话探测：同一 session_id 连续问 3 轮能力说明，要求每轮都稳定返回能力清单。
            started = time.time()
            status = "pass"
            message = ""
            error_code = None
            turns: list[dict[str, Any]] = []
            session_id = f"matrix_api_{bp.agent_type}_{int(time.time())}"
            try:
                timeout_sec = CHAT_TIMEOUT_SEC.get(bp.agent_type, 45)
                prompts = [CHAT_PROMPTS[bp.agent_type], *CHAT_MULTI_TURN_FOLLOWUPS]
                for i, prompt in enumerate(prompts, start=1):
                    chat = session.post(
                        f"{API_URL}/api/v1/chat",
                        headers={"Authorization": f"Bearer {token}"},
                        json={
                            "message": prompt,
                            "session_id": session_id,
                            "agent_instance_id": ins.get("id"),
                        },
                        timeout=timeout_sec,
                    )
                    if chat.status_code != 200:
                        status = "fail"
                        message = f"turn{i}: HTTP {chat.status_code}"
                        turns.append({"turn": i, "status": "fail", "prompt": prompt, "message": message})
                        break

                    payload = chat.json()
                    resp_text = str(payload.get("response", ""))
                    error_code = payload.get("error_code")
                    ok = error_code is None and _is_capability_answer(bp.agent_type, resp_text)
                    turns.append({
                        "turn": i,
                        "ok": ok,
                        "prompt": prompt,
                        "error_code": error_code,
                        "preview": resp_text[:200],
                    })
                    if not ok:
                        status = "fail"
                        message = f"turn{i}: error_code={error_code}; preview={resp_text[:120]}"
                        break
            except Exception as e:  # noqa: BLE001
                status = "fail"
                message = str(e)[:200]

            elapsed = round(time.time() - started, 2)
            report["checks"]["chat_probe"].append({
                "agent_type": bp.agent_type,
                "status": status,
                "elapsed_sec": elapsed,
                "error_code": error_code,
                "message": message,
                "turns": turns,
            })
            if status != "pass":
                report["hard_failures"].append(f"chat probe 未通过: {bp.agent_type} -> {message}")

        # 额外回归：校验 charts 序列化（历史上曾出现 ChartData 直接回传导致 ChatResponse 校验失败）
        apaas_ins = by_type.get("apaas_agent")
        if apaas_ins:
            started = time.time()
            status = "pass"
            message = ""
            try:
                chat = session.post(
                    f"{API_URL}/api/v1/chat",
                    headers={"Authorization": f"Bearer {token}"},
                    json={
                        "message": "如何查询项目收入数据？（只需要说明路径，不要执行真实查询）",
                        "session_id": f"matrix_chart_apaas_{int(time.time())}",
                        "agent_instance_id": apaas_ins.get("id"),
                    },
                    timeout=45,
                )
                if chat.status_code != 200:
                    status = "fail"
                    message = f"HTTP {chat.status_code}"
                else:
                    payload = chat.json()
                    charts = payload.get("charts", [])
                    has_valid_chart = (
                        payload.get("error_code") is None
                        and isinstance(charts, list)
                        and len(charts) >= 1
                        and isinstance(charts[0], dict)
                        and bool(charts[0].get("chart_type"))
                    )
                    # 允许“文本回答成功但无图表”作为 warning，不阻断套件。
                    if has_valid_chart:
                        status = "pass"
                    else:
                        response_text = str(payload.get("response") or "").strip()
                        if payload.get("error_code") is None and response_text:
                            status = "warn"
                            message = "no_chart_but_text_response_ok"
                            report["warnings"].append("charts 回归：apaas_agent 未返回图表，但文本回答成功")
                        else:
                            status = "fail"
                            preview = str(charts[0])[:120] if isinstance(charts, list) and charts else "no_charts"
                            message = f"charts invalid: {preview}"
            except Exception as e:  # noqa: BLE001
                status = "fail"
                message = str(e)[:200]

            elapsed = round(time.time() - started, 2)
            report["checks"]["chart_serialization"].append({
                "agent_type": "apaas_agent",
                "status": status,
                "elapsed_sec": elapsed,
                "message": message,
            })
            if status == "fail":
                report["hard_failures"].append(f"charts 序列化回归未通过: apaas_agent -> {message}")
        else:
            report["checks"]["chart_serialization"].append({
                "agent_type": "apaas_agent",
                "status": "skipped",
                "message": "apaas_agent instance not found",
            })

    report["summary"] = {
        "required_types": len(AGENT_BLUEPRINTS),
        "instance_checks": len(report["checks"]["instances"]),
        "health_checks": len(report["checks"]["health"]),
        "chat_probes": len(report["checks"]["chat_probe"]),
        "chart_serialization": len(report["checks"]["chart_serialization"]),
        "hard_failure_count": len(report["hard_failures"]),
        "warning_count": len(report["warnings"]),
    }
    report["ok"] = len(report["hard_failures"]) == 0
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="API automation suite for all MarsAgent agent types.")
    parser.add_argument("--skip-chat", action="store_true", help="Skip chat probe stage.")
    parser.add_argument("--out", default="", help="Output report path.")
    args = parser.parse_args()

    result = run_api_suite(skip_chat=args.skip_chat)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = Path(args.out) if args.out else OUT_DIR / f"api-suite-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    brief = {
        "ok": result["ok"],
        "hard_failure_count": result["summary"]["hard_failure_count"],
        "warning_count": result["summary"]["warning_count"],
        "out": str(out_path),
    }
    print(json.dumps(brief, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
