from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient

from marsagent.main import app


def test_get_request_should_not_be_rate_limited() -> None:
    client = TestClient(app)
    with patch("marsagent.utils.rate_limiter.api_rate_limiter.is_allowed", return_value=False):
        resp = client.get("/api/v1/not-exists", headers={"User-Agent": "Mozilla/5.0"})
    # 读请求应走正常路由结果（404），而不是 429
    assert resp.status_code == 404


def test_post_rate_limited_response_includes_cors_headers() -> None:
    client = TestClient(app)
    with patch("marsagent.utils.rate_limiter.api_rate_limiter.is_allowed", return_value=False), \
         patch("marsagent.utils.rate_limiter.api_rate_limiter.get_retry_after", return_value=1.5):
        resp = client.post(
            "/api/v1/not-exists",
            headers={"User-Agent": "Mozilla/5.0", "Origin": "http://localhost:3000"},
            json={},
        )
    assert resp.status_code == 429
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:3000"
    assert resp.headers.get("retry-after") == "2"
