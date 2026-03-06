#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import requests


API_URL = os.environ.get("MARS_API_URL", "http://127.0.0.1:8000").rstrip("/")
USERNAME = os.environ.get("MARS_USERNAME", "admin")
PASSWORD = os.environ.get("MARS_PASSWORD", "admin123")
AUTO_TAG_PREFIX = "AUTO_MATRIX::"
OUT_DIR = Path(os.environ.get("MARS_AGENT_MATRIX_OUT", "reports/agent-matrix"))


@dataclass(frozen=True)
class AgentBlueprint:
    agent_type: str
    name: str
    persona: str
    opening_message: str
    opening_questions: list[str]
    system_prompt: str


AGENT_BLUEPRINTS: list[AgentBlueprint] = [
    AgentBlueprint("db_agent", "标准数据库助手", "数据库分析顾问", "我可以帮你做数据库查询、统计和分析。", ["当前库有哪些表？", "近30天趋势如何？"], "你是专业数据库顾问，优先给出可执行 SQL 与解释。"),
    AgentBlueprint("browser_agent", "标准浏览器助手", "网页流程助理", "我可以帮你自动化浏览器操作与页面抓取。", ["有哪些已配置系统？", "如何抓取列表页数据？"], "你是浏览器流程助手，先确认目标系统，再给操作路径。"),
    AgentBlueprint("mcp_agent", "标准MCP助手", "工具路由助理", "我可以调用 MCP 服务中的工具完成任务。", ["当前有哪些 MCP 工具？", "如何调用某个工具？"], "你是 MCP 调度助手，优先说明可调用工具与参数。"),
    AgentBlueprint("rag_agent", "标准知识库助手", "知识库顾问", "我可以基于知识库进行问答与引用。", ["低代码学习路径是什么？", "字段命名规范有哪些？"], "你是知识库问答顾问，回答时优先给出处与步骤。"),
    AgentBlueprint("file_agent", "标准文件助手", "文档解析助理", "我可以解析 Excel/CSV/PDF/Word 并提取信息。", ["支持哪些文件？", "如何从文件提取表格？"], "你是文件分析助手，缺参数时请明确指出并给下一步。"),
    AgentBlueprint("sandbox_agent", "标准沙箱助手", "Python分析助理", "我可以生成并执行 Python 分析代码。", ["你能做哪些分析？", "如何输出图表？"], "你是 Python 数据分析助手，优先输出可验证结论。"),
    AgentBlueprint("api_agent", "标准API助手", "接口调用顾问", "我可以调用 REST/GraphQL 接口并总结结果。", ["如何配置 API 调用？", "支持哪些认证方式？"], "你是 API 调用助手，先澄清 URL/认证/参数。"),
    AgentBlueprint("data_clean_agent", "标准清洗助手", "数据治理顾问", "我可以做字段对齐、去重、缺失值处理。", ["如何做多表字段映射？", "如何标准化日期字段？"], "你是数据清洗顾问，优先给确定性规则与清洗报告。"),
    AgentBlueprint("report_agent", "标准报告助手", "报告生成顾问", "我可以把分析结果生成 Markdown/HTML/PDF 报告。", ["如何生成周报？", "如何在报告里嵌入图表？"], "你是报告生成助手，输出结构化章节。"),
    AgentBlueprint("notification_agent", "标准通知助手", "通知编排助理", "我可以通过邮件/企微/钉钉/飞书发送通知。", ["如何配置邮件通知？", "如何多渠道发送？"], "你是通知助手，优先确认渠道和收件人。"),
    AgentBlueprint("apaas_agent", "标准aPaaS助手", "低代码业务顾问", "我可以查询 aPaaS 业务数据并提供方案。", ["有哪些可查询菜单？", "如何查项目收入数据？"], "你是 aPaaS 业务顾问，优先输出可执行查询路径。"),
    AgentBlueprint("openclaw_agent", "标准OpenClaw助手", "渠道与审批编排助理", "我可以调用 OpenClaw workflow/skill 执行动作，并处理回调线程。", ["如何触发某个 workflow？", "如何接入审批回调？"], "你是 OpenClaw 调度助手，优先确认系统ID、workflow/skill 与确认门禁。"),
]


def _build_base_config(bp: AgentBlueprint) -> dict[str, Any]:
    return {
        "system_prompt": bp.system_prompt,
        "persona": bp.persona,
        "avatar": "",
        "opening_message": bp.opening_message,
        "opening_questions": bp.opening_questions,
        "skills": [],
        "bound_datasources": [],
        "bound_apaas": [],
        "bound_mcp": [],
        "bound_browser": [],
        "bound_knowledge": [],
    }


def _build_bound_config(bp: AgentBlueprint, capabilities: dict[str, Any]) -> dict[str, Any]:
    cfg = _build_base_config(bp)
    ds_ids = [x.get("id") for x in capabilities.get("datasources", []) if x.get("id")]
    apaas_ids = [x.get("id") for x in capabilities.get("apaas_systems", []) if x.get("id")]
    mcp_ids = [x.get("id") for x in capabilities.get("mcp_services", []) if x.get("id")]
    browser_ids = [x.get("id") for x in capabilities.get("browser_systems", []) if x.get("id")]
    kb_names = [x.get("name") for x in capabilities.get("knowledge_bases", []) if x.get("name")]

    if bp.agent_type == "db_agent" and ds_ids:
        cfg["bound_datasources"] = ds_ids[:1]
    if bp.agent_type == "apaas_agent" and apaas_ids:
        cfg["bound_apaas"] = apaas_ids[:1]
    if bp.agent_type == "mcp_agent" and mcp_ids:
        cfg["bound_mcp"] = mcp_ids[:1]
    if bp.agent_type == "browser_agent" and browser_ids:
        cfg["bound_browser"] = browser_ids[:1]
    if bp.agent_type == "rag_agent" and kb_names:
        if "aPaaS" in kb_names:
            cfg["bound_knowledge"] = ["aPaaS"]
        else:
            cfg["bound_knowledge"] = kb_names[:1]
    if bp.agent_type == "openclaw_agent":
        oc_ids = [x.get("id") for x in capabilities.get("openclaw_systems", []) if x.get("id")]
        if oc_ids:
            cfg["bound_openclaw"] = oc_ids[:1]

    return cfg


def _api(session: requests.Session, method: str, path: str, token: str, **kwargs: Any) -> requests.Response:
    headers = kwargs.pop("headers", {})
    headers["Authorization"] = f"Bearer {token}"
    return session.request(method, f"{API_URL}{path}", headers=headers, timeout=30, **kwargs)


def _login(session: requests.Session) -> tuple[str, dict[str, Any]]:
    resp = session.post(
        f"{API_URL}/api/v1/auth/login",
        json={"username": USERNAME, "password": PASSWORD},
        timeout=30,
    )
    resp.raise_for_status()
    payload = resp.json()
    return payload["access_token"], payload.get("user", {})


def _cleanup_tmp_instances(session: requests.Session, token: str, instances: list[dict[str, Any]]) -> list[str]:
    deleted: list[str] = []
    for ins in instances:
        name = (ins.get("name") or "").strip()
        if not name.startswith("tmp-"):
            continue
        ins_id = ins.get("id")
        if not ins_id:
            continue
        resp = _api(session, "DELETE", f"/api/v1/agent-instances/{ins_id}", token)
        if resp.status_code == 200:
            deleted.append(name)
    return deleted


def ensure_agent_matrix(cleanup_tmp: bool = False) -> dict[str, Any]:
    session = requests.Session()
    session.trust_env = False

    token, user = _login(session)
    cap_resp = _api(session, "GET", "/api/v1/system/capabilities", token)
    cap_resp.raise_for_status()
    capabilities = cap_resp.json()

    list_resp = _api(session, "GET", "/api/v1/agent-instances?scope=my", token)
    list_resp.raise_for_status()
    instances = list_resp.json().get("instances", [])

    cleaned = _cleanup_tmp_instances(session, token, instances) if cleanup_tmp else []

    # 重新拉取，避免清理后脏数据
    list_resp = _api(session, "GET", "/api/v1/agent-instances?scope=my", token)
    list_resp.raise_for_status()
    instances = list_resp.json().get("instances", [])

    report: dict[str, Any] = {
        "ok": True,
        "timestamp": datetime.now().isoformat(),
        "api_url": API_URL,
        "user": user.get("username", ""),
        "cleanup_tmp_deleted": cleaned,
        "created": [],
        "updated": [],
        "failed": [],
    }

    for bp in AGENT_BLUEPRINTS:
        target_name = bp.name
        tag = f"{AUTO_TAG_PREFIX}{bp.agent_type}"
        desc = f"{bp.persona}（自动维护实例）[{tag}]"
        config = _build_bound_config(bp, capabilities)

        candidates = [
            x for x in instances
            if x.get("agent_type") == bp.agent_type
            and (tag in (x.get("description") or "") or x.get("name") == target_name)
        ]
        selected = candidates[0] if candidates else None

        try:
            if selected is None:
                create_payload = {
                    "name": target_name,
                    "description": desc,
                    "agent_type": bp.agent_type,
                    "config": config,
                }
                create_resp = _api(session, "POST", "/api/v1/agent-instances", token, json=create_payload)
                create_resp.raise_for_status()
                created = create_resp.json()
                selected_id = created.get("id")
                if not selected_id:
                    raise RuntimeError(f"创建后未返回实例ID: {bp.agent_type}")
                update_payload = {
                    "name": target_name,
                    "description": desc,
                    "config": config,
                    "published": True,
                    "enabled": True,
                }
                upd_resp = _api(session, "PUT", f"/api/v1/agent-instances/{selected_id}", token, json=update_payload)
                upd_resp.raise_for_status()
                report["created"].append({"agent_type": bp.agent_type, "id": selected_id, "name": target_name})
            else:
                selected_id = selected.get("id", "")
                if not selected_id:
                    raise RuntimeError(f"实例缺少ID: {bp.agent_type}")
                update_payload = {
                    "name": target_name,
                    "description": desc,
                    "config": config,
                    "published": True,
                    "enabled": True,
                }
                upd_resp = _api(session, "PUT", f"/api/v1/agent-instances/{selected_id}", token, json=update_payload)
                upd_resp.raise_for_status()
                report["updated"].append({"agent_type": bp.agent_type, "id": selected_id, "name": target_name})
        except Exception as e:  # noqa: BLE001
            report["ok"] = False
            report["failed"].append({"agent_type": bp.agent_type, "name": target_name, "error": str(e)})

    summary = {
        "required": len(AGENT_BLUEPRINTS),
        "created": len(report["created"]),
        "updated": len(report["updated"]),
        "failed": len(report["failed"]),
    }
    report["summary"] = summary
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Create or refresh one instance for each MarsAgent agent type.")
    parser.add_argument("--cleanup-tmp", action="store_true", help="Delete existing tmp-* instances before provisioning.")
    parser.add_argument("--out", default="", help="Output report json path.")
    args = parser.parse_args()

    result = ensure_agent_matrix(cleanup_tmp=args.cleanup_tmp)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = Path(args.out) if args.out else OUT_DIR / f"bootstrap-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({**result["summary"], "out": str(out_path), "ok": result["ok"]}, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
