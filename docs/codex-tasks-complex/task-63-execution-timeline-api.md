# Task-63: 执行时间线 API

## 目标

为前端提供结构化执行时间线，方便排障与复盘。

## 改动点

1. 统一记录执行步骤（开始/结束/耗时/状态/错误码）。
2. 提供 `/api/v1/execution-timeline/{trace_id}` 查询接口。
3. 支持分页与最近 24h 的索引缓存。

## 涉及文件

- `marsagent/utils/telemetry.py`
- `marsagent/routers/execution.py`
- `marsagent/models/execution_models.py`
- `frontend/src/lib/api.ts`

## 验收标准

- 前端可按 trace_id 拉取完整执行时间线。
- 时间线包含步骤耗时与错误信息。

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
.venv/bin/pytest -q tests/test_execution_timeline.py
```
