# Task 25: Agent 执行结果结构化日志增强

> 优先级: P2 | 类型: 可观测性 | 预计改动: 1 个文件

## 目标

`BaseAgent.execute()` 的成功/失败日志中增加 `result.metadata` 的关键业务字段，排查问题时不用翻大量日志。

## 改动清单

### 修改 `marsagent/agents/base.py` — `execute` 方法

找到 `execute` 方法中记录执行结果的日志点。

**成功日志**（当前大概是）：
```python
logger.info("agent_execution_completed", agent=self.name, success=True, elapsed=elapsed)
```

改为：
```python
# 从 metadata 中提取关键业务字段
meta = result.metadata or {}
log_extra = {}
for key in ("datasource_id", "sql", "menu_name", "row_count", "code", "error_code", "retries"):
    val = meta.get(key)
    if val is not None:
        if key == "sql":
            log_extra[key] = str(val)[:120]
        elif key == "code":
            log_extra["code_length"] = len(str(val))
        else:
            log_extra[key] = val

# 从 result.data 中提取行数（如果 metadata 中没有）
if "row_count" not in log_extra and isinstance(result.data, dict):
    rows = result.data.get("rows")
    if isinstance(rows, list):
        log_extra["row_count"] = len(rows)

logger.info(
    "agent_execution_completed",
    agent=self.name,
    success=result.success,
    elapsed=round(elapsed, 2),
    summary_length=len(result.summary or ""),
    has_charts=bool(result.charts),
    **log_extra,
)
```

**失败日志**同理：
```python
logger.warning(
    "agent_execution_failed",
    agent=self.name,
    success=False,
    elapsed=round(elapsed, 2),
    error=str(result.error)[:300] if result.error else "",
    **log_extra,
)
```

## 验证方式

```bash
python3 -c "import marsagent.main"
python -m pytest tests/ -x -q
```

## 注意事项

- SQL 截断到 120 字符，code 只记长度，避免日志过大
- 不改变 `AgentResult` 模型
- 只增加日志字段，不影响任何业务逻辑
