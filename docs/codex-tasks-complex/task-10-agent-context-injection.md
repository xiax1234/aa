# Task 10: Agent 内部注入对话上下文（db_agent + apaas_agent）

> 优先级: P0 | 类型: 功能增强 | 预计改动: 3 个文件

## 目标

让 db_agent 和 apaas_agent 在执行时能"看到"上一轮自己干了什么（查了哪张表/菜单、用了什么 SQL、返回了什么字段），使续问场景（"换个维度看看"、"按部门汇总"）不再失忆。

## 问题现状

1. `db_agent._text_to_sql()` 只传 `instruction` + `schema`，没有对话历史。用户说"按部门再看看"，LLM 不知道上一轮查的是什么表、什么 WHERE 条件
2. `apaas_agent._execute()` 虽然有 `previous_menus` 机制，但只在 `_is_followup_dimension_analysis_request`（硬编码关键词"按XX分析"）时才用，覆盖面极窄
3. `execute_node` 构建 `AgentTask` 时，`context` 只注入了 `previous_query_data`（上一轮的原始数据），没有注入上一轮的执行元信息（SQL、字段、agent_name）

## 依赖

- Task 09 的 `context_builder.py` 中的 `build_execution_summary` 函数

## 改动清单

### 1. 修改 `marsagent/core/orchestrator.py` — `execute_node`

在构建 `context` 时（约 L416-429），增加注入上一轮执行摘要：

**在现有的 `prev_data` 注入之后，追加**：

```python
# 注入上一轮执行摘要，供 agent 内部做续问理解
last_exec = shared_memory.get("last_execution_summary")
if last_exec and isinstance(last_exec, dict):
    context["last_execution"] = last_exec
```

同时在 `intent_node` 中（Task 09 已经构建了 `last_execution`），把它写入 `shared_memory`：

在 `intent_node` 返回的 `shared_memory` 中追加：

```python
if last_execution:
    shared_memory["last_execution_summary"] = last_execution
```

### 2. 修改 `marsagent/agents/db_agent.py` — `_text_to_sql` 增加对话上下文

**当前签名**：
```python
async def _text_to_sql(self, instruction, schema_text, *, table_hint=None, raw_result_only=False) -> str:
```

**改为**：
```python
async def _text_to_sql(self, instruction, schema_text, *, table_hint=None, raw_result_only=False, last_execution=None) -> str:
```

**在 LLM 调用处**（约 L545-549），当前代码：
```python
response = await llm.ainvoke([
    SystemMessage(content=prompt),
    HumanMessage(content=instruction),
])
```

**改为**：
```python
messages = [SystemMessage(content=prompt)]
# 注入上一轮执行上下文，让 LLM 理解续问
if last_execution and last_execution.get("agent_name") == "db_agent":
    prev_sql = last_execution.get("sql", "")
    prev_columns = last_execution.get("data_schema", {}).get("columns", [])
    prev_row_count = last_execution.get("data_schema", {}).get("row_count")
    prev_summary = last_execution.get("summary_excerpt", "")
    context_parts = ["[上一轮查询上下文]"]
    if prev_sql:
        context_parts.append(f"SQL: {prev_sql[:500]}")
    if prev_columns:
        context_parts.append(f"返回字段: {', '.join(prev_columns[:20])}")
    if prev_row_count is not None:
        context_parts.append(f"返回行数: {prev_row_count}")
    if prev_summary:
        context_parts.append(f"结果摘要: {prev_summary[:300]}")
    context_parts.append(
        "如果用户的新请求是基于上一轮查询的续问（如换维度、加条件、看详情），"
        "请基于上一轮的表和条件进行修改，不要从零开始生成全新 SQL。"
    )
    messages.append(HumanMessage(content="\n".join(context_parts)))
messages.append(HumanMessage(content=instruction))
response = await llm.ainvoke(messages)
```

**在 `_execute` 中调用 `_text_to_sql` 时传入 `last_execution`**：

当前代码（约 L218-221）：
```python
sql = await self._text_to_sql(
    instruction, schema_text, table_hint=table_hint, raw_result_only=want_raw_only
)
```

改为：
```python
last_execution = (task.context or {}).get("last_execution")
sql = await self._text_to_sql(
    instruction, schema_text, table_hint=table_hint, raw_result_only=want_raw_only,
    last_execution=last_execution,
)
```

### 3. 修改 `marsagent/agents/apaas/agent.py` — `_execute` 增加上下文感知

在 `_execute` 方法中（约 L450 附近，菜单关键词提取逻辑之前），增加：

```python
# 从上一轮执行摘要中获取菜单信息，用于续问时锁定菜单
last_execution = (task.context or {}).get("last_execution")
last_apaas_menu = ""
if last_execution and last_execution.get("agent_name") == "apaas_agent":
    last_apaas_menu = last_execution.get("menu_name", "")
```

然后在菜单关键词提取的 else 分支中（当前约 L460），在 `self._guess_menu_keywords_from_instruction` 之前增加一个判断：

```python
# 如果上一轮是 apaas_agent 且用户没有明确提到新菜单，优先复用上一轮菜单
elif last_apaas_menu and not self._has_new_menu_signal(instruction, scoped_menus):
    menu_keywords = [last_apaas_menu]
```

新增一个简单的辅助方法：

```python
@staticmethod
def _has_new_menu_signal(instruction: str, available_menus: list[dict]) -> bool:
    """判断用户是否在指令中提到了新的菜单名（而非续问上一轮）。"""
    text = (instruction or "").strip()
    if not text:
        return False
    # 明确切换信号
    switch_signals = ("换个菜单", "切换到", "改查", "换成", "查一下", "帮我查")
    if any(s in text for s in switch_signals):
        return True
    # 指令中直接包含某个菜单名
    for m in available_menus:
        mn = str(m.get("menuName") or "").strip()
        if mn and mn in text:
            return True
    return False
```

## 验证方式

```bash
python3 -c "import marsagent.main"
python -m pytest tests/ -x -q
```

手动验证场景：
1. db_agent: 先问"查 ai_providers 表有多少条"，再问"按 status 分组看看" → 第二次 SQL 应基于 ai_providers 表生成 GROUP BY status
2. apaas_agent: 先问"查项目收入管理本月数据"，再问"按部门汇总一下" → 应锁定"项目收入管理"菜单，不重新做菜单匹配

## 注意事项

- `last_execution` 可能为 None（首次对话或老数据），所有使用处都要做 None 检查
- 不改变 `AgentTask` 的 model 定义（`context` 本来就是 `dict[str, Any]`）
- db_agent 的 `_text_to_sql` 新参数 `last_execution` 有默认值 None，不影响其他调用方
- apaas_agent 的 `_has_new_menu_signal` 是 `@staticmethod`，不依赖实例状态
