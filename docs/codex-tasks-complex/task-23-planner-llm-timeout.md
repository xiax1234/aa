# Task 23: Planner LLM 调用增加 timeout 和 fallback

> 优先级: P1 | 类型: 可靠性 | 预计改动: 1 个文件

## 目标

`plan_task` 中的 `llm.ainvoke` 增加 15 秒超时，超时后 fallback 到规则路由，避免 LLM 服务慢时整个请求卡死。

## 问题现状

`_select_agent_with_llm` 和 `plan_task` 中的 `llm.ainvoke(messages)` 没有超时控制。LLM 服务慢或挂了时，请求会卡住直到 HTTP 层超时（通常 60s+），用户体验极差。

## 改动清单

### 修改 `marsagent/core/planner.py`

**1) 在 `_select_agent_with_llm` 中包裹 timeout**

找到 `llm.ainvoke(messages)` 调用：

```python
# 当前
response = await llm.ainvoke(messages)
```

改为：

```python
import asyncio

try:
    response = await asyncio.wait_for(llm.ainvoke(messages), timeout=15.0)
except asyncio.TimeoutError:
    logger.warning("planner_llm_selection_timeout", timeout=15)
    return None  # 返回 None 表示 LLM 选择失败
```

**2) 在 `plan_task` 中处理 LLM 选择失败的 fallback**

当 `_select_agent_with_llm` 返回 None 时（超时或异常），fallback 到规则路由：

```python
selection = await _select_agent_with_llm(user_message, context, ...)
if selection is None:
    # LLM 超时或失败，fallback 到规则路由
    logger.info("planner_fallback_to_rules", reason="llm_timeout_or_error")
    rule_plan = _build_rule_driven_plan(user_message, ...)
    if rule_plan:
        return rule_plan
    qf_plan = _build_queryframe_plan(user_message, ...)
    if qf_plan:
        return qf_plan
    # 规则也没命中，返回友好错误
    return TaskPlan(
        intent="unknown",
        steps=[],
        error_message="智能体选择暂时不可用，请稍后重试",
        error_code="PLANNER_TIMEOUT",
    )
```

**3) 如果 `plan_task` 中还有其他 `llm.ainvoke` 调用（如 LLM full plan），同样包裹**

```python
try:
    response = await asyncio.wait_for(llm.ainvoke(messages), timeout=20.0)
except asyncio.TimeoutError:
    logger.warning("planner_llm_full_plan_timeout", timeout=20)
    return TaskPlan(
        intent="unknown",
        steps=[],
        error_message="任务规划超时，请简化问题后重试",
        error_code="PLANNER_TIMEOUT",
    )
```

## 验证方式

```bash
python3 -c "import marsagent.main"
python -m pytest tests/ -x -q
```

## 注意事项

- `_select_agent_with_llm` 超时 15s，full plan 超时 20s（full plan prompt 更长，给多一点时间）
- fallback 顺序：规则路由 → QueryFrame → 友好错误，不是直接报错
- `PLANNER_TIMEOUT` error_code 供前端识别并展示重试按钮
- 不改变 LLM 调用本身的参数（temperature、model 等）
