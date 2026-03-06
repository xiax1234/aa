"""Feature flags for gradual rollout."""

from __future__ import annotations

import os
from typing import Literal

APaaSAuthMode = Literal["legacy", "hybrid", "sso_only"]


def get_apaas_auth_mode() -> APaaSAuthMode:
    raw = str(os.environ.get("MARS_APAAS_AUTH_MODE", "legacy") or "legacy").strip().lower()
    if raw in {"legacy", "hybrid", "sso_only"}:
        return raw  # type: ignore[return-value]
    return "hybrid"


def is_apaas_sso_enforced() -> bool:
    return get_apaas_auth_mode() == "sso_only"


def is_apaas_sso_enabled() -> bool:
    return get_apaas_auth_mode() in {"hybrid", "sso_only"}
