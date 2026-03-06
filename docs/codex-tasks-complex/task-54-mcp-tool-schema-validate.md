# Task-54: MCP 工具参数校验

## 目标

为 MCP 工具调用引入严格的 schema 校验与错误回传，降低参数错误导致的失败率与不可解释错误。

## 改动点

1. 建立工具参数 schema 注册与版本管理（含可选字段默认值）。
2. 在工具执行前进行参数校验与类型转换（失败时返回可读错误）。
3. 记录校验失败原因与工具调用上下文到 telemetry。
4. 前端/客户端能展示清晰的字段级错误提示。

## 涉及文件

- `marsagent/mcp/schema_registry.py`
- `marsagent/mcp/validator.py`
- `marsagent/mcp/runner.py`
- `marsagent/telemetry/mcp_events.py`
- `marsagent/frontend/components/ToolErrorPanel.tsx`
- `tests/test_mcp_tool_schema_validate.py`

## 验收标准

- 错误参数触发可读错误（包含字段名、期望类型、实际值）。
- 合法参数可通过校验且不影响执行性能（P95 增幅 < 5%）。
- telemetry 可查询到校验失败次数与常见字段。

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
.venv/bin/pytest -q tests/test_mcp_tool_schema_validate.py
```
