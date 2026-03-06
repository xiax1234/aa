"""MarsAgent FastAPI 应用入口。"""

from __future__ import annotations

import pathlib

# 优先从项目根目录加载 .env，避免因启动目录不同导致 MARS_SECURITY_ALLOW_DEV_LOGIN 等未生效
_project_root = pathlib.Path(__file__).resolve().parent.parent
_env_file = _project_root / ".env"
if _env_file.exists():
    try:
        from dotenv import load_dotenv
        load_dotenv(_env_file)
    except ImportError:
        pass

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from marsagent.core.registry import agent_registry
from marsagent.lifespan import lifespan
from marsagent.middleware import rate_limit_middleware
from marsagent.utils.exception_handlers import register_exception_handlers

# ============================================================
# FastAPI 应用
# ============================================================

app = FastAPI(
    title="MarsAgent API",
    description="企业级多智能体数据分析平台",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.middleware("http")(rate_limit_middleware)
register_exception_handlers(app)

# 静态文件服务 — 上传的图片/附件通过 /uploads 路径访问
UPLOAD_DIR = pathlib.Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(UPLOAD_DIR)), name="uploads")

# ============================================================
# 注册所有路由
# ============================================================

from marsagent.routers.auth import router as auth_router
from marsagent.routers.chat import router as chat_router
from marsagent.routers.datasources import router as datasources_router
from marsagent.routers.mcp_services import router as mcp_router
from marsagent.routers.browser_systems import router as browser_router
from marsagent.routers.apaas import router as apaas_router
from marsagent.routers.openclaw import router as openclaw_router
from marsagent.routers.agents import router as agents_router
from marsagent.routers.knowledge import router as knowledge_router
from marsagent.routers.system import router as system_router
from marsagent.routers.execution import router as execution_router
from marsagent.routers.telemetry import router as telemetry_router
from marsagent.routers.upload import router as upload_router
from marsagent.routers.feedback import router as feedback_router
from marsagent.routers.dingtalk import router as dingtalk_router
from marsagent.routers.skills import router as skills_router

app.include_router(auth_router)
app.include_router(chat_router)
app.include_router(datasources_router)
app.include_router(mcp_router)
app.include_router(browser_router)
app.include_router(apaas_router)
app.include_router(openclaw_router)
app.include_router(agents_router)
app.include_router(knowledge_router)
app.include_router(system_router)
app.include_router(execution_router)
app.include_router(telemetry_router)
app.include_router(upload_router)
app.include_router(feedback_router)
app.include_router(dingtalk_router)
app.include_router(skills_router)


@app.get("/")
async def root():
    """根路径。"""
    return {
        "name": "MarsAgent",
        "version": "0.1.0",
        "description": "企业级多智能体数据分析平台",
        "docs": "/docs",
        "agents": agent_registry.list_names(),
    }
