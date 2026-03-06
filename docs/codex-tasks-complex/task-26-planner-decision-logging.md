# Task 26: Planner 决策链路日志

> 优先级: P2 | 类型: 可观测性 | 预计改动: 1 个文件

## 目标

在 `plan_task` 的每个决策分支增加结构化日志，记录走了哪条路径、匹配原因、confidence、耗时。

## 改动清单

### 修改 `marsagent/core/planner.py` — `plan_task`

在每个 return 点之前增加日志。

**1) followup_reuse 路径**：
```python
logger.info(
    "planner_route_selected",
    route="followup_reuse",
    signal=matched_signal,  # 命中的关键词
    elapsed=round(time.time() - t0, 3),
)
```

**2) rule_driven 路径**：
```python
logger.info(
    "planner_route_selected",
    route="rule_driven",
    matched_rule=rule_name,
    agent=selected_agent,
    elapsed=round(time.time() - t0, 3),
)
```

**3) queryframe 路径**（如果仍存在独立路由）：
```python
logger.info(
    "planner_route_selected",
    route="queryframe",
    source=qf.source,
    confidence=round(qf.confidence, 2),
    elapsed=round(time.time() - t0, 3),
)
```

**4) llm_selection 路径**：
```python
logger.info(
    "planner_route_selected",
    route="llm_selection",
    agent=selection.selected_agent,
    reason=selection.reason[:100],
    is_followup=getattr(selection, "is_followup", False),
    elapsed=round(time.time() - t0, 3),
)
```

**5) llm_full_plan 路径**：
```python
logger.info(
    "planner_route_selected",
    route="llm_full_plan",
    steps_count=len(plan.steps),
    elapsed=round(time.time() - t0, 3),
)
```

**6) 在函数入口记录起始时间**：
```python
import time
t0 = time.time()
```

## 验证方式

```bash
python3 -c "import marsagent.main"
python -m pytest tests/ -x -q
```

## 注意事项

- 所有日志用同一个 event name `planner_route_selected`，方便 grep 和统计
- `route` 字段是枚举值，方便后续 Task 27 做指标聚合
- reason 截断到 100 字符
