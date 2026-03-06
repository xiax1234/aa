# MarsAgent 产品能力迭代执行结果（2026-02-20）

## 已完成项（本次落地）

1. Agent 配置与执行一致性（CapabilityContract）
- 新增 `marsagent/core/capability_contract.py`
- 在实例创建/更新时强制解析契约并拦截越权绑定
- 在对话执行入口强制走契约解析，注入 `effective_capabilities`

2. 外部调用错误码标准化
- 新增 `marsagent/utils/error_codes.py`
- 模型连通性测试统一返回 `error_code`（`AUTH_INVALID` / `MODEL_NOT_FOUND` / `INSUFFICIENT_BALANCE` / `UPSTREAM_TIMEOUT` / `INVALID_ARGUMENT`）
- MCP 测试接口统一返回 `error_code`

3. MCP 测试中心结构化结果
- `POST /api/v1/mcp-services/{service_id}/test` 返回结构化卡片：
  - `connectivity`
  - `authentication`
  - `tool_discovery`
  - `sample_call`
  - `repair_actions`
  - `trace_id`

4. P0 Smoke 门禁
- 新增 `scripts/run_p0_smoke.sh`
- 覆盖：能力契约、模型测试错误码、MCP 测试结构化返回

5. 自动化测试补齐
- 新增 `tests/test_capability_contract.py`
- 更新 `tests/test_api.py`（MCP 测试结构断言）
- 更新 `tests/test_llm_models_store.py`（错误码映射断言）

## 已完成项（继续推进 / Week2）

6. 路由解释面板（后端数据 + 前端展示）
- `marsagent/core/planner.py` 增加 `route_explain` 快照（已选实例、未选候选及原因、已用绑定能力）
- `marsagent/core/orchestrator.py` 将路由解释透传到执行步骤 `data`
- `frontend/src/components/ExecutionSteps.tsx` 新增“路由解释”卡片展示

7. 查询语义守卫（aPaaS）
- `marsagent/agents/apaas/agent.py` 增加 `_apply_invoice_semantic_guard`
- 对“已开票/预计开票”结果做二次一致性过滤，输出守卫描述（通过/剔除条数）

8. 前端渲染容错增强
- `frontend/src/components/Chart.tsx` 增加图表/表格结构异常兜底卡片，异常结构不再触发渲染崩溃

9. 回归测试补充
- `tests/test_planner_routing.py` 补充 `route_explain` 断言
- `tests/test_apaas_menu_matching.py` 补充语义守卫测试（issued/planned）

## 已完成项（继续推进 / Week3 + Week4）

10. composite_agent 标准化强化
- `marsagent/agents/composite_agent.py`
  - 增加工具调用超时控制（`TOOL_TIMEOUT_SEC`）
  - 增加重复工具调用幂等拦截（`duplicate_call_skipped`）
  - 增加失败回退策略（aPaaS 失败回退 DB，浏览器失败回退 MCP）
  - 输出完整 `tool_trace`（时延、错误码、回退来源）

11. 能力健康看板
- 新增接口 `GET /api/v1/system/health-board`
- 输出模型/MCP/数据源/知识库/OpenClaw 五类健康分与总分

12. 配置变更审计与回滚
- 新增 `marsagent/config/config_audit_store.py`
- 新增接口：
  - `GET /api/v1/system/config-audit`
  - `POST /api/v1/system/config-audit/{event_id}/rollback`
- 接入审计点：
  - Agent-Main 规则更新
  - 智能体实例更新

13. 发布门禁（Main 发布前检查）
- `marsagent/routers/agents.py` 在实例 `published: false -> true` 时触发门禁：
  - 强制跑 `scripts/run_p0_smoke.sh`（支持环境变量开关）
  - 可选要求回归（`MARSAGENT_PUBLISH_GATE_REQUIRE_REGRESSION=1`）

14. T-005 配置页能力约束联调回归（全类型）
- 新增绑定矩阵回归脚本：`scripts/run_binding_regression.sh`
- 测试覆盖：
  - `tests/test_api.py`：`agent_type` 允许绑定矩阵（apaas/rag/db/mcp/browser/openclaw/composite）
  - `tests/test_capability_contract.py`：严格模式下非法绑定拦截 + composite 全绑定支持
- 回归结果：14 个相关断言全部通过。

15. T-008 Skills 冲突检测
- 新增 `marsagent/core/skills_guard.py`
  - 冲突类型：`SKILL_NAME_DUPLICATE` / `SKILL_INTENT_CONFLICT` / `SKILL_HIGH_RISK_CONFLICT`
  - 冲突时阻断保存并输出可读提示
- 接入实例保存链路：
  - `marsagent/config/agent_instance_store.py` 在 `create/update` 时校验 `config.skills`
  - `marsagent/routers/agents.py` 把冲突校验错误转为 HTTP 400
- 测试覆盖：
  - `tests/test_skills_guard.py`（规则级 5 条）
  - `tests/test_api.py` 新增创建/更新实例冲突阻断用例（API 级 2 条）
- 验证结果：`7 passed`（`tests/test_skills_guard.py` + 2 条 API 用例）

16. T-009 知识库上传失败定位增强
- 后端错误结构化（`marsagent/routers/knowledge.py`）：
  - `UNSUPPORTED_FORMAT`（格式不支持）
  - `FILE_TOO_LARGE`（超过 500MB）
  - `FILE_PARSE_FAILED`（文件解析失败）
  - `EMPTY_CONTENT`（无可提取文本）
  - `KNOWLEDGE_WRITE_FAILED`（向量库写入失败）
- 前端上传错误提示增强（`frontend/src/lib/api.ts`）：
  - `Failed to fetch` 明确为网络/服务地址可达性检查
  - 超时单独标记为 `TIMEOUT`
  - 401/403 自动映射 `AUTH_ERROR`
  - 结合后端 `suggestion` 给出可执行修复提示
- 测试覆盖：
  - `tests/test_api.py`：上传不支持格式 -> `UNSUPPORTED_FORMAT`
  - `tests/test_api.py`：写入失败 -> `KNOWLEDGE_WRITE_FAILED`
- 验证结果：`7 passed`（含 `tests/test_skills_guard.py` 与知识库上传新增用例）

17. Task-43 MCP 诊断与测试中心
- 新增统一诊断模型：`marsagent/models/mcp_models.py`
  - 统一字段：`status / error_code / stage / message / suggestion / raw`
  - 兼容历史字段：`ok / connectivity / authentication / tool_discovery / sample_call`
- 新增诊断服务层：`marsagent/services/mcp_service.py`
  - 测试阶段拆分：`connect -> discover_tools -> invoke_smoke`
  - Google CSE 403（未启用 API）映射：`GOOGLE_CSE_API_DISABLED`
  - DingTalk TaskGroup 异常展开根因并输出可执行修复建议
- 路由接入：`marsagent/routers/mcp_services.py` 改为调用服务层，保持接口兼容
- 前端展示增强：`frontend/src/app/mcp/page.tsx`、`frontend/src/lib/api.ts`
  - 展示失败阶段、错误码、修复建议
  - 支持“一键复制调试信息”
- 测试覆盖：
  - `tests/test_api.py::TestMCPEndpoints::test_test_mcp_service`
  - `tests/test_api.py::TestMCPEndpoints::test_test_mcp_service_google_api_disabled`
  - `tests/test_api.py::TestMCPEndpoints::test_test_mcp_service_dingtalk_taskgroup_root_error`
  - `tests/test_api.py::TestMCPEndpoints` 全量通过（5 passed）

18. Task-44 aPaaS 菜单命中与表单解析准确化
- 菜单策略升级（`marsagent/agents/apaas/menu_matcher.py`）：
  - `resolve_menus_from_keywords` 新增 `preferred_menu_names` 历史上下文加权
  - 新增 `preflight_check`：执行前校验命中菜单必须可执行且在绑定范围
  - 持续保持 GROUP/MENU 混合场景下优先叶子菜单
- 执行链路接入（`marsagent/agents/apaas/agent.py`）：
  - 菜单解析时注入上一轮命中菜单作为优先权重
  - 新增 preflight 拦截（`APAAS_MENU_PREFLIGHT_FAILED`）
  - “先查后开页”约束收紧：仅在明确新增/录入时进入新增后续流程，普通“打开详情”不再误判
- 测试覆盖：
  - `tests/test_apaas_menu_matcher.py`：历史加权命中、preflight 拦截
  - `tests/test_apaas_skill_binding.py`：条件新增识别收紧
  - `tests/test_apaas*.py` 全量通过（`71 passed`）

19. Task-45 Prompt / Skill / 能力路由优先级统一
- 新增统一策略模块：`marsagent/core/routing_policy.py`
  - 优先级链路：安全门 -> 用户显式意图 -> 能力约束后候选 -> skill 命中
  - 写操作 skill 默认确认门（无确认时降级只读）
  - 输出路由解释（`selected/ignored/safety_gate`）
- Skill 约束模型补齐：
  - 新增 `marsagent/models/skill_models.py`
  - `marsagent/core/apaas_skills.py` 在技能生成后统一补齐 `intent_scope` / `operation_mode`
- 接入 aPaaS skill 路由：
  - `marsagent/agents/apaas/agent.py` 的 `_match_skill_from_instruction` 改为调用统一策略
  - 命中日志增加 `routing_explain`，便于调试面板透传
- 测试覆盖：
  - 新增 `tests/test_skill_routing_policy.py`
  - 回归 `tests/test_apaas_skill_binding.py`、`tests/test_planner_routing.py`
  - `tests/test_apaas*.py tests/test_skill*.py` 全量通过（`80 passed`）

20. Task-46 结果去重与图表渲染兜底
- 后端 merge 去重（`marsagent/core/orchestrator.py`）：
  - 新增 `_dedupe_chart_blocks`，按 `title + data signature` 去重同构图表块
  - `merge_node` 输出前统一去重，避免重复报表重复渲染
- 前端图表兜底现状确认（`frontend/src/components/Chart.tsx`）：
  - 表格结构严格校验（非数组自动降级提示）
  - 图表异常统一 fallback 文案（不再白屏）
- 测试覆盖：
  - 新增 `tests/test_orchestrator_merge_dedup.py`
  - 回归 `tests/test_orchestrator.py`（dedup/merge 相关）
  - 结果：`5 passed`

21. Task-47 知识库上传可靠性增强
- 新增服务层：`marsagent/services/knowledge_service.py`
  - 统一构造上传错误结构：`error_code/message/suggestion/request_id`
- 上传接口增强（`marsagent/routers/knowledge.py`）：
  - 每次上传生成 `request_id`
  - 增加分段进度日志（按 64MB 打点）
  - 错误详情统一带 `request_id` 和上下文字段
  - 成功返回中附带 `request_id`
- 前端增强：
  - `frontend/src/lib/api.ts` 在报错文案中展示 `request_id`
  - `frontend/src/app/knowledge/page.tsx` 批量上传单文件网络/超时失败自动重试 1 次
- 测试覆盖：
  - `tests/test_api.py::TestKnowledgeEndpoints` 新增 `request_id` 断言
  - 结果：`8 passed`（含知识库端点与相关回归）

22. Task-48 OpenClaw 模型与额度自检
- 新增健康检查服务：`marsagent/services/openclaw_service.py`
  - 检查项：`model_connectivity / balance / message_echo`
  - 错误码映射：`INSUFFICIENT_BALANCE / MODEL_NOT_FOUND / AUTH_INVALID / UPSTREAM_TIMEOUT / INVALID_ARGUMENT`
  - 输出修复建议：切模型、检查套餐额度、更新 key、检查网关连通性
- 路由接入：`marsagent/routers/openclaw.py`
  - 新增 `POST /api/v1/openclaw-systems/{system_id}/health-check`
- 前端接入：
  - `frontend/src/lib/api.ts` 新增 `runOpenClawHealthCheck` 与类型定义
  - `frontend/src/app/openclaw-systems/page.tsx` 新增“健康检查”按钮与结果卡（状态/时间/检查项/建议）
- 测试覆盖：
  - `tests/test_api.py::TestOpenClawSystemEndpoints::test_openclaw_health_check`
  - `tests/test_api.py::TestOpenClawSystemEndpoints::test_openclaw_health_check_not_found`
  - 结果：`10 passed`（含 OpenClaw 端点相关回归）

23. Task-49 MCP 运行时可观测性
- telemetry 增加 MCP 指标：`marsagent/utils/telemetry.py`
  - 新增 `record_mcp_call(service_id, tool_name, success, elapsed_ms, error_code, trace_id)`
  - `get_metrics_summary()` 新增最近 24h MCP 统计：
    - 服务维度成功率
    - 平均时延
    - 错误分布
    - 最近错误（含 `trace_id/tool_name/error_code/ts`）
  - `reset_metrics()` 补充清空 `mcp_calls`
- MCP 客户端埋点：`marsagent/tools/mcp_client.py`
  - 工具发现与调用均记录成功/失败指标
  - 调用链路支持透传 `trace_id`
- 测试服务接入 trace：`marsagent/services/mcp_service.py`
- 前端管理页展示：`frontend/src/app/mcp/page.tsx`
  - 增加每服务 24h 成功率、平均时延、最近错误 trace
- 测试覆盖：
  - 新增 `tests/test_telemetry_mcp.py`
  - 结果：`13 passed`（含 MCP/API 相关回归）

24. Task-50 Agent 执行解释面板（决策链）
- 规划器补齐决策链：`marsagent/core/planner.py`
  - 在 LLM 选路结果中新增 `decision_trace`：
    - `route_candidates`
    - `chosen_route`
    - `rejected_reasons`
  - `route_explain` 中未选原因按能力约束细化（如“未绑定可执行菜单/未绑定知识库/线索不足”）
- 模型字段补齐：`marsagent/models/task_models.py`
  - `TaskStep` 新增 `decision_trace` 字段
- 编排执行透传：`marsagent/core/orchestrator.py`
  - 执行步骤 `data` 透传 `decision_trace`
- 前端展示增强：`frontend/src/components/ExecutionSteps.tsx`
  - “路由解释”卡片新增“决策命中 / 候选链路 / 拒绝原因”可视化说明
- 测试覆盖：
  - `tests/test_planner_routing.py` 新增 `decision_trace` 结构断言
  - `tests/test_orchestrator.py` 新增执行步骤透传 `decision_trace` 断言
  - 结果：`77 passed`（planner/orchestrator/telemetry/openclaw/mcp 联合回归）
- 备注：
  - `npm run test --prefix frontend` 当前不可执行（frontend 无 `test` script）

25. Task-62 统一 trace_id 贯穿多 Agent
- 编排器 trace 复用能力：
  - `marsagent/core/orchestrator.py` 的 `run_orchestrator` 支持外部传入 `trace_id`，未传时再生成
  - chat/openclaw 接口透传 trace：`marsagent/routers/chat.py`、`marsagent/routers/openclaw.py`
- 任务模型补齐：
  - `marsagent/models/task_models.py` 为 `AgentTask` 增加 `trace_id`
  - `execute_node` 构建 `AgentTask` 时显式注入 trace（含降级重试分支）
- agent/tool 链路贯通：
  - `marsagent/agents/base.py` 记录 agent 级 trace 事件（start/end/exception）
  - `marsagent/agents/mcp_agent.py` 直连/并行 MCP 调用透传 `trace_id`
  - `marsagent/agents/apaas/agent.py` 的 Google CSE MCP 调用透传 `trace_id`
  - `marsagent/tools/db_tools.py`、`marsagent/agents/db_agent.py` 增加 DB 调用 trace 埋点
- 测试覆盖：
  - 新增 `tests/test_trace_propagation.py`
  - 结果：相关链路测试通过（含 `run_orchestrator` 固定 trace 复用）

26. Task-63 执行时间线 API
- 新增时间线模型与查询接口：
  - `marsagent/models/execution_models.py`
  - `marsagent/routers/execution.py`：`GET /api/v1/execution-timeline/{trace_id}`
  - `marsagent/main.py` 注册 execution 路由
- telemetry 时间线能力：
  - `marsagent/utils/telemetry.py` 新增：
    - `record_trace_event`
    - `record_execution_timeline`
    - `get_execution_timeline(page/page_size)`
  - 支持最近 24h 事件清理与 trace 索引缓存
  - `run_orchestrator` 完成/异常时落时间线快照
- 前端 API 接入：
  - `frontend/src/lib/api.ts` 新增 `getExecutionTimeline` 与类型定义
- 测试覆盖：
  - 新增 `tests/test_execution_timeline.py`
  - 结果：分页查询与 API 返回验证通过

27. Task-64 Telemetry 导出与采样
- 新增导出与采样控制：
  - `marsagent/utils/telemetry.py`
    - 采样配置：`sample_rate / max_events_per_minute / keep_errors`
    - 导出函数：`export_telemetry(format=json|prom, ...)`
    - 错误优先保留（默认不丢错）
- 新增脱敏模块：
  - `marsagent/utils/sanitizer.py`
  - 对 `token/key/secret/password/authorization/url query` 做掩码处理
- 新增导出路由：
  - `marsagent/routers/telemetry.py`：`GET /api/v1/telemetry/export`
  - `marsagent/main.py` 注册 telemetry 路由
- 测试覆盖：
  - 新增 `tests/test_telemetry_export.py`
  - 验证 JSON/Prom 导出、采样保错、脱敏规则、API 可用性

本轮回归结果（覆盖 62/63/64 及相关影响面）：
- `33 passed`（`tests/test_trace_propagation.py`、`tests/test_execution_timeline.py`、`tests/test_telemetry_export.py`、`tests/test_telemetry_mcp.py`、`tests/test_planner_routing.py`、`tests/test_orchestrator.py`、`tests/test_api.py` 相关筛选）

28. Task-65 前端执行时间线视图
- 新增组件：`frontend/src/components/ExecutionTimeline.tsx`
  - 按 `trace_id` 调用 `/api/v1/execution-timeline/{trace_id}`
  - 支持“仅看失败步骤”筛选
  - 支持复制 `trace_id`
  - 展示首个失败节点的错误详情摘要
- 会话页接入：
  - `frontend/src/components/ChatMessageBubble.tsx` 增加“执行时间线”折叠区
  - 与既有 `TraceViewer` 并存，可分层查看
- API 接口类型：
  - `frontend/src/lib/api.ts` 增加 `ExecutionTimelineResponse` / `getExecutionTimeline`

29. Task-66 MCP/aPaaS 服务健康徽标（先落 MCP 维度）
- 新增组件：`frontend/src/components/ServiceHealthBadges.tsx`
  - 从 `/api/v1/system/metrics` 拉取 MCP 服务健康数据
  - 展示健康徽标（健康/警告/异常）
  - 展开查看成功率、平均延迟、最近错误
  - 60s 自动刷新
- 会话页头部接入：
  - `frontend/src/app/chat/page.tsx` 集成健康徽标组件
- 说明：
  - aPaaS 服务粒度指标当前后端尚未输出；本次先完成 MCP 徽标链路，后续可在 telemetry 增加 aPaaS 维度后补齐展示

30. Task-68 工具错误解释卡片
- 新增组件：`frontend/src/components/ErrorExplainCard.tsx`
  - 支持 `MCP/aPaaS/DB` 三类模板化解释
  - 展示失败原因、建议、替代路线
  - 支持复制 `trace_id`
- 消息渲染接入：
  - `frontend/src/components/ChatMessageBubble.tsx` 从 `agent_results` 抽取失败项并自动渲染解释卡片

补充验证（后端相关）：
- `31 passed`（`tests/test_trace_propagation.py`、`tests/test_execution_timeline.py`、`tests/test_telemetry_export.py`、`tests/test_api.py` 相关筛选）
- 前端脚本现状：无 `npm run test --prefix frontend`，可用 `npm run lint --prefix frontend` 与 `npm run test:ui --prefix frontend`
