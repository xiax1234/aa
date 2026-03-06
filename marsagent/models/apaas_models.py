"""aPaaS SSO/binding/audit models."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field


class APaaSUserBinding(BaseModel):
    id: str
    tenant_id: str = "default"
    system_id: str
    mars_user_id: str
    apaas_user_id: str
    apaas_user_name: str = ""
    bind_source: str = "manual"  # manual | sso_sync | first_login
    is_active: bool = True
    allowed_menu_ids: list[str] = []
    allowed_operations: list[str] = []
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class APaaSBindingSyncItem(BaseModel):
    tenant_id: str = "default"
    system_id: str
    mars_user_id: str
    apaas_user_id: str
    apaas_user_name: str = ""
    bind_source: str = "sso_sync"
    is_active: bool = True
    allowed_menu_ids: list[str] = []
    allowed_operations: list[str] = []


class APaaSManualBindingRequest(BaseModel):
    tenant_id: str = "default"
    system_id: str
    mars_user_id: str
    apaas_user_id: str
    apaas_user_name: str = ""
    is_active: bool = True
    allowed_menu_ids: list[str] = []
    allowed_operations: list[str] = []


class APaaSSystemCredentialPayload(BaseModel):
    auth_type: str = "client_credentials"  # client_credentials | oauth2 | custom
    client_id: str = ""
    client_secret: str = ""
    token_url: str = ""
    scope: str = ""
    is_active: bool = True


class APaaSCallAuditRecord(BaseModel):
    trace_id: str
    tenant_id: str = "default"
    mars_user_id: str = ""
    apaas_user_id: str = ""
    system_id: str = ""
    menu_name: str = ""
    skill_id: str = ""
    operation: str = "query"
    result: str = "success"  # success | denied | failed
    error_code: str = ""
    elapsed_ms: int = 0
    metadata: dict[str, Any] = {}
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
