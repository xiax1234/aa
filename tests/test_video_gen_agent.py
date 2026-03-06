from __future__ import annotations

import pytest

from marsagent.agents.video_gen_agent import VideoGenAgent
from marsagent.models.task_models import AgentTask


def _task(instruction: str, parameters: dict | None = None) -> AgentTask:
    return AgentTask(
        task_type="video_gen_agent",
        instruction=instruction,
        parameters=parameters or {},
    )


@pytest.mark.asyncio
async def test_video_gen_agent_requires_configured_video_model(monkeypatch):
    monkeypatch.setattr("marsagent.agents.video_gen_agent.get_active_model_ids_by_type", lambda: {})
    agent = VideoGenAgent()
    res = await agent.execute(_task("生成一个猫咪散步的视频"))
    assert res.success is False
    assert "文生视频模型" in (res.error or "")


@pytest.mark.asyncio
async def test_video_gen_agent_supports_openai_style_response(monkeypatch):
    monkeypatch.setattr(
        "marsagent.agents.video_gen_agent.get_active_model_ids_by_type",
        lambda: {"video": "video-test"},
    )
    monkeypatch.setattr(
        "marsagent.agents.video_gen_agent.get_model_config",
        lambda _mid: {
            "model_type": "video",
            "base_url": "https://api.example.com/openai/v1",
            "api_key": "sk-test",
            "model": "kling-v2.6-pro-t2v",
        },
    )

    captured = {}

    class _Resp:
        status_code = 200
        content = b'{"videos":[{"url":"https://example.com/v.mp4"}]}'
        text = '{"videos":[{"url":"https://example.com/v.mp4"}]}'

        @staticmethod
        def json():
            return {"videos": [{"url": "https://example.com/v.mp4"}]}

    class _Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def post(self, url, headers=None, json=None):
            captured["url"] = url
            captured["payload"] = json
            return _Resp()

    monkeypatch.setattr("marsagent.agents.video_gen_agent.httpx.AsyncClient", lambda *args, **kwargs: _Client())

    agent = VideoGenAgent()
    res = await agent.execute(_task("生成一个产品宣传短视频"))

    assert res.success is True
    assert captured["url"] == "https://api.example.com/openai/v1/video/generations"
    assert (res.data or {}).get("videos") == ["https://example.com/v.mp4"]


@pytest.mark.asyncio
async def test_video_gen_agent_polls_async_task_and_returns_video(monkeypatch):
    monkeypatch.setattr(
        "marsagent.agents.video_gen_agent.get_active_model_ids_by_type",
        lambda: {"video": "video-test"},
    )
    monkeypatch.setattr(
        "marsagent.agents.video_gen_agent.get_model_config",
        lambda _mid: {
            "model_type": "video",
            "base_url": "https://api.jiekou.ai/v3",
            "api_key": "sk-test",
            "model": "kling-v2.6-pro-t2v",
        },
    )

    class _PostResp:
        status_code = 200
        content = b'{"task_id":"task_123"}'
        text = '{"task_id":"task_123"}'

        @staticmethod
        def json():
            return {"task_id": "task_123"}

    class _GetResp:
        status_code = 200
        content = b'{"status":"success","videos":[{"url":"https://example.com/video.mp4"}]}'
        text = '{"status":"success","videos":[{"url":"https://example.com/video.mp4"}]}'

        @staticmethod
        def json():
            return {"status": "success", "videos": [{"url": "https://example.com/video.mp4"}]}

    class _Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def post(self, *args, **kwargs):
            return _PostResp()

        async def get(self, *args, **kwargs):
            return _GetResp()

    monkeypatch.setattr("marsagent.agents.video_gen_agent.httpx.AsyncClient", lambda *args, **kwargs: _Client())
    async def _noop_sleep(*_args, **_kwargs):
        return None
    monkeypatch.setattr("marsagent.agents.video_gen_agent.asyncio.sleep", _noop_sleep)

    agent = VideoGenAgent()
    res = await agent.execute(_task("生成一个赛车漂移视频"))

    assert res.success is True
    assert (res.data or {}).get("videos") == ["https://example.com/video.mp4"]
    assert "已生成" in (res.summary or "")


@pytest.mark.asyncio
async def test_video_gen_agent_returns_task_when_poll_timeout(monkeypatch):
    monkeypatch.setattr(
        "marsagent.agents.video_gen_agent.get_active_model_ids_by_type",
        lambda: {"video": "video-test"},
    )
    monkeypatch.setattr(
        "marsagent.agents.video_gen_agent.get_model_config",
        lambda _mid: {
            "model_type": "video",
            "base_url": "https://api.jiekou.ai/v3",
            "api_key": "sk-test",
            "model": "kling-v2.6-pro-t2v",
        },
    )

    class _PostResp:
        status_code = 200
        content = b'{"task_id":"task_123"}'
        text = '{"task_id":"task_123"}'

        @staticmethod
        def json():
            return {"task_id": "task_123"}

    class _GetResp:
        status_code = 200
        content = b'{"status":"waiting"}'
        text = '{"status":"waiting"}'

        @staticmethod
        def json():
            return {"status": "waiting"}

    class _Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def post(self, *args, **kwargs):
            return _PostResp()

        async def get(self, *args, **kwargs):
            return _GetResp()

    monkeypatch.setattr("marsagent.agents.video_gen_agent.httpx.AsyncClient", lambda *args, **kwargs: _Client())
    async def _noop_sleep(*_args, **_kwargs):
        return None
    monkeypatch.setattr("marsagent.agents.video_gen_agent.asyncio.sleep", _noop_sleep)

    agent = VideoGenAgent()
    res = await agent.execute(_task("生成一个赛车漂移视频", {"poll_timeout_seconds": 3, "poll_interval_seconds": 2}))

    assert res.success is True
    assert (res.data or {}).get("task_id") == "task_123"
    assert "任务已创建" in (res.summary or "")
