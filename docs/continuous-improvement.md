# MarsAgent 持续优化计划（Continuous Improvement）

本文描述 **如何每天自动自检、自动归因、自动推进修复**，让 MarsAgent 进入可持续迭代状态。

## 1. 运行节奏（Cadence）

### 每日（Nightly / Daily）

- 运行端到端自检：启动服务 -> 跑 Agent Matrix 套件（API + pytest + UI）-> 产出报告与截图
- 若失败：
  - 归类失败类型（启动/鉴权/实例/能力问答/图表序列化/aPaaS/前端渲染）
  - 自动在 `docs/self-check-status.md` 记录失败摘要与回归链接
  - 进入“修复循环”：尽量自动修复可明确定位的问题；否则输出可执行的排障清单

### 每周

- 回顾本周失败 TopN 与修复耗时
- 将高频失败收敛为：
  - 更强的兜底逻辑（partial success）
  - 更稳的自动化（减少 flaky）
  - 更明确的产品约束（提示用户补参）

### 每月

- 梳理能力缺口（用户真实对话日志 + 失败原因）
- 更新评测集与基准（accuracy / actionable / citation / latency）

## 2. 自动自检入口（Single Command）

推荐用脚本（便于自动任务调用）：

```bash
cd /Users/mars/Vibe Coding/Cursor/MarsAgent
./scripts/run_self_check_e2e.sh
# 或使用分档门禁总控
PROFILE=standard ./scripts/run_quality_loop.sh
```

可选环境变量：

- `PHASE1_GATE=1`：在自检中追加 Phase 1 门禁（默认开启）
- `PHASE1_SKIP_REGRESSION=0`：Phase 1 门禁是否跳过 regression-50（默认不跳过）
- `RUN_PHASE1_REGRESSION=1`：仅运行 `run_agent_matrix_suite.sh` 时是否追加 regression-50

产物：

- `reports/agent-matrix/`：bootstrap/api-suite/ui-suite + UI 截图目录
- `docs/self-check-status.md`：最新一次自检摘要（通过/失败、关键报告路径、失败项）
- `reports/quality/quality-*.json`：分档质量门禁报告
- `reports/quality/quality-latest.md`：最新质量摘要

## 3. 修复循环（Fix Loop）

当 nightly 自检失败时，按以下优先级处理：

1. P0 启动/不可用问题（端口、健康检查、依赖不可用）
2. P0 对话链路（能力问答缺参、charts 校验、实例模式失败）
3. P0 aPaaS 稳定性（断连、超时、分页、权限）
4. UI flaky（等待条件/选择器/路由守卫）
5. 体验增强（提示文案、导出、预览）

修复要求（强制）：

- 必须新增一个回归（API/pytest/UI 任一）
- 必须跑一遍 `scripts/run_agent_matrix_suite.sh` 或 `scripts/run_self_check_e2e.sh` 证明通过

## 4. 质量指标（Metrics）

建议至少追踪：

- `agent-matrix`：
  - API suite `ok`（pass/fail）
  - UI suite `ok`（pass/fail）与 flaky 次数
- 对话：
  - `CAPABILITIES_FAILED` / `INSTANCE_AGENT_FAILED` / 401 发生率
- aPaaS：
  - 登录成功率、菜单拉取成功率、分页断连率（partial_error 次数）
  - 月度清单场景成功率
