# Task 15: sandbox_agent 注入上一轮数据 schema 提示

> 优先级: P0 | 类型: Agent 闭环增强 | 预计改动: 1 个文件

## 目标

sandbox_agent 生成代码时，用结构化的数据 schema（字段名、类型、样本值）替代原始 JSON dump，让 LLM 生成的代码字段名准确、类型正确。

## 问题现状

`sandbox_agent._generate_code` 中：
```python
context_data = json.dumps(context, ensure_ascii=False, default=str)[:3000]
```

直接把 `previous_query_data`（可能含几百行原始数据）dump 成 JSON 截断到 3000 字符。LLM 看到的是一坨混乱的 JSON，经常搞错字段名（如把 `invoiceAmount` 写成 `invoice_amount`）或数据类型（把字符串数字当 int 处理）。

## 改动清单

### 1. 在 `marsagent/agents/sandbox_agent.py` 中新增 schema 提取函数

在 `SandboxAgent` 类之前添加模块级函数：

```python
def _extract_data_schema(context: dict[str, Any]) -> str:
    """从 context 中提取数据 schema 信息，供代码生成 prompt 使用。

    返回格式化的 schema 描述文本，比原始 JSON dump 更精准。
    """
    rows = context.get("previous_query_rows") or []
    if not rows or not isinstance(rows, list):
        # fallback: 从 previous_query_data 中提取
        prev_data = context.get("previous_query_data") or {}
        if isinstance(prev_data, dict):
            for key, val in prev_data.items():
                if isinstance(val, dict):
                    data = val.get("data") or {}
                    if isinstance(data, dict) and data.get("rows"):
                        rows = data["rows"]
                        break
    if not rows or not isinstance(rows, list):
        return ""

    # 取前 3 行分析 schema
    sample = rows[:3]
    if not sample or not isinstance(sample[0], dict):
        return ""

    lines = [
        f"数据行数: {len(rows)}",
        f"字段数: {len(sample[0])}",
        "",
        "| 字段名 | 类型 | 样本值 |",
        "| --- | --- | --- |",
    ]

    for key in list(sample[0].keys())[:30]:
        # 收集该字段在样本中的值
        values = [row.get(key) for row in sample if key in row]
        non_none = [v for v in values if v is not None]

        # 推断类型
        if not non_none:
            dtype = "null"
            sample_val = "None"
        else:
            v = non_none[0]
            if isinstance(v, bool):
                dtype = "bool"
            elif isinstance(v, int):
                dtype = "int"
            elif isinstance(v, float):
                dtype = "float"
            elif isinstance(v, str):
                # 尝试判断是否是日期字符串
                if any(c in str(v) for c in ("-", "/")) and len(str(v)) >= 8 and len(str(v)) <= 25:
                    dtype = "str (可能是日期)"
                else:
                    dtype = "str"
            elif isinstance(v, list):
                dtype = "list"
            elif isinstance(v, dict):
                dtype = "dict"
            else:
                dtype = type(v).__name__
            sample_val = str(non_none[0])[:60]

        lines.append(f"| {key} | {dtype} | {sample_val} |")

    if len(sample[0]) > 30:
        lines.append(f"| ... | ... | （共 {len(sample[0])} 个字段，仅展示前 30 个） |")

    return "\n".join(lines)
```

### 2. 修改 `_generate_code` 方法

**当前代码**：
```python
async def _generate_code(self, instruction: str, context: dict) -> str:
    context_data = ""
    session_data_hint = ""
    if context:
        context_data = json.dumps(context, ensure_ascii=False, default=str)[:3000]
        if context.get("previous_query_rows") or context.get("previous_query_data"):
            session_data_hint = (
                "\n## 会话内数据（执行时已注入，可直接使用）\n"
                "变量 previous_query_rows（列表，每项为字典）、previous_query_data（字典）已注入。"
                "请优先用 previous_query_rows 转 DataFrame 分析，例如: df = pd.DataFrame(previous_query_rows)。不要重新查库。"
            )
```

**改为**：
```python
async def _generate_code(self, instruction: str, context: dict) -> str:
    context_data = ""
    session_data_hint = ""
    if context:
        # 优先用结构化 schema 替代原始 JSON dump
        schema_text = _extract_data_schema(context)
        if schema_text:
            context_data = f"数据 Schema:\n{schema_text}"
        else:
            context_data = json.dumps(context, ensure_ascii=False, default=str)[:3000]

        if context.get("previous_query_rows") or context.get("previous_query_data"):
            row_count = len(context.get("previous_query_rows") or [])
            session_data_hint = (
                "\n## 会话内数据（执行时已注入，可直接使用）\n"
                f"变量 `previous_query_rows`（list[dict]，共 {row_count} 行）、`previous_query_data`（dict）已注入执行环境。\n"
                "请优先用 `previous_query_rows` 转 DataFrame 分析：`df = pd.DataFrame(previous_query_rows)`\n"
                "不要重新查库。字段名必须严格使用上方 Schema 中列出的名称，不要自行猜测或转换大小写。"
            )
```

## 验证方式

```bash
python3 -c "import marsagent.main"
python -m pytest tests/ -x -q
```

手动验证：先用 db_agent 查一张表，再说"帮我做个统计分析"，观察 sandbox_agent 生成的代码中字段名是否与实际数据一致。

## 注意事项

- `_extract_data_schema` 是纯函数，不依赖外部状态
- 最多展示前 30 个字段，避免 prompt 过长
- 样本值截断到 60 字符
- 如果 context 中没有 rows 数据，fallback 到原来的 JSON dump 逻辑
- 在 `session_data_hint` 中强调"字段名必须严格使用 Schema 中的名称"
