# Task-53: MCP 健康度面板与趋势

## 目标

建立 MCP 可观测健康度面板，提供核心错误率、延迟、重试与可用性趋势。

## 改动点

1. 新增 MCP 健康度聚合指标（成功率、P95 延迟、重试率、超时率）。
2. 提供按工具、按来源的维度切分与时间窗口选择。
3. 结合 SLO 阈值输出健康等级（Green/Yellow/Red）与退化说明。
4. 输出可前端消费的 API / 数据模型。

## 涉及文件

- `marsagent/telemetry/mcp_metrics.py`
- `marsagent/observability/health_api.py`
- `marsagent/observability/slo.py`
- `marsagent/frontend/components/McpHealthDashboard.tsx`
- `tests/test_mcp_health_dashboard.py`

## 验收标准

- 面板可展示过去 24h/7d/30d 的趋势图与当前健康等级。
- 不同维度切分下，健康等级一致且可解释。
- 当超过阈值时输出明确告警原因（例如超时率>2%）。

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
.venv/bin/pytest -q tests/test_mcp_health_dashboard.py
```
