# 回归用例库与看板

## 概述

回归用例库提供约 50 条典型场景，覆盖多智能体路由、aPaaS/DB/RAG/能力发现/澄清等关键能力，可自动化执行并统计通过率、JSON 合规率、路由命中率等指标。看板用于发布前验收与迭代质量跟踪，并与 [发布门禁](release-gate.md) 衔接。

## 回归用例库

- **位置**：`tests/regression_cases_50.json`
- **规模**：50 条，按场景分为：
  - capability：能力询问（不派发执行）
  - clarification：缺字段澄清（预期 MISSING_REQUIRED_FIELDS）
  - db / browser / mcp / apaas / rag / file / sandbox / report：对应 agent 路由
  - mixed：综合场景
- **结构**：每条含 `id`、`scene`、`input`，以及可选的 `expected_error_code`、`expected_agent`、`expected_no_dispatch` 等期望，供执行器判定通过与否。

## 执行方式

### 1. 独立 Runner（对真实后端）

需先启动后端（如 `uvicorn marsagent.main:app`），再执行：

```bash
./scripts/run_regression_50.sh
# 或指定 base-url / cases
./scripts/run_regression_50.sh --base-url http://127.0.0.1:8000
```

- 报告写入：`reports/regression/regression_50_<时间戳>.json`
- 同时生成看板：`reports/regression/regression-latest.md`（最近一次关键指标）

### 2. Pytest 回归契约（CI / 本地，无需后端）

校验对话接口响应结构与 agent_results 契约，使用 Mock 编排，不依赖真实 LLM/DB：

```bash
pytest tests/regression -m regression -v
```

- 与 `tests/smoke` 一样可在 CI 中作为门禁的一部分；全量 `pytest tests` 已包含本套件。

### 3. 历史趋势

生成最近 N 次回归的通过率趋势（用于看板「历史」）：

```bash
python scripts/analyze_regression_trend.py
```

- 输出：`reports/regression/regression-trend-latest.md`

## 看板与指标

- **最近一次**：`reports/regression/regression-latest.md`  
  - 通过率、路由命中率、JSON 合规率、工具契约合规率、错误分布等。
- **历史趋势**：`reports/regression/regression-trend-latest.md`  
  - 最近若干次通过率与平均通过率。

发布前可查看上述两个文档，或直接查看最新 `reports/regression/regression_50_*.json` 的 `summary` 段。

## 与发布门禁的关系

- **Smoke 套件**（`tests/smoke`）为回归的**子集**，覆盖最核心链路；CI 门禁以 Smoke 为必过项。
- **回归用例库**：完整 50 条可在本地或 full 质量档中执行，门禁可引用「回归通过率」或「用例库执行结果」作为发布前验收参考（见 [发布门禁说明](release-gate.md)）。
- **Phase1 门禁**（`scripts/run_phase1_gate.sh`）在未设置 `SKIP_REGRESSION=1` 时会调用 `run_regression_50.sh`，即把回归纳入质量自检。

## 相关文档

- [发布门禁](release-gate.md)
- [开发规范 - 测试与 Smoke](../development-guide.md#64-关键链路-smoke-与发布门禁)
