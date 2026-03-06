"""系统依赖深度健康检查。"""

from __future__ import annotations

import time
from typing import Any
from urllib.parse import urlparse

import httpx
from sqlalchemy import text

from marsagent.config.settings import settings
from marsagent.core.session_store import session_store
from marsagent.tools.db_tools import db_manager


def _ok(latency_ms: int, detail: str = "") -> dict[str, Any]:
    return {"status": "ok", "latency_ms": latency_ms, "detail": detail}


def _warn(latency_ms: int, detail: str = "") -> dict[str, Any]:
    return {"status": "warning", "latency_ms": latency_ms, "detail": detail}


def _err(detail: str) -> dict[str, Any]:
    return {"status": "error", "detail": detail}


async def check_mysql_session_store() -> dict[str, Any]:
    t0 = time.perf_counter()
    try:
        conn = session_store.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
            return _ok(int((time.perf_counter() - t0) * 1000), "session store")
        finally:
            conn.close()
    except Exception as e:
        return _err(str(e))


async def check_datasources() -> dict[str, Any]:
    t0 = time.perf_counter()
    failures: list[str] = []
    for ds in db_manager.list_datasources():
        try:
            engine = db_manager.get_engine(ds.id)
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception as e:
            failures.append(f"{ds.id}:{e}")
    if failures:
        return _warn(int((time.perf_counter() - t0) * 1000), "; ".join(failures[:3]))
    return _ok(int((time.perf_counter() - t0) * 1000), f"datasources={len(db_manager.list_datasources())}")


async def check_redis() -> dict[str, Any]:
    t0 = time.perf_counter()
    try:
        import redis.asyncio as aioredis

        client = aioredis.from_url(settings.redis.url, decode_responses=True)
        await client.ping()
        try:
            await client.aclose()
        except Exception:
            pass
        return _ok(int((time.perf_counter() - t0) * 1000), settings.redis.url)
    except Exception as e:
        return _warn(int((time.perf_counter() - t0) * 1000), str(e))


async def check_chromadb() -> dict[str, Any]:
    t0 = time.perf_counter()
    base = f"http://{settings.chroma.host}:{settings.chroma.port}"
    urls = [f"{base}/api/v2/heartbeat", f"{base}/api/v1/heartbeat", f"{base}/"]
    try:
        async with httpx.AsyncClient(timeout=3.0, follow_redirects=True) as client:
            for u in urls:
                try:
                    r = await client.get(u)
                    if r.status_code < 500:
                        return _ok(int((time.perf_counter() - t0) * 1000), u)
                except Exception:
                    continue
        return _warn(int((time.perf_counter() - t0) * 1000), "heartbeat endpoint unavailable")
    except Exception as e:
        return _warn(int((time.perf_counter() - t0) * 1000), str(e))


async def check_llm_api() -> dict[str, Any]:
    t0 = time.perf_counter()
    api_key = str(settings.llm.api_key or "").strip()
    base_url = str(settings.llm.base_url or "").strip().rstrip("/")
    if not api_key:
        return _warn(0, "MARS_LLM_API_KEY empty")
    if not base_url:
        return _warn(0, "MARS_LLM_BASE_URL empty")

    parsed = urlparse(base_url)
    if not parsed.scheme or not parsed.netloc:
        return _err("invalid base_url")

    # 只做轻量连通性探测，避免真实推理调用。
    probe = f"{base_url}/models"
    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            resp = await client.get(probe, headers={"Authorization": f"Bearer {api_key}"})
        if resp.status_code < 500:
            return _ok(int((time.perf_counter() - t0) * 1000), f"status={resp.status_code}")
        return _warn(int((time.perf_counter() - t0) * 1000), f"status={resp.status_code}")
    except Exception as e:
        return _warn(int((time.perf_counter() - t0) * 1000), str(e))


async def run_deep_checks() -> dict[str, Any]:
    checks = {
        "mysql": await check_mysql_session_store(),
        "datasources": await check_datasources(),
        "redis": await check_redis(),
        "chromadb": await check_chromadb(),
        "llm_api": await check_llm_api(),
    }
    return checks
