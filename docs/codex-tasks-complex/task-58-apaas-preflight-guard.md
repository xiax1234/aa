# Task-58: aPaaS 预检与权限守卫

## 目标

在 aPaaS 路由执行前增加轻量预检与权限守卫，确保目标应用、菜单与关键字段权限满足执行条件，避免误路由后再失败，并为路由评分提供强约束信号。

## 改动点

1. 新增预检层：在路由命中后、工具执行前验证应用可用性、菜单存在性、关键字段权限与必填项。
2. 预检失败时生成结构化拒绝原因（缺少权限、字段缺失、菜单不可用）并回写给路由器用于降级或重选。
3. 将预检结果纳入 route score：成功加权、失败降低并记录失败计数用于后续训练或回退策略。

## 涉及文件

- `marsagent/routers/apaas.py`
- `marsagent/agents/apaas/preflight.py`
- `marsagent/agents/apaas_agent.py`
- `marsagent/observability/events.py`
- `tests/test_apaas_preflight_guard.py`

## 验收标准

- 预检在执行前完成，不触发真实写操作。
- 预检失败输出统一的 error code 与原因字段，路由器能基于该结果回退或重试。
- 预检成功时 route score 提升并记录 audit 信息。

## 自测

```bash
cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent
.venv/bin/pytest -q tests/test_apaas_preflight_guard.py
```
