from marsagent.core.orchestrator_helpers import (
    _extract_json_obj,
    _looks_like_direct_query_request,
)


def test_extract_json_obj_from_markdown_text() -> None:
    text = "结果如下:\n```json\n{\"need_agent\": true, \"reason\": \"query\"}\n```"
    obj = _extract_json_obj(text)
    assert obj is not None
    assert obj["need_agent"] is True


def test_looks_like_direct_query_request_keywords() -> None:
    assert _looks_like_direct_query_request("请查询数据库中的收入统计")
    assert not _looks_like_direct_query_request("你好，今天天气不错")
