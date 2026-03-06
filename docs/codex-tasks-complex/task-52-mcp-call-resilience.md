# Task-52: MCP 调用熔断与重试策略

## 目标

降低 MCP 端偶发错误对主流程的影响，保障快速失败与可恢复。

## 改动点

1. 为 MCP 调用增加按服务的熔断器（错误率/连续失败阈值）。
2. 增加指数退避 + 抖动的重试策略（仅对可重试错误）。
3. 将熔断状态与重试次数写入 telemetry，便于前端显示。

## 涉及文件

- `marsagent/tools/mcp_client.py`
- `marsagent/services/mcp_service.py`
- `marsagent/utils/telemetry.py`
- `tests/test_mcp_client.py`

## 验收标准

- 触发阈值后 MCP 服务进入熔断，短时间内不再尝试调用。
- 可重试错误自动重试，最终失败时返回清晰的错误码。
- telemetry 中可看到熔断与重试指标。

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
.venv/bin/pytest -q tests/test_mcp_client.py
```
