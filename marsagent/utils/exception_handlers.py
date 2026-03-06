"""FastAPI 全局异常处理器注册。"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from marsagent.utils.error_response import build_error_response, build_generic_error_response
from marsagent.utils.exceptions import MarsAgentError, http_status_for_exception
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(MarsAgentError)
    async def _marsagent_exception_handler(request: Request, exc: MarsAgentError):  # type: ignore[unused-function]
        status_code = http_status_for_exception(exc)
        payload = build_error_response(exc)
        logger.warning(
            "handled_marsagent_exception",
            path=request.url.path,
            method=request.method,
            status_code=status_code,
            error_code=payload.get("error_code"),
            message=payload.get("message"),
        )
        return JSONResponse(status_code=status_code, content=payload)

    @app.exception_handler(Exception)
    async def _generic_exception_handler(request: Request, exc: Exception):  # type: ignore[unused-function]
        import traceback

        from marsagent.config.settings import settings

        tb = traceback.format_exc()
        logger.error(
            "unhandled_exception",
            path=request.url.path,
            method=request.method,
            error=str(exc),
            traceback=tb,
        )
        payload = build_generic_error_response()
        if getattr(settings, "debug", False):
            payload["detail"] = {"error": str(exc), "type": type(exc).__name__}
        return JSONResponse(status_code=500, content=payload)
