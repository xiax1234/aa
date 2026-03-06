"""浏览器操作智能体：自动登录老系统并抓取数据。"""

from __future__ import annotations

import json
import time
from urllib.parse import urlparse
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from marsagent.agents.base import BaseAgent
from marsagent.config.llm_config import get_llm
from marsagent.core.registry import agent_registry
from marsagent.models.agent_models import AgentCapability, AgentResult
from marsagent.models.task_models import AgentTask
from marsagent.tools.browser_tools import browser_tool
from marsagent.tools.chart_tools import auto_chart_from_data
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

# 老系统配置存储（内存缓存 + 持久化 datasource_config 双源）
_system_configs: dict[str, dict[str, Any]] = {}


def register_browser_system(config: dict[str, Any]) -> None:
    """注册老系统配置。"""
    _system_configs[config["id"]] = config
    logger.info("browser_system_registered", system_id=config["id"], name=config.get("name", ""))


def get_all_systems() -> dict[str, dict[str, Any]]:
    """获取所有已注册系统（合并内存缓存和持久化配置）。"""
    merged = dict(_system_configs)
    # 从持久化配置中加载
    try:
        from marsagent.config.datasource_config import datasource_config
        for sys_cfg in datasource_config.list_browser_systems():
            sid = sys_cfg.id
            if sid not in merged:
                merged[sid] = sys_cfg.model_dump()
    except Exception:
        pass
    return merged


SYSTEM_MATCH_PROMPT = """你是一个系统匹配助手。用户想操作某个系统，请从已配置的系统列表中选择最匹配的一个。

## 已配置的系统列表

{systems_list}

## 用户请求

{user_request}

## 输出

只返回匹配的系统 ID（纯文本，不加引号不加解释）。如果没有匹配的系统，返回 "none"。"""


@agent_registry.register
class BrowserAgent(BaseAgent):
    """浏览器操作智能体。

    能力：
    - 自动登录已配置的老系统（无需用户提供 URL 和密码）
    - 从页面中提取表格数据和文本
    - 自动翻页和数据聚合
    - 操作截图记录
    """

    name = "browser_agent"
    description = "浏览器操作智能体：自动操作浏览器登录老系统网页，抓取页面数据和表格"

    def get_capabilities(self) -> list[AgentCapability]:
        """动态生成能力，包含已配置的老系统信息。"""
        systems = get_all_systems()

        base_keywords = ["登录", "网页", "系统", "抓取", "老系统", "浏览器", "页面"]

        if not systems:
            return [
                AgentCapability(
                    name="网页数据抓取",
                    description="自动操作浏览器登录老系统并提取数据（当前未配置任何系统）",
                    input_types=["text"],
                    output_types=["table", "text", "screenshot"],
                    keywords=base_keywords,
                    priority=8,
                ),
            ]

        # 动态加入已配置系统的信息
        capabilities = []
        all_keywords = list(base_keywords)

        for sys_id, cfg in systems.items():
            name = cfg.get("name", sys_id)
            desc = cfg.get("description", "")
            sys_keywords = [name, sys_id]
            if desc:
                sys_keywords.extend([w for w in desc.replace("，", " ").replace("、", " ").split() if len(w) >= 2])

            all_keywords.extend(sys_keywords)

            capabilities.append(
                AgentCapability(
                    name=f"系统:{name}",
                    description=f"自动登录「{name}」系统并抓取数据。{desc}（系统ID: {sys_id}，已配置账号密码，可直接操作）",
                    input_types=["text"],
                    output_types=["table", "text", "screenshot"],
                    keywords=sys_keywords + ["登录", "系统", "抓取"],
                    priority=9,
                ),
            )

        # 汇总能力
        sys_names = "、".join([cfg.get("name", sid) for sid, cfg in systems.items()])
        capabilities.insert(0, AgentCapability(
            name="网页数据抓取",
            description=f"自动操作浏览器登录老系统并提取数据。已配置的系统：{sys_names}（账号密码已存储，无需用户提供）",
            input_types=["text"],
            output_types=["table", "text", "screenshot"],
            keywords=list(set(all_keywords)),
            priority=9,
        ))

        return capabilities

    async def _execute(self, task: AgentTask) -> AgentResult:
        """执行浏览器操作任务。"""
        instruction = task.instruction
        params = task.parameters
        apaas_system_id = params.get("apaas_system_id") or ""

        # 0. 实例配置：按 bound_browser 限制可操作系统（与 db_agent 的 bound_datasources 语义一致）
        instance_config = params.get("instance_config") or {}
        bound_browser = instance_config.get("bound_browser")
        if bound_browser is not None and len(bound_browser) == 0:
            return AgentResult(
                success=False,
                error="该智能体未绑定任何老系统，请在配置中至少选择一个老系统",
            )
        bound_browser = list(bound_browser or [])

        # 1. 获取所有已配置系统（若实例绑定了老系统，则仅允许这些系统）
        all_systems = get_all_systems()
        if bound_browser:
            all_systems = {sid: cfg for sid, cfg in all_systems.items() if sid in bound_browser}
            if not all_systems:
                return AgentResult(
                    success=False,
                    error="该智能体实例未绑定可用的老系统，或所选系统未就绪",
                )

        # 2. 尝试从参数中获取 system_id
        system_id = params.get("system_id", "")
        if bound_browser and system_id and system_id not in bound_browser:
            return AgentResult(
                success=False,
                error=f"该智能体实例未绑定老系统 {system_id}，仅可操作已绑定的老系统",
            )
        config = all_systems.get(system_id, {})

        # 3. 如果没有指定 system_id，自动匹配
        if not config and all_systems and not apaas_system_id:
            matched_id = await self._match_system(instruction)
            if matched_id and matched_id in all_systems:
                system_id = matched_id
                config = all_systems[matched_id]
                logger.info("browser_system_auto_matched", matched=matched_id, instruction=instruction[:60])

        # 3. 如果还是没有配置，看看有没有直接传 URL
        login_url_param = params.get("login_url") or ""
        username_param = params.get("username") or ""
        password_param = params.get("password") or ""
        force_playwright = bool(params.get("force_playwright"))

        # 约定：只要匹配到已配置系统，就优先使用配置中的登录地址和账号密码。
        # Planner/LLM 可能会“猜”URL（例如搜索到另一个社区站点），这里直接纠偏。
        login_url_cfg = config.get("login_url", "") if config else ""
        username_cfg = config.get("username", "") if config else ""
        password_cfg = config.get("password", "") if config else ""

        login_url = login_url_cfg or login_url_param
        username = username_cfg or username_param
        password = password_cfg or password_param

        # 支持通过 aPaaS 系统配置桥接浏览器登录（用于 aPaaS API 不可用时的自动降级抓取）。
        if (not login_url or not username or not password) and apaas_system_id:
            try:
                from marsagent.config.datasource_config import datasource_config
                from marsagent.config.vault import vault

                apaas_cfg = datasource_config.get_apaas_system(str(apaas_system_id))
                if apaas_cfg:
                    if not system_id:
                        system_id = str(apaas_system_id)
                    login_url = login_url or apaas_cfg.url
                    username = username or apaas_cfg.username
                    if not password:
                        if apaas_cfg.password_ref:
                            password = vault.get_credential_or_default(apaas_cfg.password_ref, "")
                        else:
                            password = apaas_cfg.password
                    logger.info("browser_agent_apaas_bridge_applied", apaas_system_id=apaas_system_id)
            except Exception as e:
                logger.warning("browser_agent_apaas_bridge_failed", apaas_system_id=apaas_system_id, error=str(e))

        # aPaaS 场景统一规范登录入口，避免落到非目标站点主页导致“已成功但无业务数据”。
        login_url = self._normalize_login_url(login_url, apaas_system_id)

        if login_url_cfg and login_url_param and login_url_cfg != login_url_param:
            logger.warning(
                "browser_agent_login_url_overridden_by_config",
                system_id=system_id or "",
                login_url_param=login_url_param,
                login_url_config=login_url_cfg,
            )
        target_url = params.get("target_url") or config.get("target_url", "")
        login_steps = params.get("login_steps") or config.get("login_steps")
        extraction_rules = params.get("extraction_rules") or config.get("extraction_rules")

        # 5. 如果只有一个系统配置且没有匹配到，就用那个
        if not login_url and len(all_systems) == 1:
            only_config = list(all_systems.values())[0]
            system_id = only_config.get("id", "")
            login_url = only_config.get("login_url", "")
            username = only_config.get("username", "")
            password = only_config.get("password", "")
            logger.info("browser_using_only_system", system_id=system_id)

        if not login_url:
            # 给出友好提示，列出可用系统
            if all_systems:
                available = ", ".join([f"{cfg.get('name', sid)}(ID:{sid})" for sid, cfg in all_systems.items()])
                return AgentResult(
                    success=False,
                    error=f"无法确定要操作的系统。已配置的系统有：{available}。请在对话中说明要操作哪个系统。",
                )
            return AgentResult(
                success=False,
                error="没有配置任何老系统。请先在「老系统管理」页面添加系统的登录地址和账号密码。",
            )

        logger.info(
            "browser_agent_starting",
            system_id=system_id or "direct",
            login_url=login_url,
        )

        # 从指令中提取需要导航到的页面名称
        navigate_to = params.get("navigate_to", "")
        if not navigate_to and not target_url:
            # 用简单规则从指令中提取菜单名
            import re
            patterns = [
                r'(?:打开|进入|查看|访问|点击)\s*(.+?)\s*(?:页面|菜单|模块|功能)',
                r'(?:打开|进入|查看|访问)\s*(.+?)\s*$',
                r'(?:中的?|里的?)\s*(.+?)\s*(?:数据|信息|内容|页面)',
            ]
            for pat in patterns:
                m = re.search(pat, instruction)
                if m:
                    navigate_to = m.group(1).strip()
                    if len(navigate_to) > 20:
                        navigate_to = ""  # 太长的可能匹配错了
                    break

        logger.info("browser_agent_execute", system=system_id, navigate_to=navigate_to or "默认首页")

        # 策略：优先用 browser-use 智能浏览器（LLM 看截图操作），失败回退 Playwright DOM，并带重试。
        if apaas_system_id:
            force_playwright = True

        max_retries = 2
        result = None
        last_error = ""
        attempts = 0
        for attempt in range(max_retries + 1):
            attempts = attempt + 1
            smart_result = None
            try:
                if not force_playwright:
                    smart_result = await self._try_smart_browser(
                        instruction, login_url, username, password, navigate_to
                    )
                if smart_result and smart_result.get("success"):
                    result = {
                        "success": True,
                        "data": {
                            "extracted_data": smart_result.get("extracted_data"),
                            "page_text": smart_result.get("result", ""),
                            "title": "browser-use 智能提取",
                        },
                        "current_url": "",
                    }
                    break
                logger.info(
                    "browser_fallback_to_playwright",
                    reason=smart_result.get("error", "")[:100] if smart_result else "smart_browser_disabled",
                    attempt=attempts,
                )
                result = await browser_tool.login_and_extract(
                    login_url=login_url,
                    username=username,
                    password=password,
                    login_steps=login_steps,
                    extraction_rules=extraction_rules,
                    target_url=target_url,
                    navigate_to=navigate_to if navigate_to else None,
                )
                break
            except Exception as e:
                last_error = str(e)
                logger.warning(
                    "browser_agent_attempt_failed",
                    attempt=attempts,
                    max_retries=max_retries,
                    error=last_error[:200],
                )
                if attempt < max_retries and self._is_retryable_browser_error(last_error):
                    logger.info("browser_agent_retrying", next_attempt=attempt + 2)
                    continue
                break

        if not isinstance(result, dict):
            screenshot_path = await self._capture_error_screenshot()
            metadata = {"retries": attempts}
            if screenshot_path:
                metadata["error_screenshot"] = screenshot_path
            return AgentResult(
                success=False,
                error=f"浏览器操作失败（已重试 {attempts} 次）: {last_error or '未知错误'}",
                metadata=metadata,
            )

        # 处理提取的数据
        data = result.get("data", {})
        current_url = str(result.get("current_url", "") or "")
        page_text_lc = str(data.get("page_text") or "").lower()
        has_business_data = self._has_business_data(data)
        target_reached = self._is_target_menu_reached(data, navigate_to)

        if (
            "doesn't work properly without javascript enabled" in page_text_lc
            and not has_business_data
            and not target_reached
        ):
            return AgentResult(
                success=False,
                error="目标页面前端脚本未正常运行（JavaScript 未启用或资源加载失败），当前无法抓取有效业务数据。",
                error_code="BROWSER_JS_RUNTIME_UNAVAILABLE",
                retryable=False,
                metadata={"system_id": system_id, "current_url": current_url, "navigate_to": navigate_to},
            )

        # 命中登录页视为失败：避免“抓到了登录页文本”被当成业务查询成功。
        if navigate_to and self._looks_like_login_page(data, current_url) and not has_business_data:
            return AgentResult(
                success=False,
                error="浏览器未完成登录，当前仍停留在登录页，无法抓取业务数据。",
                error_code="BROWSER_NOT_AUTHENTICATED",
                retryable=False,
                metadata={"system_id": system_id, "current_url": current_url, "navigate_to": navigate_to},
            )

        # 未到目标菜单且无业务数据也视为失败，提示后续重试或调整导航词。
        if navigate_to and (not target_reached) and not has_business_data:
            return AgentResult(
                success=False,
                error=f"浏览器未进入目标菜单「{navigate_to}」，请确认菜单名称或权限后重试。",
                error_code="BROWSER_TARGET_NOT_REACHED",
                retryable=True,
                metadata={"system_id": system_id, "current_url": current_url, "navigate_to": navigate_to},
            )

        # 已进入目标菜单但无数据时，返回确定性空结果，避免 LLM 过度发挥。
        if navigate_to and target_reached and not has_business_data:
            return AgentResult(
                success=True,
                data=data,
                summary=f"已进入「{navigate_to}」页面，但当前未检索到可用业务记录（0 条或页面无可解析表格）。",
                charts=[],
                metadata={
                    "system_id": system_id,
                    "system_name": config.get("name", system_id),
                    "current_url": current_url,
                    "empty_result": True,
                },
            )

        charts = []
        summary_parts = []

        # 优先处理 API 拦截到的结构化数据
        if data.get("table_data"):
            td = data["table_data"]
            total = td.get("total", 0)
            rows = td.get("rows", [])
            summary_parts.append(f"通过 API 拦截获取到 {total} 条业务数据（当前页 {len(rows)} 条）")

            # 把 API 数据转为可读格式给 LLM
            if rows:
                # 提取字段值（跳过复杂嵌套对象，取简单值）
                readable_rows = []
                for row in rows[:5]:  # 取前5条作为样本
                    readable = {}
                    for k, v in row.items():
                        if isinstance(v, (str, int, float)) and v:
                            readable[k] = v
                        elif isinstance(v, dict) and v.get("label"):
                            readable[k] = v["label"]
                    readable_rows.append(readable)

                data["sample_rows"] = readable_rows
                data["total_count"] = total
                summary_parts.append(f"数据样本（前{len(readable_rows)}条）已提取")

        # DOM 提取的表格
        if data.get("tables"):
            for i, table in enumerate(data["tables"]):
                if table.get("columns") and table.get("rows"):
                    columns = table["columns"]
                    dict_rows = [dict(zip(columns, row)) if isinstance(row, list) else row for row in table["rows"]]
                    table_charts = auto_chart_from_data(f"表格 {i + 1}", columns, dict_rows)
                    charts.extend(table_charts)
                    summary_parts.append(f"DOM 表格 {i + 1}: {len(table['rows'])} 行 x {len(columns)} 列")

        # 页面菜单
        if data.get("menus"):
            summary_parts.append(f"页面菜单: {len(data['menus'])} 项")

        # 页面标题
        if data.get("title"):
            summary_parts.insert(0, f"页面: {data['title']}")

        summary = await self._generate_summary(instruction, data, summary_parts)

        return AgentResult(
            success=True,
            data=data,
            summary=summary,
            charts=charts,
            metadata={
                "system_id": system_id,
                "system_name": config.get("name", system_id),
                "current_url": current_url,
                "retries": attempts,
            },
        )

    @staticmethod
    def _is_retryable_browser_error(error: str) -> bool:
        low = (error or "").lower()
        retryable_keywords = (
            "timeout",
            "navigation",
            "net::",
            "target closed",
            "element not found",
            "not visible",
            "detached",
            "browser operation failed",
        )
        return any(k in low for k in retryable_keywords)

    async def _capture_error_screenshot(self) -> str | None:
        timestamp = int(time.time())
        path = f"/tmp/browser_agent_error_{timestamp}.png"
        saved = await browser_tool.capture_current_page_screenshot(path)
        if saved:
            logger.info("browser_agent_error_screenshot_saved", path=saved)
        return saved

    @staticmethod
    def _normalize_login_url(login_url: str, apaas_system_id: str) -> str:
        url = (login_url or "").strip()
        if not url:
            return url
        if not apaas_system_id:
            return url
        try:
            p = urlparse(url)
            host = (p.netloc or "").lower()
            path = (p.path or "").rstrip("/")
            if path.endswith("/app"):
                return f"{p.scheme}://{p.netloc}/app/account/login"
            if "definesys.cn" in host and path == "":
                return f"{p.scheme}://{p.netloc}/app/account/login"
        except Exception:
            return url
        return url

    @staticmethod
    def _has_business_data(data: dict[str, Any]) -> bool:
        td = data.get("table_data") or {}
        if isinstance(td, dict) and td.get("rows"):
            return True
        tables = data.get("tables") or []
        if isinstance(tables, list):
            for t in tables:
                if BrowserAgent._is_placeholder_table(t):
                    continue
                rows = (t or {}).get("rows") if isinstance(t, dict) else None
                if rows:
                    return True
        return False

    @staticmethod
    def _is_placeholder_table(table: Any) -> bool:
        if not isinstance(table, dict):
            return True
        columns = table.get("columns") or []
        rows = table.get("rows") or []
        if len(columns) != 1:
            return False
        col = str(columns[0]).strip()
        if col not in {"1", "#"}:
            return False
        if not isinstance(rows, list) or not rows:
            return False
        # 典型分页占位：[[1],[2]]、[['1'],['2']]
        normalized: list[str] = []
        for r in rows[:10]:
            if isinstance(r, list) and r:
                normalized.append(str(r[0]).strip())
            elif isinstance(r, dict):
                vals = list(r.values())
                normalized.append(str(vals[0]).strip() if vals else "")
            else:
                normalized.append(str(r).strip())
        return all(v.isdigit() for v in normalized if v)

    @staticmethod
    def _looks_like_login_page(data: dict[str, Any], current_url: str) -> bool:
        title = str(data.get("title") or "")
        page_text = str(data.get("page_text") or "")
        probe = f"{title}\n{page_text}\n{current_url}".lower()
        login_markers = ("登录", "验证码", "手机号登录", "password", "sign in", "/login")
        return any(m.lower() in probe for m in login_markers)

    @staticmethod
    def _is_target_menu_reached(data: dict[str, Any], navigate_to: str) -> bool:
        target = (navigate_to or "").strip()
        if not target:
            return True
        page_text = str(data.get("page_text") or "")
        if target in page_text:
            return True
        menus = data.get("menus") or []
        if isinstance(menus, list):
            for m in menus:
                text = str((m or {}).get("text") or "")
                if target and target in text:
                    return True
        return False

    async def _try_smart_browser(
        self, instruction: str, login_url: str, username: str, password: str, navigate_to: str
    ) -> dict | None:
        """尝试用 browser-use 智能浏览器执行任务。"""
        try:
            from marsagent.tools.smart_browser import run_browser_task

            # 构造任务描述
            task = instruction
            if navigate_to:
                task = f"登录后，在左侧菜单中找到并点击'{navigate_to}'，然后提取页面中的所有数据表格内容"

            result = await run_browser_task(
                task=task,
                login_url=login_url,
                username=username,
                password=password,
                max_steps=12,
                use_vision=True,
            )
            return result

        except ImportError:
            logger.warning("browser_use_not_available")
            return None
        except Exception as e:
            logger.warning("smart_browser_failed", error=str(e))
            return {"success": False, "error": str(e)}

    async def _match_system(self, instruction: str) -> str | None:
        """用 LLM 从已配置系统中匹配最合适的一个。"""
        all_systems = get_all_systems()
        if not all_systems:
            return None

        systems_list = []
        for sid, cfg in all_systems.items():
            name = cfg.get("name", sid)
            desc = cfg.get("description", "")
            url = cfg.get("login_url", "")
            systems_list.append(f"- ID: {sid} | 名称: {name} | URL: {url} | 描述: {desc}")

        prompt = SYSTEM_MATCH_PROMPT.format(
            systems_list="\n".join(systems_list),
            user_request=instruction,
        )

        try:
            llm = get_llm(temperature=0.0)
            response = await llm.ainvoke([HumanMessage(content=prompt)])
            matched = response.content.strip().strip('"').strip("'")
            if matched and matched != "none" and matched in all_systems:
                return matched
        except Exception as e:
            logger.warning("browser_system_match_failed", error=str(e))

        return None

    async def _generate_summary(self, instruction: str, data: dict, summary_parts: list[str]) -> str:
        """使用 LLM 生成数据摘要。"""
        extra = "\n".join(summary_parts) if summary_parts else "无结构化数据"

        # 构建数据预览（优先用 sample_rows，其次用 page_text）
        preview_parts = []
        if data.get("sample_rows"):
            preview_parts.append(f"数据样本（共 {data.get('total_count', '?')} 条）:")
            preview_parts.append(json.dumps(data["sample_rows"], ensure_ascii=False, default=str)[:2000])
        if data.get("menus"):
            menu_texts = [m.get("text", "") for m in data["menus"][:15]]
            preview_parts.append(f"菜单: {', '.join(menu_texts)}")
        if data.get("page_text") and not data.get("sample_rows"):
            preview_parts.append(f"页面文本: {data['page_text'][:1500]}")

        data_preview = "\n".join(preview_parts) if preview_parts else json.dumps(data, ensure_ascii=False, default=str)[:2000]

        llm = get_llm()
        prompt = f"""请根据从网页系统中提取的数据，生成简洁的中文总结。

用户请求: {instruction}
数据概况: {extra}
数据内容:
{data_preview}

重要：如果有数据样本，请直接分析数据内容（字段含义、数据特征、关键发现），不要说"无法获取"。"""

        response = await llm.ainvoke([HumanMessage(content=prompt)])
        return response.content

    async def health_check(self) -> bool:
        """健康检查：验证运行依赖可用（配置是否齐全不作为健康失败）。"""
        try:
            import playwright  # noqa: F401
            return True
        except Exception:
            return False
