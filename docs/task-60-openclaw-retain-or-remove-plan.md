# Task-60: OpenClaw 模块保留/清理决策与执行方案

## 背景

当前 OpenClaw 在代码层是完整接入（系统管理、健康检查、skills 同步、回调、审计、agent 调用、配置绑定），但业务侧是否“持续产生价值”需要按真实使用数据判断。

## 已确认现状（基于当前代码与本地配置）

1. 已有完整后端能力：
   - `marsagent/routers/openclaw.py`
   - `marsagent/tools/openclaw_client.py`
   - `marsagent/agents/openclaw_agent.py`
2. 已有完整前端入口：
   - `frontend/src/app/openclaw-systems/page.tsx`
   - `frontend/src/components/AgentConfigForm.tsx`（`bound_openclaw`）
3. 已有运维与审计痕迹：
   - `config_data/openclaw_audit.json`
   - `config_data/openclaw_bridge_store.json`
4. 当前本地实例配置里，`openclaw_agent` 实例和 `bound_openclaw` 绑定看起来偏少/接近 0（需用线上真实数据最终确认）。

## 决策门槛（先判定，再行动）

连续 14 天观察以下指标：

- 指标 A：OpenClaw 会话占总会话比例
  - 低于 3%：倾向清理或降级为插件
  - 高于 10%：保留并继续增强
- 指标 B：OpenClaw 调用成功率
  - 低于 95%：先修稳定性，再谈扩展
- 指标 C：业务方是否有刚需流程（审批/渠道自动化）
  - 存在刚需：建议保留
  - 无刚需：可清理

## 方案 A：确认“低价值”后清理（推荐按两期）

### A1 软下线（1 周）

目标：不破坏现网，先隐藏入口并停止新增依赖。

改动：

1. 前端隐藏 OpenClaw 配置入口（功能开关）  
2. `AgentConfigForm` 不再展示 `bound_openclaw`（仅保留历史只读）
3. 新建/发布实例禁止 `openclaw_agent`
4. `/api/v1/openclaw-*` 接口保留只读，不允许新增/修改

验收：

- 新用户看不到 OpenClaw 功能
- 历史实例可读不可写

### A2 硬清理（1~2 周）

目标：删除代码与配置冗余。

改动：

1. 删除后端模块：
   - `marsagent/routers/openclaw.py`
   - `marsagent/tools/openclaw_client.py`
   - `marsagent/agents/openclaw_agent.py`
   - `marsagent/config/openclaw_audit_store.py`
   - `marsagent/config/openclaw_bridge_store.py`
2. 清理注册与引用：
   - `marsagent/main.py`
   - `marsagent/lifespan.py`
   - `marsagent/config/agent_instance_store.py`（移除 `openclaw_agent`、`bound_openclaw`）
3. 清理前端页面与 API：
   - `frontend/src/app/openclaw-systems/page.tsx`
   - `frontend/src/lib/api.ts` 中 OpenClaw 部分
   - `frontend/src/components/Sidebar.tsx` OpenClaw 菜单
4. 数据迁移脚本：
   - 清理 `datasources.json` 中 `openclaw_systems`
   - 历史审计归档到 `archive/openclaw/`

验收：

- 全仓无 OpenClaw 运行时引用
- 回归测试通过

## 方案 B：确认“有价值”后保留并标准化（推荐）

### B1 明确使用边界

- 只承接：审批、渠道、外部流程编排
- 不承接：通用问答、纯报表查询（避免和 aPaaS/RAG 重叠）

### B2 标准接入方式

1. 强制健康检查通过后才可启用系统  
2. 强制每个 `openclaw_agent` 至少绑定 1 个系统  
3. 每次调用必须写审计（trace_id、skill、耗时、结果码）

### B3 产品化最小闭环

1. 在执行步骤中显示：
   - 是否调用 OpenClaw
   - 调用哪个 skill/workflow
   - 失败原因和修复建议
2. 提供 OpenClaw 专项看板：
   - 成功率
   - 失败分布
   - 最近错误

## 建议结论

基于当前状态，OpenClaw 不是“没用”，而是“能力完整但业务价值待量化”。  
建议先走“决策门槛 + 软下线保护”路线：14 天内看数据，不达标再硬清理。

## 实施顺序建议

1. 先做指标采集（2 天）
2. 并行做软下线开关（1 天）
3. 第 14 天做保留/清理决策
4. 若清理，执行 A2；若保留，执行 B2/B3
