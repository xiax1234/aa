# Task 19: LLM Gate 增加对话上下文感知

> 优先级: P1 | 类型: 架构优化 | 预计改动: 2 个文件

## 目标

LLM Gate 在判断是否需要 agent 时，注入上一轮执行摘要，避免把续问（"分析一下"、"汇总一下"）误判为闲聊直接回复。

## 问题现状

`_llm_first_gate_response` 只传了最近 4 条历史的截断文本（每条 220 字符）。用户说"帮我分析一下"，gate 看不到上一轮有查询数据，误判为闲聊直接回复。

## 改动清单

### 1. 修改 `marsagent/core/llm_gate.py`

在 gate prompt 中增加上一轮执行摘要的注入点。

找到 `_llm_first_gate_response` 函数（或 `_build_gate_prompt`），在构建 prompt 时：

```python
# 注入上一轮执行摘要（如果有）
last_exec_hint = ""
if context and context.get("last_execution"):
    le = context["last_execution"]
    parts = ["[上一轮执行摘要]"]
    if le.get("agent_name"):
        parts.append(f"智能体: {le['agent_name']}")
    if le.get("success") is not None:
        parts.append(f"结果: {'成功' if le['success'] else '失败'}")
    schema = le.get("data_schema") or {}
    if schema.get("columns"):
        parts.append(f"返回字段: {', '.join(schema['columns'][:10])}")
    if schema.get("row_count") is not None:
        parts.append(f"返回行数: {schema['row_count']}")
    last_exec_hint = " | ".join(parts)
```

在 gate 的规则中追加：

```
重要：如果上一轮有成功的 agent 执行结果（见上方执行摘要），且用户当前消息含有
"分析"、"统计"、"图表"、"汇总"、"对比"、"趋势"、"详细"、"展开"、"继续"等词，
必须设 need_agent=true，因为用户很可能是在对上一轮结果做续问操作。
```

### 2. 修改 `marsagent/core/orchestrator.py` — gate 调用处

在 `intent_node` 中调用 gate 时，把 `last_execution` 信息传入 context：

找到调用 `_llm_first_gate_response` 的位置，确保 context 参数中包含 `last_execution`（来自 Task 09 的 `context_builder`）。

如果当前 gate 函数签名没有 context 参数，增加一个可选参数：

```python
async def _llm_first_gate_response(
    user_message: str,
    history_excerpt: str,
    context: dict | None = None,  # 新增
) -> dict:
```

## 验证方式

```bash
python3 -c "import marsagent.main"
python -m pytest tests/ -x -q
```

手动验证：先查一张表（db_agent 成功返回数据），再说"帮我分析一下"，gate 应该返回 `need_agent=true` 而非直接回复。

## 注意事项

- 依赖 Task 09 的 `last_execution` 结构，如果 Task 09 未完成，`context.get("last_execution")` 为 None，gate 行为不变
- 不改变 gate 对纯闲聊的判断（"你好"、"谢谢"仍然直接回复）
- `last_exec_hint` 控制在 200 字符以内，不显著增加 gate 的 token 消耗
