# Task 14: browser_agent 页面操作重试与截图诊断

> 优先级: P0 | 类型: Agent 闭环增强 | 预计改动: 2 个文件

## 目标

browser_agent 操作老系统时，页面加载慢或元素定位失败自动重试（最多 2 次），失败时自动截图保存供排查。

## 问题现状

`browser_agent._execute` 中 Playwright 操作失败后直接返回错误，没有重试。老系统页面经常加载慢、元素延迟渲染，一次失败不代表真的不行。且失败时没有截图，排查全靠猜。

## 改动清单

### 1. 修改 `marsagent/agents/browser_agent.py` — `_execute` 增加重试循环

**当前结构**（简化）：
```python
async def _execute(self, task: AgentTask) -> AgentResult:
    # ... 选系统、匹配 ...
    try:
        result = await browser_tool.scrape_with_login(...)
        # ... 处理结果 ...
        return AgentResult(success=True, ...)
    except Exception as e:
        return AgentResult(success=False, error=str(e))
```

**改为**：
```python
async def _execute(self, task: AgentTask) -> AgentResult:
    # ... 选系统、匹配 ...
    max_retries = 2
    last_error = ""
    for attempt in range(max_retries + 1):
        try:
            result = await browser_tool.scrape_with_login(...)
            # ... 处理结果 ...
            return AgentResult(success=True, ...)
        except Exception as e:
            last_error = str(e)
            logger.warning(
                "browser_agent_attempt_failed",
                attempt=attempt + 1,
                max_retries=max_retries,
                error=last_error[:200],
            )
            if attempt < max_retries:
                # 可重试的错误类型
                retryable = any(kw in last_error.lower() for kw in (
                    "timeout", "navigation", "net::", "target closed",
                    "element not found", "not visible", "detached",
                ))
                if not retryable:
                    break
                logger.info("browser_agent_retrying", attempt=attempt + 2)
                continue
    
    # 所有重试都失败，尝试截图
    screenshot_path = await self._capture_error_screenshot(browser_tool)
    metadata = {"retries": attempt + 1}
    if screenshot_path:
        metadata["error_screenshot"] = screenshot_path
    
    return AgentResult(
        success=False,
        error=f"浏览器操作失败（已重试 {attempt + 1} 次）: {last_error}",
        metadata=metadata,
    )
```

### 2. 在 `BrowserAgent` 类中新增截图方法

```python
async def _capture_error_screenshot(self, browser_tool_instance) -> str | None:
    """失败时尝试截图保存，返回截图路径或 None。"""
    import time
    try:
        timestamp = int(time.time())
        path = f"/tmp/browser_agent_error_{timestamp}.png"
        # 尝试获取当前页面截图
        page = getattr(browser_tool_instance, '_current_page', None)
        if page is None:
            # 尝试从 context 获取
            context = getattr(browser_tool_instance, '_context', None)
            if context and hasattr(context, 'pages') and context.pages:
                page = context.pages[-1]
        if page and not page.is_closed():
            await page.screenshot(path=path, full_page=False, timeout=5000)
            logger.info("browser_agent_error_screenshot_saved", path=path)
            return path
    except Exception as e:
        logger.warning("browser_agent_screenshot_failed", error=str(e)[:100])
    return None
```

### 3. 修改 `marsagent/tools/browser_tools.py` — 暴露当前 page 引用

在 `BrowserTool` 类中，确保 `scrape_with_login` 执行过程中把当前 page 保存到实例属性：

```python
self._current_page = page  # 在 page = await context.new_page() 之后
```

这样 `_capture_error_screenshot` 才能拿到 page 引用。如果 `browser_tools.py` 中已经有类似机制，直接使用即可。

## 验证方式

```bash
python3 -c "import marsagent.main"
python -m pytest tests/ -x -q
```

手动验证：
1. 配置一个响应慢的老系统 URL，观察日志中是否出现 `browser_agent_retrying`
2. 故意配置一个不存在的 URL，确认失败后 `/tmp/` 下有截图文件

## 注意事项

- 只对可重试的错误类型重试（timeout、navigation、element not found 等），认证失败等不重试
- 截图只在最终失败时执行，不在每次重试时截图
- 截图超时 5s，避免截图本身卡住
- 截图路径写入 `AgentResult.metadata["error_screenshot"]`，前端可选择展示
