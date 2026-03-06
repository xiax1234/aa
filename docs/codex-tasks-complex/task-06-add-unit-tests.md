# Task 06: 核心辅助函数补单元测试

> 风险: 低 | 预估: 2-3h | 不改业务代码，只加测试

## 目标

为拆分后的纯函数模块补充单元测试，优先覆盖无外部依赖的确定性函数。

## 测试文件规划

### 1. `tests/test_apaas_menu_matcher.py` — 菜单匹配

测试函数（来自 Task 01 拆分后的 `agents/apaas/menu_matcher.py`）：

```python
# split_keywords
def test_split_keywords_basic():
    assert split_keywords(["商机、项目收入管理"]) == ["商机", "项目收入管理"]

def test_split_keywords_dedup():
    assert split_keywords(["商机", "商机"]) == ["商机"]

def test_split_keywords_strip_suffix():
    # "商机的数据" → "商机"
    assert split_keywords(["商机的数据"]) == ["商机"]

def test_split_keywords_max_6():
    result = split_keywords(["a、b、c、d、e、f、g、h"])
    assert len(result) <= 6

# guess_menu_keywords_from_instruction
def test_guess_menu_keywords_todo():
    result = guess_menu_keywords_from_instruction("帮我查一下待办")
    assert "我的待办" in result

def test_guess_menu_keywords_invoice():
    result = guess_menu_keywords_from_instruction("查一下预计开票数据")
    assert "项目收入管理" in result

# extract_explicit_menu_hint
def test_extract_explicit_menu_hint_found():
    assert extract_explicit_menu_hint('仅查询「商机管理」菜单') == "商机管理"

def test_extract_explicit_menu_hint_none():
    assert extract_explicit_menu_hint("帮我查数据") == ""

# iter_menus
def test_iter_menus_flat():
    menus = [{"menuName": "A"}, {"menuName": "B", "children": [{"menuName": "C"}]}]
    result = iter_menus(menus)
    assert len(result) == 3

# resolve_menus_from_keywords
def test_resolve_menus_exact_match():
    menus = [{"menuName": "商机管理", "id": "1", "formId": "f1"}]
    resolved, missing, suggestions = resolve_menus_from_keywords(menus, ["商机"])
    assert len(resolved) == 1
    assert resolved[0][1]["menuName"] == "商机管理"

def test_resolve_menus_missing():
    menus = [{"menuName": "商机管理", "id": "1", "formId": "f1"}]
    resolved, missing, suggestions = resolve_menus_from_keywords(menus, ["不存在的菜单xyz"])
    assert "不存在的菜单xyz" in missing
```

### 2. `tests/test_apaas_data_parser.py` — 数据解析

测试函数（来自 `agents/apaas/data_parser.py`）：

```python
# extract_year_month_hint
def test_extract_year_month_hint_explicit():
    assert extract_year_month_hint("2026年2月") == (2026, 2)

def test_extract_year_month_hint_relative():
    # "本月" → 当前年月
    result = extract_year_month_hint("本月数据")
    assert result is not None
    assert result[1] == date.today().month

def test_extract_year_month_hint_none():
    assert extract_year_month_hint("查一下商机") is None

# month_range
def test_month_range_feb():
    start, end = month_range(2026, 2)
    assert start == "2026-02-01"
    assert end == "2026-02-28"

# is_invoice_plan_question
def test_is_invoice_plan_question_yes():
    assert is_invoice_plan_question("2月预计开票清单") is True

def test_is_invoice_plan_question_no():
    assert is_invoice_plan_question("查一下商机") is False

# parse_date_any
def test_parse_date_any_string():
    dt = parse_date_any("2026-02-18")
    assert dt is not None
    assert dt.year == 2026

def test_parse_date_any_timestamp_ms():
    # 2026-01-01 00:00:00 UTC ≈ 1767225600000 ms
    dt = parse_date_any(1767225600000)
    assert dt is not None
    assert dt.year >= 2025

def test_parse_date_any_none():
    assert parse_date_any(None) is None
    assert parse_date_any("") is None

# to_markdown_table
def test_to_markdown_table_basic():
    rows = [{"名称": "A", "数量": 10}]
    result = to_markdown_table(rows, ["名称", "数量"])
    assert "| 名称 | 数量 |" in result
    assert "| A | 10 |" in result

def test_to_markdown_table_empty():
    assert to_markdown_table([], ["a"]) == "（无）"

# convert_value
def test_convert_value_dict_label():
    assert convert_value({"label": "已完成"}) == "已完成"

def test_convert_value_list():
    result = convert_value([{"label": "A"}, {"label": "B"}])
    assert "A" in result and "B" in result

def test_convert_value_none():
    assert convert_value(None) is None

# extract_max_rows_from_text
def test_extract_max_rows_from_text_found():
    assert extract_max_rows_from_text("前50条") == 50

def test_extract_max_rows_from_text_none():
    assert extract_max_rows_from_text("查一下数据") is None

# wants_table_output
def test_wants_table_output_yes():
    assert wants_table_output("请用表格输出") is True

def test_wants_table_output_no():
    assert wants_table_output("分析一下") is False

# is_howto_query
def test_is_howto_query_yes():
    assert is_howto_query("如何查询商机数据") is True

def test_is_howto_query_no():
    assert is_howto_query("帮我查一下商机") is False
```

### 3. `tests/test_orchestrator_helpers.py` — 编排器辅助函数

测试函数（来自 `core/orchestrator_helpers.py`）：

```python
# _is_retryable_error
def test_is_retryable_error_timeout():
    assert _is_retryable_error("timeout", "AGENT_TIMEOUT") is True

def test_is_retryable_error_not_found():
    assert _is_retryable_error("数据源不存在") is False

def test_is_retryable_error_permission():
    assert _is_retryable_error("无权限访问") is False

def test_is_retryable_error_apaas_todo():
    assert _is_retryable_error("todo api", "APAAS_TODO_API_UNAVAILABLE") is False

# _extract_json_obj
def test_extract_json_obj_clean():
    result = _extract_json_obj('{"key": "value"}')
    assert result == {"key": "value"}

def test_extract_json_obj_embedded():
    result = _extract_json_obj('some text {"key": 1} more text')
    assert result == {"key": 1}

def test_extract_json_obj_none():
    assert _extract_json_obj("no json here") is None
    assert _extract_json_obj("") is None

# _looks_like_fabricated_empty_plan_summary
def test_fabricated_summary_positive():
    assert _looks_like_fabricated_empty_plan_summary("基于返回的数据如下") is True

def test_fabricated_summary_negative():
    assert _looks_like_fabricated_empty_plan_summary("未执行任何查询") is False

# _looks_like_direct_query_request
def test_direct_query_request_yes():
    assert _looks_like_direct_query_request("查询一下销售数据") is True

def test_direct_query_request_no():
    assert _looks_like_direct_query_request("你好") is False

# _has_followup_reuse_signal
def test_followup_reuse_signal():
    # 具体关键词取决于实现，这里测试基本行为
    result = _has_followup_reuse_signal("基于上面的数据再分析一下")
    assert isinstance(result, bool)
```

### 4. `tests/test_planner_utils.py` — 规划器工具函数

测试函数（来自 `core/planner_utils.py`）：

```python
# _extract_month_window
def test_extract_month_window_explicit():
    result = _extract_month_window("2026年2月的数据")
    assert result is not None

# _detect_apaas_business_line
def test_detect_apaas_business_line():
    result = _detect_apaas_business_line("aPaaS业务线的收入")
    assert result is not None

# _is_follow_up_analysis_request
def test_is_follow_up_analysis():
    assert _is_follow_up_analysis_request("基于上面的结果再分析") is True
    assert _is_follow_up_analysis_request("查一下商机") is False

# _is_analysis_only_request
def test_is_analysis_only():
    assert _is_analysis_only_request("帮我分析一下趋势") is True

# _has_breakout_signal
def test_has_breakout_signal():
    assert _has_breakout_signal("换个话题") is True
    assert _has_breakout_signal("继续分析") is False
```

## 执行步骤

1. 等 Task 01-04 完成后再写测试（函数签名可能因拆分而变化）
2. 如果 Task 01-04 尚未完成，先基于当前代码写测试，import 路径用原始路径
3. 每个测试文件独立可运行

## 验证

```bash
cd "/Users/mars/Vibe Coding/Cursor/MarsAgent"

# 跑新增测试
python -m pytest tests/test_apaas_menu_matcher.py tests/test_apaas_data_parser.py tests/test_orchestrator_helpers.py tests/test_planner_utils.py -v

# 跑全量测试确认无回归
python -m pytest tests/ -x -q
```

## 注意事项

- 所有测试用例都是纯函数测试，不需要 mock 外部服务
- 如果某些函数内部调用了 `get_llm()`（如 `_extract_menu_keywords_llm`），跳过不测，或用 mock
- 优先测试确定性函数（输入→输出固定），这些是最有价值的回归保护
- git commit: `test: add unit tests for core helper functions`
