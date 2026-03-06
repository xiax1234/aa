# MarsAgent x OpenClaw 深度融合开发计划（方案 C）

更新时间：2026-02-16

## 进度

- [x] Phase 1 基础接入（OpenClaw client/agent/config/API）
- [x] Phase 2-1 回调入口与基础安全（签名校验、时间窗、幂等、防重放）
- [x] Phase 2-2 线程-会话映射（external_thread_id <-> session_id）
- [x] Phase 2-3 回调签名兼容实现（raw-body 与 timestamp.body 双模式，待联调验收）
- [ ] Phase 2-4 链路追踪增强（双端 trace 可视化）
- [x] Phase 3-1 审计日志与查询接口（agent/callback 统一落库）
- [x] Phase 3-2 高风险确认门禁（requires_confirmation）

## 1. 目标与范围

本计划用于将 OpenClaw 深度引入 MarsAgent，实现“双向编排 + 风控审批 + 可观测闭环”。

- MarsAgent 负责：企业数据查询、分析、报告、现有多智能体编排。
- OpenClaw 负责：渠道接入、外部动作执行、审批与风险控制。
- 双向调用：MarsAgent 可调用 OpenClaw；OpenClaw 也可回调 MarsAgent。

## 2. 分阶段路线

### Phase 1（当前执行）

目标：打通 MarsAgent -> OpenClaw 的最小闭环。

交付项：
- 新增 `openclaw_agent`（可被编排器调度）。
- 新增 `openclaw_client`（统一 HTTP 调用、超时、错误处理）。
- 新增 OpenClaw 系统配置模型与管理 API（增删改查）。
- 支持实例级绑定范围（`bound_openclaw`）。
- 覆盖基础单测与 API 测试。

验收标准：
- 可在配置中接入至少一个 OpenClaw 系统。
- 通过 `agent_instance_id` 绑定 `openclaw_agent` 后可成功发起 OpenClaw 调用。
- 失败时返回结构化错误（含错误码与摘要）。

### Phase 2

目标：双向编排与会话打通。

交付项：
- OpenClaw -> MarsAgent 回调入口（带签名校验）。
- `session_id` 与 `external_thread_id` 映射存储。
- 幂等键、防重放、可重试策略。
- Trace 关联（同一链路可追踪双端调用）。

验收标准：
- 可从 OpenClaw 渠道触发到 MarsAgent 并返回结果。
- 同一请求重复投递不会重复执行高风险动作。
- Trace 可看到跨系统链路。

### Phase 3

目标：审批风控闭环与运营化。

交付项：
- 高风险动作统一走审批门禁（human-in-the-loop）。
- 策略中心（允许/拒绝/条件放行）与审计日志。
- 失败补偿与降级策略（fallback 到本地 agent 或人工确认）。
- 关键指标看板（成功率、延迟、错误率、审批通过率）。

验收标准：
- 高风险动作未审批无法执行。
- 审计日志可追溯“谁在何时执行了什么动作”。
- 指标具备最小可运营能力。

## 3. 技术设计要点

### 3.1 防循环调用

必须在协议层加入：
- `x-mars-hop-count`（默认 0，上限 2）。
- `x-call-source`（marsagent/openclaw）。
- 触顶后直接拒绝并记录告警。

### 3.2 会话与上下文

统一字段：
- `session_id`（MarsAgent 内部会话）
- `external_thread_id`（OpenClaw 线程）
- `trace_id`（全链路追踪）

### 3.3 安全边界

- OpenClaw API Key 不落明文，优先使用 Vault 引用。
- 高风险 action 必须 `requires_confirmation=true`。
- 回调接口要求签名与时间窗校验。

## 4. 测试策略

- 单元测试：client/agent/config store。
- API 测试：OpenClaw 配置接口与能力概览。
- 集成测试：Mock OpenClaw 成功/失败/超时。
- 回归门禁：保持现有 `tests/test_api.py`、`tests/test_orchestrator.py` 通过。

## 5. 当前迭代任务清单（Phase 1）

1. 新增 OpenClaw 配置模型与配置管理存储字段。
2. 新增 OpenClaw 客户端与 `openclaw_agent`。
3. 接入应用启动注册、能力概览、配置 API。
4. 补充测试并执行。
5. 输出 Phase 1 结果与 Phase 2 开工清单。

## 6. 本地配置与验证（已落地）

1. 写入 OpenClaw 系统配置（推荐）：

```bash
.venv/bin/python scripts/setup_openclaw_integration.py \
  --id openclaw-main \
  --name "OpenClaw 主系统" \
  --base-url "http://127.0.0.1:18090" \
  --enabled true
```

2. 前台入口：
- 侧边栏 -> `OpenClaw 系统`
- 或 `能力接入` 页面中的 OpenClaw 卡片

3. 验证接口：
- `GET /api/v1/openclaw-systems`
- `GET /api/v1/system/capabilities`（包含 `openclaw_systems`）
- `GET /api/v1/openclaw/audit`
