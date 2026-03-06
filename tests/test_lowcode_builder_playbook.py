from __future__ import annotations

from marsagent.core.lowcode_builder_playbook import (
    build_crm_blueprint,
    build_lowcode_crm_skills,
    lowcode_development_tasks,
    lowcode_learning_tasks,
    render_crm_blueprint_markdown,
)


def test_lowcode_tasks_are_not_empty() -> None:
    learn = lowcode_learning_tasks()
    dev = lowcode_development_tasks()
    assert len(learn) >= 3
    assert len(dev) >= 3
    assert any("SOP" in i["source"] or "十步法" in i["title"] for i in learn)


def test_build_lowcode_crm_skills_contains_core_items() -> None:
    skills = build_lowcode_crm_skills()
    names = {s.get("name") for s in skills}
    assert "低代码需求澄清" in names
    assert "CRM 数据模型设计" in names
    assert "CRM 表单与列表构建" in names
    assert "CRM 流程编排" in names
    assert "CRM 权限治理" in names
    assert "CRM 自检与回归测试" in names


def test_crm_blueprint_extracts_month_focus() -> None:
    bp = build_crm_blueprint("帮我搭建CRM，重点看2026年2月预计开票")
    assert bp["project"]["month_focus"] == "2026-02"
    md = render_crm_blueprint_markdown(bp)
    assert "低代码 CRM 示例系统" in md
    assert "时间焦点：2026-02" in md
    assert "### 3. 流程" in md
