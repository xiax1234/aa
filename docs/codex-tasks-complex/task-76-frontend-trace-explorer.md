# Task-76: 前端 Trace Explorer 与异常高亮

## 目标

提供一站式 Trace Explorer，快速定位慢点与异常阶段。

## 改动点

1. 在前端新增 Trace Explorer 页面（时间线 + 阶段统计）。
2. 异常/超时阶段高亮，显示 SLO 触发原因。
3. 支持按工具/阶段过滤并链接到日志片段。

## 涉及文件

- `frontend/src/pages/TraceExplorer.tsx`
- `frontend/src/components/TraceTimeline.tsx`
- `frontend/src/api/telemetry.ts`
- `tests/test_trace_explorer_ui.py`

## 验收标准

- 可查看单次执行的完整时间线。
- 异常阶段有明确原因提示。
- 过滤条件不影响渲染性能。

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
.venv/bin/pytest -q tests/test_trace_explorer_ui.py
```
