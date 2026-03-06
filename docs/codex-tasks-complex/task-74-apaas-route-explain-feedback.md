# Task-74: aPaaS 路由解释包与反馈闭环

## 目标

提升路由可解释性并引入用户反馈闭环，持续提升命中率。

## 改动点

1. 在路由结果中输出解释包（关键特征、置信度、替代路径）。
2. 前端提供“路由正确/错误”轻量反馈入口并回传。
3. 反馈进入离线评测集与特征权重调参记录。

## 涉及文件

- `marsagent/core/planner.py`
- `marsagent/models/task_models.py`
- `marsagent/observability/feedback_store.py`
- `tests/test_apaas_route_explain.py`

## 验收标准

- 路由结果包含解释字段与替代建议。
- 反馈可落库并可被评测脚本读取。
- 不影响既有路由性能。

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
.venv/bin/pytest -q tests/test_apaas_route_explain.py
```
