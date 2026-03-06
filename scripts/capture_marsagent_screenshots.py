#!/usr/bin/env python3
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from playwright.async_api import async_playwright
import requests


BASE_URL = "http://127.0.0.1:3000"
USERNAME = "admin"
PASSWORD = "admin123"
RESULT_JSON = Path("/Users/mars/低代码/lowcode-kb-upload/notebook-upload-pack-20260213/automation-result.json")
OUT_DIR = Path("/Users/mars/低代码/lowcode-kb-upload/notebook-upload-pack-20260213/scene-assets")
OUT_META = Path("/Users/mars/低代码/lowcode-kb-upload/notebook-upload-pack-20260213/scene-screenshots.json")


async def shot(page, name: str, full_page: bool = False) -> str:
    path = OUT_DIR / name
    await page.screenshot(path=str(path), full_page=full_page)
    return str(path)


async def run() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    result = json.loads(RESULT_JSON.read_text(encoding="utf-8"))
    agent_id = result.get("agent", {}).get("updated", {}).get("id") or result.get("agent", {}).get("created", {}).get("id")
    # 通过 API 登录，避免 UI 登录流程中的偶发状态干扰
    sess = requests.Session()
    sess.trust_env = False
    auth = sess.post(
        "http://127.0.0.1:8000/api/v1/auth/login",
        json={"username": USERNAME, "password": PASSWORD},
        timeout=30,
    )
    auth.raise_for_status()
    auth_data = auth.json()
    token = auth_data["access_token"]
    user_json = json.dumps(auth_data.get("user", {}), ensure_ascii=False)

    shots: list[str] = []

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(viewport={"width": 1920, "height": 1080}, locale="zh-CN")
        page = await context.new_page()

        await page.goto(f"{BASE_URL}/login", wait_until="networkidle")
        shots.append(await shot(page, "01-login-page.png"))

        await page.evaluate(
            """([token, user]) => {
                localStorage.setItem('marsagent_token', token);
                localStorage.setItem('marsagent_user', user);
            }""",
            [token, user_json],
        )
        await page.goto(f"{BASE_URL}/", wait_until="networkidle")
        await page.wait_for_load_state("networkidle")
        shots.append(await shot(page, "02-workbench.png"))

        await page.goto(f"{BASE_URL}/knowledge", wait_until="networkidle")
        await page.wait_for_timeout(1200)
        shots.append(await shot(page, "03-knowledge-page.png"))

        apaas = page.locator("text=aPaaS").first
        if await apaas.count() > 0:
            try:
                await apaas.click(timeout=3000)
                await page.wait_for_timeout(600)
                shots.append(await shot(page, "04-knowledge-apaas-expanded.png"))
            except Exception:
                pass

        await page.goto(f"{BASE_URL}/my-agents", wait_until="networkidle")
        await page.wait_for_timeout(1000)
        shots.append(await shot(page, "05-my-agents-page.png"))

        if agent_id:
            await page.goto(f"{BASE_URL}/my-agents/{agent_id}", wait_until="networkidle")
            await page.wait_for_timeout(1200)
            shots.append(await shot(page, "06-agent-config-top.png"))
            shots.append(await shot(page, "07-agent-config-full.png", full_page=True))

        await browser.close()

    meta = {
        "generated_at": __import__("datetime").datetime.now().isoformat(),
        "base_url": BASE_URL,
        "agent_id": agent_id,
        "screenshots": shots,
    }
    OUT_META.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(meta, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(run())
