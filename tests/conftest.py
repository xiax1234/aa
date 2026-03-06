"""Shared test fixtures."""

import os
import sys
import tempfile
from pathlib import Path

import pytest

# Ensure project root is on sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

# Set test environment variables before any imports (avoid startup validation failure)
os.environ.setdefault("MARS_VAULT_KEY", "test-vault-key-for-testing-only")
os.environ.setdefault("MARS_LLM__API_KEY", "test-key")
os.environ.setdefault("MARS_LLM__BASE_URL", "http://localhost:11434/v1")
os.environ.setdefault("MARS_DEBUG", "true")
os.environ.setdefault("MARS_SECURITY_SECRET_KEY", "test-secret-key-for-testing-only")


@pytest.fixture
def tmp_dir():
    """Provide a temporary directory that is cleaned up after the test."""
    with tempfile.TemporaryDirectory() as d:
        yield Path(d)


@pytest.fixture
def sample_datasource_config():
    """Return a minimal datasource config dict."""
    return {
        "datasources": {
            "test_db": {
                "id": "test_db",
                "name": "Test Database",
                "type": "sqlite",
                "connection_url": "sqlite:///test.db",
                "description": "Test",
            }
        },
        "browser_systems": {
            "test_sys": {
                "id": "test_sys",
                "name": "Test System",
                "login_url": "https://example.com/login",
                "username": "user",
                "password": "secret123",
            }
        },
        "mcp_services": {},
    }
