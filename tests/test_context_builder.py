"""context_builder 单元测试。"""

from marsagent.core.context_builder import build_execution_summary, build_structured_history


def test_build_execution_summary_with_step_data() -> None:
    msg = {
        "role": "assistant",
        "content": "查询完成",
        "metadata": {
            "intent": "query",
            "execution_steps": [
                {"status": "running", "agent": "db_agent"},
                {
                    "status": "done",
                    "agent": "db_agent",
                    "data": {
                        "sql": "SELECT * FROM invoices",
                        "columns": ["id", "amount"],
                        "row_count": 12,
                    },
                },
            ],
        },
    }
    summary = build_execution_summary(msg)
    assert summary["agent_name"] == "db_agent"
    assert summary["data_schema"]["row_count"] == 12
    assert "SELECT" in summary["sql"]


def test_build_execution_summary_fallback_from_agent_results() -> None:
    msg = {
        "role": "assistant",
        "content": "完成",
        "metadata": {
            "agent_results": {
                "step1": {
                    "agent_name": "apaas_agent",
                    "metadata": {"sql": "SELECT 1"},
                }
            }
        },
    }
    summary = build_execution_summary(msg)
    assert summary["agent_name"] == "apaas_agent"
    assert summary["sql"] == "SELECT 1"


def test_build_structured_history_empty() -> None:
    out = build_structured_history([])
    assert out["history_text"] == ""
    assert out["last_execution"] is None
    assert out["turn_count"] == 0


def test_build_structured_history_with_last_execution_marker() -> None:
    msgs = [
        {"role": "user", "content": "查一下开票"},
        {
            "role": "assistant",
            "content": "查到了 40 行",
            "metadata": {
                "intent": "开票查询",
                "execution_steps": [
                    {
                        "status": "done",
                        "agent": "apaas_agent",
                        "data": {"row_count": 40, "columns": ["付款状态", "金额"]},
                    }
                ],
            },
        },
    ]
    out = build_structured_history(msgs)
    assert "assistant:" in out["history_text"]
    assert "[上轮执行:" in out["history_text"]
    assert isinstance(out["last_execution"], dict)
    assert out["last_execution"]["agent_name"] == "apaas_agent"


def test_build_structured_history_max_turns() -> None:
    msgs = [{"role": "user", "content": f"msg-{i}"} for i in range(20)]
    out = build_structured_history(msgs, max_turns=5)
    assert out["turn_count"] == 5
    assert "msg-19" in out["history_text"]
