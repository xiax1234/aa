# Task-62: 统一 trace_id 贯穿多 Agent

## 目标

让一次请求在多智能体调用中可被端到端追踪。

## 改动点

1. 统一生成 trace_id 并注入到 AgentTask/上下文。
2. MCP/aPaaS/DB 工具调用复用同一 trace_id。
3. telemetry 输出完整链路（planner → agent → tool）。

## 涉及文件

- `marsagent/core/orchestrator.py`
- `marsagent/models/task_models.py`
- `marsagent/utils/telemetry.py`
- `tests/test_trace_propagation.py`

## 验收标准

- 任意一次请求可在日志中串联到所有工具调用。
- trace_id 可在前端执行步骤中展示。

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
.venv/bin/pytest -q tests/test_trace_propagation.py
```
