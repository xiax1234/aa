# Task 13: apaas_agent 查询失败自修复（API 过滤器字段纠错）

> 优先级: P0 | 类型: Agent 闭环增强 | 预计改动: 2 个文件

## 目标

apaas_agent 调用 aPaaS API 查询返回 0 行结果时，自动分析字段映射表，修正过滤器字段名重试一次，减少"明明有数据但查不到"的问题。

## 问题现状

`apaas_agent._execute` 中，当 `query_form_data_limited` 返回 0 行时，直接把空结果返回给用户。常见原因：
- 过滤器用了"开票日期"，但实际字段叫"预计开票日期"或"invoiceDate"
- 日期格式不匹配（`2026-02` vs `2026-02-01`）
- 业务线字段名不一致（"所属业务线" vs "businessLine"）

这些问题 LLM 看到字段映射表后完全能自行修正。

## 改动清单

### 1. 在 `marsagent/agents/apaas/agent.py` 中新增辅助方法

在 `APaaSAgent` 类中添加：

```python
async def _try_fix_empty_result_filters(
    self,
    client: Any,
    form_id: str,
    menu_id: str,
    instruction: str,
    field_map: dict[str, Any],
    original_filters: list[dict[str, Any]],
    max_rows: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]] | None:
    """当查询返回 0 行时，让 LLM 分析字段映射并修正过滤器，重试一次。

    返回 (rows, corrected_filters) 或 None（无法修正）。
    """
    if not original_filters or not field_map:
        return None

    # 提取字段映射中的所有可用字段名
    available_fields = []
    for code, info in field_map.items():
        label = info.get("label", "") if isinstance(info, dict) else str(info)
        available_fields.append({"code": code, "label": label})

    llm = get_llm(temperature=0.0)
    prompt = (
        "aPaaS 表单查询返回了 0 行结果，可能是过滤器字段名不匹配。\n\n"
        f"## 原始过滤器\n{json.dumps(original_filters, ensure_ascii=False)}\n\n"
        f"## 表单可用字段（前 50 个）\n{json.dumps(available_fields[:50], ensure_ascii=False)}\n\n"
        f"## 用户原始需求\n{instruction[:300]}\n\n"
        "请分析过滤器中的字段名是否与可用字段匹配，如果不匹配，输出修正后的过滤器 JSON 数组。\n"
        "规则：\n"
        "1. 只修正字段名（fieldCode），不改变过滤逻辑和值\n"
        "2. 从可用字段中找最接近的匹配（如'开票日期'→找含'开票'或'invoice'的字段）\n"
        "3. 如果过滤器字段已经正确，返回空数组 []\n"
        "4. 只返回 JSON 数组，不要解释\n"
    )
    try:
        response = await llm.ainvoke([
            SystemMessage(content=prompt),
            HumanMessage(content="请输出修正后的过滤器 JSON 数组："),
        ])
        raw = response.content.strip()
        if raw.startswith("```"):
            lines = raw.split("\n")
            raw = "\n".join(lines[1:-1]).strip()
        corrected = json.loads(raw)
        if not isinstance(corrected, list) or not corrected:
            return None
        # 验证修正后的字段确实存在于 field_map 中
        valid_codes = set(field_map.keys())
        for f in corrected:
            if isinstance(f, dict) and f.get("fieldCode") not in valid_codes:
                return None  # 修正后的字段仍然无效，放弃

        logger.info(
            "apaas_filter_auto_corrected",
            original=json.dumps(original_filters, ensure_ascii=False)[:200],
            corrected=json.dumps(corrected, ensure_ascii=False)[:200],
        )
        # 用修正后的过滤器重新查询
        retry_result = query_form_data_limited(
            client, form_id, menu_id,
            filters=corrected,
            max_rows=max_rows,
        )
        rows = retry_result.get("rows") or []
        if rows:
            return rows, corrected
    except Exception as e:
        logger.warning("apaas_filter_fix_failed", error=str(e))
    return None
```

### 2. 在 `_execute` 的查询结果处理中调用

在 `_execute` 方法中，每个菜单查询完成后（约在 `per_menu.append(...)` 之前），当 `raw_rows` 为空且有过滤器时，尝试修正：

找到查询结果为空的处理位置（表单查询成功但 rows 为空的分支），在返回空结果之前插入：

```python
# 查询返回 0 行且有过滤器时，尝试自动修正过滤器字段名
if not raw_rows and applied_filters:
    fix_result = await self._try_fix_empty_result_filters(
        client, form_id, menu_id, enriched_instruction,
        field_map, applied_filters, max_rows,
    )
    if fix_result is not None:
        raw_rows, applied_filters = fix_result
        logger.info("apaas_retry_with_fixed_filters_success", menu=menu_name, row_count=len(raw_rows))
```

注意：`applied_filters` 变量需要在查询过程中被记录下来。当前代码中过滤器是在 `apply_deterministic_filters` 和 `extract_and_apply_filter` 中构建的，需要把实际使用的 filters 列表保存到一个局部变量中。

### 3. 在 `marsagent/agents/apaas/api_client.py` 中确保 `query_form_data_limited` 返回 applied_filters

如果 `query_form_data_limited` 当前没有返回实际使用的过滤器，在返回的 dict 中增加 `"applied_filters": filters_list` 字段，供上层使用。

## 验证方式

```bash
python3 -c "import marsagent.main"
python -m pytest tests/ -x -q
```

手动验证：构造一个过滤器字段名不完全匹配的查询（如用"开票日期"查一个实际字段叫"预计开票日期"的表单），观察日志中是否出现 `apaas_filter_auto_corrected`。

## 注意事项

- 只在查询返回 0 行时触发，正常查询不受影响
- 最多重试 1 次，避免循环
- LLM 修正后的字段必须在 field_map 中存在，否则放弃修正
- 不改变 `query_form_data_limited` 的核心逻辑
