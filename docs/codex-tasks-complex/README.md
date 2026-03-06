# Codex 迭代任务清单

> 生成时间: 2026-02-18
> 按顺序执行，每个任务完成后跑测试验证

| 序号 | 任务文件 | 目标 | 风险 | 预估 |
|------|----------|------|------|------|
| 1 | `task-01-split-apaas-agent.md` | 拆分 apaas_agent.py (2371行) → 4个模块 | 中 | 2-3h |
| 2 | `task-02-split-orchestrator.md` | 拆分 orchestrator.py (2018行) → 5个模块 | 高 | 2-3h |
| 3 | `task-03-extract-planner-prompts.md` | planner.py prompt模板外置 (1108行→~500行) | 低 | 1h |
| 4 | `task-04-split-memory.md` | 拆分 memory.py (866行) → 2个模块 | 中 | 1h |
| 5 | `task-05-move-apaas-fallback.md` | aPaaS降级逻辑从orchestrator移出 | 中 | 1h |
| 6 | `task-06-add-unit-tests.md` | 核心辅助函数补单元测试 | 低 | 2-3h |
| 7 | `task-07-fix-test-api-mocks.md` | 修复 test_api.py mock 路径 | 低 | 1h |
| 8 | `task-08-fix-planner-tests.md` | 修复 Planner 测试断言 | 低 | 15min |

---

### Phase 2: 对话上下文与 Agent 闭环增强

> 目标: 解决续问场景下 Planner "失忆" + Agent 内部 "单次无状态" 两层问题

| 序号 | 任务文件 | 目标 | 依赖 | 优先级 | 预估 |
|------|----------|------|------|--------|------|
| 9 | `task-09-orchestrator-context-enhancement.md` | Orchestrator 上下文传递增强：结构化历史摘要 | 无 | P0 | 1-2h |
| 10 | `task-10-agent-context-injection.md` | Agent 内部注入对话上下文（db_agent + apaas_agent） | Task 09 | P0 | 1-2h |
| 11 | `task-11-db-agent-sql-self-repair.md` | db_agent SQL 执行失败自修复循环（最多重试2次） | 无 | P1 | 1h |
| 12 | `task-12-llm-followup-detection.md` | 续问意图识别从关键词升级为 LLM 判断 | Task 09 | P1 | 1-2h |

执行顺序: **09 → 10 → 11 → 12**（09/10 是 P0 先做，11/12 可并行）

---

### Phase 3: 可用性与可观测性深化（Task 43 ~ 50）

> 目标: 解决 MCP 测试不可定位、aPaaS 菜单/技能误命中、结果重复、上传失败不可诊断等线上体验问题

| 序号 | 任务文件 | 目标 | 优先级 | 预估 |
|------|----------|------|--------|------|
| 43 | `task-43-mcp-diagnostics-and-test-center.md` | MCP 测试中心 + 结构化错误诊断 | P0 | 1-2d |
| 44 | `task-44-apaas-menu-form-resolution.md` | aPaaS 菜单命中与表单打开准确化 | P0 | 1d |
| 45 | `task-45-skill-routing-precedence.md` | Prompt/Skill/能力路由优先级统一 | P0 | 1d |
| 46 | `task-46-result-dedup-and-chart-guard.md` | 重复报表去重 + 图表渲染兜底 | P1 | 0.5-1d |
| 47 | `task-47-knowledge-upload-reliability.md` | 知识库上传稳定性与失败分类 | P1 | 1d |
| 48 | `task-48-openclaw-model-selfcheck.md` | OpenClaw 模型/额度健康自检 | P1 | 0.5d |
| 49 | `task-49-mcp-runtime-observability.md` | MCP 调用指标与追踪 | P1 | 1d |
| 50 | `task-50-agent-execution-explainability.md` | Agent 执行决策解释面板 | P2 | 1d |

执行顺序: **43 → 44 → 45 → 46 → 47 → 48 → 49 → 50**

## 执行原则

1. 每个任务单独一个 git commit
2. 每次改完先跑 `python3 -c "import marsagent.main"` 确认无导入错误
3. 再跑 `cd /Users/mars/Vibe\ Coding/Cursor/MarsAgent && ./.venv/bin/python -m pytest tests/ -x -q`
4. Phase 1 是纯重构不改业务逻辑；Phase 2 是功能增强，需要手动验证续问场景
