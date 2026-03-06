"""Fixtures for smoke tests: shared HTTP client with auth patches."""

from contextlib import ExitStack
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client():
    """FastAPI TestClient with router-level auth guards patched (same as test_api)."""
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
