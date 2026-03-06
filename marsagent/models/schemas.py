"""通用数据模型定义。"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class DataSourceType(str, Enum):
    """数据源类型。"""

    MYSQL = "mysql"
    POSTGRESQL = "postgresql"
    ORACLE = "oracle"
    SQLSERVER = "sqlserver"
    SQLITE = "sqlite"


class DataSourceConfig(BaseModel):
    """数据源配置。"""

    id: str
    name: str
    type: DataSourceType
    connection_url: str
    description: str = ""
    max_connections: int = 5
    query_timeout: int = 60
    read_only: bool = True
    included_tables: list[str] = []  # 空列表 = 全部表接入；非空 = 仅接入指定表
    catalog_tables: list[str] = []  # 表目录快照（用于对话目录查询，避免每次实时探测）
    # 目录明细快照：用于业务可读输出（表名称/表编码/表说明）
    catalog_table_details: list[dict[str, str]] = []
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class MCPServiceConfig(BaseModel):
    """MCP 服务配置。"""

    id: str
    name: str
    url: str
    transport: str = "stdio"  # stdio | http
    description: str = ""
    auth_token: str = ""
    enabled: bool = True


class BrowserSystemConfig(BaseModel):
    """老系统浏览器操作配置。"""

    id: str
    name: str
    login_url: str
    username: str = ""
    password: str = ""         # 密码（直接存储，生产环境建议用 Vault）
    password_ref: str = ""     # Vault 凭证引用（可选）
    description: str = ""
    login_steps: list[dict[str, Any]] = []
    data_extraction_rules: list[dict[str, Any]] = []


class APaaSSystemConfig(BaseModel):
    """aPaaS 低代码平台系统配置。"""

    id: str
    name: str
    url: str              # aPaaS 系统访问地址
    auth_type: str = "legacy_password"  # legacy_password | client_credentials | oauth2 | custom
    client_id: str = ""
    client_secret_ref: str = ""  # Vault 引用，不保存明文
    token_url: str = ""
    scope: str = ""
    credential_active: bool = False
    username: str = ""
    password: str = ""         # 明文密码（迁移后会被清空）
    password_ref: str = ""     # Vault 凭证引用
    description: str = ""
    enabled: bool = True
    allowed_menus: list[dict[str, Any]] = []  # 接入白名单菜单（id/menuName/formId/menuType/path）


class OpenClawSystemConfig(BaseModel):
    """OpenClaw 系统配置。"""

    id: str
    name: str
    base_url: str
    api_key: str = ""
    api_key_ref: str = ""
    webhook_secret: str = ""
    webhook_secret_ref: str = ""
    default_workflow_id: str = ""
    default_skill_name: str = ""
    skills_catalog: list[dict[str, Any]] = []
    timeout_sec: int = 45
    description: str = ""
    enabled: bool = True


class ChartData(BaseModel):
    """图表数据。"""

    chart_type: str = "bar"  # bar | line | pie | scatter | table
    title: str = ""
    x_label: str = ""
    y_label: str = ""
    data: dict[str, Any] = {}
    options: dict[str, Any] = {}


class KnowledgeBase(BaseModel):
    """知识库配置。"""

    id: str
    name: str
    description: str = ""
    collection_name: str = ""
    document_count: int = 0
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ChatMessage(BaseModel):
    """对话消息。"""

    role: str = "user"  # user | assistant | system
    content: str = ""
    agent_name: str | None = None
    charts: list[ChartData] = []
    attachments: list[str] = []
    metadata: dict[str, Any] = {}
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class WSMessage(BaseModel):
    """WebSocket 消息格式。"""

    version: str = "v1"
    type: str = "agent_result"  # execution_step | agent_result | final | error
    agent: str | None = None
    trace_id: str | None = None
    step_id: int | None = None
    status: str | None = None
    error_code: str | None = None
    content: str = ""
    data: dict[str, Any] | None = None
    progress: float | None = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
