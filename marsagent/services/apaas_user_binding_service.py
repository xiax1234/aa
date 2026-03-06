"""aPaaS user binding service."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from marsagent.models.apaas_models import APaaSBindingSyncItem, APaaSManualBindingRequest, APaaSUserBinding
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

STORE_FILE = Path("config_data/apaas_user_bindings.json")


class APaaSUserBindingService:
    def __init__(self) -> None:
        self._loaded = False
        self._rows: list[dict[str, Any]] = []

    def _load(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        if not STORE_FILE.exists():
            return
        try:
            raw = json.loads(STORE_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                self._rows = [x for x in raw if isinstance(x, dict)]
        except Exception as e:
            logger.warning("apaas_binding_load_failed", error=str(e))

    def _save(self) -> None:
        STORE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STORE_FILE.write_text(json.dumps(self._rows, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    @staticmethod
    def _key(tenant_id: str, system_id: str, mars_user_id: str) -> str:
        return f"{tenant_id}|{system_id}|{mars_user_id}"

    def _upsert(self, payload: dict[str, Any], bind_source: str) -> APaaSUserBinding:
        self._load()
        now = datetime.now(timezone.utc).isoformat()
        tenant_id = str(payload.get("tenant_id") or "default")
        system_id = str(payload.get("system_id") or "").strip()
        mars_user_id = str(payload.get("mars_user_id") or "").strip()
        apaas_user_id = str(payload.get("apaas_user_id") or "").strip()
        if not system_id or not mars_user_id or not apaas_user_id:
            raise ValueError("system_id/mars_user_id/apaas_user_id 不能为空")

        target_idx = -1
        target_key = self._key(tenant_id, system_id, mars_user_id)
        for i, row in enumerate(self._rows):
            if self._key(str(row.get("tenant_id") or "default"), str(row.get("system_id") or ""), str(row.get("mars_user_id") or "")) == target_key:
                target_idx = i
                break

        base = {
            "id": payload.get("id") or f"ab_{uuid4().hex[:12]}",
            "tenant_id": tenant_id,
            "system_id": system_id,
            "mars_user_id": mars_user_id,
            "apaas_user_id": apaas_user_id,
            "apaas_user_name": str(payload.get("apaas_user_name") or ""),
            "bind_source": bind_source,
            "is_active": bool(payload.get("is_active", True)),
            "allowed_menu_ids": list(payload.get("allowed_menu_ids") or []),
            "allowed_operations": [str(x).strip().lower() for x in (payload.get("allowed_operations") or []) if str(x).strip()],
            "updated_at": now,
        }

        if target_idx >= 0:
            existing = dict(self._rows[target_idx])
            existing.update(base)
            existing.setdefault("created_at", now)
            self._rows[target_idx] = existing
            out = existing
        else:
            base["created_at"] = now
            self._rows.append(base)
            out = base

        self._save()
        return APaaSUserBinding(**out)

    def get_binding(self, *, tenant_id: str, system_id: str, mars_user_id: str) -> APaaSUserBinding | None:
        self._load()
        target_key = self._key(str(tenant_id or "default"), str(system_id or ""), str(mars_user_id or ""))
        for row in self._rows:
            row_key = self._key(str(row.get("tenant_id") or "default"), str(row.get("system_id") or ""), str(row.get("mars_user_id") or ""))
            if row_key == target_key:
                try:
                    obj = APaaSUserBinding(**row)
                except Exception:
                    continue
                if obj.is_active:
                    return obj
                return None
        return None

    def sync_bindings(self, items: list[APaaSBindingSyncItem]) -> dict[str, Any]:
        ok = 0
        errors: list[dict[str, Any]] = []
        for idx, item in enumerate(items):
            try:
                self._upsert(item.model_dump(), bind_source=item.bind_source or "sso_sync")
                ok += 1
            except Exception as e:
                errors.append({"index": idx, "error": str(e)})
        return {"total": len(items), "success": ok, "failed": len(errors), "errors": errors}

    def manual_bind(self, req: APaaSManualBindingRequest) -> APaaSUserBinding:
        payload = req.model_dump()
        payload["bind_source"] = "manual"
        return self._upsert(payload, bind_source="manual")

    def list_bindings(
        self,
        *,
        tenant_id: str = "",
        system_id: str = "",
        mars_user_id: str = "",
        limit: int = 200,
    ) -> list[APaaSUserBinding]:
        self._load()
        rows = list(self._rows)
        if tenant_id:
            rows = [x for x in rows if str(x.get("tenant_id") or "default") == str(tenant_id)]
        if system_id:
            rows = [x for x in rows if str(x.get("system_id") or "") == str(system_id)]
        if mars_user_id:
            rows = [x for x in rows if str(x.get("mars_user_id") or "") == str(mars_user_id)]
        out: list[APaaSUserBinding] = []
        n = max(1, min(int(limit or 200), 2000))
        for row in reversed(rows[-n:]):
            try:
                out.append(APaaSUserBinding(**row))
            except Exception:
                continue
        return out


apaas_user_binding_service = APaaSUserBindingService()
