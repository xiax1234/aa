from marsagent.core.orchestrator_helpers import (
    _extract_json_obj,
    _has_followup_reuse_signal,
    _inject_skill_context,
    _is_retryable_error,
    _looks_like_direct_query_request,
    _looks_like_fabricated_empty_plan_summary,
    _render_prompt_vars,
)


def test_is_retryable_error_timeout() -> None:
    assert _is_retryable_error("timeout", "AGENT_TIMEOUT") is True


def test_is_retryable_error_not_found() -> None:
    assert _is_retryable_error("数据源不存在") is False


def test_is_retryable_error_permission() -> None:
    assert _is_retryable_error("无权限访问") is False


def test_is_retryable_error_apaas_todo() -> None:
    assert _is_retryable_error("todo api", "APAAS_TODO_API_UNAVAILABLE") is False


def test_extract_json_obj_clean() -> None:
    result = _extract_json_obj('{"key": "value"}')
    assert result == {"key": "value"}


def test_extract_json_obj_embedded() -> None:
    result = _extract_json_obj('some text {"key": 1} more text')
    assert result == {"key": 1}


def test_extract_json_obj_none() -> None:
    assert _extract_json_obj("no json here") is None
    assert _extract_json_obj("") is None


def test_fabricated_summary_positive() -> None:
    assert _looks_like_fabricated_empty_plan_summary("基于返回的数据如下") is True


def test_fabricated_summary_negative() -> None:
    assert _looks_like_fabricated_empty_plan_summary("未执行任何查询") is False


def test_direct_query_request_yes() -> None:
    assert _looks_like_direct_query_request("查询一下销售数据") is True


def test_direct_query_request_no() -> None:
    assert _looks_like_direct_query_request("你好") is False


def test_followup_reuse_signal() -> None:
    assert _has_followup_reuse_signal("基于上面的数据再分析一下") is True


def test_render_prompt_vars() -> None:
    text = "来源: {{数据源列表}}; 系统: {{aPaaS系统}}; 用户: {{当前用户}}"
    out = _render_prompt_vars(
        text,
        {"bound_datasources": ["ds1"], "bound_apaas": ["apaas-1"]},
        session_id="u001",
    )
    assert "ds1" in out
    assert "apaas-1" in out
    assert "u001" in out


def test_inject_skill_context_with_instructions_examples_and_bindings() -> None:
    instruction = "请帮我查开票数据"
    cfg = {
        "skills": [
            {
                "name": "开票查询",
                "description": "查询已开票明细",
                "instructions": "先筛选付款状态=已开票",
                "examples": [{"user": "查本月已开票", "assistant": "按已开票筛选"}],
                "bindings": [{"type": "datasource", "id": "ds-invoice"}],
            }
        ],
        "datasource_notes": {"ds-invoice": "这个源优先看付款状态字段"},
    }
    out, used = _inject_skill_context(instruction, cfg, session_id="sid-x")
    assert "技能执行上下文" in out
    assert "开票查询" in out
    assert "先筛选付款状态=已开票" in out
    assert "datasource:ds-invoice" in out
    assert used == ["开票查询"]
