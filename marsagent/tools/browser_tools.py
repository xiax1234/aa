"""浏览器自动化工具：基于 Playwright 的网页操作。"""

from __future__ import annotations

import asyncio
import base64
import subprocess
import sys
from typing import Any

from marsagent.config.settings import settings
from marsagent.utils.exceptions import BrowserError
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)


class BrowserTool:
    """浏览器自动化工具，封装 Playwright 操作。"""

    def __init__(self) -> None:
        self._playwright = None
        self._browser = None
        self._semaphore = asyncio.Semaphore(settings.browser.max_instances)
        self._install_lock = asyncio.Lock()
        self._current_page = None
        self._current_context = None

    async def _ensure_browser(self):
        """确保浏览器已启动。"""
        if self._browser is None:
            from playwright.async_api import async_playwright

            try:
                self._playwright = await async_playwright().start()
                self._browser = await self._playwright.chromium.launch(
                    headless=settings.browser.headless,
                )
                logger.info("browser_launched", headless=settings.browser.headless)
            except Exception as e:
                msg = str(e)
                need_install = (
                    "Executable doesn't exist" in msg
                    or "Please run the following command to download new browsers" in msg
                )
                if not need_install:
                    raise
                logger.warning("playwright_browser_missing_try_install", error=msg[:300])
                await self._install_playwright_chromium()
                # 重新启动并重试一次
                await self.close()
                self._playwright = await async_playwright().start()
                self._browser = await self._playwright.chromium.launch(
                    headless=settings.browser.headless,
                )
                logger.info("browser_launched_after_install", headless=settings.browser.headless)

    async def _install_playwright_chromium(self) -> None:
        """安装 Playwright Chromium 浏览器二进制。"""
        async with self._install_lock:
            def _run_install():
                return subprocess.run(
                    [sys.executable, "-m", "playwright", "install", "chromium"],
                    capture_output=True,
                    text=True,
                    check=False,
                )

            proc = await asyncio.to_thread(_run_install)
            if proc.returncode != 0:
                logger.error(
                    "playwright_install_failed",
                    returncode=proc.returncode,
                    stderr=(proc.stderr or "")[:500],
                )
                raise BrowserError("浏览器组件缺失且自动安装失败，请手动执行: python -m playwright install chromium")
            logger.info("playwright_install_ok")

    async def new_page(self):
        """创建新页面（自动拦截 API 响应）。"""
        await self._ensure_browser()
        context = await self._browser.new_context(
            viewport={"width": 1920, "height": 1080},
            locale="zh-CN",
        )
        page = await context.new_page()
        self._current_context = context
        self._current_page = page
        page.set_default_timeout(settings.browser.timeout)

        # 自动拦截 API 响应，捕获业务数据
        page._captured_api_data = []

        async def _capture_api(response):
            try:
                url = response.url
                ct = response.headers.get("content-type", "")
                if response.status == 200 and "json" in ct:
                    body = await response.json()
                    size = len(str(body))
                    if size > 500:  # 只捕获有意义的响应
                        page._captured_api_data.append({
                            "url": url.split("/")[-1][:80] if "/" in url else url[:80],
                            "full_url": url,
                            "size": size,
                            "body": body,
                        })
            except Exception:
                pass

        page.on("response", _capture_api)
        return page

    async def login_and_extract(
        self,
        login_url: str,
        username: str,
        password: str,
        login_steps: list[dict[str, Any]] | None = None,
        extraction_rules: list[dict[str, Any]] | None = None,
        target_url: str | None = None,
        navigate_to: str | None = None,
    ) -> dict[str, Any]:
        """登录系统并提取数据。

        Args:
            login_url: 登录页面 URL。
            username: 用户名。
            password: 密码。
            login_steps: 预定义的登录操作步骤。
            extraction_rules: 数据提取规则。
            target_url: 登录后要访问的目标页面。

        Returns:
            提取的数据和截图。
        """
        async with self._semaphore:
            page = await self.new_page()
            screenshots = []

            try:
                # 1. 导航到登录页
                await page.goto(login_url, wait_until="networkidle")
                logger.info("browser_navigated", url=login_url)

                # 2. 执行登录
                if login_steps:
                    await self._execute_steps(page, login_steps, username, password)
                else:
                    await self._auto_login(page, username, password)

                await page.wait_for_load_state("networkidle")
                # SPA 需要更多时间渲染 —— 等待 DOM 稳定
                await asyncio.sleep(3)
                # 再等一次 networkidle 确保 XHR 请求完成
                try:
                    await page.wait_for_load_state("networkidle", timeout=10000)
                except Exception:
                    pass
                screenshots.append(await self._take_screenshot(page, "after_login"))

                # 3. 导航到目标页
                if target_url:
                    await page.goto(target_url, wait_until="networkidle")
                    await asyncio.sleep(3)
                elif navigate_to:
                    # 在 SPA 中通过点击菜单导航到目标页面
                    await self._navigate_to_menu(page, navigate_to)
                    await asyncio.sleep(5)
                    try:
                        await page.wait_for_load_state("networkidle", timeout=15000)
                    except Exception:
                        pass
                    await asyncio.sleep(3)

                screenshots.append(await self._take_screenshot(page, "target_page"))

                # 4. 提取数据（优先用 API 拦截，回退到 DOM 提取）
                data = await self._extract_page_content(page, extraction_rules)

                # 5. 补充：从拦截到的 API 响应中提取结构化数据
                if hasattr(page, '_captured_api_data') and page._captured_api_data:
                    api_data = page._captured_api_data
                    # 找最大的数据响应
                    api_data.sort(key=lambda x: x.get("size", 0), reverse=True)
                    data["api_responses"] = api_data[:5]
                    # 找表格数据
                    for resp in api_data:
                        body = resp.get("body", {})
                        if isinstance(body, dict) and body.get("total") and body.get("table"):
                            data["table_data"] = {
                                "total": body["total"],
                                "rows": body["table"],
                                "row_count": len(body["table"]),
                            }
                            break

                return {
                    "success": True,
                    "data": data,
                    "screenshots": screenshots,
                    "current_url": page.url,
                }

            except Exception as e:
                screenshots.append(await self._take_screenshot(page, "error"))
                raise BrowserError(f"浏览器操作失败: {e}") from e
            finally:
                self._current_page = None
                self._current_context = None
                await page.context.close()

    async def capture_current_page_screenshot(self, path: str) -> str | None:
        """Capture screenshot from current active page for debugging."""
        page = self._current_page
        if page is None:
            return None
        try:
            if page.is_closed():
                return None
            await page.screenshot(path=path, full_page=False, timeout=5000)
            return path
        except Exception as e:
            logger.warning("browser_capture_current_page_failed", error=str(e)[:200])
            return None

    async def _auto_login(self, page, username: str, password: str) -> None:
        """自动识别并填写登录表单。"""
        # 尝试常见的用户名输入框选择器
        username_selectors = [
            'input[type="text"][name*="user"]',
            'input[type="text"][name*="account"]',
            'input[type="text"][name*="login"]',
            'input[name="username"]',
            'input[id*="user"]',
            'input[placeholder*="用户"]',
            'input[placeholder*="账号"]',
            'input[type="text"]:first-of-type',
        ]

        password_selectors = [
            'input[type="password"]',
            'input[name="password"]',
            'input[id*="pass"]',
        ]

        submit_selectors = [
            'button[type="submit"]',
            'input[type="submit"]',
            'button:has-text("登录")',
            'button:has-text("登 录")',
            'button:has-text("Login")',
            'button:has-text("Sign in")',
            '.login-btn',
            '#loginBtn',
        ]

        # 填写用户名
        for selector in username_selectors:
            try:
                elem = page.locator(selector).first
                if await elem.is_visible(timeout=1000):
                    await elem.fill(username)
                    logger.debug("browser_filled_username", selector=selector)
                    break
            except Exception:
                continue

        # 填写密码
        for selector in password_selectors:
            try:
                elem = page.locator(selector).first
                if await elem.is_visible(timeout=1000):
                    await elem.fill(password)
                    logger.debug("browser_filled_password")
                    break
            except Exception:
                continue

        # 点击提交
        for selector in submit_selectors:
            try:
                elem = page.locator(selector).first
                if await elem.is_visible(timeout=1000):
                    await elem.click()
                    logger.debug("browser_clicked_submit", selector=selector)
                    break
            except Exception:
                continue

        await asyncio.sleep(2)

    async def _execute_steps(
        self, page, steps: list[dict[str, Any]], username: str, password: str
    ) -> None:
        """执行预定义的操作步骤。"""
        for step in steps:
            action = step.get("action", "")
            selector = step.get("selector", "")
            value = step.get("value", "")

            # 替换变量
            value = value.replace("{{username}}", username).replace("{{password}}", password)

            if action == "fill":
                await page.locator(selector).fill(value)
            elif action == "click":
                await page.locator(selector).click()
            elif action == "wait":
                await asyncio.sleep(float(value) if value else 1)
            elif action == "goto":
                await page.goto(value, wait_until="networkidle")

            await asyncio.sleep(0.5)

    async def _navigate_to_menu(self, page, menu_name: str) -> None:
        """在 SPA 中通过点击菜单导航到指定页面。"""
        logger.info("browser_navigating_to_menu", menu=menu_name)

        # 可能是多级菜单（如"基础数据 > 项目收入管理"），需要逐级展开
        keywords = [kw.strip() for kw in menu_name.replace(">", "/").replace("→", "/").split("/") if kw.strip()]
        if len(keywords) == 1:
            # 单个关键词，直接查找
            keywords = [menu_name]

        for kw in keywords:
            found = False
            # 尝试多种定位策略
            for selector in [f"text={kw}", f"span:has-text('{kw}')", f"a:has-text('{kw}')", f"div:has-text('{kw}')"]:
                try:
                    el = page.locator(selector).first
                    if await el.count() > 0 and await el.is_visible(timeout=2000):
                        await el.click()
                        await asyncio.sleep(2)
                        logger.info("browser_menu_clicked", keyword=kw)
                        found = True
                        break
                except Exception:
                    continue

            if not found:
                logger.warning("browser_menu_not_found", keyword=kw)

        # 等待目标页面加载
        await asyncio.sleep(3)
        logger.info("browser_navigation_complete", url=page.url)

    async def _extract_page_content(
        self, page, rules: list[dict[str, Any]] | None = None
    ) -> dict[str, Any]:
        """智能提取页面内容（支持 SPA 应用）。"""
        result: dict[str, Any] = {}

        # 如果有自定义规则，用规则提取
        if rules:
            return await self._extract_data(page, rules)

        # 基本信息
        result["title"] = await page.title()
        result["url"] = page.url

        # 提取导航菜单（SPA 常见模式）
        menu_items = []
        menu_selectors = [
            "nav a", ".menu a", ".sidebar a", ".nav-item", ".menu-item",
            "[class*='menu'] a", "[class*='nav'] a", "[class*='sidebar'] a",
            ".ant-menu-item", ".el-menu-item", ".ant-menu-submenu-title",
            "aside a", "[role='menu'] [role='menuitem']",
        ]
        for selector in menu_selectors:
            try:
                items = await page.locator(selector).all()
                if len(items) > 2:  # 找到有意义的菜单
                    for item in items[:50]:
                        text = (await item.text_content() or "").strip()
                        href = await item.get_attribute("href") or ""
                        if text and len(text) < 50:
                            menu_items.append({"text": text, "href": href})
                    if menu_items:
                        break
            except Exception:
                continue

        if menu_items:
            result["menus"] = menu_items
            logger.info("browser_menus_extracted", count=len(menu_items))

        # 提取表格
        tables = await self._extract_all_tables(page)
        if tables:
            result["tables"] = tables

        # 提取页面文本（去掉脚本和样式后的干净文本）
        try:
            page_text = await page.evaluate("""
                () => {
                    const body = document.body.cloneNode(true);
                    body.querySelectorAll('script, style, svg, path').forEach(el => el.remove());
                    return body.innerText.replace(/\\n{3,}/g, '\\n\\n').trim();
                }
            """)
            if page_text:
                result["page_text"] = page_text[:5000]
        except Exception:
            result["page_text"] = await page.locator("body").inner_text()

        # 提取页面中的卡片/统计数据
        stat_selectors = [
            "[class*='card']", "[class*='stat']", "[class*='dashboard']",
            "[class*='count']", "[class*='metric']",
        ]
        stats = []
        for selector in stat_selectors:
            try:
                items = await page.locator(selector).all()
                for item in items[:20]:
                    text = (await item.text_content() or "").strip()
                    if text and 5 < len(text) < 200:
                        stats.append(text)
            except Exception:
                continue
        if stats:
            result["stats"] = stats[:20]

        return result

    async def _extract_data(
        self, page, rules: list[dict[str, Any]] | None = None
    ) -> dict[str, Any]:
        """从页面提取数据。"""
        result: dict[str, Any] = {}

        if rules:
            for rule in rules:
                name = rule.get("name", "data")
                rule_type = rule.get("type", "table")
                selector = rule.get("selector", "table")

                if rule_type == "table":
                    result[name] = await self._extract_table(page, selector)
                elif rule_type == "text":
                    elem = page.locator(selector)
                    result[name] = await elem.text_content() if await elem.count() > 0 else ""
                elif rule_type == "list":
                    result[name] = await self._extract_list(page, selector)
        else:
            # 自动提取所有表格
            tables = await self._extract_all_tables(page)
            if tables:
                result["tables"] = tables
            else:
                result["page_text"] = await page.locator("body").inner_text()

        return result

    async def _extract_table(self, page, selector: str = "table") -> dict[str, Any]:
        """提取单个表格数据。"""
        try:
            table = page.locator(selector).first
            if await table.count() == 0:
                return {"columns": [], "rows": []}

            # 提取表头
            headers = await table.locator("thead th, thead td").all_text_contents()
            if not headers:
                headers = await table.locator("tr:first-child th, tr:first-child td").all_text_contents()

            # 提取数据行
            rows_data = []
            rows = await table.locator("tbody tr").all()
            if not rows:
                rows = (await table.locator("tr").all())[1:]  # 跳过表头行

            for row in rows:
                cells = await row.locator("td").all_text_contents()
                if cells:
                    rows_data.append(cells)

            return {
                "columns": [h.strip() for h in headers],
                "rows": rows_data,
                "row_count": len(rows_data),
            }
        except Exception as e:
            logger.warning("table_extraction_failed", error=str(e))
            return {"columns": [], "rows": [], "error": str(e)}

    async def _extract_all_tables(self, page) -> list[dict[str, Any]]:
        """提取页面中所有表格。"""
        tables = []
        table_count = await page.locator("table").count()
        for i in range(min(table_count, 10)):  # 最多 10 个表格
            data = await self._extract_table(page, f"table >> nth={i}")
            if data.get("rows"):
                tables.append(data)
        return tables

    async def _extract_list(self, page, selector: str) -> list[str]:
        """提取列表数据。"""
        return await page.locator(selector).all_text_contents()

    async def _take_screenshot(self, page, name: str = "screenshot") -> dict[str, str]:
        """截取页面截图并返回 base64 编码。"""
        try:
            screenshot_bytes = await page.screenshot(full_page=False)
            b64 = base64.b64encode(screenshot_bytes).decode()
            return {"name": name, "base64": b64[:100] + "...(truncated)"}  # 日志中截断
        except Exception:
            return {"name": name, "error": "截图失败"}

    async def close(self) -> None:
        """关闭浏览器。"""
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
        self._browser = None
        self._playwright = None
        logger.info("browser_closed")


# 全局单例
browser_tool = BrowserTool()
