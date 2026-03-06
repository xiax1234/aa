# Task-52: 当前用户与 aPaaS 用户身份映射

## 目标

建立 `mars_user_id -> apaas_user_id` 映射，调用 aPaaS 时使用当前用户身份，不再用共享账号。

## 数据结构

`apaas_user_bindings`
- `id` (pk)
- `tenant_id`
- `system_id`
- `mars_user_id`
- `apaas_user_id`
- `apaas_user_name` (nullable)
- `bind_source` (`manual` / `sso_sync` / `first_login`)
- `is_active`
- `created_at`
- `updated_at`

唯一索引：`(tenant_id, system_id, mars_user_id)`

## API

- `GET /api/v1/apaas/bindings/me?system_id=...`
- `POST /api/v1/apaas/bindings/sync`（批量同步）
- `POST /api/v1/apaas/bindings/manual`（管理员手工绑定）

## 执行逻辑

- agent 执行前必须解析当前用户 ID
- 若绑定缺失：返回可读提示 + 引导绑定
- 不允许默认回退到管理员身份

## 涉及文件

- `marsagent/routers/apaas.py`
- `marsagent/services/apaas_user_binding_service.py`（新增）
- `marsagent/models/apaas_models.py`
- `frontend/src/pages/admin/apaas-bindings.tsx`（新增）

## 验收

- 任意 aPaaS 查询均可在日志中看到 `mars_user_id/apaas_user_id`
- 未绑定用户不会执行实际查询
