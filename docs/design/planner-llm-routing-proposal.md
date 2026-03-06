# 优化方案：Planner 从"规则驱动"转向"LLM 智能选择 + 规则加速"

> 状态: 设计讨论稿
> 日期: 2026-02-18

## 问题诊断

### 当前架构

```
用户消息
  ↓
① _extract_missing_required_fields()  — 全局必填校验（硬编码 aPaaS 场景）
  ↓
② _build_rule_driven_plan()           — agent_main_rules.json 关键词硬匹配
  ↓
③ _build_followup_reuse_plan()        — 续问复用检测
  ↓
④ _build_queryframe_plan()            — 轻量路由（正则 + 启发式）
  ↓
⑤ LLM 规划                            — 最后兜底
```

### 核心问题

1. **规则脆弱**：`trigger_all_keywords` 要求所有关键词同时命中，用户换个说法就漏。
   - "帮我看看这个月开票情况" → 不含"项目收入管理" → 规则不命中 → 掉到 LLM
   - "aPaaS 业务线本月商机有哪些" → 命中 → 但"aPaaS 本月商机数据" → 不含"apaas"（大小写）→ 可能漏

2. **规则和子 agent 能力重复定义**：子 agent 实例已经配了 skills/description/allowed_menus，但 planner 的规则又重新定义了一套 trigger_keywords + instruction_template，两边不同步。

3. **LLM 兜底质量低**：LLM 拿到的 capabilities 文本是实例列表的拼接，缺乏结构化的"什么场景该选谁"的指导。

4. **全局必填校验过于激进**：`_extract_missing_required_fields` 在规则匹配之前就拦截，导致一些本不需要时间/业务线的查询也被追问。

## 优化方向

### 原则
- Agent Main = **智能路由器**，不是业务逻辑执行者
- 子 agent 自己知道自己能干什么（skills/description），planner 应该**读取并利用**这些信息
- 规则从"必经之路"降级为"快捷通道"——命中了走快路，没命中也不影响

### 新架构

```
用户消息
  ↓
① 续问检测（不变）
  ↓
② 规则快捷通道（可选，命中则跳过 LLM）
  ↓
③ LLM 智能选择（核心改造）
  ├─ 输入：用户消息 + 结构化的 agent 能力卡片
  ├─ 输出：选哪个 agent + 给它的 instruction
  └─ 必填字段校验由 LLM 判断，不再硬编码
  ↓
④ 执行
```

### 具体改动

#### 改动 1：构建结构化 Agent 能力卡片

从已发布实例 + agent 注册信息 + 绑定的数据源配置，自动生成结构化能力描述：

```json
{
  "instance_id": "inst-apaas-biz",
  "name": "aPaaS业务线查询",
  "agent_type": "apaas_agent",
  "description": "查询aPaaS业务线的项目收入、商机、合同等数据",
  "skills": ["项目收入管理", "商机管理", "合同管理"],
  "available_menus": ["项目收入管理", "商机管理", "商机金额明细", "合同管理"],
  "typical_queries": [
    "本月预计开票数据",
    "aPaaS业务线商机有哪些",
    "查一下项目收入明细"
  ],
  "required_context": ["时间范围", "业务线（如果涉及多业务线）"]
}
```

这些信息大部分已经存在于 instance config + apaas_system.allowed_menus 中，只需要组装。

#### 改动 2：LLM 选择 prompt 重写

当前 prompt（`PLANNER_SYSTEM_PROMPT_INSTANCES_ONLY`）是让 LLM 输出完整的 plan JSON。
改为两阶段：

**阶段 A：Agent 选择（轻量，快）**
```
你是一个智能路由器。根据用户消息，从以下智能体中选择最合适的一个（或多个）来处理。

可用智能体：
{agent_capability_cards}

用户消息：{user_message}

请输出 JSON：
{
  "selected_agent": "instance_id",
  "reason": "选择原因",
  "instruction": "给该 agent 的具体指令",
  "needs_clarification": false,
  "clarification_question": ""
}
```

如果 LLM 判断信息不足，它自己会设 `needs_clarification=true` 并给出追问——不需要我们硬编码必填字段。

**阶段 B：多 agent 协作（仅在需要时）**
大部分请求是单 agent 就能搞定的。只有 LLM 判断需要多步协作时才走完整的 plan 生成。

#### 改动 3：规则降级为"快捷通道"

`agent_main_rules.json` 保留，但语义变了：
- 不再是"必须命中规则才能派发"
- 而是"命中规则 = 跳过 LLM 调用，直接派发"（省一次 LLM 调用的延迟）
- 没命中规则 = 正常走 LLM 选择，一样能选对

这样规则覆盖不全也没关系，LLM 兜底能力足够强。

#### 改动 4：删除全局必填校验

`_extract_missing_required_fields()` 删除或大幅弱化。
必填字段的判断交给 LLM——它看到 agent 能力卡片里写了"需要时间范围"，自然会追问。

## 实施分期

### Phase 1：能力卡片 + LLM prompt 重写（核心价值）
- 新增 `core/agent_capabilities.py`：从实例+配置自动生成能力卡片
- 重写 `PLANNER_SYSTEM_PROMPT`：基于能力卡片的选择 prompt
- `plan_task()` 中 LLM 路径改用新 prompt
- 规则快捷通道保留不动
- 预期效果：规则没覆盖的场景也能正确选择 agent

### Phase 2：规则降级（减少维护负担）
- `_build_rule_driven_plan` 从"优先"改为"可选加速"
- 删除 `_extract_missing_required_fields` 全局拦截
- 规则不再要求 `trigger_all_keywords` 全部命中，改为模糊匹配 + 置信度
- 预期效果：不用再手动维护规则，新增 agent 实例自动可用

### Phase 3：多 agent 协作增强（锦上添花）
- LLM 判断需要多步时，自动生成 parallel/sequential plan
- 支持 agent 间数据传递（step1 结果 → step2 输入）
- 预期效果：复杂查询（如"对比 aPaaS 和数据库中的收入数据"）自动拆分

## 风险评估

- Phase 1 增加了一次 LLM 调用（对于规则未覆盖的场景），延迟 +1-2s
- 但规则命中的场景不受影响（快捷通道跳过 LLM）
- LLM 选择错误的风险：通过能力卡片的 typical_queries 示例来降低
