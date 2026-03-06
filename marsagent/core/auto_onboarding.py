"""自动接入草案生成：从用户输入提取 aPaaS 接入信息。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from marsagent.core.apaas_skills import build_apaas_skills

_DRAFTS_FILE = Path(os.environ.get("MARS_APAAS_ONBOARDING_DRAFTS_FILE", "config_data/apaas_onboarding_drafts.json"))
_DRAFT_TTL_SEC = 30 * 60


def mask_secret(value: str) -> str:
    s = (value or "").strip()
    if not s:
        return ""
    if len(s) <= 2:
        return s[0] + "*"
    if len(s) <= 6:
        return s[:1] + "***" + s[-1:]
    return s[:2] + "****" + s[-2:]


def extract_apaas_hints(message: str) -> dict[str, str]:
    """从自然语言中提取 URL/账号/密码/业务线等线索。"""
    text = (message or "").strip()
    out: dict[str, str] = {}
    if not text:
        return out

    m = re.search(r"(https?://[^\s]+)", text)
    if m:
        out["url"] = m.group(1).strip()

    m = re.search(r"用户名[:：\s]*([^\s/，。；;]+)", text, re.IGNORECASE)
    if m:
        out["username"] = m.group(1).strip()
    m = re.search(r"账号[:：\s]*([^\s/，。；;]+)", text, re.IGNORECASE)
    if m and not out.get("username"):
        out["username"] = m.group(1).strip()
    m = re.search(r"密码[:：\s]*([^\s/，。；;]+)", text, re.IGNORECASE)
    if m:
        out["password"] = m.group(1).strip()

    # 常见写法：账号 18661220521/Mars888521（避免误识别 URL 路径 /app）
    m = re.search(
        r"(?:账号|用户名)[:：\s]*([A-Za-z0-9_.@+-]{3,})\s*/\s*([^\s/，。；;]{3,})",
        text,
        re.IGNORECASE,
    )
    if m:
        out["username"] = m.group(1).strip()
        out["password"] = m.group(2).strip()
    else:
        for pair in re.finditer(r"\b([A-Za-z0-9_.@+-]{3,})\s*/\s*([^\s/，。；;]{3,})\b", text):
            prefix = text[max(0, pair.start() - 12):pair.start()].lower()
            if "http" in prefix or "https" in prefix:
                continue
            out.setdefault("username", pair.group(1).strip())
            out.setdefault("password", pair.group(2).strip())
            break

    m = re.search(r"([A-Za-z0-9_\u4e00-\u9fa5]+)业务线", text)
    if m:
        out["business_line"] = m.group(1).strip()

    m = re.search(r"系统名称[:：\s]*([A-Za-z0-9_\-\u4e00-\u9fa5]+)", text)
    if m:
        out["system_name"] = m.group(1).strip()
    elif out.get("business_line"):
        out["system_name"] = f"{out['business_line']}业务线"
    return out


def normalize_system_id(explicit_id: str, system_name: str, url: str) -> str:
    """生成稳定的系统 ID（可读且可重复）。"""
    raw = (explicit_id or "").strip()
    if not raw:
        if system_name:
            raw = system_name
        else:
            parsed = urlparse(url or "")
            raw = parsed.hostname or "apaas-system"
    # 保留字母数字与连接符
    sid = raw.lower().replace("_", "-")
    sid = re.sub(r"[^a-z0-9\-]+", "-", sid)
    sid = re.sub(r"-{2,}", "-", sid).strip("-")
    return sid or "apaas-system"


def build_apaas_onboarding_draft(req: dict[str, Any]) -> dict[str, Any]:
    """生成 aPaaS 自动接入草案（系统/实例/规则）。"""
    message = str(req.get("message") or "")
    hints = extract_apaas_hints(message)

    url = str(req.get("url") or hints.get("url") or "").strip()
    username = str(req.get("username") or hints.get("username") or "").strip()
    password = str(req.get("password") or hints.get("password") or "").strip()
    business_line = str(req.get("business_line") or hints.get("business_line") or "").strip()
    system_name = str(req.get("system_name") or hints.get("system_name") or "").strip()
    if not system_name:
        system_name = "aPaaS系统"
    system_id = normalize_system_id(str(req.get("system_id") or ""), system_name, url)
    allowed_menus = req.get("allowed_menus") if isinstance(req.get("allowed_menus"), list) else []

    trigger_keywords = ["apaas", system_name]
    if business_line:
        trigger_keywords.append(f"{business_line}业务线")
    trigger_keywords = [x for i, x in enumerate(trigger_keywords) if x and x not in trigger_keywords[:i]]

    rule_id = f"apaas_{system_id}_query_draft"
    draft = {
        "system": {
            "id": system_id,
            "name": system_name,
            "url": url,
            "username": username,
            "password_masked": mask_secret(password),
            "password_provided": bool(password),
            "business_line": business_line,
        },
        "instance_draft": {
            "name": f"{system_name}查询助手",
            "description": f"自动接入草案：{system_name}",
            "agent_type": "apaas_agent",
            "config": {
                "bound_apaas": [system_id],
                "system_prompt": f"优先查询系统「{system_name}」，若菜单不明确先追问确认。",
                "skills": build_apaas_skills(system_name, allowed_menus),
            },
            "published": False,
        },
        "rule_draft": {
            "id": rule_id,
            "enabled": False,
            "priority": 60,
            "intent": f"apaas_{system_id}_query",
            "target_agent_type": "apaas_agent",
            "trigger_all_keywords": trigger_keywords,
            "required_fields": [],
            "summary_instruction": "优先返回明细，若菜单有歧义必须先追问确认菜单。",
            "instruction_template": (
                f"在aPaaS系统「{system_name}」中执行查询；若用户未明确菜单，先确认菜单后再查。"
            ),
        },
    }
    return draft


def _ensure_parent() -> None:
    _DRAFTS_FILE.parent.mkdir(parents=True, exist_ok=True)


def _load_store() -> dict[str, Any]:
    _ensure_parent()
    if not _DRAFTS_FILE.exists():
        return {"drafts": []}
    try:
        data = json.loads(_DRAFTS_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("drafts"), list):
            return data
    except Exception:
        pass
    return {"drafts": []}


def _save_store(data: dict[str, Any]) -> None:
    _ensure_parent()
    _DRAFTS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _now_ts() -> int:
    return int(time.time())


def purge_expired_apaas_onboarding_drafts() -> int:
    store = _load_store()
    drafts = store.get("drafts", [])
    now = _now_ts()
    kept = [d for d in drafts if int(d.get("expires_at", 0) or 0) > now and d.get("status") == "pending"]
    removed = len(drafts) - len(kept)
    if removed:
        store["drafts"] = kept
        _save_store(store)
    return removed


def create_apaas_onboarding_confirmation(
    *,
    created_by: str,
    draft: dict[str, Any],
    options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """创建一次确认草案，返回 draft_id + confirmation_token。"""
    purge_expired_apaas_onboarding_drafts()
    token = secrets.token_urlsafe(24)
    draft_id = f"onb_{uuid.uuid4().hex[:12]}"
    now = _now_ts()
    rec = {
        "draft_id": draft_id,
        "created_by": created_by or "admin",
        "created_at": now,
        "expires_at": now + _DRAFT_TTL_SEC,
        "status": "pending",
        "token_hash": _hash_token(token),
        "draft": draft,
        "options": options or {},
    }
    store = _load_store()
    drafts = store.get("drafts", [])
    drafts = [d for d in drafts if d.get("draft_id") != draft_id]
    drafts.append(rec)
    store["drafts"] = drafts[-300:]
    _save_store(store)
    return {
        "draft_id": draft_id,
        "confirmation_token": token,
        "expires_at": rec["expires_at"],
        "draft": draft,
        "options": rec["options"],
    }


def get_apaas_onboarding_confirmation(
    *,
    draft_id: str,
    confirmation_token: str,
    current_user: str,
    is_admin: bool = False,
) -> dict[str, Any]:
    """读取并校验确认草案。"""
    purge_expired_apaas_onboarding_drafts()
    store = _load_store()
    for rec in store.get("drafts", []):
        if str(rec.get("draft_id") or "") != draft_id:
            continue
        if rec.get("status") != "pending":
            raise ValueError("该草案已提交或失效，请重新预览生成草案")
        if int(rec.get("expires_at", 0) or 0) <= _now_ts():
            raise ValueError("草案已过期，请重新预览生成草案")
        if not is_admin and (rec.get("created_by") or "") != (current_user or ""):
            raise ValueError("无权限使用该草案")
        if _hash_token(confirmation_token) != (rec.get("token_hash") or ""):
            raise ValueError("确认令牌无效，请重新预览生成草案")
        return rec
    raise ValueError("草案不存在，请重新预览生成草案")


def mark_apaas_onboarding_confirmation_applied(draft_id: str) -> None:
    store = _load_store()
    changed = False
    for rec in store.get("drafts", []):
        if str(rec.get("draft_id") or "") == draft_id:
            rec["status"] = "applied"
            changed = True
            break
    if changed:
        _save_store(store)


def mark_apaas_onboarding_confirmation_cancelled(draft_id: str) -> None:
    store = _load_store()
    changed = False
    for rec in store.get("drafts", []):
        if str(rec.get("draft_id") or "") == draft_id:
            rec["status"] = "cancelled"
            changed = True
            break
    if changed:
        _save_store(store)
