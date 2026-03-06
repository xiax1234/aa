# Task-69: Planner 路由评分与工具预算

## 目标

通过路由评分与工具预算控制，减少无效调用并提升命中率。

## 改动点

1. 为 Planner 增加 route scoring（结合上下文 + 实例绑定）。
2. 引入 tool_budget（每类工具可调用次数）。
3. 低分路由提供替代策略与原因。

## 涉及文件

- `marsagent/core/planner.py`
- `marsagent/core/orchestrator.py`
- `marsagent/models/task_models.py`
- `tests/test_planner_routing.py`

## 验收标准

- 路由输出包含评分与预算消耗。
- 超预算时自动切换到低成本路线。

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
.venv/bin/pytest -q tests/test_planner_routing.py
```
