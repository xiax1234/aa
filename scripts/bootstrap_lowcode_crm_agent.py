#!/usr/bin/env python3
"""一键创建/更新低代码 CRM 智能体实例。"""

from __future__ import annotations

import os
from typing import Any

import httpx

from marsagent.core.lowcode_builder_playbook import build_lowcode_crm_skills


BASE_URL = os.environ.get("MARS_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
USERNAME = os.environ.get("MARS_BOOTSTRAP_USER", "admin")
PASSWORD = os.environ.get("MARS_BOOTSTRAP_PASS", "admin123")
INSTANCE_NAME = "低代码CRM搭建助手"


def _build_config() -> dict[str, Any]:
    return {
        "system_prompt": (
            "你是低代码CRM搭建助手。"
            "请把用户业务需求转换为可执行的低代码实施方案，"
            "必须输出：学习任务、开发任务、CRM数据模型、表单/流程/权限设计、自检与迭代策略。"
        ),
        "persona": "资深低代码架构师，回答结构化、可执行、验收导向。",
        "opening_message": "我可以帮你通过对话搭建低代码 CRM 系统，并给出完整自检方案。",
        "opening_questions": [
            "请帮我搭建一个低代码CRM系统",
            "先给我低代码学习任务和开发任务",
            "输出CRM模型、流程和权限设计",
        ],
        "skills": [{"name": s["name"], "description": s.get("description", "")} for s in build_lowcode_crm_skills()],
        "bound_datasources": [],
        "bound_apaas": [],
        "bound_mcp": [],
        "bound_browser": [],
        "bound_knowledge": [],
        "bound_openclaw": [],
    }


def main() -> int:
    # trust_env=False 避免被系统 HTTP(S)_PROXY 劫持本地 127.0.0.1 调用。
    with httpx.Client(timeout=20, trust_env=False) as client:
        login_resp = client.post(
            f"{BASE_URL}/api/v1/auth/login",
            json={"username": USERNAME, "password": PASSWORD},
        )
        if login_resp.status_code != 200:
            raise RuntimeError(f"login_failed: {login_resp.status_code} {login_resp.text[:300]}")
        token = login_resp.json().get("access_token", "")
        if not token:
            raise RuntimeError("login_failed: missing_access_token")

        headers = {"Authorization": f"Bearer {token}"}
        list_resp = client.get(f"{BASE_URL}/api/v1/agent-instances?scope=my", headers=headers)
        if list_resp.status_code != 200:
            raise RuntimeError(f"list_instances_failed: {list_resp.status_code} {list_resp.text[:300]}")
        items = list_resp.json().get("instances") or []

        existing = None
        for item in items:
            if item.get("name") == INSTANCE_NAME and item.get("agent_type") == "lowcode_builder_agent":
                existing = item
                break

        payload = {
            "name": INSTANCE_NAME,
            "description": "通过对话搭建低代码 CRM 系统，输出模型/流程/权限/验收方案。",
            "agent_type": "lowcode_builder_agent",
            "config": _build_config(),
        }

        if existing:
            update_resp = client.put(
                f"{BASE_URL}/api/v1/agent-instances/{existing['id']}",
                headers=headers,
                json={"config": payload["config"], "description": payload["description"], "published": True, "enabled": True},
            )
            if update_resp.status_code != 200:
                raise RuntimeError(f"update_instance_failed: {update_resp.status_code} {update_resp.text[:300]}")
            inst = update_resp.json()
            print(f"updated_instance: id={inst.get('id')} name={inst.get('name')} published={inst.get('published')}")
            return 0

        create_resp = client.post(
            f"{BASE_URL}/api/v1/agent-instances",
            headers=headers,
            json=payload,
        )
        if create_resp.status_code != 200:
            raise RuntimeError(f"create_instance_failed: {create_resp.status_code} {create_resp.text[:300]}")
        created = create_resp.json()
        publish_resp = client.put(
            f"{BASE_URL}/api/v1/agent-instances/{created['id']}",
            headers=headers,
            json={"published": True, "enabled": True},
        )
        if publish_resp.status_code != 200:
            raise RuntimeError(f"publish_instance_failed: {publish_resp.status_code} {publish_resp.text[:300]}")
        inst = publish_resp.json()
        print(f"created_instance: id={inst.get('id')} name={inst.get('name')} published={inst.get('published')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
