from __future__ import annotations

from marsagent.core.query_frame import build_query_frame


def test_query_frame_db_high_confidence() -> None:
    qf = build_query_frame(
        "在数据库里使用数字员工数据库数据源查询 employees 表前20行",
        available_sources=["db", "apaas", "rag"],
    )
    assert qf.source == "db"
    assert qf.confidence >= 0.72
    assert qf.datasource_hint == "数字员工数据库"
    assert qf.table_hint == "employees"
    assert qf.needs_clarification is False


def test_query_frame_rag_for_learning_question() -> None:
    qf = build_query_frame(
        "低代码如何学习？给我知识库里的实践方法",
        available_sources=["db", "apaas", "rag"],
    )
    assert qf.source == "rag"
    assert qf.confidence >= 0.72
    assert qf.needs_clarification is False


def test_query_frame_apaas_for_business_line_query() -> None:
    qf = build_query_frame(
        "帮我查aPaaS业务线2月份收入收款情况",
        available_sources=["db", "apaas", "rag"],
    )
    assert qf.source == "apaas"
    assert qf.confidence >= 0.72
    assert qf.needs_clarification is False


def test_query_frame_apaas_for_open_document_request() -> None:
    qf = build_query_frame(
        "帮我打开商机管理里约策德乐（上海）医药有限公司的单据详情",
        available_sources=["db", "apaas", "rag"],
    )
    assert qf.source == "apaas"
    assert qf.confidence >= 0.72
    assert qf.needs_clarification is False


def test_query_frame_conflict_should_clarify_once() -> None:
    qf = build_query_frame(
        "查一下这个月的数据",
        available_sources=["db", "apaas", "rag"],
    )
    assert qf.needs_clarification is True
    assert "查询哪个来源" in qf.clarification_question


def test_query_frame_lowcode_route() -> None:
    qf = build_query_frame(
        "请帮我用低代码搭建一个CRM系统",
        available_sources=["db", "apaas", "rag", "lowcode"],
    )
    assert qf.source == "lowcode"
    assert qf.confidence >= 0.72
    assert qf.needs_clarification is False
