# Task-51: MCP 能力缓存 TTL 与刷新策略

## 目标

降低 MCP 工具列表过期导致的路由误判，支持按服务刷新并记录命中率。

## 改动点

1. 为 `mcp_client` 能力缓存增加 TTL 与失效策略（按服务粒度）。
2. 发现工具失败时自动触发一次强制刷新（带退避）。
3. 记录缓存命中率与过期刷新次数到 telemetry。

## 涉及文件

- `marsagent/tools/mcp_client.py`
- `marsagent/agents/mcp_agent.py`
- `marsagent/utils/telemetry.py`
- `tests/test_mcp_client.py`

## 验收标准

- 超过 TTL 的服务会自动刷新工具列表。
- 触发刷新后可在 telemetry 中看到命中率/刷新次数。
- MCP 工具调用不因缓存过期而误报“无工具”。

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
.venv/bin/pytest -q tests/test_mcp_client.py tests/test_mcp_agent.py
```
