# Task 01: 拆分 apaas_agent.py → 4 个模块

> 风险: 中 | 预估: 2-3h | 纯重构，不改业务逻辑

## 目标

将 `marsagent/agents/apaas_agent.py`（2371 行）拆分为 4 个文件，每个文件不超过 600 行。

## 当前结构分析

文件中的函数/方法按职责可分为 4 组：

### 1. Agent 主类 + execute 入口 → `agents/apaas/agent.py`

保留：
- 模块级函数: `register_apaas_system`, `_get_apaas_systems`, `_create_client`
- `class APaaSAgent` 主类定义（name, description, `__init__`, `get_capabilities`, `_execute`, `health_check`）
- 缓存方法: `_cache_get`, `_cache_put`
- 系统匹配: `_match_system`, `_pick_system_by_menu_keywords`, `_pick_system_by_explicit_mention`
- 实例配置/绑定相关逻辑

从其他子模块 import 需要的工具函数。

### 2. 菜单模糊匹配 + 路由 → `agents/apaas/menu_matcher.py`

提取为独立函数（不再是 APaaSAgent 的方法）：
- `iter_menus(menus)` — 递归遍历菜单树
- `apply_allowed_menu_scope(all_menus, allowed_menus)`
- `resolve_menus_from_keywords(all_menus, keywords)` — 含内部 `score_one`, `pick_best`
- `is_menu_confirmation_needed(instruction, explicit_menu, resolved, suggestions)`
- `build_menu_confirmation_text(explicit_menu, requested_keywords, resolved, suggestions, available_menus)`
- `split_keywords(keywords)`
- `guess_menu_keywords_from_instruction(instruction)`
- `extract_explicit_menu_hint(instruction)`
- `extract_direct_menu_reply(instruction, menus)`
- `extract_menu_keyword_llm(instruction)` — 原 `_extract_menu_keywords_llm`
- `flatten_menu_names(menus, depth)`

### 3. aPaaS REST API 封装 → `agents/apaas/api_client.py`

提取：
- `query_form_data_limited(client, form_id, menu_id, ...)` — 原 `_query_form_data_limited`
- `extract_and_apply_filter(instruction, fields, rows)` — 原 `_extract_and_apply_filter`
- `apply_single_filter(rows, field, op, value)` — 原 `_apply_single_filter`
- `apply_deterministic_filters(instruction, rows)` — 原 `_apply_deterministic_filters`
- `choose_existing_field(rows, candidates)` — 原 `_choose_existing_field`
- `extract_tab_hint(instruction, menu_name)` — 原 `_extract_tab_hint`

### 4. 数据解析 + 图表 + 摘要生成 → `agents/apaas/data_parser.py`

提取：
- `convert_value(val)` — 原 `_convert_value`
- `convert_rows(raw_rows, field_map)` — 原 `_convert_rows`
- `convert_rows_generic(raw_rows)` — 原 `_convert_rows_generic`
- `normalize_todo_rows(rows, menu_name)` — 原 `_normalize_todo_rows`
- `pick_first(row, keys)` — 原 `_pick_first`
- `parse_date_any(val)` — 原 `_parse_date_any`
- `extract_year_month_hint(instruction)` — 原 `_extract_year_month_hint`
- `month_range(year, month)` — 原 `_month_range`
- `is_invoice_plan_question(instruction)` — 原 `_is_invoice_plan_question`
- `filter_invoice_plan_rows(rows, year, month, ...)` — 原 `_filter_invoice_plan_rows`
- `pick_invoice_columns(rows)` — 原 `_pick_invoice_columns`
- `to_markdown_table(rows, columns)` — 原 `_to_markdown_table`
- `wants_table_output(instruction)` — 原 `_wants_table_output`
- `extract_max_rows_from_text(instruction)` — 原 `_extract_max_rows_from_text`
- `is_howto_query(instruction)` — 原 `_is_howto_query`
- `is_open_document_request(instruction)` — 原 `_is_open_document_request`
- `extract_open_record_hint(instruction)` — 原 `_extract_open_record_hint`
- `extract_open_index_hint(instruction)` — 原 `_extract_open_index_hint`
- `to_abs_http_url(raw_url, system_url)` — 原 `_to_abs_http_url`
- `pick_row_open_url(row, system_url)` — 原 `_pick_row_open_url`
- `build_open_actions_from_results(instruction, system_url, per_menu, ...)` — 原 `_build_open_actions_from_results`
- `extract_previous_apaas_menus(context, system_id)` — 原 `_extract_previous_apaas_menus`
- `generate_multi_menu_summary(instruction, system_name, per_menu, ...)` — 原 `_generate_multi_menu_summary`
- `build_todo_menu_summary(instruction, system_name, per_menu, ...)` — 原 `_build_todo_menu_summary`
- `build_invoice_plan_table_summary(instruction, system_name, per_menu)` — 原 `_build_invoice_plan_table_summary`
- `generate_summary(instruction, menu_name, total, rows, ...)` — 原 `_generate_summary`

## 目录结构

```
marsagent/agents/apaas/
├── __init__.py          # 导出 APaaSAgent + register_apaas_system
├── agent.py             # APaaSAgent 主类 (~500行)
├── menu_matcher.py      # 菜单匹配逻辑 (~350行)
├── api_client.py        # API查询+过滤 (~300行)
└── data_parser.py       # 数据解析+摘要 (~700行，可接受)
```

## 执行步骤

### Step 1: 创建目录和 `__init__.py`

```bash
mkdir -p marsagent/agents/apaas
```

`marsagent/agents/apaas/__init__.py`:
```python
"""aPaaS 低代码平台智能体包。"""

from marsagent.agents.apaas.agent import APaaSAgent, register_apaas_system

__all__ = ["APaaSAgent", "register_apaas_system"]
```

### Step 2: 创建 `menu_matcher.py`

将上述"菜单模糊匹配"组的所有函数移入。去掉 `self` 参数（原来是 `@staticmethod` 或 `@classmethod` 的直接变成模块级函数）。保留原有 import（`re`, `difflib`, `json`, `get_llm`, `HumanMessage` 等）。

### Step 3: 创建 `api_client.py`

将"API 封装"组的函数移入。注意 `_extract_and_apply_filter` 是 async 方法，需要保留 async。`STAGE_TERMS` 常量也移到这里（`apply_deterministic_filters` 用到）。

### Step 4: 创建 `data_parser.py`

将"数据解析"组的函数移入。`OPEN_URL_KEYS` 常量移到这里。

### Step 5: 重写 `agent.py`

APaaSAgent 类中的 `_execute` 方法调用子模块函数时，改为：
```python
from marsagent.agents.apaas.menu_matcher import (
    iter_menus, apply_allowed_menu_scope, resolve_menus_from_keywords,
    is_menu_confirmation_needed, build_menu_confirmation_text,
    split_keywords, guess_menu_keywords_from_instruction,
    extract_explicit_menu_hint, extract_direct_menu_reply,
    extract_menu_keyword_llm,
)
from marsagent.agents.apaas.api_client import (
    query_form_data_limited, extract_and_apply_filter,
    apply_deterministic_filters, extract_tab_hint,
)
from marsagent.agents.apaas.data_parser import (
    convert_rows, convert_rows_generic, convert_value,
    normalize_todo_rows, is_howto_query, extract_max_rows_from_text,
    extract_year_month_hint, month_range, is_invoice_plan_question,
    filter_invoice_plan_rows, wants_table_output,
    generate_multi_menu_summary, build_open_actions_from_results,
    extract_previous_apaas_menus, is_open_document_request,
)
```

### Step 6: 保持向后兼容

原 `marsagent/agents/apaas_agent.py` 改为薄代理文件：
```python
"""向后兼容：原 apaas_agent.py 的所有公开符号从新包重新导出。"""
from marsagent.agents.apaas import APaaSAgent, register_apaas_system  # noqa: F401
```

这样其他文件（如 `routers/apaas.py`、`orchestrator.py`、测试文件）中的 `from marsagent.agents.apaas_agent import ...` 不会立即报错。

### Step 7: 更新 agent_registry 注册

确认 `@agent_registry.register` 装饰器仍在 `agent.py` 的 `APaaSAgent` 类上。`__init__.py` import 时会触发注册。

## 验证

```bash
cd "/Users/mars/Vibe Coding/Cursor/MarsAgent"

# 1. 导入检查
python3 -c "import marsagent.main"
python3 -c "from marsagent.agents.apaas import APaaSAgent; print(APaaSAgent.name)"
python3 -c "from marsagent.agents.apaas_agent import APaaSAgent; print('compat ok')"

# 2. 跑测试
python -m pytest tests/ -x -q

# 3. 行数检查（每个文件不超过 700 行）
wc -l marsagent/agents/apaas/*.py
```

## 注意事项

- `TODO_MENU_TYPES` 已经从 `marsagent.core.apaas_skills` import，不需要改
- `_create_client` 依赖 `query_apaas.APaaSClient`（通过 sys.path hack），这个 hack 保留在 `agent.py` 中
- `auto_chart_from_data`, `create_table_chart` 的 import 保留在 `agent.py`（`_execute` 中直接用到）和 `data_parser.py`（摘要生成用到）
- 拆分后 git commit: `refactor: split apaas_agent.py into apaas/ package (4 modules)`
