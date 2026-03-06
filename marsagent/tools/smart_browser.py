"""智能浏览器工具：基于 browser-use，LLM 驱动的视觉浏览器操作。

核心思路：LLM 看截图理解页面 → 决定点击/输入/滚动 → 循环直到完成任务。
类似 Anthropic Claude Computer Use 的方式。
"""

from __future__ import annotations

import json
from typing import Any

from marsagent.config.settings import settings
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)


async def run_browser_task(
    task: str,
    login_url: str = "",
    username: str = "",
    password: str = "",
    max_steps: int = 15,
    use_vision: bool = True,
) -> dict[str, Any]:
    """用 browser-use Agent 执行浏览器任务。

    LLM 会自动：看截图 → 理解页面 → 点击/输入/滚动 → 提取数据。

    Args:
        task: 自然语言任务描述（如"登录系统，导航到项目收入管理，提取表格数据"）
        login_url: 起始 URL
        username: 登录账号
        password: 登录密码
        max_steps: 最大操作步数
        use_vision: 是否使用视觉模式（截图理解）

    Returns:
        包含 result, steps, extracted_data 的字典
    """
    from browser_use import Agent, Browser, BrowserProfile
    from langchain_openai import ChatOpenAI

    # 构建完整任务指令
    full_task = task
    if login_url:
        full_task = f"请执行以下任务：\n"
        full_task += f"1. 打开 {login_url}\n"
        if username and password:
            full_task += f"2. 使用账号 {username} 密码 {password} 登录\n"
            full_task += f"3. {task}\n"
        else:
            full_task += f"2. {task}\n"
        full_task += "\n重要：提取到的数据请以 JSON 格式输出，包含所有可见的表格数据和关键信息。"

    # 创建 LLM（用千问多模态模型）
    llm = ChatOpenAI(
        model=settings.llm.model,
        api_key=settings.llm.api_key,
        base_url=settings.llm.base_url,
        temperature=0.1,
    )

    # 创建浏览器
    browser = Browser(
        config=BrowserProfile(
            headless=True,
            disable_security=True,
        )
    )

    # 创建 Agent
    steps_log = []

    async def on_step(step_info):
        steps_log.append(str(step_info)[:200])

    agent = Agent(
        task=full_task,
        llm=llm,
        browser=browser,
        use_vision=use_vision,
        max_actions_per_step=3,
        register_new_step_callback=on_step,
    )

    logger.info("smart_browser_started", task=task[:100], url=login_url)

    try:
        result = await agent.run(max_steps=max_steps)

        # 提取最终结果
        final_text = ""
        extracted_data = None

        if result:
            if hasattr(result, "final_result"):
                final_text = str(result.final_result())
            elif hasattr(result, "history"):
                # 从最后一步提取结果
                history = result.history
                if history:
                    last = history[-1]
                    if hasattr(last, "result"):
                        final_text = str(last.result)

            # 尝试从文本中解析 JSON 数据
            if final_text:
                try:
                    # 查找 JSON 块
                    import re
                    json_match = re.search(r'\{[\s\S]*\}|\[[\s\S]*\]', final_text)
                    if json_match:
                        extracted_data = json.loads(json_match.group())
                except (json.JSONDecodeError, AttributeError):
                    pass

        logger.info("smart_browser_completed", steps=len(steps_log), has_data=extracted_data is not None)

        return {
            "success": True,
            "result": final_text,
            "extracted_data": extracted_data,
            "steps_count": len(steps_log),
            "steps_log": steps_log[:10],
        }

    except Exception as e:
        logger.error("smart_browser_error", error=str(e))
        return {
            "success": False,
            "error": str(e),
            "steps_count": len(steps_log),
            "steps_log": steps_log[:10],
        }

    finally:
        try:
            await browser.close()
        except Exception:
            pass
