# MarsAgent 优化计划（2026-02-18）

> 基于全量代码审查，识别当前系统的结构性问题和改进方向。

## 一、现状概览

| 指标 | 数值 |
|------|------|
| Python 后端总行数 | 21,232 行 |
| 文件数 | ~65 个 .py |
| 最大文件 | apaas_agent.py (2,369 行) |
| 次大文件 | orchestrator.py (2,066 行) |
| Git 提交 | 仅 1 条（baseline 快照） |

## 二、发现的问题

### P0 — 巨型文件需拆分（可维护性风险）

1. **`apaas_agent.py` (2,369 行)**：aPaaS 系统注册、菜单匹配、API 调用、数据解析、图表生成全部堆在一个文件。任何改动都有误伤风险。
   - 建议拆分：
     - `agents/apaas/agent.py` — Agent 主类 + execute 入口
     - `agents/apaas/menu_matcher.py` — 菜单模糊匹配 + 路由逻辑
     - `agents/apaas/api_client.py` — aPaaS REST API 封装
     - `agents/apaas/data_parser.py` — 数据解析 + 图表生成

2. **`orchestrator.py` (2,066 行)**：编排核心，包含 ExecutionTracer、辅助函数（~20 个）、intent_node、execute_node、summarize_node、LangGraph 构建。
   - 建议拆分：
     - `core/orchestrator.py` — 保留 LangGraph 图构建 + 节点注册（瘦主文件）
     - `core/execution_tracer.py` — ExecutionTracer 类
     - `core/orchestrator_helpers.py` — 辅助函数（_is_retryable_error、_extract_json_obj、_build_primary_direct_response 等）
     - `core/vision_handler.py` — _handle_image_with_vision + 图片附件处理
     - `core/llm_gate.py` — LLM 门控逻辑（_llm_first_gate_response 等）

3. **`planner.py` (1,108 行)**：两套巨大的 system prompt 模板 + 规划逻辑混在一起。
   - 建议：prompt 模板抽到 `core/prompts/planner_prompts.py`，planner.py 只保留规划函数。

### P1 — 代码质量问题

4. **常量重复定义**：`TODO_MENU_TYPES` 在 3 个文件中各定义一次（apaas_agent.py、apaas_skills.py、routers/apaas.py），改一处漏一处。
   - 建议：统一到 `models/constants.py` 或 `core/apaas_skills.py`，其他文件 import。

5. **`main.py` 职责混合 (252 行)**：lifespan 初始化（~100 行）、中间件、路由注册、静态文件挂载全在一个文件。
   - 建议拆分：
     - `lifespan.py` — 生命周期管理
     - `middleware.py` — 限流 + 请求日志中间件
     - `main.py` — 瘦入口（创建 app、挂中间件、注册路由）

6. **`_handle_image_with_vision` 直接用 httpx 调 OpenAI 兼容接口**：绕过了 `get_llm()` 统一入口，模型切换时容易遗漏。
   - 建议：走 `llm_config` 统一路径，或至少抽成独立的 `VisionClient` 类。

7. **`memory.py` (866 行)**：Redis 内存管理 + MySQL 会话存储 + 消息历史全在一起。
   - 建议拆分：`core/memory.py`（内存/Redis）+ `core/session_store.py`（MySQL 会话持久化）。

### P2 — 架构改进

8. **orchestrator 中 aPaaS 待办降级逻辑硬编码**：`_build_apaas_todo_browser_fallback_plan` 和 `_detect_todo_navigate_to` 是 aPaaS 特有的业务逻辑，不应放在通用编排器中。
   - 建议：移到 `agents/apaas/` 或 `core/fallback_strategies.py`，orchestrator 通过策略接口调用。

9. **缺少单元测试覆盖**：tests/ 目录存在但 git 只有 1 条 baseline 提交，无法判断测试覆盖率。
   - 建议：对 planner、orchestrator 的核心辅助函数补充单元测试（纯函数优先）。

10. **`trace_records.json` 17MB 在项目根目录**：应加入 .gitignore，避免提交到仓库。

11. **config 目录膨胀（12 个文件）**：`vault.py`、`mcp_catalog.py`、`openclaw_bridge_store.py`、`openclaw_audit_store.py` 等可考虑按领域归组。

## 三、执行优先级

### 本周（2/18 - 2/21）

| 优先级 | 任务 | 预估工时 | 风险 |
|--------|------|----------|------|
| P0-1 | 拆分 apaas_agent.py → 4 个模块 | 2-3h | 中（需回归 aPaaS 全流程） |
| P0-2 | 拆分 orchestrator.py → 5 个模块 | 2-3h | 高（核心编排，需充分测试） |
| P1-1 | 统一 TODO_MENU_TYPES 常量 | 15min | 低 |
| P1-2 | 拆分 main.py → 3 个模块 | 30min | 低 |
| P1-3 | trace_records.json 加入 .gitignore | 1min | 无 |

### 下周（2/24 - 2/28）

| 优先级 | 任务 | 预估工时 |
|--------|------|----------|
| P1-4 | planner.py prompt 模板外置 | 1h |
| P1-5 | memory.py 拆分 | 1h |
| P2-1 | aPaaS 降级逻辑从 orchestrator 移出 | 1h |
| P2-2 | vision 处理走统一 LLM 入口 | 1h |
| P2-3 | 核心辅助函数单元测试 | 2-3h |

## 四、执行原则

1. 每次拆分前先跑 `python3 -c "import marsagent.main"` 确认无导入错误
2. 拆分后跑已有测试 + 手动冒烟验证核心链路
3. 每个拆分单独一个 git commit，方便回滚
4. 不改业务逻辑，只做结构重组（纯重构）

## 五、验收标准

- 单文件不超过 600 行（orchestrator/apaas_agent 拆分后）
- 无重复常量定义
- `main.py` < 80 行
- 所有现有测试通过
- 核心链路冒烟正常（chat → plan → execute → summarize）
