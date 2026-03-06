"""报告生成智能体：自动生成带图表的分析报告（支持 Markdown / HTML / PDF）。"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from html import escape

from langchain_core.messages import HumanMessage

from marsagent.agents.base import BaseAgent
from marsagent.config.llm_config import get_llm
from marsagent.core.registry import agent_registry
from marsagent.models.agent_models import AgentCapability, AgentResult
from marsagent.models.task_models import AgentTask
from marsagent.tools.chart_tools import render_chart_to_image
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

REPORT_DIR = Path("reports")

# Jinja2 HTML 报告模板
HTML_REPORT_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>{{ title }}</title>
<style>
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
    max-width: 1000px; margin: 40px auto; padding: 0 24px;
    line-height: 1.8; color: #1a1a2e; background: #fafbfc;
  }
  .report-header {
    background: linear-gradient(135deg, #667eea, #764ba2);
    color: #fff; padding: 40px 32px; border-radius: 12px; margin-bottom: 32px;
  }
  .report-header h1 { font-size: 28px; margin-bottom: 8px; }
  .report-header .meta { font-size: 14px; opacity: 0.85; }
  .summary-box {
    background: #fff; border-left: 4px solid #667eea;
    padding: 20px 24px; border-radius: 8px; margin-bottom: 24px;
    box-shadow: 0 1px 3px rgba(0,0,0,.06);
  }
  .summary-box h2 { font-size: 18px; color: #667eea; margin-bottom: 8px; }
  .section {
    background: #fff; padding: 24px; border-radius: 8px;
    margin-bottom: 20px; box-shadow: 0 1px 3px rgba(0,0,0,.06);
  }
  .section h2 { font-size: 20px; color: #2d3748; margin-bottom: 12px; border-bottom: 2px solid #edf2f7; padding-bottom: 8px; }
  .section h3 { font-size: 16px; color: #4a5568; margin: 12px 0 8px; }
  table { width: 100%; border-collapse: collapse; margin: 16px 0; }
  th, td { border: 1px solid #e2e8f0; padding: 10px 12px; text-align: left; font-size: 14px; }
  th { background: #f7fafc; font-weight: 600; color: #4a5568; }
  tr:nth-child(even) { background: #f7fafc; }
  .chart-container { text-align: center; margin: 16px 0; }
  .chart-container img { max-width: 100%; border-radius: 8px; box-shadow: 0 2px 8px rgba(0,0,0,.08); }
  .data-source { font-size: 13px; color: #718096; margin-top: 24px; padding-top: 16px; border-top: 1px solid #e2e8f0; }
  .footer { text-align: center; font-size: 12px; color: #a0aec0; margin-top: 40px; padding: 20px 0; }
  ul, ol { padding-left: 20px; margin: 8px 0; }
  li { margin-bottom: 4px; }
  p { margin-bottom: 8px; }
  blockquote { border-left: 4px solid #667eea; padding: 8px 16px; margin: 12px 0; background: #f7fafc; color: #4a5568; }
</style>
</head>
<body>
  <div class="report-header">
    <h1>{{ title }}</h1>
    <div class="meta">生成时间: {{ timestamp }} | 生成方式: MarsAgent 自动分析报告</div>
  </div>

  <div class="summary-box">
    <h2>摘要</h2>
    <div>{{ summary }}</div>
  </div>

  {% for section in sections %}
  <div class="section">
    <h2>{{ section.title }}</h2>
    <div>{{ section.content }}</div>
    {% if section.chart_image %}
    <div class="chart-container">
      <img src="data:image/png;base64,{{ section.chart_image }}" alt="{{ section.title }} 图表">
    </div>
    {% endif %}
    {% if section.table %}
    <table>
      <thead><tr>{% for col in section.table.columns %}<th>{{ col }}</th>{% endfor %}</tr></thead>
      <tbody>
        {% for row in section.table.rows %}
        <tr>{% for cell in row %}<td>{{ cell }}</td>{% endfor %}</tr>
        {% endfor %}
      </tbody>
    </table>
    {% endif %}
  </div>
  {% endfor %}

  <div class="data-source">
    <strong>数据来源:</strong> {{ data_sources }}
  </div>

  <div class="footer">
    本报告由 MarsAgent 多智能体数据分析平台自动生成
  </div>
</body>
</html>"""

REPORT_MD_TEMPLATE = """# {title}

> 生成时间: {timestamp}
> 生成方式: MarsAgent 自动分析报告

---

## 摘要

{summary}

---

{sections}

---

## 数据来源

{data_sources}

---

*本报告由 MarsAgent 多智能体数据分析平台自动生成*
"""

SECTION_TEMPLATE = """## {title}

{content}

"""


@agent_registry.register
class ReportAgent(BaseAgent):
    """报告生成智能体。

    能力：
    - 整合多智能体分析结果
    - 自动生成 Markdown / HTML / PDF 报告
    - Jinja2 模板引擎 + 图表嵌入
    - 报告存储和版本管理
    """

    name = "report_agent"
    description = "报告生成智能体：自动生成带图表和文字分析的专业报告，支持 Markdown、HTML 和 PDF 格式"

    def get_capabilities(self) -> list[AgentCapability]:
        return [
            AgentCapability(
                name="报告生成",
                description="根据分析结果自动生成结构化的分析报告，支持 Markdown/HTML/PDF",
                input_types=["data", "chart", "summary"],
                output_types=["report", "file"],
                keywords=["报告", "报表", "导出", "PDF", "HTML", "总结", "生成报告"],
                priority=4,
            ),
        ]

    async def health_check(self) -> bool:
        """健康检查：验证报告输出目录可写。"""
        try:
            REPORT_DIR.mkdir(exist_ok=True)
            return REPORT_DIR.is_dir()
        except Exception:
            return False

    async def _execute(self, task: AgentTask) -> AgentResult:
        """执行报告生成任务。"""
        instruction = task.instruction
        context = task.context
        params = task.parameters

        title = params.get("title", "数据分析报告")
        report_format = params.get("format", "html")  # markdown | html | pdf

        # 收集分析结果
        sections_data = []
        data_sources = []
        charts_data = []

        for key, value in context.items():
            if isinstance(value, dict):
                if value.get("summary"):
                    section = {"title": key, "content": value["summary"]}
                    # 嵌入表格数据
                    if value.get("columns") and value.get("rows"):
                        section["table"] = {
                            "columns": value["columns"],
                            "rows": [[row.get(c, "") for c in value["columns"]] for row in value["rows"][:20]],
                        }
                    sections_data.append(section)
                if value.get("charts"):
                    charts_data.extend(value["charts"])
                if value.get("metadata", {}).get("datasource_id"):
                    data_sources.append(value["metadata"]["datasource_id"])
                elif value.get("metadata", {}).get("url"):
                    data_sources.append(value["metadata"]["url"])

        # 用 LLM 生成报告内容
        summary, generated_sections = await self._generate_report_content(
            title=title,
            instruction=instruction,
            sections=sections_data,
            context=context,
        )

        # 渲染图表为图片并嵌入报告
        for section in generated_sections:
            section["chart_image"] = None
        for chart in charts_data:
            from marsagent.models.schemas import ChartData
            if isinstance(chart, dict):
                chart = ChartData(**chart)
            if chart.chart_type != "table":
                img = render_chart_to_image(chart)
                if img and generated_sections:
                    # 将图表图片附加到第一个相关的 section
                    generated_sections[0]["chart_image"] = img

        # 保存报告
        REPORT_DIR.mkdir(exist_ok=True)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        timestamp_display = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        ds_text = ", ".join(data_sources) if data_sources else "MarsAgent 多智能体分析"

        result_paths = {}

        # 始终生成 Markdown
        md_content = self._render_markdown(title, timestamp_display, summary, generated_sections, ds_text)
        md_filename = f"report_{timestamp}.md"
        md_path = REPORT_DIR / md_filename
        md_path.write_text(md_content, encoding="utf-8")
        result_paths["markdown"] = str(md_path)

        # 生成 HTML
        if report_format in ("html", "pdf"):
            html_content = self._render_html(title, timestamp_display, summary, generated_sections, ds_text)
            html_filename = f"report_{timestamp}.html"
            html_path = REPORT_DIR / html_filename
            html_path.write_text(html_content, encoding="utf-8")
            result_paths["html"] = str(html_path)

            # 生成 PDF（如果 weasyprint 可用）
            if report_format == "pdf":
                pdf_path = await self._html_to_pdf(html_content, f"report_{timestamp}.pdf")
                if pdf_path:
                    result_paths["pdf"] = str(pdf_path)

        logger.info("report_generated", paths=result_paths)

        return AgentResult(
            success=True,
            data={"report_paths": result_paths},
            summary=f"报告已生成: {', '.join(result_paths.values())}",
            metadata={"format": report_format, "sections": len(generated_sections)},
        )

    async def _generate_report_content(
        self,
        title: str,
        instruction: str,
        sections: list[dict],
        context: dict,
    ) -> tuple[str, list[dict]]:
        """用 LLM 生成报告摘要和章节内容。"""
        llm = get_llm()

        context_preview = json.dumps(context, ensure_ascii=False, default=str)[:5000]

        # 生成摘要
        summary_prompt = f"""请根据以下分析结果，生成报告的执行摘要（200字以内）：

用户需求: {instruction}
分析数据:
{context_preview}"""

        summary_response = await llm.ainvoke([HumanMessage(content=summary_prompt)])
        summary = summary_response.content

        # 构建章节
        result_sections = []
        if sections:
            for section in sections:
                result_sections.append({
                    "title": section["title"],
                    "content": section["content"],
                    "table": section.get("table"),
                    "chart_image": None,
                })
        else:
            gen_prompt = f"""请根据以下数据，生成分析报告的正文内容。
要求：输出 2-4 个章节，每个章节有标题和内容。用 JSON 数组格式返回：
[{{"title": "章节标题", "content": "章节内容（支持 HTML 标签）"}}]

用户需求: {instruction}
数据:
{context_preview}"""
            gen_response = await llm.ainvoke([HumanMessage(content=gen_prompt)])
            raw = gen_response.content.strip()
            if raw.startswith("```"):
                lines = raw.split("\n")
                raw = "\n".join(lines[1:-1])
            try:
                parsed = json.loads(raw)
                for item in parsed:
                    result_sections.append({
                        "title": item.get("title", "分析"),
                        "content": item.get("content", ""),
                        "table": None,
                        "chart_image": None,
                    })
            except (json.JSONDecodeError, TypeError):
                result_sections.append({
                    "title": "分析结果",
                    "content": gen_response.content,
                    "table": None,
                    "chart_image": None,
                })

        return summary, result_sections

    def _render_markdown(
        self,
        title: str | dict[str, Any],
        timestamp: str | None = None,
        summary: str | None = None,
        sections: list[dict[str, Any]] | None = None,
        data_sources: str | None = None,
    ) -> str:
        """渲染 Markdown 报告。"""
        if isinstance(title, dict):
            payload = title
            title = str(payload.get("title") or "数据分析报告")
            timestamp = str(payload.get("timestamp") or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"))
            summary = str(payload.get("summary") or "")
            sections = payload.get("sections") or []
            data_sources = str(payload.get("data_sources") or "MarsAgent 多智能体分析")

        timestamp = timestamp or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        summary = summary or ""
        sections = sections or []
        data_sources = data_sources or "MarsAgent 多智能体分析"

        sections_text = ""
        for section in sections:
            sections_text += SECTION_TEMPLATE.format(
                title=section["title"],
                content=section["content"],
            )
            if section.get("table"):
                t = section["table"]
                sections_text += "| " + " | ".join(str(c) for c in t["columns"]) + " |\n"
                sections_text += "| " + " | ".join("---" for _ in t["columns"]) + " |\n"
                for row in t["rows"]:
                    sections_text += "| " + " | ".join(str(c) for c in row) + " |\n"
                sections_text += "\n"

        return REPORT_MD_TEMPLATE.format(
            title=title,
            timestamp=timestamp,
            summary=summary,
            sections=sections_text,
            data_sources=data_sources,
        )

    def _render_html(
        self,
        title: str,
        timestamp: str | None = None,
        summary: str | None = None,
        sections: list[dict[str, Any]] | None = None,
        data_sources: str | None = None,
    ) -> str:
        """使用 Jinja2 渲染 HTML 报告。"""
        if timestamp is None and summary is None and sections is None and data_sources is None:
            # 兼容旧调用：传入 markdown 字符串
            return self._render_html_fallback(title)
        timestamp = timestamp or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        summary = summary or ""
        sections = sections or []
        data_sources = data_sources or "MarsAgent 多智能体分析"
        try:
            from jinja2 import Template
            template = Template(HTML_REPORT_TEMPLATE)
            return template.render(
                title=title,
                timestamp=timestamp,
                summary=summary,
                sections=sections,
                data_sources=data_sources,
            )
        except ImportError:
            # Jinja2 不可用时，手动渲染
            return self._render_html_fallback(title, timestamp, summary, sections, data_sources)

    def _render_html_fallback(
        self,
        title: str,
        timestamp: str | None = None,
        summary: str | None = None,
        sections: list[dict[str, Any]] | None = None,
        data_sources: str | None = None,
    ) -> str:
        """无 Jinja2 时的 HTML 回退渲染。"""
        if timestamp is None and summary is None and sections is None and data_sources is None:
            # 兼容旧调用：传入 markdown 字符串
            return self._markdown_to_html_document(title)
        timestamp = timestamp or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        summary = summary or ""
        sections = sections or []
        data_sources = data_sources or "MarsAgent 多智能体分析"

        sections_html = ""
        for section in sections:
            sections_html += f'<div class="section"><h2>{section["title"]}</h2>'
            sections_html += f'<div>{section["content"]}</div>'
            if section.get("chart_image"):
                sections_html += f'<div class="chart-container"><img src="data:image/png;base64,{section["chart_image"]}" alt="Chart"></div>'
            if section.get("table"):
                t = section["table"]
                sections_html += "<table><thead><tr>"
                for col in t["columns"]:
                    sections_html += f"<th>{col}</th>"
                sections_html += "</tr></thead><tbody>"
                for row in t["rows"]:
                    sections_html += "<tr>"
                    for cell in row:
                        sections_html += f"<td>{cell}</td>"
                    sections_html += "</tr>"
                sections_html += "</tbody></table>"
            sections_html += "</div>"

        return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="UTF-8"><title>{title}</title>
<style>body{{font-family:sans-serif;max-width:900px;margin:40px auto;padding:0 20px;line-height:1.8;color:#333}}.report-header{{background:linear-gradient(135deg,#667eea,#764ba2);color:#fff;padding:40px 32px;border-radius:12px;margin-bottom:32px}}.section{{background:#fff;padding:24px;border-radius:8px;margin-bottom:20px;box-shadow:0 1px 3px rgba(0,0,0,.06)}}.section h2{{color:#2d3748;border-bottom:2px solid #edf2f7;padding-bottom:8px}}table{{width:100%;border-collapse:collapse;margin:16px 0}}th,td{{border:1px solid #e2e8f0;padding:10px 12px;text-align:left}}th{{background:#f7fafc}}.chart-container{{text-align:center;margin:16px 0}}.chart-container img{{max-width:100%;border-radius:8px}}.footer{{text-align:center;font-size:12px;color:#a0aec0;margin-top:40px}}</style>
</head><body>
<div class="report-header"><h1>{title}</h1><div class="meta">生成时间: {timestamp}</div></div>
<div class="section"><h2>摘要</h2><div>{summary}</div></div>
{sections_html}
<div class="footer">本报告由 MarsAgent 多智能体数据分析平台自动生成</div>
</body></html>"""

    @staticmethod
    def _markdown_to_html_document(markdown_text: str) -> str:
        """简易 markdown->html（仅用于测试与兼容路径）。"""
        lines = (markdown_text or "").splitlines()
        body: list[str] = []
        for raw in lines:
            line = raw.strip()
            if not line:
                continue
            if line.startswith("### "):
                body.append(f"<h3>{escape(line[4:])}</h3>")
            elif line.startswith("## "):
                body.append(f"<h2>{escape(line[3:])}</h2>")
            elif line.startswith("# "):
                body.append(f"<h1>{escape(line[2:])}</h1>")
            else:
                body.append(f"<p>{escape(line)}</p>")
        joined = "\n".join(body) if body else "<p></p>"
        return f"<!DOCTYPE html><html lang=\"zh-CN\"><head><meta charset=\"UTF-8\"></head><body>{joined}</body></html>"

    async def _html_to_pdf(self, html_content: str, filename: str) -> Path | None:
        """将 HTML 转换为 PDF。

        优先使用 weasyprint，回退到 playwright。
        """
        pdf_path = REPORT_DIR / filename

        # 方式一：weasyprint
        try:
            from weasyprint import HTML
            HTML(string=html_content).write_pdf(str(pdf_path))
            logger.info("report_pdf_generated_weasyprint", path=str(pdf_path))
            return pdf_path
        except ImportError:
            logger.debug("weasyprint_not_available")
        except Exception as e:
            logger.warning("weasyprint_pdf_failed", error=str(e))

        # 方式二：playwright
        try:
            from playwright.async_api import async_playwright
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                page = await browser.new_page()
                await page.set_content(html_content, wait_until="networkidle")
                await page.pdf(path=str(pdf_path), format="A4", margin={"top": "20mm", "bottom": "20mm", "left": "15mm", "right": "15mm"})
                await browser.close()
            logger.info("report_pdf_generated_playwright", path=str(pdf_path))
            return pdf_path
        except ImportError:
            logger.debug("playwright_not_available_for_pdf")
        except Exception as e:
            logger.warning("playwright_pdf_failed", error=str(e))

        logger.warning("pdf_generation_not_available")
        return None
