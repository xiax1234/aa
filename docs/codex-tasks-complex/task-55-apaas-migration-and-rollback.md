# Task-55: aPaaS 迁移与回滚方案

## 目标

平滑从旧账号密码模式迁移到 SSO 映射模式，支持灰度和快速回滚。

## 迁移步骤

1. schema migration：新增凭证表与绑定表
2. 数据迁移：将旧配置迁移为“待补凭证”状态
3. 灰度开关：
   - `MARS_APAAS_AUTH_MODE=legacy|hybrid|sso_only`
4. 分租户切换至 `hybrid`，验证后切 `sso_only`

## 回滚策略

- 保留 legacy 代码路径一个版本窗口
- 若故障：租户级开关回退 `legacy`
- 回滚时保留新表，不删除数据

## 文件

- `scripts/migrations/xxxx_apaas_auth_refactor.py`
- `marsagent/config/feature_flags.py`
- `docs/runbook/apaas-auth-migration.md`（新增）

## 验收

- 可按租户灰度切换
- 回滚不丢配置
