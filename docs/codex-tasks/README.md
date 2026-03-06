# Codex 当前任务池

> 生成时间: 2026-02-20
> 目标: 维持可执行任务 >= 20，优先 MCP、aPaaS 路由、上传稳定性、可观测性与前端体验。

| 序号 | 任务文件 | 方向 | 目标 | 优先级 | 预估 |
|------|----------|------|------|--------|------|
| 50 | `task-50-agent-execution-explainability.md` | 可解释性 | 执行决策链路可视化 | P1 | 1d |
| 53 | `task-53-mcp-health-dashboard.md` | MCP | 健康度面板与趋势 | P1 | 1d |
| 54 | `task-54-mcp-tool-schema-validate.md` | MCP | 工具参数校验 | P1 | 0.5d |
| 55 | `task-55-apaas-route-confidence.md` | aPaaS | 路由置信度与回退 | P0 | 1d |
| 56 | `task-56-apaas-menu-semantic-rank.md` | aPaaS | 菜单语义匹配 | P0 | 1d |
| 57 | `task-57-apaas-schema-cache-diff.md` | aPaaS | Schema 缓存与差异 | P1 | 0.5-1d |
| 58 | `task-58-apaas-preflight-guard.md` | aPaaS | 预检与权限守卫 | P1 | 0.5d |
| 59 | `task-59-upload-chunking-checksum.md` | 上传 | 分片与校验和 | P0 | 1d |
| 60 | `task-60-upload-error-taxonomy.md` | 上传 | 错误分类与提示 | P0 | 0.5d |
| 61 | `task-61-knowledge-upload-idempotency.md` | 上传 | 幂等去重 | P1 | 0.5d |
| 62 | `task-62-trace-propagation.md` | 可观测性 | trace_id 贯穿 | P0 | 0.5d |
| 63 | `task-63-execution-timeline-api.md` | 可观测性 | 执行时间线 API | P0 | 1d |
| 64 | `task-64-telemetry-export-sampling.md` | 可观测性 | 导出与采样 | P1 | 0.5-1d |
| 65 | `task-65-frontend-timeline-view.md` | 前端体验 | 时间线视图 | P0 | 1d |
| 66 | `task-66-frontend-service-health-badges.md` | 前端体验 | 健康徽标 | P1 | 0.5d |
| 67 | `task-67-frontend-upload-progress-retry.md` | 前端体验 | 上传进度与重试 | P0 | 0.5-1d |
| 68 | `task-68-frontend-error-explain-cards.md` | 前端体验 | 错误解释卡片 | P1 | 0.5d |
| 69 | `task-69-planner-route-scoring.md` | 智能体路由 | 路由评分与预算 | P0 | 1d |
| 70 | `task-70-multi-agent-verification.md` | 智能体质量 | 结果复核与纠错 | P1 | 1d |
| 71 | `task-71-mcp-retry-budget.md` | MCP | 自适应重试预算 | P0 | 0.5-1d |
| 72 | `task-72-observability-slo-guard.md` | 可观测性 | SLO 监控与降级 | P0 | 1d |
| 73 | `task-73-apaas-router-eval-harness.md` | aPaaS | 路由离线评测 | P0 | 1d |
| 74 | `task-74-apaas-route-explain-feedback.md` | aPaaS | 路由解释与反馈 | P1 | 0.5-1d |
| 75 | `task-75-upload-resumable-session.md` | 上传 | 续传会话与重试 | P0 | 1d |
| 76 | `task-76-frontend-trace-explorer.md` | 前端体验 | Trace Explorer | P1 | 1d |

---

### Phase 5: 工程改进 — 安全 · 架构 · 质量 · 性能（Task 77 ~ 93）

> 生成时间: 2026-02-21
> 目标: 系统性提升代码质量、安全性、可维护性与可观测性，分 P0/P1/P2/P3 四级推进。

#### P0 — 安全加固 & 架构治理（必须修复）

| 序号 | 任务文件 | 方向 | 目标 | 优先级 | 预估 |
|------|----------|------|------|--------|------|
| 77 | `task-77-security-secret-key-hardening.md` | 安全 | Secret Key 硬编码清除与启动校验 | P0 | 0.5d |
| 78 | `task-78-docker-secrets-hardening.md` | 安全 | Docker Compose 密码外置与健康检查 | P0 | 0.5d |
| 79 | `task-79-env-schema-validation.md` | 安全 | .env 配置 Schema 校验与启动诊断 | P0 | 0.5d |
| 80 | `task-80-apaas-agent-decomposition.md` | 架构 | apaas_agent.py 2370行拆分为子模块 | P0 | 1-2d |
| 81 | `task-81-orchestrator-responsibility-extraction.md` | 架构 | Orchestrator 2018行业务逻辑抽离 | P0 | 1d |

#### P1 — 工程基础设施 & 代码质量

| 序号 | 任务文件 | 方向 | 目标 | 优先级 | 预估 |
|------|----------|------|------|--------|------|
| 82 | `task-82-ci-cd-pipeline.md` | 工程 | CI/CD 流水线 + Pre-commit Hooks | P1 | 1d |
| 83 | `task-83-dependency-version-pinning.md` | 工程 | 依赖版本锁定与统一管理 | P1 | 0.5d |
| 84 | `task-84-global-exception-handler.md` | 质量 | 全局异常处理统一与 HTTP 错误映射 | P1 | 0.5d |
| 85 | `task-85-agent-unit-test-coverage.md` | 质量 | Agent 单元测试覆盖补充(覆盖率+20%) | P1 | 1-2d |
| 86 | `task-86-json-store-concurrency-safety.md` | 质量 | JSON 文件存储并发安全与文件锁 | P1 | 0.5-1d |

#### P2 — 集成与可观测性

| 序号 | 任务文件 | 方向 | 目标 | 优先级 | 预估 |
|------|----------|------|------|--------|------|
| 87 | `task-87-openapi-codegen-frontend-sync.md` | 工程 | OpenAPI 类型同步与前端 SDK 生成 | P2 | 1d |
| 88 | `task-88-observability-health-deep-check.md` | 可观测性 | 深度健康检查与 Prometheus metrics | P2 | 0.5-1d |
| 89 | `task-89-agent-message-protocol.md` | 架构 | Agent 间类型安全消息协议 | P2 | 1d |

#### P3 — 性能优化 & 长期治理

| 序号 | 任务文件 | 方向 | 目标 | 优先级 | 预估 |
|------|----------|------|------|--------|------|
| 90 | `task-90-llm-result-cache.md` | 性能 | LLM 调用结果缓存（降本提速） | P3 | 1d |
| 91 | `task-91-ruff-rules-expansion.md` | 质量 | Ruff 规则扩展(+B/S/SIM/RUF) | P3 | 0.5d |
| 92 | `task-92-db-connection-pool-monitoring.md` | 性能 | 数据库连接池监控与自适应调整 | P3 | 0.5-1d |
| 93 | `task-93-i18n-string-extraction.md` | 工程 | 中文硬编码字符串提取与 i18n 基础设施 | P3 | 1-2d |

Phase 5 执行顺序: **77 → 78 → 79 → 80 → 81 → 82 → 83 → 84 → 86 → 85 → 88 → 87 → 89 → 91 → 90 → 92 → 93**

Phase 5 预估总工时: **12-18d**

---

执行原则（全局）:
1. 每个任务单独一个 git commit
2. 每次改完先跑 `python3 -c "import marsagent.main"` 确认无导入错误
3. 再跑 `cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent && ./.venv/bin/python -m pytest tests/ -x -q`

---

### Phase 4: aPaaS SSO 身份映射改造（Task 51 ~ 56）

> 目标: 去掉账号密码接入方式，改为“系统级凭证 + 当前用户身份映射 + 权限透传 + 审计”

| 序号 | 任务文件 | 目标 | 优先级 | 预估 |
|------|----------|------|--------|------|
| 51 | `task-51-apaas-credential-refactor.md` | 系统级凭证模型重构，淘汰账号密码 | P0 | 1d |
| 52 | `task-52-user-identity-mapping.md` | Mars 用户与 aPaaS 用户映射 | P0 | 1-2d |
| 53 | `task-53-apaas-obo-token-and-permission.md` | OBO token + 权限透传执行 | P0 | 1d |
| 54 | `task-54-apaas-skill-execution-policy.md` | Skill 读写分离与确认门策略 | P1 | 1d |
| 55 | `task-55-apaas-migration-and-rollback.md` | 迁移、灰度和回滚机制 | P1 | 0.5-1d |
| 56 | `task-56-audit-and-observability.md` | 审计日志与可观测性 | P1 | 1d |

执行顺序: **51 → 52 → 53 → 54 → 56 → 55**

---

### 特殊决策任务

| 序号 | 任务文件 | 目标 | 优先级 | 预估 |
|------|----------|------|--------|------|
| 60 | `task-60-openclaw-retain-or-remove-plan.md` | OpenClaw 保留/清理二选一决策与执行方案 | P0 | 0.5d（决策）+ 1-2w（实施） |
