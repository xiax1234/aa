# Task 02: 拆分 orchestrator.py → 4 个模块

> 风险: 高 | 预估: 2-3h | 纯重构，不改业务逻辑
> ⚠️ 这是核心编排文件，拆完必须充分测试

## 目标

将 `marsagent/core/orchestrator.py`（2018 行）拆分为 4 个文件，主文件控制在 ~800 行以内。

## 当前结构分析（按行号）

```
L1-42     imports + 常量 (ROLE_LABELS, ERROR_*)
L43-52    _run_agent_with_llm_context
L53-82    _normalize_tool_contract
L83-92    get_current_tracer / _step_source
L93-120   _is_retryable_error
L121-183  _detect_todo_navigate_to + _build_apaas_todo_browser_fallback_plan  ← aPaaS 特有
L184-289  _build_primary_direct_response / _looks_like_fabricated_empty_plan_summary / _extract_json_obj / _collect_filtered_rows / _looks_like_direct_query_request
L289-340  _should_run_llm_first_gate / _has_followup_reuse_signal / _build_gate_history_excerpt
L340-380  _llm_first_gate_response                                            ← LLM 门控
L381-479  _extract_image_attachments / _handle_image_with_vision              ← Vision
L480-657  intent_node                                                         ← 核心节点
L658-991  execute_node                                                        ← 核心节点
L992-1247 merge_node                                                          ← 核心节点
L1248-1355 quality_check_node                                                 ← 核心节点
L1356-1393 should_execute / should_replan / build_orchestrator_graph           ← 图构建
L1394-1569 run_orchestrator (含内部辅助函数)                                    ← 入口
```

## 拆分方案

### 1. `core/orchestrator_helpers.py` (~300 行)

纯函数辅助工具，无状态，易测试：
- `_is_retryable_error`
- `_build_primary_direct_response`
- `_looks_like_fabricated_empty_plan_summary`
- `_extract_json_obj`
- `_collect_filtered_rows_from_previous_query_data`
- `_looks_like_direct_query_request`
- `_should_run_llm_first_gate`
- `_has_followup_reuse_signal`
- `_build_gate_history_excerpt`
- `_normalize_tool_contract`
- `_step_source`
- 常量: `ROLE_LABELS`, `ERROR_*`

### 2. `core/llm_gate.py` (~100 行)

LLM 门控逻辑：
- `_llm_first_gate_response`

### 3. `core/vision_handler.py` (~120 行)

图片/Vision 处理：
- `_extract_image_attachments`
- `_handle_image_with_vision`（含内部 `_resolve_vision_cfg`, `_try_local_upload_path`）

### 4. `core/apaas_fallback.py` (~80 行)

aPaaS 待办降级策略（从通用编排器中移出业务逻辑）：
- `_detect_todo_navigate_to`
- `_build_apaas_todo_browser_fallback_plan`

### 5. `core/orchestrator.py` 瘦主文件 (~800 行)

保留：
- `_run_agent_with_llm_context`
- `get_current_tracer` / `_current_tracer`
- `intent_node` (~180 行)
- `execute_node` (~330 行)
- `merge_node` (~260 行)
- `quality_check_node` (~110 行)
- `should_execute` / `should_replan`
- `build_orchestrator_graph`
- `run_orchestrator`

从子模块 import 所需函数。

## 执行步骤

### Step 1: 创建 `core/orchestrator_helpers.py`

```python
"""编排器辅助函数：纯函数工具集，无状态依赖。"""

from __future__ import annotations

import json
import re
from typing import Any

from marsagent.config.settings import settings
from marsagent.models.agent_models import AgentResult
from marsagent.models.task_models import StepRole, TaskPlan

# ... 移入上述函数和常量
```

### Step 2: 创建 `core/llm_gate.py`

```python
"""LLM 门控：对简短/闲聊消息直接用 LLM 回复，跳过编排。"""

from __future__ import annotations

from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from marsagent.config.llm_config import get_llm
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

# 移入 _llm_first_gate_response
```

### Step 3: 创建 `core/vision_handler.py`

```python
"""图片附件处理：Vision 模型调用。"""

from __future__ import annotations

import os
import pathlib
from typing import Any

from marsagent.core.state import OrchestratorState
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

# 移入 _extract_image_attachments, _handle_image_with_vision
```

### Step 4: 创建 `core/apaas_fallback.py`

```python
"""aPaaS 待办降级策略：当 API 不可用时构建浏览器抓取计划。"""

from __future__ import annotations

from typing import Any

from marsagent.models.agent_models import AgentResult
from marsagent.models.task_models import (
    Confidence, PlanStrategy, StepRole, TaskPlan, TaskStep,
)

# 移入 _detect_todo_navigate_to, _build_apaas_todo_browser_fallback_plan
```

### Step 5: 修改 `core/orchestrator.py`

在文件头部添加 import：
```python
from marsagent.core.orchestrator_helpers import (
    ROLE_LABELS,
    ERROR_DEP_FAILED, ERROR_DEP_SKIPPED, ERROR_AGENT_TIMEOUT,
    ERROR_AGENT_EXCEPTION, ERROR_AGENT_NOT_FOUND, ERROR_INSTANCE_NOT_FOUND,
    _is_retryable_error, _build_primary_direct_response,
    _looks_like_fabricated_empty_plan_summary, _extract_json_obj,
    _collect_filtered_rows_from_previous_query_data,
    _looks_like_direct_query_request, _should_run_llm_first_gate,
    _has_followup_reuse_signal, _build_gate_history_excerpt,
    _normalize_tool_contract, _step_source,
)
from marsagent.core.llm_gate import _llm_first_gate_response
from marsagent.core.vision_handler import _extract_image_attachments, _handle_image_with_vision
from marsagent.core.apaas_fallback import _build_apaas_todo_browser_fallback_plan
```

删除已移出的函数定义，保留核心节点和图构建。

## 验证

```bash
cd "/Users/mars/Vibe Coding/Cursor/MarsAgent"

# 1. 导入检查
python3 -c "import marsagent.main"
python3 -c "from marsagent.core.orchestrator import build_orchestrator_graph, run_orchestrator; print('ok')"

# 2. 跑测试
python -m pytest tests/ -x -q

# 3. 行数检查
wc -l marsagent/core/orchestrator.py marsagent/core/orchestrator_helpers.py marsagent/core/llm_gate.py marsagent/core/vision_handler.py marsagent/core/apaas_fallback.py
```

## 注意事项

- `execution_tracer.py` 已经独立存在（52 行），不需要再拆
- `_current_tracer` 全局变量和 `get_current_tracer()` 保留在主文件中（被 `run_orchestrator` 直接操作）
- `intent_node` / `execute_node` / `merge_node` 内部引用辅助函数时，通过 import 调用
- `run_orchestrator` 内部的嵌套函数（`_normalize_charts`, `_dump_agent_results`, `_is_capability_question`, `_pick_agent_for_capability_question`, `_is_explicit_openclaw_dispatch`）保留在主文件中，因为它们与 `run_orchestrator` 紧密耦合
- git commit: `refactor: extract helpers/llm_gate/vision/apaas_fallback from orchestrator.py`
