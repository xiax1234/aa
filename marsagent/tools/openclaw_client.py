"""OpenClaw 客户端兼容层。"""

from __future__ import annotations

from typing import Any


class OpenClawClient:
    """轻量占位客户端，供兼容路径与测试 patch 使用。"""

    def list_systems(self) -> list[Any]:
        return []

    def get_system(self, system_id: str) -> Any | None:
        for item in self.list_systems():
            if str(getattr(item, "id", "")) == str(system_id):
                return item
        return None

    async def call(
        self,
        *,
        system_id: str,
        skill_name: str,
        instruction: str,
        parameters: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return {
            "status_code": 501,
            "error": "openclaw_not_configured",
            "system_id": system_id,
            "skill_name": skill_name,
            "instruction": instruction,
            "parameters": parameters or {},
        }

    async def list_remote_skills(self, *, system_id: str) -> list[dict[str, Any]]:
        return []


openclaw_client = OpenClawClient()
