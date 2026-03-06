"""Skill 路由相关模型。"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel


OperationMode = Literal["read", "write"]


class SkillModel(BaseModel):
    id: str
    name: str
    category: str = ""
    operations: list[str] = []
    intent_scope: list[str] = []
    operation_mode: OperationMode = "read"
    requires_confirmation: bool = False
    risk_level: str = ""
    meta: dict[str, Any] = {}

