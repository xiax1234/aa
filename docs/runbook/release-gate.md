# 发布门禁说明

## 概述

发布门禁指：**合并或发布前必须通过的检查**。当前门禁包括：

- **Lint**：Ruff 检查与格式
- **Smoke**：关键链路 Smoke 套件（见下文）
- **Import-check**：应用可正常导入
- **Test**：全量单元/集成测试（含 MySQL 等 CI 服务）

任一环节失败则 CI 失败，不允许合并到受保护分支（如 `main`）。

## Smoke 套件（关键链路门禁）

- **位置**：`tests/smoke/`
- **覆盖路径**（至少 3～5 条）：
  1. **对话入口 → 规划 → 单 agent 执行 → 结果返回**：`POST /api/v1/chat` 返回 200 及合法响应结构
  2. **系统健康与能力发现**：`GET /api/v1/system/health`、`/api/v1/system/capabilities`
  3. **DB 查询能力**：`db_agent` 的 `allowed-bindings` 等能力路径
  4. **MCP 调用能力**：`mcp_agent` 的 `allowed-bindings` 等能力路径
  5. **aPaaS 菜单/执行能力**：`apaas_agent` 的 `allowed-bindings` 等能力路径

- **运行**：
  - CI：`.github/workflows/ci.yml` 中 `smoke` job，在 `lint` 之后执行；`import-check` 与 `test` 依赖 `smoke` 通过。
  - 本地：`pytest tests/smoke -m smoke -v`

## 如何添加新 Smoke 用例

1. 在 `tests/smoke/` 下创建或编辑 `test_*.py`。
2. 为用例函数或类加上 `@pytest.mark.smoke`。
3. 尽量不依赖真实 LLM/DB/MCP/aPaaS（使用 Mock），保证 CI 可稳定、快速通过。
4. 本地执行：`pytest tests/smoke -m smoke -v`，通过后再提交。

## 门禁规则（何时必须跑 Smoke/回归）

- 新增或变更**核心能力**（如新 agent 类型、新路由、对话/规划/执行链路改动）时，需通过：
  - Smoke 套件，或
  - 指定的回归用例（若已有回归任务）。
- 仅文档、注释、非核心配置变更时，仍建议跑一次 Smoke，以确认未误伤关键路径。

## 回归用例与门禁

- **回归用例库与看板**：见 [回归用例库与看板](regression-dashboard.md)。约 50 条回归用例覆盖多智能体路由、aPaaS/DB/RAG 等；可执行 `./scripts/run_regression_50.sh` 产出通过率与 JSON 合规率，看板为 `reports/regression/regression-latest.md` 与 `regression-trend-latest.md`。
- **关系**：核心 Smoke 可视为回归子集；发布前可选用例库执行结果或回归通过率作为门禁参考；Phase1 门禁（full 质量档）会执行回归 50 条（除非 `SKIP_REGRESSION=1`）。

## 相关文档

- [开发规范 - 测试规范（含 Smoke）](../development-guide.md#64-关键链路-smoke-与发布门禁)
- [回归用例库与看板](regression-dashboard.md)（正式回归用例库与看板 → task-009）
- [当前问题清单 §7](../当前问题清单.md)（关键链路无硬性验收 → 已通过 task-007 解决）
