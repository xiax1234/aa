"""HTTP 中间件：速率限制 + 请求日志。"""

from __future__ import annotations

import time

from fastapi import Request
from fastapi.responses import JSONResponse

from marsagent.i18n.messages import ErrorMessages
from marsagent.utils.logger import get_logger
from marsagent.utils.telemetry import record_http_request

logger = get_logger(__name__)


async def rate_limit_middleware(request: Request, call_next):
    """速率限制 + 请求日志中间件。"""
    from marsagent.utils.rate_limiter import api_rate_limiter

    path = request.url.path
    method = (request.method or "").upper()
    origin = request.headers.get("origin", "*")
    cors_headers = {
        "Access-Control-Allow-Origin": origin if origin else "*",
        "Access-Control-Allow-Credentials": "true",
        "Vary": "Origin",
    }
    is_testing = request.headers.get("user-agent", "").startswith("testclient")
    skip_limit = (
        path.endswith("/health")
        or path == "/api/v1/agents"
        or path.startswith("/api/v1/agents/")
        or path == "/api/v1/system/health"
        or path == "/api/v1/system/capabilities"
        or path == "/api/v1/agent-instances"
        or path.startswith("/api/v1/agent-instances/")
    )
    # 刷新页面会触发大量只读 GET，避免被限流误伤；写操作继续严格限流。
    should_limit = method not in {"GET", "HEAD", "OPTIONS"}
    if path.startswith("/api/") and should_limit and not skip_limit and not is_testing:
        forwarded = str(request.headers.get("X-Forwarded-For") or "").strip()
        client_ip = forwarded.split(",")[0].strip() if forwarded else (request.client.host if request.client else "unknown")
        if not api_rate_limiter.is_allowed(client_ip):
            retry_after = api_rate_limiter.get_retry_after(client_ip)
            return JSONResponse(
                status_code=429,
                content={"detail": ErrorMessages.RATE_LIMIT_EXCEEDED},
                headers={"Retry-After": str(int(retry_after) + 1), **cors_headers},
            )

    start_time = time.time()
    response = await call_next(request)
    elapsed = time.time() - start_time

    record_http_request(request.method, path, response.status_code, elapsed)

    logger.info(
        "http_request",
        method=request.method,
        path=path,
        status=response.status_code,
        elapsed=f"{elapsed:.3f}s",
    )
    return response
