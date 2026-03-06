from marsagent.agents.rag_agent import RAGAgent, _simple_chunk


def test_simple_chunk_splits_text():
    text = "a" * 2000
    chunks = _simple_chunk(text, chunk_size=400, overlap=50)
    assert len(chunks) >= 4
    assert all(isinstance(c, str) for c in chunks)


def test_rag_capabilities_present():
    agent = RAGAgent()
    caps = agent.get_capabilities()
    assert caps


def test_rag_capabilities_text_contains_name():
    agent = RAGAgent()
    text = agent.get_capabilities_text()
    assert "rag_agent" in text


async def test_rag_health_check():
    agent = RAGAgent()
    ok = await agent.health_check()
    assert isinstance(ok, bool)


def test_simple_chunk_empty():
    assert _simple_chunk("") == []
