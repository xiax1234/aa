# Phase 4: aPaaS 接入从账号密码升级到 SSO 映射（Task 51 ~ 56）

> 目标：移除“写死账号密码”模式，升级为“系统级凭证 + 当前用户身份映射 + 权限透传”

## 总览

| 序号 | 任务文件 | 目标 | 优先级 | 预估 |
|------|----------|------|--------|------|
| 51 | `task-51-apaas-credential-refactor.md` | 系统级凭证模型改造，淘汰账号密码 | P0 | 1d |
| 52 | `task-52-user-identity-mapping.md` | Mars 用户与 aPaaS 用户映射 | P0 | 1-2d |
| 53 | `task-53-apaas-obo-token-and-permission.md` | OBO token + 权限透传执行 | P0 | 1d |
| 54 | `task-54-apaas-skill-execution-policy.md` | Skill 执行策略（读写分离+确认门） | P1 | 1d |
| 55 | `task-55-apaas-migration-and-rollback.md` | 迁移脚本、灰度、回滚策略 | P1 | 0.5-1d |
| 56 | `task-56-audit-and-observability.md` | 审计日志与可观测性补齐 | P1 | 1d |

## 执行顺序

1. `51 -> 52 -> 53`（先把身份和令牌体系跑通）
2. `54 -> 56`（补执行策略与监控）
3. `55`（上线前后都要执行，负责迁移和兜底）

## 统一验收门槛

- 不允许再使用 aPaaS 明文账号密码（UI/API 双禁用）
- 查询必须以“当前用户身份”执行（而非共享管理员身份）
- 写操作必须二次确认并落审计日志
