# Task 03: planner.py prompt 模板外置

> 风险: 低 | 预估: 1h | 纯重构

## 目标

将 `marsagent/core/planner.py`（1108 行）中的大段 prompt 模板字符串抽到 `core/prompts/planner_prompts.py`，planner.py 只保留规划逻辑函数。预期 planner.py 降到 ~500 行。

## 当前 prompt 分布

- L22-82: `PLANNER_SYSTEM_PROMPT_INSTANCES_ONLY` — 约 60 行的多行字符串
- L83: `PLANNER_NO_INSTANCES_MESSAGE` 等常量（5 个）

planner.py 的 prompt 模板占了 ~60 行，加上常量 ~10 行。但真正让文件膨胀的是大量规则驱动的规划函数。prompt 外置后文件仍会有 ~1000 行，所以同时把以下纯工具函数也移出。

## 拆分方案

### 1. `core/prompts/planner_prompts.py` (~80 行)

移入：
- `PLANNER_SYSTEM_PROMPT_INSTANCES_ONLY`
- `PLANNER_NO_INSTANCES_MESSAGE`
- `PLANNER_NO_INSTANCES_CODE`
- `PLANNER_NO_EXECUTED_STEP_MESSAGE`
- `PLANNER_NO_EXECUTED_STEP_CODE`
- `PLANNER_MISSING_REQUIRED_FIELDS_CODE`
- `PLANNER_SCHEMA_INVALID_CODE`
- `PLANNER_JSON_INVALID_CODE`
- `PLANNER_INVALID_INSTANCE_FILTERED_CODE`

### 2. `core/planner_utils.py` (~400 行)

移入纯工具/检测函数：
- `_extract_month_window`
- `_detect_apaas_business_line`
- `_extract_structured_fields`
- `_extract_missing_required_fields`
- `_has_required_field`
- `_match_rule`
- `_SafeFormatDict`
- `_render_template`
- `_is_follow_up_analysis_request`
- `_has_session_reuse_signal`
- `_is_analysis_only_request`
- `_has_breakout_signal`
- `_needs_conflict_clarification`
- `_available_sources_from_instances`

### 3. `core/planner.py` 瘦主文件 (~550 行)

保留：
- `PlannerStepRaw`, `PlannerOutputRaw` 模型
- `_fallback_plan`
- `_get_published_instances`, `_format_skills`, `_build_instances_only_capabilities`
- `_build_rule_driven_plan`
- `_pick_instance_by_type`
- `_build_queryframe_plan`
- `_build_followup_reuse_plan`
- `plan_task` — 主入口

从子模块 import prompt 常量和工具函数。

## 目录结构

```
marsagent/core/
├── prompts/
│   ├── __init__.py
│   └── planner_prompts.py    # prompt 模板 + 常量
├── planner_utils.py           # 纯工具函数
└── planner.py                 # 瘦主文件
```

## 执行步骤

### Step 1: 创建 `core/prompts/__init__.py`

```python
"""Prompt 模板集合。"""
```

### Step 2: 创建 `core/prompts/planner_prompts.py`

将 `PLANNER_SYSTEM_PROMPT_INSTANCES_ONLY` 和所有 `PLANNER_*` 常量移入。

### Step 3: 创建 `core/planner_utils.py`

将上述纯工具函数移入。注意保留必要的 import（`re`, `json`, `settings` 等）。

### Step 4: 修改 `core/planner.py`

头部添加：
```python
from marsagent.core.prompts.planner_prompts import (
    PLANNER_SYSTEM_PROMPT_INSTANCES_ONLY,
    PLANNER_NO_INSTANCES_MESSAGE, PLANNER_NO_INSTANCES_CODE,
    PLANNER_NO_EXECUTED_STEP_MESSAGE, PLANNER_NO_EXECUTED_STEP_CODE,
    PLANNER_MISSING_REQUIRED_FIELDS_CODE,
    PLANNER_SCHEMA_INVALID_CODE, PLANNER_JSON_INVALID_CODE,
    PLANNER_INVALID_INSTANCE_FILTERED_CODE,
)
from marsagent.core.planner_utils import (
    _extract_month_window, _detect_apaas_business_line,
    _extract_structured_fields, _extract_missing_required_fields,
    _has_required_field, _match_rule, _render_template,
    _is_follow_up_analysis_request, _has_session_reuse_signal,
    _is_analysis_only_request, _has_breakout_signal,
    _needs_conflict_clarification, _available_sources_from_instances,
)
```

## 验证

```bash
cd "/Users/mars/Vibe Coding/Cursor/MarsAgent"

python3 -c "import marsagent.main"
python3 -c "from marsagent.core.planner import plan_task; print('ok')"
python -m pytest tests/ -x -q

wc -l marsagent/core/planner.py marsagent/core/planner_utils.py marsagent/core/prompts/planner_prompts.py
```

## git commit

`refactor: extract planner prompts and utils from planner.py`
