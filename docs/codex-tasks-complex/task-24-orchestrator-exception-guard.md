# Task 24: orchestrator_app.ainvoke 全局异常兜底

> 优先级: P1 | 类型: 可靠性 | 预计改动: 1 个文件

## 目标

`run_orchestrator` 中 `orchestrator_app.ainvoke(initial_state)` 如果抛出未预期异常，捕获后返回友好错误响应（含 trace_id），不让 500 直接到用户。

## 改动清单

### 修改 `marsagent/core/orchestrator.py` — `run_orchestrator`

找到 `orchestrator_app.ainvoke(initial_state)` 调用处：

```python
# 当前
final_state = await orchestrator_app.ainvoke(initial_state)
```

改为：

```python
import traceback as _tb

try:
    final_state = await orchestrator_app.ainvoke(initial_state)
except Exception as e:
    logger.error(
        "orchestrator_unhandled_exception",
        session_id=session_id,
        trace_id=trace_id,
        error=str(e)[:500],
        traceback=_tb.format_exc()[-1000:],
    )
    return {
        "success": False,
        "summary": "系统处理异常，请稍后重试。如持续出现，请联系管理员。",
        "data": None,
        "charts": [],
        "metadata": {
            "error": str(e)[:200],
            "trace_id": trace_id,
            "error_code": "ORCHESTRATOR_INTERNAL_ERROR",
        },
    }
```

注意：`trace_id` 变量在 `run_orchestrator` 函数开头已经生成（用于 telemetry），直接使用即可。如果当前没有 `trace_id`，用 `uuid.uuid4().hex[:12]` 生成一个。

## 验证方式

```bash
python3 -c "import marsagent.main"
python -m pytest tests/ -x -q
```

## 注意事项

- log level 用 error（这是真正的未预期异常）
- traceback 截断到 1000 字符，避免日志过长
- 返回格式与正常响应一致（有 success/summary/data/charts/metadata），前端不需要特殊处理
- `trace_id` 写入 metadata，用户反馈时可以用来定位日志
