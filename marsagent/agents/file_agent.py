"""文件处理智能体：解析 Excel/CSV/PDF/Word 并分析数据。"""

from __future__ import annotations

import json
from typing import Any

from langchain_core.messages import HumanMessage

from marsagent.agents.base import BaseAgent
from marsagent.config.llm_config import get_llm
from marsagent.core.registry import agent_registry
from marsagent.models.agent_models import AgentCapability, AgentResult
from marsagent.models.task_models import AgentTask
from marsagent.tools.chart_tools import auto_chart_from_data
from marsagent.tools.file_tools import detect_file_type, parse_file
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)


@agent_registry.register
class FileAgent(BaseAgent):
    """文件处理智能体。

    能力：
    - 解析多种文件格式（Excel, CSV, PDF, Word）
    - 提取结构化数据
    - 数据预览和摘要
    - 自动生成可视化图表
    """

    name = "file_agent"
    description = "文件处理智能体：解析 Excel/CSV/PDF/Word 等文件，提取数据并生成分析图表"

    def get_capabilities(self) -> list[AgentCapability]:
        return [
            AgentCapability(
                name="文件解析分析",
                description="解析上传的 Excel、CSV、PDF、Word 文件，提取数据并分析",
                input_types=["file"],
                output_types=["table", "chart", "summary"],
                keywords=["文件", "Excel", "CSV", "PDF", "Word", "上传", "导入", "表格", "解析"],
                priority=7,
            ),
        ]

    async def health_check(self) -> bool:
        """健康检查：验证文件解析工具可用。"""
        try:
            from marsagent.tools.file_tools import parse_file  # noqa: F401
            return True
        except ImportError:
            return False

    async def _execute(self, task: AgentTask) -> AgentResult:
        """执行文件处理任务。"""
        instruction = task.instruction
        params = task.parameters
        file_path = params.get("file_path", "")

        if not file_path:
            return AgentResult(success=False, error="缺少文件路径参数 file_path")

        file_type = detect_file_type(file_path)
        logger.info("file_agent_parsing", file_path=file_path, file_type=file_type)

        # 1. 解析文件
        try:
            parsed = parse_file(file_path)
        except Exception as e:
            return AgentResult(success=False, error=f"文件解析失败: {e}")

        # 2. 根据解析结果生成图表
        charts = []
        if "columns" in parsed and "rows" in parsed:
            charts = auto_chart_from_data(
                title=file_path.split("/")[-1] if "/" in file_path else file_path,
                columns=parsed["columns"],
                rows=parsed["rows"],
            )

        # 3. 生成摘要
        summary = await self._generate_summary(instruction, parsed, file_type)

        return AgentResult(
            success=True,
            data=parsed,
            summary=summary,
            charts=charts,
            metadata={"file_type": file_type, "file_path": file_path},
        )

    async def _generate_summary(
        self, instruction: str, parsed: dict[str, Any], file_type: str
    ) -> str:
        """生成文件分析摘要。"""
        preview = json.dumps(parsed, ensure_ascii=False, default=str)[:3000]

        llm = get_llm()
        prompt = f"""请分析以下从 {file_type} 文件中解析出的数据，并回答用户的问题。

用户问题: {instruction}
文件数据预览:
{preview}

请提供简洁的分析总结。"""

        response = await llm.ainvoke([HumanMessage(content=prompt)])
        return response.content
