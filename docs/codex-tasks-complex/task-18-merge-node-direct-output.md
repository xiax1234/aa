# Task 18: merge_node 直出逻辑增强，减少不必要的 LLM 整合调用

> 优先级: P1 | 类型: 架构优化 | 预计改动: 1 个文件

## 目标

扩展 `merge_node` 中 `_build_primary_direct_response` 的覆盖范围，单 step 成功或只有一个 primary 成功时直接返回 agent 原始结果，跳过 LLM 整合调用，减少延迟和信息丢失。

## 问题现状

当前 `merge_node` 中 `_build_primary_direct_response` 只处理了部分直出场景。当只有一个 primary step 且成功时，仍然可能走 LLM 整合：
1. 多一次 LLM 调用（1-2s 延迟）
2. LLM 有时会"改写"原始数据（如把精确数字四舍五入、把表格数据变成文字描述）
3. 浪费 token

## 改动清单

### 修改 `marsagent/core/orchestrator.py` — `merge_node` 或 `_build_primary_direct_response`

**扩展直出判断逻辑**：

```python
def _should_direct_output(step_results: list[dict]) -> bool:
    """判断是否可以跳过 LLM 整合，直接输出 agent 结果。"""
    successful = [r for r in step_results if r.get("success")]
    failed = [r for r in step_results if not r.get("success")]

    if not successful:
        return False

    # 场景 1: 只有一个 step 且成功 → 直出
    if len(step_results) == 1 and successful:
        return True

    # 场景 2: 只有一个 primary 成功，其余都是 supplement 且失败 → 直出 primary
    primary_success = [r for r in successful if r.get("role") == "primary"]
    supplement_success = [r for r in successful if r.get("role") == "supplement"]
    if len(primary_success) == 1 and not supplement_success:
        return True

    # 场景 3: 只有一个 primary 成功 + supplement 也成功但 summary 为空 → 直出 primary
    if len(primary_success) == 1 and all(
        not (r.get("summary") or "").strip() for r in supplement_success
    ):
        return True

    # 多个 primary 都成功 → 需要 LLM 整合
    return False
```

**在 merge_node 中使用**：

找到 merge_node 中决定是否走 LLM 整合的位置，替换为：

```python
if _should_direct_output(step_results):
    # 找到要直出的 primary 结果
    primary_result = next(
        (r for r in step_results if r.get("success") and r.get("role") == "primary"),
        next((r for r in step_results if r.get("success")), None),
    )
    if primary_result:
        logger.info(
            "merge_node_direct_output",
            agent=primary_result.get("agent_name"),
            reason="single_primary_success",
        )
        # 直接使用 agent 的 summary、data、charts，不走 LLM 整合
        return _build_primary_direct_response(primary_result, step_results)

# 多个 primary 都成功，走 LLM 整合
logger.info("merge_node_llm_merge", successful_count=len(successful))
# ... 原有的 LLM 整合逻辑 ...
```

**确保 `_build_primary_direct_response` 完整传递 agent 输出**：

```python
def _build_primary_direct_response(primary: dict, all_results: list[dict]) -> dict:
    """直接使用 primary agent 的输出构建响应，不经过 LLM 整合。"""
    # 保留原始 summary，不做任何改写
    summary = primary.get("summary", "")

    # 如果有 supplement 的成功结果，追加到 metadata 中（不影响主输出）
    supplement_notes = []
    for r in all_results:
        if r.get("success") and r.get("role") == "supplement" and r.get("summary"):
            supplement_notes.append(f"[{r.get('agent_name', '')}] {r['summary'][:200]}")

    metadata = dict(primary.get("metadata") or {})
    metadata["direct_output"] = True
    if supplement_notes:
        metadata["supplement_notes"] = supplement_notes

    return {
        "summary": summary,
        "data": primary.get("data"),
        "charts": primary.get("charts", []),
        "metadata": metadata,
        "success": True,
    }
```

## 验证方式

```bash
python3 -c "import marsagent.main"
python -m pytest tests/ -x -q
```

手动验证：
1. 单 agent 查询（如"查本月商机"），观察日志中出现 `merge_node_direct_output` 而非 LLM 整合
2. 多 agent 查询（如"查商机并生成报告"），确认仍然走 LLM 整合

## 注意事项

- 不改变多 primary 成功时的 LLM 整合逻辑
- `_build_primary_direct_response` 必须完整传递 data、charts、metadata，不能丢字段
- supplement 的结果放到 metadata 中，不丢弃但也不影响主输出
- 日志中标记 `direct_output=True`，方便统计直出比例
