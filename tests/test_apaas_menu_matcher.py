from marsagent.agents.apaas.menu_matcher import (
    extract_explicit_menu_hint,
    guess_menu_keywords_from_instruction,
    iter_menus,
    preflight_check,
    resolve_menus_from_keywords,
    split_keywords,
)


def test_split_keywords_basic() -> None:
    assert split_keywords(["商机、项目收入管理"]) == ["商机", "项目收入管理"]


def test_split_keywords_dedup() -> None:
    assert split_keywords(["商机", "商机"]) == ["商机"]


def test_split_keywords_strip_suffix() -> None:
    assert split_keywords(["商机的数据"]) == ["商机"]


def test_split_keywords_max_6() -> None:
    result = split_keywords(["a、b、c、d、e、f、g、h"])
    assert len(result) <= 6


def test_guess_menu_keywords_todo() -> None:
    result = guess_menu_keywords_from_instruction("帮我查一下待办")
    assert "我的待办" in result


def test_guess_menu_keywords_invoice() -> None:
    result = guess_menu_keywords_from_instruction("查一下预计开票数据")
    assert "项目收入管理" in result


def test_extract_explicit_menu_hint_found() -> None:
    assert extract_explicit_menu_hint('仅查询「商机管理」菜单') == "商机管理"


def test_extract_explicit_menu_hint_none() -> None:
    assert extract_explicit_menu_hint("帮我查数据") == ""


def test_iter_menus_flat() -> None:
    menus = [{"menuName": "A"}, {"menuName": "B", "children": [{"menuName": "C"}]}]
    result = iter_menus(menus)
    assert len(result) == 3


def test_resolve_menus_exact_match() -> None:
    menus = [{"menuName": "商机管理", "id": "1", "formId": "f1"}]
    resolved, missing, suggestions = resolve_menus_from_keywords(menus, ["商机"])
    assert len(resolved) == 1
    assert resolved[0][1]["menuName"] == "商机管理"
    assert missing == []
    assert "商机" in suggestions


def test_resolve_menus_missing() -> None:
    menus = [{"menuName": "商机管理", "id": "1", "formId": "f1"}]
    resolved, missing, suggestions = resolve_menus_from_keywords(menus, ["不存在的菜单xyz"])
    assert resolved == []
    assert "不存在的菜单xyz" in missing
    assert "不存在的菜单xyz" in suggestions


def test_resolve_menus_prefers_real_menu_over_group_same_name() -> None:
    menus = [
        {"menuName": "客户管理", "id": "g1", "menuType": "GROUP"},
        {"menuName": "客户管理", "id": "m1", "menuType": "MENU", "formId": "f-customer"},
    ]
    resolved, _, _ = resolve_menus_from_keywords(menus, ["客户管理"])
    assert len(resolved) == 1
    assert resolved[0][1].get("id") == "m1"


def test_resolve_menus_prefers_previous_menu_context() -> None:
    menus = [
        {"menuName": "商机金额明细", "id": "m1", "menuType": "MODEL", "formId": "f1"},
        {"menuName": "商机管理", "id": "m2", "menuType": "MODEL", "formId": "f2"},
    ]
    resolved, _, _ = resolve_menus_from_keywords(menus, ["商机"], preferred_menu_names=["商机管理"])
    assert len(resolved) == 1
    assert resolved[0][1].get("id") == "m2"


def test_preflight_check_blocks_group_menu() -> None:
    ok, msg = preflight_check(
        scoped_menus=[{"id": "g1", "menuName": "客户管理", "menuType": "GROUP"}],
        resolved=[("客户管理", {"id": "g1", "menuName": "客户管理", "menuType": "GROUP"})],
        menu_keywords=["客户管理"],
    )
    assert ok is False
    assert "上级分组菜单" in msg
