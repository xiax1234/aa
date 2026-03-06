from marsagent.utils.llm_cache import llm_cache


def test_llm_cache_roundtrip_and_clear():
    key, cached = llm_cache.get_or_none(model_id="m1", messages="hello", temperature=0.0, kwargs={})
    assert cached is None
    llm_cache.set(key, "world")
    _, cached2 = llm_cache.get_or_none(model_id="m1", messages="hello", temperature=0.0, kwargs={})
    assert cached2 is not None
    assert cached2.content == "world"
    assert llm_cache.clear() >= 1
