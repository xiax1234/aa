from marsagent.agents.report_agent import ReportAgent


def test_report_agent_capabilities():
    agent = ReportAgent()
    caps = agent.get_capabilities()
    assert caps


def test_render_markdown_contains_title():
    agent = ReportAgent()
    content = {"title": "周报", "summary": "一切正常", "sections": []}
    md = agent._render_markdown(content)
    assert "# 周报" in md


def test_render_html_fallback_basic():
    agent = ReportAgent()
    html = agent._render_html_fallback("# 标题\n\n内容")
    assert "<html" in html.lower()


def test_render_html_basic():
    agent = ReportAgent()
    html = agent._render_html("# 标题\n\n内容")
    assert "<html" in html.lower()


async def test_report_health_check():
    agent = ReportAgent()
    assert await agent.health_check() is True
