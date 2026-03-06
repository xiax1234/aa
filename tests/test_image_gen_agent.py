from __future__ import annotations

import base64

import pytest

from marsagent.agents.image_gen_agent import ImageGenAgent
from marsagent.models.task_models import AgentTask


def _task(instruction: str, parameters: dict | None = None) -> AgentTask:
    return AgentTask(
        task_type="image_gen_agent",
        instruction=instruction,
        parameters=parameters or {},
    )


@pytest.mark.asyncio
async def test_image_gen_agent_requires_configured_image_model(monkeypatch):
    monkeypatch.setattr("marsagent.agents.image_gen_agent.get_active_model_ids_by_type", lambda: {})
    agent = ImageGenAgent()
    res = await agent.execute(_task("画一只猫"))
    assert res.success is False
    assert "文生图模型" in (res.error or "")


@pytest.mark.asyncio
async def test_image_gen_agent_handles_b64_result(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "marsagent.agents.image_gen_agent.get_active_model_ids_by_type",
        lambda: {"image": "img-test"},
    )
    monkeypatch.setattr(
        "marsagent.agents.image_gen_agent.get_model_config",
        lambda _mid: {
            "model_type": "image",
            "base_url": "https://api.example.com/openai/v1",
            "api_key": "sk-test",
            "model": "gpt-image-1",
        },
    )

    class _Resp:
        status_code = 200
        content = b'{"ok":true}'
        text = '{"ok":true}'

        @staticmethod
        def json():
            return {
                "data": [
                    {"b64_json": base64.b64encode(b"fakepngbytes").decode("utf-8")},
                ]
            }

    class _Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def post(self, *args, **kwargs):
            return _Resp()

    monkeypatch.setattr("marsagent.agents.image_gen_agent.httpx.AsyncClient", lambda *args, **kwargs: _Client())

    agent = ImageGenAgent()
    res = await agent.execute(_task("画一只戴墨镜的柴犬"))

    assert res.success is True
    assert "![文生图结果](" in (res.summary or "")
    images = (res.data or {}).get("images") or []
    assert len(images) == 1
    assert str(images[0]).startswith("/uploads/generated-images/")
    saved = tmp_path / str(images[0]).lstrip("/")
    assert saved.exists()


@pytest.mark.asyncio
async def test_image_gen_agent_returns_clear_message_on_404(monkeypatch):
    monkeypatch.setattr(
        "marsagent.agents.image_gen_agent.get_active_model_ids_by_type",
        lambda: {"image": "img-test"},
    )
    monkeypatch.setattr(
        "marsagent.agents.image_gen_agent.get_model_config",
        lambda _mid: {
            "model_type": "image",
            "base_url": "https://api.example.com/openai/v1",
            "api_key": "sk-test",
            "model": "gpt-image-1",
        },
    )

    class _Resp:
        status_code = 404
        content = b"404 page not found"
        text = "404 page not found"

    class _Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def post(self, *args, **kwargs):
            return _Resp()

    monkeypatch.setattr("marsagent.agents.image_gen_agent.httpx.AsyncClient", lambda *args, **kwargs: _Client())

    agent = ImageGenAgent()
    res = await agent.execute(_task("画一张科幻海报"))

    assert res.success is False
    assert "文生图模型不可用" in (res.error or "")


@pytest.mark.asyncio
async def test_image_gen_agent_supports_jiekou_v3_images_response(monkeypatch):
    monkeypatch.setattr(
        "marsagent.agents.image_gen_agent.get_active_model_ids_by_type",
        lambda: {"image": "img-v3"},
    )
    monkeypatch.setattr(
        "marsagent.agents.image_gen_agent.get_model_config",
        lambda _mid: {
            "model_type": "image",
            "base_url": "https://api.jiekou.ai/v3/",
            "api_key": "sk-test",
            "model": "nano-banana-pro-light-t2i",
        },
    )

    captured = {}

    class _Resp:
        status_code = 200
        content = b'{"images":["https://example.com/a.png"]}'
        text = '{"images":["https://example.com/a.png"]}'

        @staticmethod
        def json():
            return {"images": ["https://example.com/a.png"]}

    class _Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def post(self, url, headers=None, json=None):
            captured["url"] = url
            captured["payload"] = json
            return _Resp()

    monkeypatch.setattr("marsagent.agents.image_gen_agent.httpx.AsyncClient", lambda *args, **kwargs: _Client())

    agent = ImageGenAgent()
    res = await agent.execute(_task("画一只蓝色机械猫"))

    assert res.success is True
    assert captured["url"] == "https://api.jiekou.ai/v3/nano-banana-pro-light-t2i"
    assert "model" not in (captured["payload"] or {})
    assert captured["payload"]["size"] == "1x1"
    assert (res.data or {}).get("images") == ["https://example.com/a.png"]
