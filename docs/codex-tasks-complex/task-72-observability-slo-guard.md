# Task-72: 可观测性 SLO 监控与降级门控

## 目标

对关键工具与链路建立延迟/错误 SLO 监控，在异常时自动降级与提示。

## 改动点

1. 定义工具级 SLO（P95 延迟、错误率）并在执行周期内滚动计算。
2. 异常时触发降级策略（优先缓存/离线答案/降低并发）。
3. 暴露 SLO 状态给前端与告警通道（含原因与窗口）。

## 涉及文件

- `marsagent/core/telemetry.py`
- `marsagent/observability/slo_monitor.py`
- `marsagent/core/orchestrator.py`
- `tests/test_slo_guard.py`

## 验收标准

- SLO 触发时会写入降级原因与窗口。
- 关键工具异常时会走降级分支。
- 前端能读取到当前 SLO 状态。

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
.venv/bin/pytest -q tests/test_slo_guard.py
```
