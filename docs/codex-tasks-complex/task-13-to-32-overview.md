# Phase 2 扩展任务清单（Task 13 ~ 32）

> 基于完整代码审查，覆盖：Agent 闭环增强、架构优化、可靠性、可观测性、安全加固、开发体验
> 执行顺序建议见底部

---

## 🔁 Agent 闭环增强

### Task 13: apaas_agent 查询失败自修复（API 参数/过滤器纠错）

**问题**: apaas_agent 调用 aPaaS API 时，如果过滤器字段名不匹配（如"开票日期"实际叫"预计开票日期"），直接返回空结果或报错，没有重试。
**改动**: 在 `_execute` 的查询循环中，当 `row_count=0` 且有日期/字段过滤器时，让 LLM 分析字段映射表，自动修正过滤器字段名重试（最多 1 次）。参考 Task 11 的 db_agent 自修复模式。
**文件**: `marsagent/agents/apaas/agent.py`, `marsagent/agents/apaas/api_client.py`
**预估**: 1-2h

### Task 14: browser_agent 增加页面操作重试与截图诊断

**问题**: browser_agent 操作老系统时，页面加载慢或元素定位失败直接报错，没有重试。且失败时没有截图，排查困难。
**改动**: 
1. `_execute` 中 Playwright 操作加 retry（最多 2 次，每次重新等待页面加载）
2. 失败时自动截图保存到 `/tmp/browser_agent_error_{timestamp}.png`，截图路径写入 `AgentResult.metadata`
**文件**: `marsagent/agents/browser_agent.py`, `marsagent/tools/browser_tools.py`
**预估**: 1-2h

### Task 15: sandbox_agent 注入上一轮数据 schema 提示

**问题**: sandbox_agent 生成代码时，`CODE_GEN_PROMPT` 的 `context_data` 是原始 JSON dump（可能几千字符），LLM 经常搞错字段名或数据类型。
**改动**: 在 `_generate_code` 中，从 `context["previous_query_rows"]` 提取 schema 信息（字段名、类型、样本值），生成结构化的 `## 数据 Schema` 块替代原始 JSON dump。
**文件**: `marsagent/agents/sandbox_agent.py`
**预估**: 1h

### Task 16: rag_agent 检索结果相关度反馈与追问

**问题**: rag_agent 检索到的文档相关度低于阈值时直接说"知识库中暂无相关信息"，没有给用户提供改进方向。
**改动**: 当所有检索结果 score < `MIN_RELEVANCE_SCORE` 时，返回最接近的 3 个文档标题 + 建议用户换关键词或上传相关文档。当 score 在 0.35~0.5 之间时，标注"以下内容仅供参考，相关度较低"。
**文件**: `marsagent/agents/rag_agent.py`
**预估**: 1h

---

## 🏗️ 架构优化

### Task 17: Planner 规则模式统一为 shortcut，删除 strict 路径中的 QueryFrame 优先逻辑

**问题**: `_planner_rule_mode()` 支持 strict/shortcut/llm_first 三种模式，但 strict 模式下 QueryFrame 优先于 LLM，导致正则匹配的低质量路由覆盖了 LLM 的高质量选择。实际生产已经用 shortcut 模式。
**改动**: 
1. 删除 `plan_task` 中 `if rule_mode == "strict"` 的 QueryFrame 分支
2. QueryFrame 降级为 LLM 选择的辅助信号（在 `_select_agent_with_llm` 的 context 中传入 QueryFrame 结果作为参考）
3. 环境变量 `MARS_PLANNER_RULE_MODE` 只保留 shortcut 和 llm_first
**文件**: `marsagent/core/planner.py`
**预估**: 1h

### Task 18: orchestrator merge_node 直出逻辑增强，减少不必要的 LLM 整合调用

**问题**: `merge_node` 中 `_build_primary_direct_response` 只处理了部分直出场景。当只有一个 primary step 且成功时，仍然可能走 LLM 整合（多一次 LLM 调用 + 1-2s 延迟），且 LLM 有时会"改写"原始数据导致信息丢失。
**改动**: 扩展 `_build_primary_direct_response` 的覆盖范围：
1. 单 step + 成功 → 直接返回 agent 的 summary，不走 LLM
2. 多 step 但只有一个 primary 成功 + supplement 全失败 → 直接返回 primary 的 summary
3. 只在多个 primary 都成功时才走 LLM 整合
**文件**: `marsagent/core/orchestrator.py`（merge_node 部分）
**预估**: 1h

### Task 19: LLM Gate 增加对话上下文感知，减少误判

**问题**: `_llm_first_gate_response` 只传了最近 4 条历史的截断文本（`_build_gate_history_excerpt` 每条 220 字符）。用户说"帮我分析一下"，gate 看不到上一轮有查询数据，误判为闲聊直接回复。
**改动**: 
1. 在 gate prompt 中注入 Task 09 的 `last_execution` 摘要
2. 增加规则：如果上一轮有成功的 agent 执行结果，且用户消息含"分析/统计/图表/汇总"等词，强制 `need_agent=true`
**文件**: `marsagent/core/llm_gate.py`, `marsagent/core/orchestrator.py`（gate 调用处）
**预估**: 1h

### Task 20: 抽取 orchestrator 中的 `_is_capability_question` + `run_orchestrator` 实例模式为独立模块

**问题**: `run_orchestrator` 函数已经 360+ 行，其中能力问答快捷路径（~80行）和实例模式快捷路径（~150行）与核心编排逻辑混在一起，可读性差。
**改动**: 
1. 新建 `marsagent/core/orchestrator_shortcuts.py`
2. 将 `_is_capability_question`、`_pick_agent_for_capability_question`、`_is_explicit_openclaw_dispatch` 和实例模式的完整处理逻辑移入
3. `run_orchestrator` 中调用 `handle_capability_shortcut()` 和 `handle_instance_shortcut()`，命中则直接返回
**文件**: `marsagent/core/orchestrator.py` → `marsagent/core/orchestrator_shortcuts.py`
**预估**: 1-2h

---

## 🛡️ 可靠性与错误处理

### Task 21: Agent 执行超时分级（快查询 vs 重分析）

**问题**: 所有 agent 统一 300s 超时（`AgentTask.timeout=300`），但 db_agent 简单查询 5s 就够了，sandbox_agent 复杂分析可能需要 60s+。超时太长导致用户等待体验差，太短导致复杂任务被误杀。
**改动**: 
1. 在 `execute_node` 构建 task 时，根据 agent_type 设置差异化超时：db_agent=60s, apaas_agent=90s, browser_agent=120s, sandbox_agent=90s, rag_agent=30s, 其他=60s
2. Planner 的 step parameters 中可覆盖超时（`"timeout": 120`）
**文件**: `marsagent/core/orchestrator.py`（execute_node）
**预估**: 30min

### Task 22: session_store 消息写入失败不应阻塞主流程

**问题**: `memory_manager.add_message` 在 `intent_node` 和 `merge_node` 中被 await 调用，如果 MySQL 连接异常，整个请求会失败。但消息持久化是"尽力而为"，不应阻塞用户获取结果。
**改动**: 
1. 在 `orchestrator.py` 中所有 `await memory_manager.add_message(...)` 调用处包裹 try/except，失败时 log warning 但不中断
2. 在 `merge_node` 的缓存写入（`memory_manager.shared.put`）同理
**文件**: `marsagent/core/orchestrator.py`
**预估**: 30min

### Task 23: Planner LLM 调用增加 timeout 和 fallback

**问题**: `plan_task` 中 `llm.ainvoke(messages)` 没有超时控制。如果 LLM 服务慢或挂了，整个请求会卡住直到 HTTP 层超时。
**改动**: 
1. `_select_agent_with_llm` 和 `plan_task` 中的 `llm.ainvoke` 包裹 `asyncio.wait_for(timeout=15)`
2. 超时后 fallback 到规则路由（`_build_rule_driven_plan` → `_build_queryframe_plan`），都不命中则返回友好错误
**文件**: `marsagent/core/planner.py`
**预估**: 1h

### Task 24: 全局异常兜底：orchestrator_app.ainvoke 的 unhandled exception 处理

**问题**: `run_orchestrator` 中 `orchestrator_app.ainvoke(initial_state)` 如果抛出未预期异常（如 LangGraph 内部错误），会直接 500 到用户。
**改动**: 在 `run_orchestrator` 的 `orchestrator_app.ainvoke` 调用处包裹 try/except，捕获所有异常后返回友好错误响应（含 trace_id 供排查）。
**文件**: `marsagent/core/orchestrator.py`
**预估**: 30min

---

## 📊 可观测性

### Task 25: Agent 执行结果结构化日志增强

**问题**: 当前 agent 执行日志只有 `agent_execution_completed(success=True, elapsed=1.2s)`，缺少关键业务信息（查了哪个数据源、返回多少行、用了什么 SQL）。排查问题时需要翻大量日志。
**改动**: 在 `BaseAgent.execute()` 的成功/失败日志中，增加 `result.metadata` 的关键字段输出（datasource_id, sql[:100], row_count, error_code）。
**文件**: `marsagent/agents/base.py`
**预估**: 30min

### Task 26: Planner 决策链路日志（选了谁、为什么、走了哪条路径）

**问题**: `plan_task` 的日志只有 `task_planning_completed(intent=..., steps_count=...)`，看不到决策过程：是规则命中的还是 LLM 选的？LLM 选择的 reason 是什么？QueryFrame 的 confidence 是多少？
**改动**: 在 `plan_task` 的每个分支（followup_reuse / rule_driven / queryframe / llm_selection / llm_full_plan）增加结构化日志，包含：路径名、匹配原因、confidence、耗时。
**文件**: `marsagent/core/planner.py`
**预估**: 30min

### Task 27: telemetry 增加 Planner 路径分布指标

**问题**: `_metrics` 中只有 agent 执行和 HTTP 请求的指标，没有 Planner 路径分布（多少走了规则、多少走了 LLM、多少走了 followup_reuse）。无法量化 Task 09-12 的优化效果。
**改动**: 
1. 在 `telemetry.py` 增加 `record_planner_route(route_name: str, elapsed: float)`
2. 在 `plan_task` 的每个返回点调用
3. `/api/v1/system/metrics` 中暴露 planner 路径分布
**文件**: `marsagent/utils/telemetry.py`, `marsagent/core/planner.py`, `marsagent/routers/system.py`
**预估**: 1h

---

## 🔒 安全加固

### Task 28: sandbox_agent 执行环境收紧（禁止 os/subprocess/importlib）

**问题**: sandbox_agent 的 `_execute_code` 用 `exec(code, {"__builtins__": __builtins__}, local_vars)` 执行代码，`__builtins__` 是完整的内置模块，用户可以 `import os; os.system("rm -rf /")` 或 `import subprocess`。
**改动**: 
1. 构建受限的 `__builtins__` 白名单（保留 print, len, range, enumerate, zip, map, filter, sorted, min, max, sum, abs, round, int, float, str, list, dict, set, tuple, bool, type, isinstance, hasattr, getattr 等安全函数）
2. 在 exec 前用 AST 检查 import 语句，只允许白名单模块（pandas, numpy, matplotlib, json, datetime, math, statistics, collections, re）
3. 禁止 `open()` 对 `/tmp` 以外路径的访问
**文件**: `marsagent/agents/sandbox_agent.py`
**预估**: 1-2h

### Task 29: db_agent SQL 注入防护增强

**问题**: `is_dangerous_sql` 只检查了 INSERT/UPDATE/DELETE/DROP 等关键词，但没有防护 `LOAD DATA INFILE`、`INTO OUTFILE`、`CALL`、`EXEC` 等。
**改动**: 扩展 `is_dangerous_sql` 的黑名单：增加 `LOAD DATA`, `INTO OUTFILE`, `INTO DUMPFILE`, `CALL`, `EXEC`, `EXECUTE`, `SET`, `GRANT`, `REVOKE`, `CREATE`, `ALTER`, `TRUNCATE`, `RENAME`。
**文件**: `marsagent/utils/helpers.py`（`is_dangerous_sql` 函数）
**预估**: 30min

---

## 🧪 测试与开发体验

### Task 30: 为 context_builder 和 agent 续问逻辑补单元测试

**问题**: Task 09-12 新增的 `context_builder.py`、db_agent 的 `_reflect_and_fix_sql`、apaas_agent 的 `_has_new_menu_signal` 没有测试覆盖。
**改动**: 新建 `tests/test_context_builder.py` 和 `tests/test_agent_followup.py`：
1. `test_context_builder.py`: 测试 `build_structured_history` 的各种输入（空历史、有 metadata、无 metadata、多轮对话）
2. `test_agent_followup.py`: 测试 db_agent 的 `_reflect_and_fix_sql`（mock LLM）、apaas_agent 的 `_has_new_menu_signal`
**文件**: `tests/test_context_builder.py`, `tests/test_agent_followup.py`
**预估**: 1-2h

### Task 31: Planner 集成测试（验证 4 条路径都能正确路由）

**问题**: 现有测试只覆盖了 planner_utils 的工具函数，没有端到端测试 `plan_task` 的 4 条路径（followup_reuse → rule_driven → llm_selection → llm_full_plan）。
**改动**: 新建 `tests/test_planner_routing.py`，mock LLM 和 agent_instance_store，验证：
1. 续问场景 → 走 followup_reuse 路径
2. 规则命中场景 → 走 rule_driven 路径
3. 规则未命中 → 走 llm_selection 路径
4. 无实例 → 返回 NO_PUBLISHED_INSTANCE
**文件**: `tests/test_planner_routing.py`
**预估**: 2h

### Task 32: 开发环境一键健康检查脚本

**问题**: 开发者 clone 项目后，需要手动检查 MySQL 连接、Redis 可选、ChromaDB 目录、LLM API key 等，容易遗漏。
**改动**: 新建 `scripts/health_check.py`，检查并报告：
1. MySQL 连接（localhost:3306, marsagent/marsagent2026）
2. Redis 连接（可选，报告降级模式）
3. LLM API 可用性（尝试一次简单调用）
4. ChromaDB 目录权限
5. 已注册 agent 数量
6. 已发布实例数量
7. 已配置数据源数量
输出彩色终端报告，全绿 = 可以开发。
**文件**: `scripts/health_check.py`
**预估**: 1h

---

## 执行顺序建议

```
第一批（P0，核心体验）:
  09 → 10 → 11 → 12    （已创建，Codex 在做）

第二批（P0，Agent 闭环）:
  13 → 14 → 15 → 16

第三批（P1，架构优化）:
  17 → 18 → 19 → 20

第四批（P1，可靠性）:
  21 → 22 → 23 → 24

第五批（P2，可观测+安全+测试）:
  25 → 26 → 27 → 28 → 29 → 30 → 31 → 32
```

独立无依赖的任务（可并行）: 11, 13, 14, 15, 16, 21, 22, 24, 25, 28, 29, 32
