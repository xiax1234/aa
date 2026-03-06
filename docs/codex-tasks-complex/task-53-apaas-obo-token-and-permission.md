# Task-53: OBO Token 与权限透传执行

## 目标

aPaaS 调用采用“系统凭证换 token + 代表当前用户执行（On-Behalf-Of）”，并在执行前做权限预检。

## API/执行层改动

- `marsagent/agents/apaas/api_client.py`
  - 所有请求注入 `X-User-Id` / `X-User-Login`（按 aPaaS 要求）
  - 请求头改为 OBO token
- `marsagent/agents/apaas/agent.py`
  - 增加 `preflight_permission_check`
  - 无权限时直接返回可读拒绝

## 权限模型

- 菜单权限：是否可见
- 动作权限：`query/create/update/delete`
- 数据权限：aPaaS 返回为准（不在 Mars 侧二次放权）

## 验收

- 两个不同用户同一问句返回数据范围不同（符合权限）
- 无菜单权限时不再误打开/误查询
