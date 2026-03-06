# Task 04: 拆分 memory.py → 2 个模块

> 风险: 中 | 预估: 1h | 纯重构

## 目标

将 `marsagent/core/memory.py`（866 行）拆分为：
- `core/memory.py` — SharedMemory + MemoryManager（~330 行）
- `core/session_store.py` — SessionStore + init_session_store（~540 行）

## 当前结构

```
L1-25     imports + 常量
L26-234   class SharedMemory          ← 智能体间共享数据（内存/Redis/文件）
L236-761  class SessionStore          ← MySQL 会话持久化（消息历史、会话管理、自动压缩）
L762-777  init_session_store()        ← 初始化函数
L778-866  class MemoryManager         ← 门面类，组合 SharedMemory + SessionStore
```

职责非常清晰：SharedMemory 管智能体间数据传递，SessionStore 管 MySQL 会话持久化。

## 拆分方案

### 1. `core/session_store.py` (~540 行)

移入：
- `class SessionStore`（L236-761，含所有方法）
- `def init_session_store()`（L762-777）
- 必要 import: `pymysql`, `PooledDB`, `json`, `time`, `settings`, `get_logger`

### 2. `core/memory.py` 瘦主文件 (~330 行)

保留：
- `class SharedMemory`（L26-234）
- `class MemoryManager`（L778-866）
- 常量: `_LARGE_DATA_THRESHOLD`, `_SHARED_DATA_DIR`
- 模块级单例: `memory_manager = MemoryManager()`

添加 import：
```python
from marsagent.core.session_store import SessionStore, init_session_store
```

MemoryManager 内部引用 `SessionStore` 和 `init_session_store` 不变。

## 外部引用检查

需要确认哪些文件 import 了 memory.py 中的符号：

```bash
grep -rn "from marsagent.core.memory import\|from marsagent.core import memory" marsagent/ --include="*.py"
```

预期大部分文件只 import `memory_manager`，少数可能 import `init_session_store`。

- `memory_manager` → 保留在 `core/memory.py`，无需改
- `init_session_store` → 从 `core/memory.py` 重新导出：
  ```python
  from marsagent.core.session_store import SessionStore, init_session_store  # noqa: F401
  ```
  这样外部 `from marsagent.core.memory import init_session_store` 仍然有效。

## 执行步骤

### Step 1: 创建 `core/session_store.py`

```python
"""会话持久化存储：基于 MySQL 的消息历史管理、会话列表、自动压缩。"""

from __future__ import annotations

import json
import time
from typing import Any

import pymysql
from dbutils.pooled_db import PooledDB

from marsagent.config.settings import settings
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)


class SessionStore:
    # ... 完整移入
    pass


def init_session_store() -> None:
    # ... 完整移入
    pass
```

### Step 2: 修改 `core/memory.py`

- 删除 `class SessionStore` 和 `def init_session_store()` 的定义
- 删除 `pymysql` 和 `PooledDB` 的 import（SharedMemory 不需要）
- 添加：
  ```python
  from marsagent.core.session_store import SessionStore, init_session_store  # noqa: F401
  ```
- `MemoryManager.__init__` 中的 `self.session_store = SessionStore()` 不变（通过 import 可用）

## 验证

```bash
cd "/Users/mars/Vibe Coding/Cursor/MarsAgent"

python3 -c "import marsagent.main"
python3 -c "from marsagent.core.memory import memory_manager, init_session_store; print('ok')"
python3 -c "from marsagent.core.session_store import SessionStore; print('ok')"
python -m pytest tests/ -x -q

wc -l marsagent/core/memory.py marsagent/core/session_store.py
```

## git commit

`refactor: extract SessionStore from memory.py into session_store.py`
