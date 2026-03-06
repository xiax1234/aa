"""Skills 中台迁移服务：从现有模块抽取存量 skills 到中台。"""

from __future__ import annotations

from collections import defaultdict
import hashlib
import json
import re
from typing import Any

from marsagent.config.agent_config_store import load_all as load_agent_configs
from marsagent.config.agent_instance_store import agent_instance_store
from marsagent.config.datasource_config import datasource_config
from marsagent.config.skill_center_store import skill_center_store
from marsagent.core.apaas_skills import build_apaas_skills
from marsagent.utils.logger import get_logger

logger = get_logger(__name__)

_SAFE_ID_PATTERN = re.compile(r"^[a-z0-9_-]+$")
_SYSTEM_DESC_PREFIX_PATTERN = re.compile(r"^(?:在|为|针对)\s*[「『【\[][^」』】\]]+[」』】\]]\s*")
_RISK_LEVEL_RANK = {"": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}


def _normalize_text_list(values: list[Any] | None) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for item in values or []:
        text = str(item or "").strip()
        if not text:
            continue
        low = text.lower()
        if low in seen:
            continue
        seen.add(low)
        out.append(text)
    return out


def _to_safe_skill_id(candidate_id: str, *, name: str, source: str, source_ref: str) -> str:
    raw = str(candidate_id or "").strip().lower()
    if raw and _SAFE_ID_PATTERN.match(raw):
        return raw
    seed = f"{source}|{source_ref}|{name}|{raw}"
    digest = hashlib.md5(seed.encode("utf-8")).hexdigest()[:12]
    src = re.sub(r"[^a-z0-9_-]+", "-", str(source or "skill").lower()).strip("-") or "skill"
    return f"skill-{src}-{digest}"


def _norm_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip().lower())


def _strip_system_prefix_from_description(desc: Any) -> str:
    text = str(desc or "").strip()
    if not text:
        return ""
    return _SYSTEM_DESC_PREFIX_PATTERN.sub("", text, count=1).strip()


def _normalize_ops(values: Any) -> tuple[str, ...]:
    if not isinstance(values, list):
        return ()
    out = sorted({_norm_text(v) for v in values if _norm_text(v)})
    return tuple(out)


def _binding_items(item: dict[str, Any]) -> list[dict[str, Any]]:
    raw = item.get("bindings")
    if not isinstance(raw, list):
        return []
    return [x for x in raw if isinstance(x, dict)]


def _binding_type(item: dict[str, Any]) -> str:
    bindings = _binding_items(item)
    if not bindings:
        return ""
    return _norm_text(bindings[0].get("type"))


def _binding_system_ids(item: dict[str, Any]) -> set[str]:
    out: set[str] = set()
    for binding in _binding_items(item):
        sid = str(binding.get("id") or binding.get("system_id") or "").strip()
        if sid:
            out.add(sid)
    return out


def _dedup_fingerprint(item: dict[str, Any]) -> tuple[Any, ...]:
    source = _norm_text((item.get("meta") or {}).get("source") if isinstance(item.get("meta"), dict) else "") or _norm_text(item.get("category"))
    name = _norm_text(item.get("name"))
    desc = _norm_text(_strip_system_prefix_from_description(item.get("description")))
    category = _norm_text(item.get("category"))
    mode = _norm_text(item.get("operation_mode")) or "read"
    requires = bool(item.get("requires_confirmation"))
    risk = _norm_text(item.get("risk_level"))
    ops = _normalize_ops(item.get("operations"))
    intents = _normalize_ops(item.get("intent_scope"))
    agent_types = _normalize_ops(item.get("agent_types"))
    binding_type = _binding_type(item)
    return (source, binding_type, category, name, desc, mode, requires, risk, ops, intents, agent_types)


def _merge_text_list(*lists: Any) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    for values in lists:
        if not isinstance(values, list):
            continue
        for item in values:
            text = str(item or "").strip()
            if not text:
                continue
            low = text.lower()
            if low in seen:
                continue
            seen.add(low)
            merged.append(text)
    return merged


def _merge_dict_list(*lists: Any) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    seen: set[str] = set()
    for values in lists:
        if not isinstance(values, list):
            continue
        for item in values:
            if not isinstance(item, dict):
                continue
            key = json.dumps(item, ensure_ascii=False, sort_keys=True, default=str)
            if key in seen:
                continue
            seen.add(key)
            merged.append(item)
    return merged


def _risk_pick(*levels: Any) -> str:
    best = ""
    rank = -1
    for lv in levels:
        text = _norm_text(lv)
        cur = _RISK_LEVEL_RANK.get(text, 0)
        if cur > rank:
            rank = cur
            best = text
    return best


def _skill_from_agent_config_item(skill: Any, *, source: str, source_ref: str, agent_type: str = "") -> dict[str, Any] | None:
    if isinstance(skill, str):
        name = skill.strip()
        if not name:
            return None
        return {
            "name": name,
            "category": source,
            "tags": [source, source_ref],
            "agent_types": [agent_type] if agent_type else [],
            "meta": {"source": source, "source_ref": source_ref},
        }
    if not isinstance(skill, dict):
        return None

    sid = str(skill.get("id") or "").strip()
    name = str(skill.get("name") or sid).strip()
    if not name:
        return None

    description = str(skill.get("description") or skill.get("instructions") or "").strip()
    bindings = skill.get("bindings") if isinstance(skill.get("bindings"), list) else []
    operations = _normalize_text_list(skill.get("operations") if isinstance(skill.get("operations"), list) else [])
    intent_scope = _normalize_text_list(skill.get("intent_scope") if isinstance(skill.get("intent_scope"), list) else [])
    tags = _normalize_text_list([*(skill.get("tags") if isinstance(skill.get("tags"), list) else []), source, source_ref])
    operation_mode = str(skill.get("operation_mode") or "").strip().lower()
    if operation_mode not in {"read", "write"}:
        operation_mode = "read"

    return {
        "id": sid,
        "name": name,
        "description": description,
        "category": str(skill.get("category") or source),
        "tags": tags,
        "agent_types": _normalize_text_list(
            [*(skill.get("agent_types") if isinstance(skill.get("agent_types"), list) else []), *( [agent_type] if agent_type else [])]
        ),
        "operations": operations,
        "intent_scope": intent_scope,
        "operation_mode": operation_mode,
        "requires_confirmation": bool(skill.get("requires_confirmation", False)),
        "risk_level": str(skill.get("risk_level") or "").strip(),
        "bindings": [x for x in bindings if isinstance(x, dict)],
        "meta": {
            "source": source,
            "source_ref": source_ref,
            "examples": skill.get("examples") if isinstance(skill.get("examples"), list) else [],
        },
    }


def _skill_from_apaas_item(skill: dict[str, Any], *, system_id: str, system_name: str) -> dict[str, Any] | None:
    if not isinstance(skill, dict):
        return None
    sid = str(skill.get("id") or "").strip()
    name = str(skill.get("name") or "").strip()
    if not name:
        return None
    return {
        "id": sid,
        "name": name,
        "description": str(skill.get("description") or "").strip(),
        "category": str(skill.get("category") or "apaas"),
        "tags": _normalize_text_list([f"apaas:{system_id}", system_name, "apaas"]),
        "agent_types": ["apaas_agent", "lowcode_builder_agent"],
        "operations": _normalize_text_list(skill.get("operations") if isinstance(skill.get("operations"), list) else []),
        "intent_scope": _normalize_text_list(skill.get("required_fields") if isinstance(skill.get("required_fields"), list) else []),
        "operation_mode": "write" if bool(skill.get("requires_confirmation")) else "read",
        "requires_confirmation": bool(skill.get("requires_confirmation", False)),
        "risk_level": str(skill.get("risk_level") or "").strip(),
        "bindings": [{"type": "apaas", "id": system_id, "name": system_name}],
        "meta": {
            "source": "apaas_system",
            "system_id": system_id,
            "scope_menus": skill.get("scope_menus") if isinstance(skill.get("scope_menus"), list) else [],
            "openapi_refs": skill.get("openapi_refs") if isinstance(skill.get("openapi_refs"), list) else [],
        },
    }


def _skill_from_openclaw_item(skill: dict[str, Any], *, system_id: str, system_name: str) -> dict[str, Any] | None:
    if not isinstance(skill, dict):
        return None
    name = str(skill.get("name") or "").strip()
    if not name:
        return None
    sid = str(skill.get("id") or "").strip() or f"openclaw_{system_id}_{name}"
    return {
        "id": sid,
        "name": name,
        "description": str(skill.get("description") or "").strip(),
        "category": "openclaw",
        "tags": _normalize_text_list([f"openclaw:{system_id}", system_name, "openclaw"]),
        "agent_types": ["openclaw_agent"],
        "operations": _normalize_text_list(skill.get("operations") if isinstance(skill.get("operations"), list) else []),
        "intent_scope": _normalize_text_list(skill.get("intent_scope") if isinstance(skill.get("intent_scope"), list) else []),
        "operation_mode": "write" if bool(skill.get("requires_confirmation")) else "read",
        "requires_confirmation": bool(skill.get("requires_confirmation", False)),
        "risk_level": str(skill.get("risk_level") or "").strip(),
        "bindings": [{"type": "openclaw", "id": system_id, "name": system_name}],
        "meta": {"source": "openclaw_system", "system_id": system_id},
    }


def _collect_candidate_skills() -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []

    # 1) Agent 编排配置 skills
    try:
        all_cfg = load_agent_configs()
        if isinstance(all_cfg, dict):
            for agent_name, cfg in all_cfg.items():
                skills = (cfg or {}).get("skills")
                if not isinstance(skills, list):
                    continue
                for item in skills:
                    rec = _skill_from_agent_config_item(
                        item,
                        source="agent_config",
                        source_ref=str(agent_name),
                        agent_type=str(agent_name),
                    )
                    if rec:
                        candidates.append(rec)
    except Exception as e:
        logger.warning("skills_migration_collect_agent_configs_failed", error=str(e))

    # 2) 智能体实例 skills
    try:
        instances = agent_instance_store.list_instances("all", "", True)
        for inst in instances:
            if not isinstance(inst, dict):
                continue
            cfg = inst.get("config") or {}
            skills = cfg.get("skills") if isinstance(cfg, dict) else None
            if not isinstance(skills, list):
                continue
            ref = str(inst.get("id") or "")
            agent_type = str(inst.get("agent_type") or "")
            for item in skills:
                rec = _skill_from_agent_config_item(
                    item,
                    source="agent_instance",
                    source_ref=ref,
                    agent_type=agent_type,
                )
                if rec:
                    candidates.append(rec)
    except Exception as e:
        logger.warning("skills_migration_collect_agent_instances_failed", error=str(e))

    # 3) aPaaS 系统菜单生成技能
    try:
        for sys in datasource_config.list_apaas_systems():
            menus = list(getattr(sys, "allowed_menus", []) or [])
            if not menus:
                continue
            generated = build_apaas_skills(str(getattr(sys, "name", "") or getattr(sys, "id", "")), menus)
            for skill in generated:
                rec = _skill_from_apaas_item(
                    skill,
                    system_id=str(getattr(sys, "id", "")),
                    system_name=str(getattr(sys, "name", "") or getattr(sys, "id", "")),
                )
                if rec:
                    candidates.append(rec)
    except Exception as e:
        logger.warning("skills_migration_collect_apaas_failed", error=str(e))

    # 4) OpenClaw 技能目录
    try:
        for sys in datasource_config.list_openclaw_systems():
            catalog = list(getattr(sys, "skills_catalog", []) or [])
            for skill in catalog:
                rec = _skill_from_openclaw_item(
                    skill if isinstance(skill, dict) else {},
                    system_id=str(getattr(sys, "id", "")),
                    system_name=str(getattr(sys, "name", "") or getattr(sys, "id", "")),
                )
                if rec:
                    candidates.append(rec)
    except Exception as e:
        logger.warning("skills_migration_collect_openclaw_failed", error=str(e))

    return candidates


def migrate_existing_skills(
    *,
    actor: str = "system",
    dry_run: bool = False,
    overwrite: bool = False,
) -> dict[str, Any]:
    """迁移现有 skills 到中台。

    注意：仅写 Skills 中台，不改写原有模块配置，保证兼容与无侵入。
    """
    existing = skill_center_store.list_skills()
    by_id = {str(x.get("id") or "").strip().lower(): x for x in existing if str(x.get("id") or "").strip()}
    by_name = {str(x.get("name") or "").strip().lower(): x for x in existing if str(x.get("name") or "").strip()}

    candidates = _collect_candidate_skills()
    dedup: dict[str, dict[str, Any]] = {}
    for item in candidates:
        sid = str(item.get("id") or "").strip().lower()
        name = str(item.get("name") or "").strip().lower()
        key = sid or f"name:{name}"
        if not key or key == "name:":
            continue
        if key not in dedup:
            dedup[key] = item
            continue
        # 合并补全
        merged = dict(dedup[key])
        for field in ("tags", "agent_types", "operations", "intent_scope"):
            vals = _normalize_text_list([*(merged.get(field) or []), *(item.get(field) or [])])
            if vals:
                merged[field] = vals
        if not merged.get("description") and item.get("description"):
            merged["description"] = item["description"]
        if not merged.get("risk_level") and item.get("risk_level"):
            merged["risk_level"] = item["risk_level"]
        if not merged.get("requires_confirmation") and item.get("requires_confirmation"):
            merged["requires_confirmation"] = True
        dedup[key] = merged

    created = 0
    updated = 0
    skipped = 0
    errors = 0
    source_counter: dict[str, int] = defaultdict(int)
    rows: list[dict[str, Any]] = []

    for item in dedup.values():
        source = str((item.get("meta") or {}).get("source") or item.get("category") or "unknown")
        source_counter[source] += 1

        name = str(item.get("name") or "").strip()
        if not name:
            skipped += 1
            continue

        sid = _to_safe_skill_id(
            str(item.get("id") or "").strip(),
            name=name,
            source=source,
            source_ref=str((item.get("meta") or {}).get("source_ref") or ""),
        )
        item["id"] = sid

        matched_by_id = by_id.get(sid.lower()) if sid else None
        matched_by_name = by_name.get(name.lower())
        target = matched_by_id or matched_by_name

        if target and not overwrite:
            skipped += 1
            rows.append({"name": name, "id": sid or str(target.get("id") or ""), "result": "skipped_exists"})
            continue

        if dry_run:
            if target:
                updated += 1
                rows.append({"name": name, "id": sid or str(target.get("id") or ""), "result": "would_update"})
            else:
                created += 1
                rows.append({"name": name, "id": sid, "result": "would_create"})
            continue

        try:
            if target:
                target_id = str(target.get("id") or "")
                patch = dict(item)
                patch.pop("id", None)
                skill_center_store.update_skill(target_id, patch, updated_by=actor)
                updated += 1
                rows.append({"name": name, "id": target_id, "result": "updated"})
                latest = skill_center_store.get_skill(target_id) or {"id": target_id, "name": name}
                by_id[target_id.lower()] = latest
                by_name[name.lower()] = latest
            else:
                created_item = skill_center_store.create_skill(item, created_by=actor)
                created += 1
                rows.append({"name": name, "id": created_item.get("id", ""), "result": "created"})
                cid = str(created_item.get("id") or "").strip()
                if cid:
                    by_id[cid.lower()] = created_item
                by_name[name.lower()] = created_item
        except Exception as e:
            errors += 1
            rows.append({"name": name, "id": sid, "result": "error", "error": str(e)})
            logger.warning("skills_migration_item_failed", name=name, skill_id=sid, error=str(e))

    summary = {
        "ok": errors == 0,
        "dry_run": dry_run,
        "overwrite": overwrite,
        "candidates": len(dedup),
        "created": created,
        "updated": updated,
        "skipped": skipped,
        "errors": errors,
        "by_source": dict(source_counter),
        "items": rows,
    }
    logger.info(
        "skills_migration_done",
        dry_run=dry_run,
        overwrite=overwrite,
        candidates=summary["candidates"],
        created=created,
        updated=updated,
        skipped=skipped,
        errors=errors,
    )
    return summary


def deduplicate_skills(
    *,
    actor: str = "system",
    dry_run: bool = False,
) -> dict[str, Any]:
    """合并“同能力、不同系统”的重复 Skill。

    仅操作 Skills 中台，不影响其它模块原始配置。
    """
    items = skill_center_store.list_skills()
    groups: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
    for item in items:
        sid = str(item.get("id") or "").strip()
        name = str(item.get("name") or "").strip()
        if not sid or not name:
            continue
        groups[_dedup_fingerprint(item)].append(item)

    merged_groups = 0
    updated = 0
    removed = 0
    errors = 0
    rows: list[dict[str, Any]] = []

    for fp_items in groups.values():
        if len(fp_items) <= 1:
            continue

        binding_types = {_binding_type(x) for x in fp_items if _binding_type(x)}
        if len(binding_types) != 1:
            continue

        sys_ids: set[str] = set()
        for x in fp_items:
            sys_ids.update(_binding_system_ids(x))
        if len(sys_ids) <= 1:
            continue

        merged_groups += 1
        ordered = sorted(fp_items, key=lambda x: (str(x.get("created_at") or ""), str(x.get("id") or "")))
        keeper = ordered[0]
        keeper_id = str(keeper.get("id") or "")
        remove_ids = [str(x.get("id") or "") for x in ordered[1:] if str(x.get("id") or "")]

        merged_description = ""
        for x in ordered:
            candidate = _strip_system_prefix_from_description(x.get("description"))
            if len(candidate) > len(merged_description):
                merged_description = candidate
        if not merged_description:
            merged_description = str(keeper.get("description") or "")

        merged_meta: dict[str, Any] = dict(keeper.get("meta") or {}) if isinstance(keeper.get("meta"), dict) else {}
        merged_meta["merged_from_ids"] = sorted(set(remove_ids))
        merged_meta["merged_system_ids"] = sorted(sys_ids)
        merged_meta["merged_at"] = "skill_center_dedup"

        patch = {
            "description": merged_description,
            "tags": _merge_text_list(*[x.get("tags") for x in ordered]),
            "agent_types": _merge_text_list(*[x.get("agent_types") for x in ordered]),
            "operations": _merge_text_list(*[x.get("operations") for x in ordered]),
            "intent_scope": _merge_text_list(*[x.get("intent_scope") for x in ordered]),
            "bindings": _merge_dict_list(*[x.get("bindings") for x in ordered]),
            "enabled": any(bool(x.get("enabled", True)) for x in ordered),
            "requires_confirmation": any(bool(x.get("requires_confirmation", False)) for x in ordered),
            "risk_level": _risk_pick(*[x.get("risk_level") for x in ordered]),
            "meta": merged_meta,
        }

        if dry_run:
            updated += 1
            removed += len(remove_ids)
            rows.append(
                {
                    "keep_id": keeper_id,
                    "remove_ids": remove_ids,
                    "result": "would_merge",
                    "systems": sorted(sys_ids),
                }
            )
            continue

        try:
            skill_center_store.update_skill(keeper_id, patch, updated_by=actor)
            updated += 1
            for rid in remove_ids:
                if rid == keeper_id:
                    continue
                if skill_center_store.delete_skill(rid):
                    removed += 1
            rows.append(
                {
                    "keep_id": keeper_id,
                    "remove_ids": remove_ids,
                    "result": "merged",
                    "systems": sorted(sys_ids),
                }
            )
        except Exception as e:
            errors += 1
            rows.append({"keep_id": keeper_id, "remove_ids": remove_ids, "result": "error", "error": str(e)})
            logger.warning("skills_dedup_group_failed", keep_id=keeper_id, remove_ids=remove_ids, error=str(e))

    summary = {
        "ok": errors == 0,
        "dry_run": dry_run,
        "groups": merged_groups,
        "updated": updated,
        "removed": removed,
        "errors": errors,
        "items": rows,
    }
    logger.info(
        "skills_dedup_done",
        dry_run=dry_run,
        groups=merged_groups,
        updated=updated,
        removed=removed,
        errors=errors,
    )
    return summary
