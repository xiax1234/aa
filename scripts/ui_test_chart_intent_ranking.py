#!/usr/bin/env python3
"""浏览器 E2E：验证「收入排行」场景下图表标题为「排行」而非默认「对比」。

用法：
  1. 确保前端 (http://localhost:3000) 与后端 (http://127.0.0.1:8000) 已启动
  2. 务必使用已包含 chart_intent 逻辑的后端（见 task-027）；若刚改过代码请重启后端
  3. uv run python scripts/ui_test_chart_intent_ranking.py

通过条件：页面中出现带 data-chart-title 含「排行」的图表，且不存在标题为「xxx - 对比」的柱状图。
"""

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
# 优先使用「项目管理智能体」，否则用名称含 aPaaS/项目 的实例
INSTANCE_NAMES = ("项目管理智能体", "aPaaS对话查询助手", "aPaaS")
PROMPT = "帮我查一下本月项目收入管理里各业务线的收入排行"
import os

OUT_DIR = Path(os.environ.get("MARSAGENT_E2E_OUT", "/tmp/marsagent-ui-e2e"))
OUT_RESULT = OUT_DIR / "chart-intent-ranking.json"
OUT_SHOT = OUT_DIR / "chart-intent-ranking.png"


async def run() -> dict:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    result: dict = {
        "ok": False,
        "timestamp": datetime.now().isoformat(),
        "prompt": PROMPT,
        "assertion": "页面中应有图表标题含「排行」，且无「 - 对比」默认报表",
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
    instance_id = None
    instance_name = None
    for name in INSTANCE_NAMES:
        for x in rows:
            if name in (x.get("name") or ""):
                instance_id = x.get("id")
                instance_name = x.get("name")
                break
        if instance_id:
            break
    if not instance_id:
        result["error"] = f"未找到智能体实例（尝试名称: {INSTANCE_NAMES}）"
        OUT_RESULT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        return result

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
            if instance_id:
                await page.goto(f"{BASE_URL}/chat?instance_id={instance_id}", wait_until="networkidle")
                await page.get_by_text(re.compile(f"当前使用.*{re.escape(instance_name or '')}"), exact=False).wait_for(timeout=15000)
            else:
                await page.goto(f"{BASE_URL}/chat", wait_until="networkidle")

            textarea = page.locator("textarea[placeholder*='描述你的需求']")
            await textarea.fill(PROMPT)
            await textarea.press("Enter")

            # 等待出现图表或结束：至少有一个 [data-chart-title] 含「排行」，或先等到有任意图表/结果
            await page.wait_for_timeout(3000)
            # 最多等 2 分钟，每 3 秒检查一次
            for _ in range(40):
                await page.wait_for_timeout(3000)
                titles = await page.locator("[data-chart-title]").evaluate_all(
                    "(els) => els.map(e => e.getAttribute('data-chart-title')).filter(Boolean)"
                )
                if titles:
                    has_ranking = any("排行" in (t or "") for t in titles)
                    has_compare_default = any(" - 对比" in (t or "") for t in titles)
                    result["chart_titles"] = titles
                    result["has_ranking_title"] = has_ranking
                    result["has_compare_default"] = has_compare_default
                    if has_ranking and not has_compare_default:
                        result["ok"] = True
                        break
                    if has_compare_default and not has_ranking:
                        result["error"] = "仍出现默认「对比」报表且无「排行」图表，未通过"
                        break
                # 检查是否已报错结束
                err = page.get_by_text(re.compile("失败|错误|请先登录|请先调用"))
                if await err.first.is_visible():
                    txt = await err.first.inner_text()
                    result["error"] = f"对话返回错误: {txt[:200]}"
                    result["chart_titles"] = getattr(result, "chart_titles", [])
                    break
            else:
                result["error"] = "超时：未在约定时间内看到图表或结果"

            await page.screenshot(path=str(OUT_SHOT), full_page=True)
            result["screenshot"] = str(OUT_SHOT)
        except PlaywrightTimeoutError as e:
            await page.screenshot(path=str(OUT_SHOT), full_page=True)
            result["error"] = f"timeout: {e}"
            result["screenshot"] = str(OUT_SHOT)
        except Exception as e:
            try:
                await page.screenshot(path=str(OUT_SHOT), full_page=True)
                result["screenshot"] = str(OUT_SHOT)
            except Exception:
                pass
            result["error"] = str(e)
        finally:
            await context.close()
            await browser.close()

    OUT_RESULT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


if __name__ == "__main__":
    payload = asyncio.run(run())
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    exit(0 if payload.get("ok") else 1)
