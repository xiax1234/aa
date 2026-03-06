"""自定义异常体系。"""

from __future__ import annotations

from typing import Type


class MarsAgentError(Exception):
    """MarsAgent 基础异常类。"""

    def __init__(self, message: str = "", detail: str | None = None):
        self.message = message
        self.detail = detail
        super().__init__(self.message)


class AgentExecutionError(MarsAgentError):
    """智能体执行错误。"""


class AgentNotFoundError(MarsAgentError):
    """智能体未找到。"""


class DataSourceError(MarsAgentError):
    """数据源相关错误。"""


class DataSourceNotFoundError(DataSourceError):
    """数据源未注册。"""


class QueryExecutionError(DataSourceError):
    """SQL 查询执行失败。"""


class CredentialError(MarsAgentError):
    """凭证相关错误。"""


class TaskPlanningError(MarsAgentError):
    """任务规划错误。"""


class BrowserError(MarsAgentError):
    """浏览器操作错误。"""


class MCPError(MarsAgentError):
    """MCP 协议相关错误。"""


class OpenClawError(MarsAgentError):
    """OpenClaw 调用相关错误。"""


class SecurityError(MarsAgentError):
    """安全相关错误。"""


class FileProcessingError(MarsAgentError):
    """文件处理错误。"""


class NotificationError(MarsAgentError):
    """通知发送错误。"""


EXCEPTION_STATUS_MAP: dict[Type[Exception], int] = {
    AgentNotFoundError: 404,
    DataSourceNotFoundError: 404,
    CredentialError: 401,
    SecurityError: 403,
    TaskPlanningError: 422,
    QueryExecutionError: 400,
    AgentExecutionError: 500,
    BrowserError: 502,
    MCPError: 502,
    OpenClawError: 502,
    FileProcessingError: 400,
    NotificationError: 502,
}


def http_status_for_exception(exc: Exception) -> int:
    """根据异常类型推断 HTTP 状态码，默认 500。"""
    for err_type, status in EXCEPTION_STATUS_MAP.items():
        if isinstance(exc, err_type):
            return status
    return 500
