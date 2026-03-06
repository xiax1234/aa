# Task 20: 抽取 orchestrator 快捷路径为独立模块

> 优先级: P1 | 类型: 架构优化（重构） | 预计改动: 2 个文件

## 目标

将 `run_orchestrator` 中的能力问答快捷路径和实例模式快捷路径抽取到 `orchestrator_shortcuts.py`，让 `run_orchestrator` 聚焦核心编排逻辑。

## 问题现状

`run_orchestrator` 函数 360+ 行，其中：
- 能力问答快捷路径（`_is_capability_question` + `_pick_agent_for_capability_question`）约 80 行
- 实例模式快捷路径（`_is_explicit_openclaw_dispatch` + 实例模式完整处理）约 150 行
- 这些与核心 LangGraph 编排逻辑混在一起，可读性差

## 改动清单

### 1. 新建 `marsagent/core/orchestrator_shortcuts.py`

```python
"""run_orchestrator 的快捷路径：能力问答、实例模式等不走 LangGraph 的场景。"""

from __future__ import annotations

from typing import Any

from marsagent.utils.logger import get_logger

logger = get_logger(__name__)
```

将以下函数/逻辑从 `orchestrator.py` 移入：

- `_is_capability_question(user_message: str) -> bool`
- `_pick_agent_for_capability_question(user_message: str, ...) -> dict | None`
- `_build_capability_response(...)` — 如果有的话
- `_is_explicit_openclaw_dispatch(user_message: str, ...) -> bool`
- 实例模式的完整处理逻辑（从判断到构建 AgentTask 到执行到返回）

每个函数保持原有签名，改为模块级函数。需要的依赖（agent_registry、agent_instance_store 等）通过参数传入或在函数内 import。

### 2. 修改 `marsagent/core/orchestrator.py`

在 `run_orchestrator` 中，用简洁的调用替代原有的内联逻辑：

```python
from marsagent.core.orchestrator_shortcuts import (
    handle_capability_question,
    handle_instance_mode,
)

async def run_orchestrator(...):
    # 快捷路径 1: 能力问答
    cap_result = await handle_capability_question(user_message, session_id, ...)
    if cap_result is not None:
        return cap_result

    # 快捷路径 2: 实例模式
    inst_result = await handle_instance_mode(user_message, session_id, instance_id, ...)
    if inst_result is not None:
        return inst_result

    # 核心编排逻辑（LangGraph）
    ...
```

### 3. 更新 `__init__.py` 导出（如有）

如果 `marsagent/core/__init__.py` 有显式导出，确保新模块不需要额外导出（内部使用）。

## 验证方式

```bash
python3 -c "import marsagent.main"
python -m pytest tests/ -x -q
```

额外验证：
```bash
# 确认能力问答仍然正常
python3 -c "
from marsagent.core.orchestrator_shortcuts import _is_capability_question
assert _is_capability_question('你能做什么') == True
assert _is_capability_question('查本月商机') == False
print('OK')
"
```

## 注意事项

- 纯重构，不改业务逻辑
- 移动后的函数签名保持不变
- `run_orchestrator` 的对外接口不变
- 如果有测试直接 mock `orchestrator._is_capability_question`，需要更新 mock 路径
