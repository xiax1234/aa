# Task 09: Orchestrator 上下文传递增强

> 优先级: P0 | 类型: 功能增强 | 预计改动: 4 个文件

## 目标

让 Planner 和 Agent 能"看懂"上一轮干了什么，解决续问场景下的"失忆"问题。

## 问题现状

1. `intent_node` 取历史：`history[-5:]`，每条 `content[:200]`——assistant 消息（含数据表格）被截断到 200 字符，planner 看不到上一轮查了什么
2. 传给 `plan_task()` 的 `context["history"]` 是纯文本拼接，无结构化的上一轮执行信息
3. `_select_agent_with_llm` 只把 history 当一条 HumanMessage 传给 LLM，LLM 无法判断续问意图

## 改动清单

### 1. 新增 `marsagent/core/context_builder.py`

创建一个专门构建上下文的模块，提供两个函数：

```python
def build_structured_history(
    messages: list[dict[str, Any]],
    max_turns: int = 8,
) -> dict[str, Any]:
    """从会话消息构建结构化历史上下文。

    返回:
    {
        "history_text": "...",           # 给 LLM 看的文本摘要
        "last_execution": {              # 上一轮执行的结构化信息
            "intent": "...",
            "agent_name": "...",
            "success": True,
            "data_schema": {             # 返回数据的结构
                "columns": [...],
                "row_count": 42,
            },
            "sql": "SELECT ...",         # 如果是 db_agent
            "menu_name": "...",          # 如果是 apaas_agent
            "error": None,
            "summary_excerpt": "...",    # 摘要前 500 字符
        },
        "turn_count": 5,
    }
    """
```

```python
def build_execution_summary(message: dict[str, Any]) -> dict[str, Any]:
    """从单条 assistant 消息的 metadata 提取执行摘要。

    从 message 的 metadata 中读取:
    - intent, final_source, error_code
    - execution_steps (tracer 记录的步骤列表)
    - 从 execution_steps 中提取: agent_name, sql, datasource_id, row_count, used_skills
    """
```

实现要点：
- 遍历 messages（倒序），找到最近一条 role="assistant" 且有 metadata 的消息
- 从 metadata 中提取 `intent`、`execution_steps`、`error_code`、`final_source`
- 从 `execution_steps` 中找到 status="done" 的步骤，提取 `data.sql`、`data.datasource`、`data.row_count`、`data.used_skills`
- `history_text` 的构建规则：
  - user 消息：保留完整内容（截断到 500 字符）
  - assistant 消息：提取前 500 字符 + 追加 `[上轮执行: {agent_name}, {row_count}行, SQL: {sql[:100]}]` 结构化标注
  - 最多取最近 8 条消息（4 轮对话）

### 2. 修改 `marsagent/core/orchestrator.py` — `intent_node`

**当前代码**（约 L119-122）：
```python
history = await memory_manager.get_messages(session_id, limit=10)
history_text = ""
if history:
    history_text = "\n".join([f"{m['role']}: {m['content'][:200]}" for m in history[-5:]])
```

**改为**：
```python
from marsagent.core.context_builder import build_structured_history

history = await memory_manager.get_messages(session_id, limit=16)
structured = build_structured_history(history, max_turns=8)
history_text = structured["history_text"]
last_execution = structured.get("last_execution")
```

然后在传给 `plan_task` 时，把 `last_execution` 也传进去：

**当前代码**（约 L248-252）：
```python
plan = await plan_task(
    user_message,
    context={
        "history": history_text + previous_data_hint,
        "previous_query_data": prev_data,
    },
)
```

**改为**：
```python
plan = await plan_task(
    user_message,
    context={
        "history": history_text + previous_data_hint,
        "previous_query_data": prev_data,
        "last_execution": last_execution,
    },
)
```

### 3. 修改 `marsagent/core/planner.py` — `_select_agent_with_llm`

**当前代码**（约 L323-325）：
```python
if context and context.get("history"):
    messages.append(HumanMessage(content=f"对话历史上下文:\n{context['history']}"))
```

**改为**：
```python
if context and context.get("history"):
    history_block = f"对话历史上下文:\n{context['history']}"
    last_exec = context.get("last_execution")
    if last_exec:
        history_block += (
            f"\n\n[上一轮执行摘要]\n"
            f"- 意图: {last_exec.get('intent', '未知')}\n"
            f"- 智能体: {last_exec.get('agent_name', '未知')}\n"
            f"- 成功: {last_exec.get('success', '未知')}\n"
        )
        schema = last_exec.get("data_schema") or {}
        if schema.get("columns"):
            history_block += f"- 返回字段: {', '.join(schema['columns'][:15])}\n"
        if schema.get("row_count") is not None:
            history_block += f"- 返回行数: {schema['row_count']}\n"
        if last_exec.get("sql"):
            history_block += f"- SQL: {last_exec['sql'][:200]}\n"
        if last_exec.get("menu_name"):
            history_block += f"- aPaaS菜单: {last_exec['menu_name']}\n"
        if last_exec.get("error"):
            history_block += f"- 错误: {last_exec['error'][:200]}\n"
    messages.append(HumanMessage(content=history_block))
```

### 4. 修改 `marsagent/core/prompts/planner_prompts.py` — `PLANNER_AGENT_SELECTION_PROMPT`

在 prompt 的"规则"部分追加：

```
5) 如果对话历史中有上一轮执行摘要，判断用户当前消息是否是续问（如"换个维度"、"按部门看看"、"详细点"、"再查一下XX"）。
   - 若是续问且上一轮成功，优先选择同一个实例，并在 instruction 中注明"基于上一轮查询继续"。
   - 若是续问但要求换数据源/换系统，选择新的实例。
   - 若不确定是否续问，按新请求处理。
```

## 验证方式

```bash
python3 -c "import marsagent.main"
python -m pytest tests/ -x -q
```

手动验证场景：
1. 先问"查一下本月商机数据"，再问"按部门汇总一下" → 应该选同一个 agent，且 instruction 里带上一轮的上下文
2. 先问"查数据库里有哪些表"，再问"看看第一张表的数据" → 应该选同一个 db_agent 实例

## 注意事项

- `build_structured_history` 是纯函数，不依赖外部状态，方便测试
- 不改变 `plan_task` 的函数签名（context 本来就是 `dict[str, Any]`）
- 不改变 `memory_manager.get_messages` 的返回格式
- 向后兼容：如果 message 没有 metadata（老数据），`last_execution` 为 None，走原有逻辑
