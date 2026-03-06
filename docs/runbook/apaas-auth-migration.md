# aPaaS 认证迁移与回滚 Runbook

## 灰度开关

环境变量：`MARS_APAAS_AUTH_MODE`

- `legacy`：仅旧账号密码路径
- `hybrid`：优先 SSO/OBO，失败时可回退旧路径
- `sso_only`：强制 SSO/OBO（缺绑定/缺凭证即拒绝）

## 迁移步骤

1. 执行迁移脚本：`python scripts/migrations/20260221_apaas_auth_refactor.py`
2. 为每个系统配置并测试凭证：
   - `PUT /api/v1/apaas-systems/{system_id}/credentials`
   - `POST /api/v1/apaas-systems/{system_id}/credentials/test`
3. 同步用户绑定：`POST /api/v1/apaas/bindings/sync`
4. 先切 `hybrid` 观察 24 小时：
   - `GET /api/v1/system/metrics`
   - `GET /api/v1/apaas/audit/summary`
5. 指标稳定后切 `sso_only`

## 回滚策略

1. 先把开关切回 `legacy`
2. 保留新结构与绑定数据，不删除 `client_secret_ref` 和 binding 记录
3. 复盘故障后在低峰重新切 `hybrid`

## 故障排查

- token 连续刷新失败：查看 `GET /api/v1/system/metrics` 的 `apaas` 与 `apaas_audit`
- 用户拒绝率飙升：检查 `GET /api/v1/apaas/audit?limit=200`
- 绑定缺失：`GET /api/v1/apaas/bindings/me?system_id=...`
