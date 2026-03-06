#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import requests
from playwright.async_api import TimeoutError as PlaywrightTimeoutError
from playwright.async_api import async_playwright

from bootstrap_agent_matrix import AGENT_BLUEPRINTS, AUTO_TAG_PREFIX, ensure_agent_matrix


BASE_URL = os.environ.get("MARS_BASE_URL", "http://127.0.0.1:3000").rstrip("/")
API_URL = os.environ.get("MARS_API_URL", "http://127.0.0.1:8000").rstrip("/")
USERNAME = os.environ.get("MARS_USERNAME", "admin")
PASSWORD = os.environ.get("MARS_PASSWORD", "admin123")
OUT_DIR = Path(os.environ.get("MARS_AGENT_MATRIX_OUT", "reports/agent-matrix"))

CHAT_UI_PROBE_PROMPTS = {
    # 与 API suite 的能力问答验收保持一致：所有 agent 类型都必须稳定返回能力清单，不能因缺参数失败。
    "db_agent": "请说明你可以做哪些数据库分析，不执行真实大查询。",
    "browser_agent": "请说明你支持哪些浏览器自动化能力。",
    "mcp_agent": "请说明你支持哪些 MCP 工具调用能力。",
    "rag_agent": "请说明你如何基于知识库回答问题。",
    "file_agent": "请说明你支持哪些文件类型和处理流程。",
    "sandbox_agent": "请说明你支持哪些代码/脚本执行能力。",
    "api_agent": "请说明你支持的 API 调用方式。",
    "data_clean_agent": "请说明你支持的数据清洗能力。",
    "report_agent": "请说明你可以生成哪些类型的报告。",
    "notification_agent": "请说明你支持的通知渠道。",
    "apaas_agent": "请说明你支持的 aPaaS 查询能力。",
}

CHAT_UI_MULTI_TURN_FOLLOWUPS = [
    "你能做什么？列出功能列表。",
    "/help",
]


def _is_capability_answer(agent_type: str, text: str) -> bool:
    t = (text or "").strip()
    return (f"智能体: {agent_type}" in t) and ("能力清单" in t)


def _login() -> tuple[str, dict[str, Any], list[dict[str, Any]]]:
    sess = requests.Session()
    sess.trust_env = False
    auth = sess.post(
        f"{API_URL}/api/v1/auth/login",
        json={"username": USERNAME, "password": PASSWORD},
        timeout=30,
    )
    auth.raise_for_status()
    payload = auth.json()
    token = payload["access_token"]
    user = payload.get("user", {})

    rows = sess.get(
        f"{API_URL}/api/v1/agent-instances?scope=my",
        headers={"Authorization": f"Bearer {token}"},
        timeout=30,
    )
    rows.raise_for_status()
    return token, user, rows.json().get("instances", [])


async def _ensure_ui_auth(page, token: str, user_json: str) -> None:
    # Navigate to login first to ensure correct origin storage.
    await page.goto(f"{BASE_URL}/login", wait_until="networkidle")
    await page.evaluate(
        """([jwt, profile]) => {
            localStorage.setItem('marsagent_token', jwt);
            localStorage.setItem('marsagent_user', profile);
        }""",
        [token, user_json],
    )


async def _goto_authed(page, url: str, token: str, user_json: str) -> None:
    await page.goto(url, wait_until="networkidle")
    # If any request triggered auth clear/redirect, re-inject and retry once.
    if "/login" in page.url:
        await _ensure_ui_auth(page, token, user_json)
        await page.goto(url, wait_until="networkidle")


async def _goto_chat_ready(page, url: str, token: str, user_json: str):
    """
    Chat 页面 hydration 后会发起鉴权 API（如 getAgentInstance）。如果过程中出现 401，
    前端会跳转到 /login。这里做“晚到的重定向”兜底，保证 UI 自检稳定。
    """
    textarea = page.locator("[data-testid='chat-input']")
    for _ in range(3):
        await _goto_authed(page, url, token, user_json)
        # 给客户端 effect 一点时间触发请求与潜在跳转
        await page.wait_for_timeout(300)
        if "/login" in page.url:
            await _ensure_ui_auth(page, token, user_json)
            continue
        try:
            await textarea.wait_for(state="visible", timeout=20000)
            return textarea
        except PlaywrightTimeoutError:
            if "/login" in page.url:
                await _ensure_ui_auth(page, token, user_json)
                continue
            await page.wait_for_timeout(800)
    raise PlaywrightTimeoutError(f"chat input not ready after retries; last_url={page.url}")

async def _goto_config_ready(page, url: str, token: str, user_json: str):
    """
    配置页同样会发起鉴权请求，这里也做延迟跳转兜底。
    """
    name = page.locator("[data-testid='agent-form-name']")
    for _ in range(3):
        await _goto_authed(page, url, token, user_json)
        await page.wait_for_timeout(300)
        if "/login" in page.url:
            await _ensure_ui_auth(page, token, user_json)
            continue
        try:
            await name.wait_for(state="visible", timeout=20000)
            return
        except PlaywrightTimeoutError:
            if "/login" in page.url:
                await _ensure_ui_auth(page, token, user_json)
                continue
            await page.wait_for_timeout(800)
    raise PlaywrightTimeoutError(f"config page not ready after retries; last_url={page.url}")


async def run_ui_suite(headless: bool = True) -> dict[str, Any]:
    ensure_agent_matrix(cleanup_tmp=False)
    token, user, instances = _login()

    out_ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    shot_dir = OUT_DIR / f"ui-shots-{out_ts}"
    shot_dir.mkdir(parents=True, exist_ok=True)

    result: dict[str, Any] = {
        "ok": True,
        "timestamp": datetime.now().isoformat(),
        "base_url": BASE_URL,
        "api_url": API_URL,
        "user": user.get("username", ""),
        "screenshots": [],
        "hard_failures": [],
        "warnings": [],
        "checks": {
            "my_agents_visibility": [],
            "config_edit": [],
            "chat_page_visibility": [],
            "chat_ui_probe": [],
        },
    }

    tagged_instances: dict[str, dict[str, Any]] = {}
    for bp in AGENT_BLUEPRINTS:
        tag = f"{AUTO_TAG_PREFIX}{bp.agent_type}"
        ins = next(
            (
                x for x in instances
                if x.get("agent_type") == bp.agent_type and tag in (x.get("description") or "")
            ),
            None,
        )
        if ins:
            tagged_instances[bp.agent_type] = ins
        else:
            result["hard_failures"].append(f"缺少实例: {bp.agent_type}")

    user_json = json.dumps(user, ensure_ascii=False)
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=headless)
        context = await browser.new_context(viewport={"width": 1680, "height": 1050}, locale="zh-CN")
        page = await context.new_page()

        try:
            await _ensure_ui_auth(page, token, user_json)
            await _goto_authed(page, f"{BASE_URL}/my-agents", token, user_json)
            p1 = shot_dir / "01-my-agents.png"
            await page.screenshot(path=str(p1), full_page=True)
            result["screenshots"].append(str(p1))

            for bp in AGENT_BLUEPRINTS:
                text_node = page.get_by_text(bp.name, exact=False)
                visible = await text_node.count() > 0
                result["checks"]["my_agents_visibility"].append({
                    "agent_type": bp.agent_type,
                    "name": bp.name,
                    "visible": visible,
                })
                if not visible:
                    result["hard_failures"].append(f"我的智能体页未显示实例: {bp.name}")

            # 能力编辑挑战：逐个打开配置页，修改描述并保存，再恢复原值（避免污染环境）
            for bp in AGENT_BLUEPRINTS:
                ins = tagged_instances.get(bp.agent_type)
                if not ins:
                    result["checks"]["config_edit"].append({
                        "agent_type": bp.agent_type,
                        "status": "missing_instance",
                    })
                    continue
                iid = ins.get("id", "")
                cfg_url = f"{BASE_URL}/my-agents/{iid}"
                try:
                    await _goto_config_ready(page, cfg_url, token, user_json)
                    desc = page.locator("[data-testid='agent-form-desc']")
                    save_btn = page.locator("[data-testid='agent-form-save']")
                    await desc.wait_for(state="visible", timeout=15000)

                    original = (await desc.input_value()) if await desc.count() > 0 else ""
                    new_val = (original or "").rstrip() + " [ui-edit-test]"
                    await desc.fill(new_val)
                    await save_btn.click()
                    await page.get_by_text("已保存", exact=False).first.wait_for(timeout=20000)
                    shot = shot_dir / f"edit-saved-{bp.agent_type}.png"
                    await page.screenshot(path=str(shot), full_page=True)
                    result["screenshots"].append(str(shot))

                    # restore
                    await desc.fill(original)
                    await save_btn.click()
                    await page.get_by_text("已保存", exact=False).first.wait_for(timeout=20000)
                    shot2 = shot_dir / f"edit-restored-{bp.agent_type}.png"
                    await page.screenshot(path=str(shot2), full_page=True)
                    result["screenshots"].append(str(shot2))

                    result["checks"]["config_edit"].append({
                        "agent_type": bp.agent_type,
                        "instance_id": iid,
                        "status": "pass",
                    })
                except Exception as e:  # noqa: BLE001
                    result["hard_failures"].append(f"配置编辑未通过: {bp.agent_type} -> {e}")
                    shot = shot_dir / f"edit-fail-{bp.agent_type}.png"
                    await page.screenshot(path=str(shot), full_page=True)
                    result["screenshots"].append(str(shot))
                    result["checks"]["config_edit"].append({
                        "agent_type": bp.agent_type,
                        "instance_id": iid,
                        "status": "fail",
                        "error": str(e)[:200],
                    })

            for bp in AGENT_BLUEPRINTS:
                ins = tagged_instances.get(bp.agent_type)
                if not ins:
                    result["checks"]["chat_page_visibility"].append({
                        "agent_type": bp.agent_type,
                        "status": "missing_instance",
                    })
                    continue
                iid = ins.get("id", "")
                # Chat 页面 header 依赖客户端 effect 拉取 instance 信息，需等待渲染完成。
                await _goto_chat_ready(page, f"{BASE_URL}/chat?instance_id={iid}", token, user_json)
                header = page.locator("[data-testid='chat-current-instance']")
                ok = True
                try:
                    await header.wait_for(state="attached", timeout=20000)
                except PlaywrightTimeoutError:
                    ok = False
                result["checks"]["chat_page_visibility"].append({
                    "agent_type": bp.agent_type,
                    "instance_id": iid,
                    "ok": ok,
                })
                if not ok:
                    result["hard_failures"].append(f"对话页未正确显示实例头部: {bp.agent_type}")
                shot = shot_dir / f"chat-{bp.agent_type}.png"
                await page.screenshot(path=str(shot), full_page=True)
                result["screenshots"].append(str(shot))

            # UI 自检：对所有类型发起“能力问答”，并断言返回能力清单（避免出现缺参数导致失败）。
            for bp in AGENT_BLUEPRINTS:
                agent_type = bp.agent_type
                ins = tagged_instances.get(agent_type)
                if not ins:
                    result["checks"]["chat_ui_probe"].append({
                        "agent_type": agent_type,
                        "status": "missing_instance",
                    })
                    continue
                iid = ins.get("id", "")
                prompt = CHAT_UI_PROBE_PROMPTS.get(agent_type, "请说明你的能力（功能列表）。")

                try:
                    textarea = await _goto_chat_ready(page, f"{BASE_URL}/chat?instance_id={iid}", token, user_json)
                    await textarea.scroll_into_view_if_needed()

                    # 多轮对话：首轮 prompt + 2 轮 followups
                    prompts = [prompt, *CHAT_UI_MULTI_TURN_FOLLOWUPS]
                    for prompt_i, ptxt in enumerate(prompts, start=1):
                        assistant_nodes = page.locator("[data-testid='chat-assistant-message']")
                        before_cnt = await assistant_nodes.count()
                        await textarea.fill(ptxt)
                        await textarea.press("Enter")
                        # 等待“新产生的那条 assistant 消息”更新为能力清单，避免命中历史文本导致误判。
                        await page.wait_for_function(
                            """([selector, before]) => document.querySelectorAll(selector).length > before""",
                            arg=["[data-testid='chat-assistant-message']", before_cnt],
                            timeout=15000,
                        )
                        current = page.locator("[data-testid='chat-assistant-message']").nth(before_cnt)
                        await current.get_by_text(f"智能体: {agent_type}", exact=False).first.wait_for(timeout=45000)
                        await current.get_by_text("能力清单", exact=False).first.wait_for(timeout=45000)
                        txt = (await current.inner_text()) if await current.count() > 0 else ""
                        if not _is_capability_answer(agent_type, txt):
                            raise RuntimeError(
                                f"turn{prompt_i}: not capability answer; preview={txt.strip().replace(chr(10), ' ')[:160]}"
                            )
                except Exception as e:  # noqa: BLE001
                    result["hard_failures"].append(f"UI chat probe 输入失败: {agent_type} -> {e}")
                    shot = shot_dir / f"probe-input-fail-{agent_type}.png"
                    await page.screenshot(path=str(shot), full_page=True)
                    result["screenshots"].append(str(shot))
                    result["checks"]["chat_ui_probe"].append({
                        "agent_type": agent_type,
                        "instance_id": iid,
                        "status": "fail",
                        "matched": f"输入框不可用: {e}"[:200],
                    })
                    continue

                status = "pass"
                matched = ""
                try:
                    last = page.locator("[data-testid='chat-assistant-message']").last
                    txt = (await last.inner_text()) if await last.count() > 0 else ""
                    matched = txt.strip().replace("\n", " ")[:220]
                    if not _is_capability_answer(agent_type, txt):
                        status = "fail"
                        result["hard_failures"].append(f"UI chat probe 非能力清单响应: {agent_type} -> {matched}")
                except PlaywrightTimeoutError:
                    status = "fail"
                    matched = "45s 内未观察到能力清单响应"
                    result["hard_failures"].append(f"UI chat probe 超时: {agent_type}")

                result["checks"]["chat_ui_probe"].append({
                    "agent_type": agent_type,
                    "instance_id": iid,
                    "status": status,
                    "matched": matched,
                })
                shot = shot_dir / f"probe-{agent_type}.png"
                await page.screenshot(path=str(shot), full_page=True)
                result["screenshots"].append(str(shot))
        finally:
            await context.close()
            await browser.close()

    result["summary"] = {
        "types": len(AGENT_BLUEPRINTS),
        "hard_failure_count": len(result["hard_failures"]),
        "warning_count": len(result["warnings"]),
    }
    result["ok"] = len(result["hard_failures"]) == 0
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="UI automation self-check for all MarsAgent agent types.")
    parser.add_argument("--headed", action="store_true", help="Run browser in headed mode.")
    parser.add_argument("--out", default="", help="Output json path.")
    args = parser.parse_args()

    payload = asyncio.run(run_ui_suite(headless=not args.headed))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = Path(args.out) if args.out else OUT_DIR / f"ui-suite-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps({
        "ok": payload["ok"],
        "hard_failure_count": payload["summary"]["hard_failure_count"],
        "warning_count": payload["summary"]["warning_count"],
        "screenshots": len(payload["screenshots"]),
        "out": str(out_path),
    }, ensure_ascii=False, indent=2))
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
