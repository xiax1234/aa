# Task-49: MCP 运行时可观测性

## 背景

缺少 MCP 服务级指标与历史追踪，问题复盘成本高。

## 目标

提供 MCP 的调用成功率、时延、错误分布、最后一次错误明细。

## 改动点

1. telemetry 增加 MCP 维度指标：
   - service_id, tool_name, success, elapsed_ms, error_code
2. 新增管理页“最近 24 小时”统计
3. 失败详情支持 trace id 跳转日志

## 涉及文件

- `marsagent/utils/telemetry.py`
- `marsagent/routers/system.py`
- `frontend/src/components/MCPManager.tsx`

## 验收标准

- 可以按服务查看成功率与错误类型
- 失败可通过 trace id 快速定位后端日志

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
.venv/bin/pytest -q tests/test_telemetry*.py tests/test_mcp*.py
```

