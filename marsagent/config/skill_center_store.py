"""Skills 中台配置存储。"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from marsagent.utils.json_store import SafeJsonStore

CONFIG_FILE = Path("config_data/skills_center.json")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_text_list(values: list[Any] | None) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for v in values or []:
        text = str(v or "").strip()
        if not text:
            continue
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(text)
    return out


def _sanitize_skill_id(raw: str) -> str:
    text = str(raw or "").strip().lower()
    text = re.sub(r"[^a-z0-9_-]+", "-", text)
    text = re.sub(r"-{2,}", "-", text).strip("-")
    return text


def _build_skill_id(name: str) -> str:
    slug = _sanitize_skill_id(name)
    if slug:
        return f"skill-{slug}"
    return f"skill-{uuid.uuid4().hex[:10]}"


class SkillCenterStore:
    """Skills 中台存储（JSON，带原子写入与锁）。"""

    def __init__(self, config_file: Path | str = CONFIG_FILE) -> None:
        self._file = Path(config_file)
        self._json_store = SafeJsonStore(self._file)

    def _ensure_dir(self) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)

    def _load(self) -> dict[str, Any]:
        self._ensure_dir()
        data = self._json_store.read(default={"skills": {}})
        if not isinstance(data, dict):
            return {"skills": {}}
        skills = data.get("skills")
        if not isinstance(skills, dict):
            data["skills"] = {}
        return data

    def _save(self, data: dict[str, Any]) -> None:
        self._ensure_dir()
        self._json_store.write(data)

    @staticmethod
    def _base_record(skill_id: str, name: str, by: str) -> dict[str, Any]:
        now = _utc_now()
        return {
            "id": skill_id,
            "name": name,
            "description": "",
            "category": "",
            "tags": [],
            "agent_types": [],
            "operations": [],
            "intent_scope": [],
            "operation_mode": "read",
            "requires_confirmation": False,
            "risk_level": "",
            "bindings": [],
            "enabled": True,
            "meta": {},
            "version": 1,
            "created_by": by,
            "updated_by": by,
            "created_at": now,
            "updated_at": now,
        }

    @staticmethod
    def _sanitize_payload(payload: dict[str, Any], *, partial: bool) -> dict[str, Any]:
        out: dict[str, Any] = {}

        def put_str(key: str) -> None:
            if key in payload:
                out[key] = str(payload.get(key) or "").strip()

        put_str("name")
        put_str("description")
        put_str("category")
        put_str("risk_level")

        if "operation_mode" in payload:
            mode = str(payload.get("operation_mode") or "").strip().lower()
            if mode and mode not in {"read", "write"}:
                raise ValueError("operation_mode 仅支持 read/write")
            out["operation_mode"] = mode or "read"

        for key in ("tags", "agent_types", "operations", "intent_scope"):
            if key in payload:
                out[key] = _normalize_text_list(payload.get(key))

        if "bindings" in payload:
            raw_bindings = payload.get("bindings")
            if raw_bindings is None:
                out["bindings"] = []
            elif isinstance(raw_bindings, list):
                out["bindings"] = [x for x in raw_bindings if isinstance(x, dict)]
            else:
                raise ValueError("bindings 必须是数组")

        if "meta" in payload:
            meta = payload.get("meta")
            if meta is None:
                out["meta"] = {}
            elif isinstance(meta, dict):
                out["meta"] = meta
            else:
                raise ValueError("meta 必须是对象")

        for key in ("requires_confirmation", "enabled"):
            if key in payload:
                out[key] = bool(payload.get(key))

        if not partial:
            name = str(out.get("name") or "").strip()
            if not name:
                raise ValueError("name 不能为空")

        return out

    def list_skills(
        self,
        *,
        q: str = "",
        category: str = "",
        enabled: bool | None = None,
    ) -> list[dict[str, Any]]:
        data = self._load()
        items = [dict(v) for v in data.get("skills", {}).values() if isinstance(v, dict)]
        q_text = str(q or "").strip().lower()
        category_text = str(category or "").strip().lower()

        def matched(item: dict[str, Any]) -> bool:
            if enabled is not None and bool(item.get("enabled", True)) is not enabled:
                return False
            if category_text and str(item.get("category") or "").strip().lower() != category_text:
                return False
            if not q_text:
                return True
            haystacks = [
                str(item.get("id") or ""),
                str(item.get("name") or ""),
                str(item.get("description") or ""),
                " ".join([str(x) for x in (item.get("tags") or [])]),
            ]
            return any(q_text in h.lower() for h in haystacks)

        filtered = [x for x in items if matched(x)]
        filtered.sort(key=lambda x: str(x.get("updated_at") or ""), reverse=True)
        return filtered

    def get_skill(self, skill_id: str) -> dict[str, Any] | None:
        data = self._load()
        item = data.get("skills", {}).get(str(skill_id or "").strip())
        if not isinstance(item, dict):
            return None
        return dict(item)

    def create_skill(self, payload: dict[str, Any], *, created_by: str) -> dict[str, Any]:
        data = self._load()
        skills = data.setdefault("skills", {})
        sanitized = self._sanitize_payload(payload, partial=False)

        requested_id = str(payload.get("id") or "").strip()
        skill_id = _sanitize_skill_id(requested_id) if requested_id else _build_skill_id(sanitized["name"])
        if not skill_id:
            skill_id = f"skill-{uuid.uuid4().hex[:10]}"
        if skill_id in skills:
            raise ValueError(f"skill_id 已存在: {skill_id}")

        rec = self._base_record(skill_id, sanitized["name"], created_by)
        rec.update(sanitized)
        rec["id"] = skill_id
        rec["name"] = str(rec.get("name") or "").strip()
        if not rec["name"]:
            raise ValueError("name 不能为空")
        skills[skill_id] = rec
        self._save(data)
        return dict(rec)

    def update_skill(self, skill_id: str, payload: dict[str, Any], *, updated_by: str) -> dict[str, Any]:
        sid = str(skill_id or "").strip()
        if not sid:
            raise ValueError("skill_id 不能为空")
        data = self._load()
        skills = data.setdefault("skills", {})
        current = skills.get(sid)
        if not isinstance(current, dict):
            raise KeyError(sid)
        patch = self._sanitize_payload(payload, partial=True)
        if "name" in patch and not str(patch.get("name") or "").strip():
            raise ValueError("name 不能为空")

        rec = dict(current)
        rec.update(patch)
        rec["id"] = sid
        rec["version"] = int(rec.get("version") or 1) + 1
        rec["updated_at"] = _utc_now()
        rec["updated_by"] = updated_by
        skills[sid] = rec
        self._save(data)
        return dict(rec)

    def delete_skill(self, skill_id: str) -> bool:
        sid = str(skill_id or "").strip()
        if not sid:
            return False
        data = self._load()
        skills = data.setdefault("skills", {})
        existed = sid in skills
        if existed:
            skills.pop(sid, None)
            self._save(data)
        return existed


skill_center_store = SkillCenterStore()

