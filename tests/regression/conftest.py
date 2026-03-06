"""Fixtures for regression tests: shared HTTP client with auth patches."""

from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

REGRESSION_CASES_PATH = Path(__file__).resolve().parent.parent / "regression_cases_50.json"


@pytest.fixture
def client():
    """FastAPI TestClient with router-level auth guards patched (same as smoke)."""
    auth_user = {"username": "admin", "role": "admin"}
    auth_patches = [
        "marsagent.routers.system._require_admin",
        "marsagent.routers.datasources._require_admin",
        "marsagent.routers.mcp_services._require_admin",
        "marsagent.routers.browser_systems._require_admin",
        "marsagent.routers.apaas._require_admin",
        "marsagent.routers.openclaw._require_admin",
    ]
    with ExitStack() as stack:
        for target in auth_patches:
            stack.enter_context(patch(target, return_value=auth_user))
        from marsagent.main import app
        with TestClient(app, raise_server_exceptions=False) as c:
            yield c


@pytest.fixture
def regression_cases():
    """Load official regression case list (50 cases)."""
    import json
    if not REGRESSION_CASES_PATH.exists():
        pytest.skip(f"regression cases file not found: {REGRESSION_CASES_PATH}")
    data = json.loads(REGRESSION_CASES_PATH.read_text(encoding="utf-8"))
    if not isinstance(data, list) or len(data) < 50:
        pytest.skip("regression_cases_50.json must contain at least 50 cases")
    return data
