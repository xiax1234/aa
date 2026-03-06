# Task-56: aPaaS 审计与可观测性

## 目标

让每次 aPaaS 调用可追踪、可审计、可告警。

## 审计日志

`apaas_call_audit`
- `trace_id`
- `tenant_id`
- `mars_user_id`
- `apaas_user_id`
- `system_id`
- `menu_name`
- `skill_id`
- `operation` (`query/create/update/delete`)
- `result` (`success/denied/failed`)
- `error_code` (nullable)
- `elapsed_ms`
- `created_at`

## 指标

- 成功率（按系统/skill/operation）
- P95 耗时
- 权限拒绝率
- 写操作确认通过率

## 告警

- 5 分钟失败率 > 阈值
- 权限拒绝异常激增
- token 刷新失败连续 N 次

## 涉及文件

- `marsagent/utils/telemetry.py`
- `marsagent/routers/system.py`
- `frontend/src/components/ApaasHealthPanel.tsx`（新增）

## 验收

- 可从 trace_id 定位完整调用链路
- 管理台可查看最近 24h 核心指标
