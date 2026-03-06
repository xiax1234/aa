# Task 12: 续问意图识别从关键词升级为 LLM 判断

> 优先级: P1 | 类型: 功能增强 | 预计改动: 3 个文件

## 目标

将续问检测从硬编码关键词匹配升级为 LLM 判断，让 Planner 的 agent 选择 prompt 自带续问识别能力，覆盖"换个维度"、"详细点"、"再看看按部门分"等隐式续问。

## 问题现状

当前续问检测依赖两个硬编码函数：

1. `_has_followup_reuse_signal`（orchestrator_helpers.py）：匹配 "@上次结果"、"基于查询结果" 等固定短语
2. `_is_follow_up_analysis_request`（planner_utils.py）：匹配 "生成图表"、"可视化"、"做个分析" 等固定短语

用户说"帮我按月份汇总一下"、"再看看按部门分"、"详细点"、"换个维度"——这些典型续问都不会命中任何 marker，直接掉到 LLM 路由，而 LLM 又因为历史上下文不足（Task 09 解决）看不懂，就当新请求处理了。

## 依赖

- Task 09（Orchestrator 上下文传递增强）— 提供 `last_execution` 结构化信息
- Task 10（Agent 内部注入对话上下文）— 使用续问判断结果

## 改动清单

### 1. 修改 `marsagent/core/prompts/planner_prompts.py` — `PLANNER_AGENT_SELECTION_PROMPT`

在 prompt 的输出 JSON schema 中增加两个字段，并在规则中增加续问判断指引。

**当前输出 JSON**：
```json
{
  "selected_agent": "...",
  "reason": "...",
  "instruction": "...",
  "needs_clarification": false,
  "clarification_question": "",
  "no_dispatch": false,
  "summary_instruction": ""
}
```

**改为**：
```json
{
  "selected_agent": "...",
  "reason": "...",
  "instruction": "...",
  "needs_clarification": false,
  "clarification_question": "",
  "no_dispatch": false,
  "summary_instruction": "",
  "is_followup": false,
  "followup_action": ""
}
```

在规则部分追加：

```
5) 续问识别（重要）：结合对话历史和上一轮执行摘要，判断用户当前消息是否是对上一轮结果的续问。
   续问的典型表现：
   - 换维度："按部门看看"、"换个角度分析"、"按月份汇总"
   - 加条件："只看今年的"、"筛选一下状态为已完成的"
   - 要详情："详细点"、"展开看看"、"列出来"
   - 二次分析："做个图表"、"可视化一下"、"统计一下占比"
   - 隐式续问："还有呢"、"继续"、"然后呢"
   
   如果判断为续问：
   - 设 is_followup=true
   - followup_action 填写续问类型：reuse_and_analyze（复用数据分析）、refine_query（修改查询条件）、expand_detail（展开详情）、switch_dimension（换维度）
   - selected_agent 优先选择与上一轮相同的实例
   - instruction 中明确注明"基于上一轮查询继续，上一轮查询了XXX"
   
   如果不是续问（新请求），设 is_followup=false，followup_action 留空。
```

### 2. 修改 `marsagent/core/planner.py` — `PlannerSelectionRaw` 模型

**当前定义**：
```python
class PlannerSelectionRaw(BaseModel):
    selected_agent: str = ""
    reason: str = ""
    instruction: str = ""
    needs_clarification: bool = False
    clarification_question: str = ""
    no_dispatch: bool = False
    summary_instruction: str = ""
```

**改为**：
```python
class PlannerSelectionRaw(BaseModel):
    selected_agent: str = ""
    reason: str = ""
    instruction: str = ""
    needs_clarification: bool = False
    clarification_question: str = ""
    no_dispatch: bool = False
    summary_instruction: str = ""
    is_followup: bool = False
    followup_action: str = ""
```

### 3. 修改 `marsagent/core/planner.py` — `plan_task` 中使用续问判断

在 `plan_task` 函数中，当 `_select_agent_with_llm` 返回结果后（约 L730 附近），在构建 `TaskPlan` 时把续问信息注入 step 的 parameters：

**当前代码**（构建 TaskStep 的 parameters）：
```python
parameters={"llm_route_reason": selection.reason},
```

**改为**：
```python
parameters={
    "llm_route_reason": selection.reason,
    "is_followup": selection.is_followup,
    "followup_action": selection.followup_action,
},
```

同时，当 `selection.is_followup` 为 True 时，在 instruction 中追加上一轮执行信息（如果 context 中有 `last_execution`）：

在构建 instruction 之前增加：
```python
instruction = (selection.instruction or user_message).strip()
if selection.is_followup and context and context.get("last_execution"):
    last_exec = context["last_execution"]
    followup_context_parts = ["[续问上下文 - 基于上一轮执行结果继续]"]
    if last_exec.get("agent_name"):
        followup_context_parts.append(f"上一轮智能体: {last_exec['agent_name']}")
    if last_exec.get("sql"):
        followup_context_parts.append(f"上一轮SQL: {last_exec['sql'][:300]}")
    if last_exec.get("menu_name"):
        followup_context_parts.append(f"上一轮菜单: {last_exec['menu_name']}")
    schema = last_exec.get("data_schema") or {}
    if schema.get("columns"):
        followup_context_parts.append(f"上一轮返回字段: {', '.join(schema['columns'][:15])}")
    if schema.get("row_count") is not None:
        followup_context_parts.append(f"上一轮返回行数: {schema['row_count']}")
    instruction = "\n".join(followup_context_parts) + "\n\n" + instruction
```

### 4. 弱化硬编码续问检测（可选，建议保留作为快捷通道）

不删除 `_has_followup_reuse_signal` 和 `_build_followup_reuse_plan`，但在 `plan_task` 中调整优先级：

**当前顺序**：
```
followup_reuse → rule_driven → queryframe → LLM selection → LLM full plan
```

**保持不变**。`_build_followup_reuse_plan` 仍然作为快捷通道——命中了就跳过 LLM 调用。没命中的续问由 LLM selection 的 `is_followup` 兜底。

这样两层互补：硬编码覆盖高频模式（"@上次结果"、"生成图表"），LLM 覆盖长尾续问（"换个维度"、"详细点"）。

## 验证方式

```bash
python3 -c "import marsagent.main"
python -m pytest tests/ -x -q
```

手动验证场景：
1. 先问"查本月商机数据"，再问"按部门汇总一下" → LLM 应返回 `is_followup=true, followup_action="switch_dimension"`，选同一个实例
2. 先问"查数据库有哪些表"，再问"看看第一张表" → `is_followup=true, followup_action="expand_detail"`
3. 直接问"今天天气怎么样" → `is_followup=false`
4. 先问"查商机"，再问"帮我查合同管理" → `is_followup=false`（明确新请求）

## 注意事项

- `PlannerSelectionRaw` 新增字段都有默认值，不影响旧版 LLM 输出的解析（缺失字段自动用默认值）
- 续问判断完全由 LLM 完成，不需要维护关键词列表
- 硬编码的 `_has_followup_reuse_signal` 保留作为快捷通道，不删除
- `followup_action` 是给下游 agent 的提示，不是强制约束
