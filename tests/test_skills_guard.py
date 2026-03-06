from __future__ import annotations

import pytest

from marsagent.core.skills_guard import detect_skill_conflicts, validate_skill_conflicts


def test_skills_guard_detects_duplicate_name():
    issues = detect_skill_conflicts(
        [
            {"name": "客户查询", "instructions": "查询客户信息"},
            {"name": "客户查询", "instructions": "查询客户历史"},
        ]
    )
    assert any("SKILL_NAME_DUPLICATE" in x for x in issues)


def test_skills_guard_detects_read_write_conflict():
    issues = detect_skill_conflicts(
        [
            {"name": "客户记录查询", "instructions": "查询 客户 记录 列表"},
            {"name": "客户记录删除", "instructions": "删除 客户 记录 并提交"},
        ]
    )
    assert any("SKILL_INTENT_CONFLICT" in x for x in issues)


def test_skills_guard_detects_high_risk_write_conflict():
    issues = detect_skill_conflicts(
        [
            {"name": "订单删除A", "instructions": "删除 订单 记录", "requires_confirmation": False},
            {"name": "订单删除B", "instructions": "删除 订单 数据", "requires_confirmation": False},
        ]
    )
    assert any("SKILL_HIGH_RISK_CONFLICT" in x for x in issues)


def test_skills_guard_validate_ok_for_non_conflict():
    validate_skill_conflicts(
        [
            {"name": "客户查询", "instructions": "查询客户数据"},
            {"name": "报表分析", "instructions": "汇总并分析销售趋势"},
        ]
    )


def test_skills_guard_validate_raises_on_conflict():
    with pytest.raises(ValueError):
        validate_skill_conflicts(
            [
                {"name": "客户查询", "instructions": "查询客户"},
                {"name": "客户查询", "instructions": "查询客户历史"},
            ]
        )
