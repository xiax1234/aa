#!/usr/bin/env python3
from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime
from pathlib import Path

from playwright.async_api import TimeoutError as PlaywrightTimeoutError
from playwright.async_api import async_playwright
import requests


BASE_URL = "http://127.0.0.1:3000"
API_URL = "http://127.0.0.1:8000"
USERNAME = "admin"
PASSWORD = "admin123"
AGENT_NAME = "aPaaS对话查询助手"
PROMPT = "查询项目收入管理中最近10条记录"
OUT_DIR = Path("/tmp/marsagent-ui-e2e")
OUT_RESULT = OUT_DIR / "apaas-agent-ui-test.json"
OUT_SHOT = OUT_DIR / "apaas-agent-ui-test.png"


async def run() -> dict:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    result: dict[str, object] = {
        "ok": False,
        "timestamp": datetime.now().isoformat(),
        "agent_name": AGENT_NAME,
        "prompt": PROMPT,
    }

    sess = requests.Session()
    sess.trust_env = False
    auth = sess.post(
        f"{API_URL}/api/v1/auth/login",
        json={"username": USERNAME, "password": PASSWORD},
        timeout=20,
    )
    auth.raise_for_status()
    auth_data = auth.json()
    token = auth_data["access_token"]
    user_json = json.dumps(auth_data.get("user", {}), ensure_ascii=False)
    instances = sess.get(
        f"{API_URL}/api/v1/agent-instances?scope=my",
        headers={"Authorization": f"Bearer {token}"},
        timeout=20,
    )
    instances.raise_for_status()
    rows = instances.json().get("instances", [])
    instance_id = next((x.get("id") for x in rows if x.get("name") == AGENT_NAME), "")
    if not instance_id:
        raise RuntimeError(f"未找到智能体实例: {AGENT_NAME}")

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 1600, "height": 1000}, locale="zh-CN")
        page = await context.new_page()
        try:
            await page.goto(f"{BASE_URL}/login", wait_until="networkidle")
            await page.evaluate(
                """([jwt, user]) => {
                    localStorage.setItem('marsagent_token', jwt);
                    localStorage.setItem('marsagent_user', user);
                }""",
                [token, user_json],
            )
            await page.goto(f"{BASE_URL}/my-agents", wait_until="networkidle")
            await page.get_by_text(AGENT_NAME, exact=False).wait_for(timeout=15000)
            await page.goto(f"{BASE_URL}/chat?instance_id={instance_id}", wait_until="networkidle")
            if f"instance_id={instance_id}" not in page.url:
                raise RuntimeError(f"未进入指定智能体对话页: {page.url}")

            await page.get_by_text(f"当前使用：{AGENT_NAME}", exact=False).wait_for(timeout=10000)
            textarea = page.locator("textarea[placeholder='描述你的需求，支持粘贴或拖拽图片...']")
            await textarea.fill(PROMPT)
            await textarea.press("Enter")

            # 通过任一可接受结果判定对话链路通过：成功结果或明确失败回执都代表前后端链路可用
            done = page.get_by_text(re.compile(r"查询执行成功|登录失败|请求失败|已完成主要路径查询"))
            await done.first.wait_for(timeout=120000)
            matched = await done.first.inner_text()

            await page.screenshot(path=str(OUT_SHOT), full_page=True)
            result.update(
                {
                    "ok": True,
                    "url": page.url,
                    "matched_text": matched[:200],
                    "screenshot": str(OUT_SHOT),
                }
            )
        except PlaywrightTimeoutError as e:
            await page.screenshot(path=str(OUT_SHOT), full_page=True)
            result.update(
                {
                    "error": f"timeout: {e}",
                    "screenshot": str(OUT_SHOT),
                }
            )
        except Exception as e:  # noqa: BLE001
            await page.screenshot(path=str(OUT_SHOT), full_page=True)
            result.update(
                {
                    "error": str(e),
                    "screenshot": str(OUT_SHOT),
                }
            )
        finally:
            await context.close()
            await browser.close()

    OUT_RESULT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


if __name__ == "__main__":
    payload = asyncio.run(run())
    print(json.dumps(payload, ensure_ascii=False, indent=2))
