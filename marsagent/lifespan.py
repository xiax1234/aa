"""应用生命周期管理：启动初始化与关闭清理。"""

from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI

from marsagent.config.datasource_config import datasource_config
from marsagent.config.config_validator import format_diagnostic_report, run_config_diagnostics
from marsagent.config.settings import settings
from marsagent.config.feedback_store import init_feedback_store
from marsagent.config.model_usage_audit_store import init_model_usage_audit_store
from marsagent.config.trace_store import init_trace_store
from marsagent.core.memory import memory_manager
from marsagent.core.registry import agent_registry
from marsagent.tools.browser_tools import browser_tool
from marsagent.tools.db_tools import db_manager
from marsagent.tools.mcp_client import mcp_client
from marsagent.utils.logger import get_logger, setup_logging
from marsagent.utils.telemetry import init_telemetry

logger = get_logger(__name__)


def _import_all_agents():
    """导入所有智能体模块以触发注册。"""
    import marsagent.agents.db_agent  # noqa: F401
    import marsagent.agents.browser_agent  # noqa: F401
    import marsagent.agents.mcp_agent  # noqa: F401
    import marsagent.agents.rag_agent  # noqa: F401
    import marsagent.agents.file_agent  # noqa: F401
    import marsagent.agents.sandbox_agent  # noqa: F401
    import marsagent.agents.api_agent  # noqa: F401
    import marsagent.agents.data_clean_agent  # noqa: F401
    import marsagent.agents.report_agent  # noqa: F401
    import marsagent.agents.notification_agent  # noqa: F401
    import marsagent.agents.apaas_agent  # noqa: F401
    import marsagent.agents.lowcode_builder_agent  # noqa: F401
    import marsagent.agents.image_gen_agent  # noqa: F401
    import marsagent.agents.video_gen_agent  # noqa: F401
    import marsagent.agents.composite_agent  # noqa: F401


def _validate_critical_config() -> None:
    """启动前关键配置校验。生产环境缺失时阻断启动。"""
    report = run_config_diagnostics(settings)
    summary = report.get("summary", {})

    logger.info(
        "config_diagnostics_summary",
        ok=summary.get("ok", 0),
        warning=summary.get("warning", 0),
        error=summary.get("error", 0),
        required_errors=summary.get("required_errors", 0),
    )
    for row in report.get("results", []):
        status = str(row.get("status") or "warning")
        payload = {
            "key": row.get("key"),
            "level": row.get("level"),
            "message": row.get("message"),
        }
        if status == "error":
            logger.error("config_validation_item", **payload)
        elif status == "warning":
            logger.warning("config_validation_item", **payload)
        else:
            logger.info("config_validation_item", **payload)

    logger.info("config_diagnostics_report", report=format_diagnostic_report(report))

    if int(summary.get("required_errors", 0) or 0) > 0 and not settings.debug:
        raise SystemExit("关键配置缺失（required），拒绝启动。请修复后重试。")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用启动和关闭的生命周期管理。"""
    # --- 启动 ---
    setup_logging()
    init_telemetry(
        service_name="marsagent",
        otlp_endpoint=os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", ""),
    )
    logger.info("marsagent_starting", version="0.1.0", debug=settings.debug)
    _validate_critical_config()

    # 初始化 MySQL 会话存储
    from marsagent.core.memory import init_session_store, session_store
    pool = None
    try:
        init_session_store()
        pool = getattr(session_store, "_pool", None)
    except Exception as e:
        logger.error("mysql_session_store_init_failed", error=str(e))

    # 初始化数据源配置存储（MySQL 优先，失败回退 JSON）
    datasource_config.init(pool)
    datasource_config.load_from_file()

    # 注册已配置的数据源
    for ds in datasource_config.list_datasources():
        try:
            db_manager.add_datasource(ds)
        except Exception as e:
            logger.warning("datasource_init_failed", ds_id=ds.id, error=str(e))

    # 注册已配置的 MCP 服务，并自动探测工具能力
    for svc in datasource_config.list_mcp_services():
        mcp_client.register_service(svc)

        async def _discover(service_id: str, service_name: str):
            try:
                tools = await asyncio.wait_for(mcp_client.discover_tools(service_id), timeout=10)
                logger.info("mcp_startup_discover", service=service_name, tools=len(tools))
            except asyncio.TimeoutError:
                logger.warning("mcp_startup_discover_timeout", service=service_name, timeout_sec=10)
            except Exception as e:
                logger.warning("mcp_startup_discover_failed", service=service_name, error=str(e))

        asyncio.create_task(_discover(svc.id, svc.name))

    # 大模型管理：若 config_data/llm_models.json 不存在则从当前 .env 初始化
    from marsagent.config.llm_models_store import ensure_bootstrap
    ensure_bootstrap()

    # 初始化用户认证模块（复用 SessionStore 的连接池）
    from marsagent.core.auth import init_auth
    try:
        init_auth(pool)
    except Exception as e:
        logger.error("auth_module_init_failed", error=str(e))

    # 智能体实例存储（可发布、多实例）
    from marsagent.config.agent_instance_store import init_agent_instance_store
    init_agent_instance_store(pool)
    init_trace_store(pool)
    init_feedback_store(pool)
    init_model_usage_audit_store(pool)

    # 初始化 Redis（可选）
    try:
        await memory_manager.init_redis(settings.redis.url)
    except Exception:
        logger.warning("redis_init_failed_using_memory")

    # 导入所有智能体模块，触发 @agent_registry.register 装饰器
    _import_all_agents()

    agent_names = agent_registry.list_names()
    logger.info("marsagent_started", agents=agent_names, agent_count=len(agent_names))

    yield

    # --- 关闭 ---
    db_manager.close_all()
    await browser_tool.close()
    logger.info("marsagent_shutdown")
