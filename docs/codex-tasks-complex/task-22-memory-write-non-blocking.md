# Task 22: session_store 消息写入失败不阻塞主流程

> 优先级: P1 | 类型: 可靠性 | 预计改动: 1 个文件

## 目标

orchestrator 中所有 `memory_manager.add_message` 和 `memory_manager.shared.put` 调用包裹 try/except，写入失败时 log warning 但不中断用户请求。

## 问题现状

`intent_node` 和 `merge_node` 中 `await memory_manager.add_message(...)` 是 await 调用，MySQL 连接异常时整个请求 500。消息持久化是"尽力而为"，不应阻塞。

## 改动清单

### 修改 `marsagent/core/orchestrator.py`

用全局搜索找到所有 `memory_manager.add_message` 和 `memory_manager.shared.put` 调用点，逐个包裹。

**模式**：

```python
# 当前
await memory_manager.add_message(session_id, role, content)

# 改为
try:
    await memory_manager.add_message(session_id, role, content)
except Exception as e:
    logger.warning("memory_write_failed", op="add_message", session_id=session_id, error=str(e)[:200])
```

```python
# 当前
memory_manager.shared.put(key, value, ttl=...)

# 改为
try:
    memory_manager.shared.put(key, value, ttl=...)
except Exception as e:
    logger.warning("memory_write_failed", op="shared_put", key=key, error=str(e)[:200])
```

**可选优化**：抽一个小工具函数减少重复：

```python
async def _safe_memory_op(coro_or_fn, *, op_name: str, **log_ctx):
    """执行 memory 操作，失败时 log 但不抛异常。"""
    try:
        if asyncio.iscoroutine(coro_or_fn):
            return await coro_or_fn
        return coro_or_fn
    except Exception as e:
        logger.warning("memory_write_failed", op=op_name, error=str(e)[:200], **log_ctx)
        return None
```

## 验证方式

```bash
python3 -c "import marsagent.main"
python -m pytest tests/ -x -q
```

## 注意事项

- 只包裹写入操作（add_message、shared.put），读取操作（get_messages、shared.get）失败仍然需要处理（返回空值）
- 不改变 memory_manager 本身的实现
- log level 用 warning 不用 error，因为这是预期内的降级
