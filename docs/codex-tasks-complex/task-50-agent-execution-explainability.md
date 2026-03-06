# Task-50: Agent 执行解释面板

## 背景

用户经常问“为什么没有调用 Google MCP / 为什么查了错误菜单”，当前执行解释不足。

## 目标

让每次回答可解释：
- 选择了哪些能力
- 为什么没有选择其他能力
- 执行失败卡在哪一步

## 改动点

1. 后端返回 `decision_trace`：
   - route_candidates
   - chosen_route
   - rejected_reasons
2. 前端执行步骤支持“展开查看决策依据”
3. 对能力未调用场景给出可读说明（如未绑定、置信度不足、前置检查失败）

## 涉及文件

- `marsagent/core/planner.py`
- `marsagent/core/orchestrator.py`
- `marsagent/models/task_models.py`
- `frontend/src/components/ExecutionStepsPanel.tsx`

## 验收标准

- 用户可在 UI 看到“是否尝试调用 Google MCP 及原因”
- 错误菜单命中可查看拒绝链路

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
.venv/bin/pytest -q tests/test_planner*.py tests/test_orchestrator*.py
npm run test --prefix frontend
```

