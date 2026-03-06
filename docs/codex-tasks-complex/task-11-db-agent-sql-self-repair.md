# Task 11: db_agent SQL 自修复循环

> 优先级: P1 | 类型: 功能增强 | 预计改动: 1 个文件

## 目标

db_agent 生成的 SQL 执行失败时（语法错误、列名不存在等），自动分析错误原因并修正 SQL 重试，最多重试 2 次，减少一次性报错。

## 问题现状

当前 `db_agent._execute()` 中 SQL 执行失败后直接返回错误：

```python
try:
    query_result = db_manager.execute_query(ds_id, sql)
except Exception as e:
    return AgentResult(success=False, error=f"SQL 执行失败: {e}")
```

常见失败场景：
- LLM 生成了不存在的列名（如 `status` 写成 `state`）
- 表名大小写不匹配
- MySQL 方言差异（如用了 PostgreSQL 语法）
- 生成了 `LIMIT` 后面跟了非法表达式

这些错误 LLM 看到错误信息后完全有能力自行修正。

## 改动清单

### 1. 在 `marsagent/agents/db_agent.py` 中新增 `_reflect_and_fix_sql` 方法

在 `_generate_analysis` 方法之前添加：

```python
async def _reflect_and_fix_sql(
    self,
    original_sql: str,
    error_message: str,
    schema_text: str,
    instruction: str,
) -> str | None:
    """分析 SQL 执行错误，尝试生成修正后的 SQL。返回 None 表示无法修正。"""
    llm = get_llm(temperature=0.0)
    prompt = (
        "你是一个 SQL 修复专家。以下 SQL 执行时报错了，请根据错误信息和数据库 Schema 修正 SQL。\n\n"
        f"## 原始 SQL\n{original_sql}\n\n"
        f"## 错误信息\n{error_message[:500]}\n\n"
        f"## 数据库 Schema\n{schema_text[:3000]}\n\n"
        f"## 用户原始需求\n{instruction[:300]}\n\n"
        "## 规则\n"
        "1. 只返回修正后的一条 SELECT SQL，不要解释\n"
        "2. 如果错误是列名不存在，从 Schema 中找到最接近的正确列名\n"
        "3. 如果错误是语法问题，修正语法\n"
        "4. 如果无法修正（如表不存在），返回空字符串\n"
        "5. 不要包含 markdown 标记\n"
    )
    try:
        response = await llm.ainvoke([
            SystemMessage(content=prompt),
            HumanMessage(content="请输出修正后的 SQL："),
        ])
        fixed = response.content.strip()
        if fixed.startswith("```"):
            lines = fixed.split("\n")
            fixed = "\n".join(lines[1:-1]).strip()
        # 基本校验：必须是 SELECT 语句且与原 SQL 不同
        if not fixed or "SELECT" not in fixed.upper():
            return None
        if fixed.strip().lower() == original_sql.strip().lower():
            return None
        return fixed
    except Exception as e:
        logger.warning("db_agent_reflect_fix_failed", error=str(e))
        return None
```

### 2. 修改 `_execute` 方法中的 SQL 执行部分

**当前代码**（约 L230-235）：
```python
# 4. 执行查询
try:
    query_result = db_manager.execute_query(ds_id, sql)
except Exception as e:
    return AgentResult(success=False, error=f"SQL 执行失败: {e}")
```

**改为**：
```python
# 4. 执行查询（带自修复重试）
max_sql_retries = 2
last_error = ""
for sql_attempt in range(max_sql_retries + 1):
    try:
        query_result = db_manager.execute_query(ds_id, sql)
        last_error = ""
        break
    except Exception as e:
        last_error = str(e)
        logger.warning(
            "db_agent_sql_execution_failed",
            attempt=sql_attempt + 1,
            sql=sql[:200],
            error=last_error[:200],
        )
        if sql_attempt < max_sql_retries:
            fixed_sql = await self._reflect_and_fix_sql(
                sql, last_error, schema_text, instruction,
            )
            if fixed_sql and not is_dangerous_sql(fixed_sql):
                logger.info(
                    "db_agent_sql_auto_fixed",
                    attempt=sql_attempt + 1,
                    original_sql=sql[:100],
                    fixed_sql=fixed_sql[:100],
                )
                sql = fixed_sql
            else:
                # 无法修正，不再重试
                break
if last_error:
    return AgentResult(
        success=False,
        error=f"SQL 执行失败（已尝试 {sql_attempt + 1} 次）: {last_error}",
        metadata={"datasource_id": ds_id, "sql": sql, "retries": sql_attempt + 1},
    )
```

注意：`schema_text` 变量在此处已经可用（在步骤 1 获取 Schema 时已赋值）。

## 验证方式

```bash
python3 -c "import marsagent.main"
python -m pytest tests/ -x -q
```

手动验证场景：
1. 构造一个会生成错误列名的查询（如问一个不存在的字段），观察日志中是否出现 `db_agent_sql_auto_fixed`
2. 确认正常查询不受影响（retry 循环第一次就成功，不触发修复逻辑）

## 注意事项

- `_reflect_and_fix_sql` 会额外消耗一次 LLM 调用，但只在 SQL 执行失败时触发
- 修正后的 SQL 仍然要过 `is_dangerous_sql` 安全检查
- 最多重试 2 次（共 3 次执行机会），避免无限循环
- 如果 `_reflect_and_fix_sql` 返回 None 或与原 SQL 相同，立即停止重试
