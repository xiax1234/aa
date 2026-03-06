# Task 81: 架构 — Orchestrator 业务逻辑抽离

## 方向
代码架构 / 职责分离

## 优先级
P0

## 预估
1d

## 目标
将 `orchestrator.py`（2018 行）中的业务降级策略、结果拼装、辅助判断函数抽离为独立模块，使编排器专注于 LangGraph 状态机流转。

## 背景
`marsagent/core/orchestrator.py` 作为核心编排器，混入了大量业务逻辑：
- `_detect_todo_navigate_to()` — aPaaS 待办路由（应属于 apaas 模块）
- `_build_apaas_todo_browser_fallback_plan()` — aPaaS 降级策略
- `_looks_like_fabricated_empty_plan_summary()` — 输出质量判定
- `_looks_like_direct_query_request()` — 意图快判
- `_collect_filtered_rows_from_previous_query_data()` — 数据提取
- `_build_primary_direct_response()` — 结果拼装

这些函数与 LangGraph 状态机无关，应按职责分离。

## 改动范围
- `marsagent/core/orchestrator.py` — 精简
- `marsagent/core/fallback_strategies.py`（新建）— 降级策略
- `marsagent/core/result_builder.py`（新建）— 结果拼装与质量判定
- `marsagent/core/intent_classifier.py`（新建）— 意图快判辅助函数

## 实现要点

### 1. fallback_strategies.py
```python
# 迁入：
# - _build_apaas_todo_browser_fallback_plan()
# - _detect_todo_navigate_to()
# - 未来其他 Agent 的降级策略
```

### 2. result_builder.py
```python
# 迁入：
# - _build_primary_direct_response()
# - _looks_like_fabricated_empty_plan_summary()
# - _normalize_tool_contract()
# - _collect_filtered_rows_from_previous_query_data()
```

### 3. intent_classifier.py
```python
# 迁入：
# - _looks_like_direct_query_request()
# - _should_run_llm_first_gate()
# - 未来意图预判规则
```

### 4. orchestrator.py 保持的职责
- LangGraph StateGraph 定义（节点、边、条件路由）
- `run_orchestrator()` 入口函数
- 状态流转逻辑（INTENT → PLAN → EXECUTE → MERGE → END）
- 重试/replan 控制

## 验收标准
- [ ] `orchestrator.py` 缩减至 < 800 行
- [ ] 新模块均有 docstring 和类型注解
- [ ] 各新模块有对应单元测试
- [ ] 所有现有测试通过
- [ ] `import marsagent.main` 无错误
