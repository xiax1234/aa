"""全局配置管理，支持 .env 文件和环境变量。"""

from __future__ import annotations

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings


_ENV_FILE = ".env"


class LLMSettings(BaseSettings):
    """LLM 模型配置。"""

    provider: str = "openai"
    model: str = "gpt-4o"
    api_key: str = ""
    base_url: str = "https://api.openai.com/v1"
    temperature: float = 0.1
    max_tokens: int = 4096
    cache_enabled: bool = True
    cache_ttl_sec: int = 1800
    cache_max_items: int = 2000

    model_config = {"env_prefix": "MARS_LLM_", "env_file": _ENV_FILE, "extra": "ignore"}


class EmbeddingSettings(BaseSettings):
    """Embedding 模型配置。"""

    provider: str = "openai"
    model: str = "text-embedding-3-small"
    api_key: str = ""
    base_url: str = ""

    model_config = {"env_prefix": "MARS_EMBEDDING_", "env_file": _ENV_FILE, "extra": "ignore"}


class RedisSettings(BaseSettings):
    """Redis 配置。"""

    url: str = "redis://localhost:6379/0"

    model_config = {"env_prefix": "MARS_REDIS_", "env_file": _ENV_FILE, "extra": "ignore"}


class ChromaSettings(BaseSettings):
    """ChromaDB 配置。"""

    host: str = "localhost"
    port: int = 8001

    model_config = {"env_prefix": "MARS_CHROMA_", "env_file": _ENV_FILE, "extra": "ignore"}


class MySQLSettings(BaseSettings):
    """MySQL 数据库配置（会话持久化）。"""

    host: str = "localhost"
    port: int = 3306
    user: str = "marsagent"
    password: str = "marsagent2026"
    database: str = "marsagent"
    pool_size: int = 5
    pool_recycle: int = 3600

    model_config = {"env_prefix": "MARS_MYSQL_", "env_file": _ENV_FILE, "extra": "ignore"}

    @property
    def connection_url(self) -> str:
        """生成 pymysql 连接 URL。"""
        return f"mysql+pymysql://{self.user}:{self.password}@{self.host}:{self.port}/{self.database}?charset=utf8mb4"


class BrowserSettings(BaseSettings):
    """浏览器自动化配置。"""

    headless: bool = True
    timeout: int = 30000
    max_instances: int = 3

    model_config = {"env_prefix": "MARS_BROWSER_", "env_file": _ENV_FILE, "extra": "ignore"}


class SecuritySettings(BaseSettings):
    """安全配置。生产环境必须配置 MARS_SECURITY_SECRET_KEY，未配置或为弱默认值时非 debug 模式将拒绝启动。"""

    secret_key: str = Field(
        default="",
        description="JWT 签名密钥，生产环境必填且禁止使用默认弱值",
        validation_alias=AliasChoices(
            "MARS_SECURITY_SECRET_KEY",
            "MARS_SECURITY__SECRET_KEY",
            "MARS_SECRET_KEY",  # 兼容历史变量
        ),
    )
    allow_dev_login: bool = False
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 1440

    model_config = {"env_prefix": "MARS_SECURITY_", "env_file": _ENV_FILE, "extra": "ignore"}


class SMTPSettings(BaseSettings):
    """邮件配置。"""

    host: str = ""
    port: int = 465
    user: str = ""
    password: str = ""
    from_addr: str = "marsagent@example.com"

    model_config = {"env_prefix": "MARS_SMTP_", "env_file": _ENV_FILE, "extra": "ignore"}


class STTSettings(BaseSettings):
    """语音转写配置。"""

    provider: str = "remote"  # remote | local
    base_url: str = ""
    api_key: str = ""
    model: str = "whisper-1"
    fallback_local: bool = False
    local_model: str = "small"
    local_device: str = "auto"
    local_compute_type: str = "int8"
    language: str = "zh"
    local_beam_size: int = 5
    local_best_of: int = 5
    local_temperature: float = 0.0
    local_vad_filter: bool = True

    model_config = {"env_prefix": "MARS_STT_", "env_file": _ENV_FILE, "extra": "ignore"}


class VisionSettings(BaseSettings):
    """多模态视觉模型配置。"""

    model_name: str = ""
    base_url: str = ""
    api_key: str = ""

    model_config = {"env_prefix": "MARS_VISION_", "env_file": _ENV_FILE, "extra": "ignore"}


class NotificationSettings(BaseSettings):
    """通知渠道配置。"""

    wecom_webhook_url: str = ""
    dingtalk_webhook_url: str = ""
    feishu_webhook_url: str = ""

    model_config = {"env_prefix": "MARS_NOTIFY_", "env_file": _ENV_FILE, "extra": "ignore"}


class DingTalkSettings(BaseSettings):
    """钉钉机器人双向对话配置。"""

    app_key: str = ""
    app_secret: str = ""
    agent_instance_id: str = ""  # 可选：指定钉钉消息路由到哪个智能体实例

    model_config = {"env_prefix": "MARS_DINGTALK_", "env_file": _ENV_FILE, "extra": "ignore"}


class OrchestratorSettings(BaseSettings):
    """编排器策略配置。"""

    llm_first_gate_enabled: bool = True
    llm_first_gate_max_chars: int = 180

    model_config = {"env_prefix": "MARS_ORCH_", "env_file": _ENV_FILE, "extra": "ignore"}


class WebSocketSettings(BaseSettings):
    """WebSocket 稳定性配置。"""

    heartbeat_sec: float = 6.0

    model_config = {"env_prefix": "MARS_WS_", "env_file": _ENV_FILE, "extra": "ignore"}


class MemorySettings(BaseSettings):
    """会话上下文记忆与自动压缩配置。"""

    auto_compact_enabled: bool = True
    compact_trigger_messages: int = 120
    compact_keep_recent_messages: int = 36
    compact_min_messages_to_summarize: int = 20
    compact_trigger_tokens: int = 0  # 0 表示仅按消息条数触发
    compact_max_summary_chars: int = 4000
    compact_summary_max_lines: int = 40
    compact_marker_text: str = "Automatically compacted context"

    model_config = {"env_prefix": "MARS_MEMORY_", "env_file": _ENV_FILE, "extra": "ignore"}


class Settings(BaseSettings):
    """全局主配置。"""

    app_name: str = "MarsAgent"
    debug: bool = False
    log_level: str = "INFO"

    # 子配置
    llm: LLMSettings = LLMSettings()
    embedding: EmbeddingSettings = EmbeddingSettings()
    mysql: MySQLSettings = MySQLSettings()
    redis: RedisSettings = RedisSettings()
    chroma: ChromaSettings = ChromaSettings()
    browser: BrowserSettings = BrowserSettings()
    security: SecuritySettings = SecuritySettings()
    smtp: SMTPSettings = SMTPSettings()
    stt: STTSettings = STTSettings()
    vision: VisionSettings = VisionSettings()
    notification: NotificationSettings = NotificationSettings()
    dingtalk: DingTalkSettings = DingTalkSettings()
    orchestrator: OrchestratorSettings = OrchestratorSettings()
    ws: WebSocketSettings = WebSocketSettings()
    memory: MemorySettings = MemorySettings()

    model_config = {"env_prefix": "MARS_", "env_file": ".env", "env_nested_delimiter": "__", "extra": "ignore"}


# 全局单例
settings = Settings()
