# Task-71: MCP 自适应重试预算与熔断协同

## 目标

在高波动网络下提升 MCP 调用成功率，同时避免重试风暴与延迟放大。

## 改动点

1. 为每次 MCP 调用引入重试预算（总耗时/次数上限），基于错误类别动态调整。
2. 与熔断器协同：半开状态限制并发与重试频率，失败即快速降级。
3. 将重试策略与实际耗时写入 telemetry，支持后续优化。

## 涉及文件

- `marsagent/mcp/client.py`
- `marsagent/mcp/retry_policy.py`
- `marsagent/core/telemetry.py`
- `tests/test_mcp_retry_budget.py`

## 验收标准

- 重试预算在配置可见并可按工具覆盖。
- 熔断半开期间不会触发高频重试。
- telemetry 能看到每次重试的耗时与结果。

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
.venv/bin/pytest -q tests/test_mcp_retry_budget.py
```
