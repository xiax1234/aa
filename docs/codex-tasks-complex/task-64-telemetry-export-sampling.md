# Task-64: Telemetry 导出与采样

## 目标

保证高并发下仍可稳定采样，并支持外部系统采集。

## 改动点

1. 增加 telemetry export API（JSON/Prom 格式）。
2. 支持按错误优先级采样与限流。
3. 增加敏感字段脱敏规则（token/url）。

## 涉及文件

- `marsagent/utils/telemetry.py`
- `marsagent/routers/telemetry.py`
- `marsagent/utils/sanitizer.py`
- `tests/test_telemetry_export.py`

## 验收标准

- 导出接口可被 Prometheus 拉取。
- 采样规则可配置且默认不丢错。

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
.venv/bin/pytest -q tests/test_telemetry_export.py
```
