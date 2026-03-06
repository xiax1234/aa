from __future__ import annotations

from pathlib import Path

from marsagent.core import auto_onboarding
from marsagent.core.auto_onboarding import (
    build_apaas_onboarding_draft,
    create_apaas_onboarding_confirmation,
    extract_apaas_hints,
    get_apaas_onboarding_confirmation,
    mark_apaas_onboarding_confirmation_applied,
    normalize_system_id,
)


def test_extract_apaas_hints_from_message() -> None:
    msg = "请接入系统 http://apaas-prod.definesys.cn:30679/app/ ，账号 18661220521/Mars888521，aPaaS业务线"
    hints = extract_apaas_hints(msg)
    assert hints["url"].startswith("http://apaas-prod.definesys.cn")
    assert hints["username"] == "18661220521"
    assert hints["password"] == "Mars888521"
    assert hints["business_line"] == "aPaaS"


def test_normalize_system_id_prefers_explicit() -> None:
    assert normalize_system_id("aPaaS-business-line", "", "") == "apaas-business-line"


def test_build_apaas_onboarding_draft() -> None:
    req = {
        "message": "接入 http://apaas-prod.definesys.cn:30679/app/ 账号 18661220521/Mars888521",
        "system_name": "aPaaS业务线",
    }
    draft = build_apaas_onboarding_draft(req)
    assert draft["system"]["id"] == "apaas"
    assert draft["system"]["password_provided"] is True
    assert draft["instance_draft"]["agent_type"] == "apaas_agent"
    assert draft["rule_draft"]["enabled"] is False


def test_onboarding_confirmation_lifecycle(tmp_path: Path) -> None:
    old_file = auto_onboarding._DRAFTS_FILE
    auto_onboarding._DRAFTS_FILE = tmp_path / "drafts.json"
    draft = build_apaas_onboarding_draft(
        {
            "url": "http://apaas-prod.definesys.cn:30679/app/",
            "username": "18661220521",
            "password": "Mars888521",
            "system_name": "aPaaS业务线",
        }
    )
    try:
        created = create_apaas_onboarding_confirmation(created_by="admin", draft=draft, options={"fetch_menus": False})
        rec = get_apaas_onboarding_confirmation(
            draft_id=created["draft_id"],
            confirmation_token=created["confirmation_token"],
            current_user="admin",
            is_admin=True,
        )
        assert rec["draft"]["system"]["name"] == "aPaaS业务线"
        mark_apaas_onboarding_confirmation_applied(created["draft_id"])
        try:
            get_apaas_onboarding_confirmation(
                draft_id=created["draft_id"],
                confirmation_token=created["confirmation_token"],
                current_user="admin",
                is_admin=True,
            )
            assert False, "applied draft should not be reusable"
        except ValueError:
            pass
    finally:
        auto_onboarding._DRAFTS_FILE = old_file
