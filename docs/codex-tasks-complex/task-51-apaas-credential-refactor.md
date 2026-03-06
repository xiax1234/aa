# Task-51: aPaaS 系统凭证模型重构（去账号密码）

## 目标

把 aPaaS 接入从 `username/password` 模式升级为系统级凭证模式（client_id/client_secret 或等价密钥），并统一加密存储。

## 数据结构

### 新表（或扩展既有表）

`apaas_system_credentials`
- `id` (pk)
- `system_id` (unique)
- `auth_type` (`client_credentials` / `oauth2` / `custom`)
- `client_id` (nullable)
- `client_secret_encrypted` (nullable)
- `token_url` (nullable)
- `scope` (nullable)
- `created_at`
- `updated_at`
- `is_active`

## 后端改动

- `marsagent/routers/apaas.py`
  - 新增凭证保存/更新/测试接口
  - 禁止接收 `username/password` 字段
- `marsagent/services/apaas_auth_service.py`（新增）
  - 统一换 token
  - token 缓存与过期刷新
- `marsagent/config/security.py`
  - 复用已有加密能力存储 secret

## 前端改动

- `frontend/src/components/ApaasSystemConfig.tsx`
  - 移除账号密码输入项
  - 增加系统凭证配置区域

## 验收

- UI 不再出现账号密码字段
- API 提交账号密码返回 400（含迁移提示）
- 凭证测试通过后才允许启用系统
