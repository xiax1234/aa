from __future__ import annotations

import json


def test_builtin_model_type_is_auto_corrected(tmp_path, monkeypatch):
    from marsagent.config import llm_models_store as store

    cfg_dir = tmp_path / "config_data"
    cfg_file = cfg_dir / "llm_models.json"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    cfg_file.write_text(
        json.dumps(
            {
                "active_model_id": "jiekou-opus46",
                "models": {
                    "jiekou-opus46": {
                        "model_id": "jiekou-opus46",
                        "model_name": "opus",
                        "model": "claude-opus-4-6",
                        "base_url": "https://api.jiekou.ai/openai/v1",
                        "api_key": "sk-x",
                        "model_type": "chat",
                    },
                    "jiekou-image": {
                        "model_id": "jiekou-image",
                        "model_name": "GPT 文生图 (接口AI)",
                        "model": "gpt-image-1",
                        "base_url": "https://api.jiekou.ai/openai/v1",
                        "api_key": "sk-x",
                        "model_type": "chat",
                    },
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(store, "CONFIG_DIR", cfg_dir)
    monkeypatch.setattr(store, "STORE_FILE", cfg_file)

    models = store.list_models(include_api_key=True)
    image = next(m for m in models if m["model_id"] == "jiekou-image")
    assert image["model_type"] == "image"

    persisted = json.loads(cfg_file.read_text(encoding="utf-8"))
    assert persisted["models"]["jiekou-image"]["model_type"] == "image"


def test_active_models_are_distinct_by_type(tmp_path, monkeypatch):
    from marsagent.config import llm_models_store as store

    cfg_dir = tmp_path / "config_data"
    cfg_file = cfg_dir / "llm_models.json"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    cfg_file.write_text(
        json.dumps(
            {
                "active_model_id": "jiekou-opus46",
                "models": {
                    "jiekou-opus46": {
                        "model_id": "jiekou-opus46",
                        "model_name": "opus",
                        "model": "claude-opus-4-6",
                        "base_url": "https://api.jiekou.ai/openai/v1",
                        "api_key": "sk-x",
                        "model_type": "chat",
                    },
                    "jiekou-video": {
                        "model_id": "jiekou-video",
                        "model_name": "video",
                        "model": "kling-v2.6-pro-t2v",
                        "base_url": "https://api.jiekou.ai/openai/v1",
                        "api_key": "sk-x",
                        "model_type": "video",
                    },
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(store, "CONFIG_DIR", cfg_dir)
    monkeypatch.setattr(store, "STORE_FILE", cfg_file)

    ok = store.set_active_model_id("jiekou-video")
    assert ok is True
    by_type = store.get_active_model_ids_by_type()
    assert by_type["video"] == "jiekou-video"
    assert by_type["chat"] == "jiekou-opus46"


def test_migrate_nano_banana_legacy_model_name(tmp_path, monkeypatch):
    from marsagent.config import llm_models_store as store

    cfg_dir = tmp_path / "config_data"
    cfg_file = cfg_dir / "llm_models.json"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    cfg_file.write_text(
        json.dumps(
            {
                "active_model_id": "jiekou-opus46",
                "models": {
                    "jiekou-opus46": {
                        "model_id": "jiekou-opus46",
                        "model_name": "opus",
                        "model": "claude-opus-4-6",
                        "base_url": "https://api.jiekou.ai/openai/v1",
                        "api_key": "sk-x",
                        "model_type": "chat",
                    },
                    "jiekou-nano-banana": {
                        "model_id": "jiekou-nano-banana",
                        "model_name": "Nano Banana 文生图 (接口AI)",
                        "model": "nano-banana",
                        "base_url": "https://api.jiekou.ai/v3",
                        "api_key": "sk-x",
                        "model_type": "image",
                    },
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(store, "CONFIG_DIR", cfg_dir)
    monkeypatch.setattr(store, "STORE_FILE", cfg_file)

    models = store.list_models(include_api_key=True)
    row = next(m for m in models if m["model_id"] == "jiekou-nano-banana")
    assert row["model"] == "nano-banana-pro-light-t2i"


def test_image_connectivity_uses_v3_model_endpoint(monkeypatch):
    from marsagent.config import llm_models_store as store

    monkeypatch.setattr(
        store,
        "get_model_config",
        lambda _mid=None: {
            "model_id": "img-v3",
            "model": "nano-banana-pro-light-t2i",
            "model_type": "image",
            "base_url": "https://api.jiekou.ai/v3/",
            "api_key": "sk-test",
        },
    )

    captured = {}

    class _Resp:
        status_code = 200
        text = '{"images":["https://example.com/a.png"]}'

    class _Client:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def post(self, url, headers=None, json=None):
            captured["url"] = url
            captured["payload"] = json
            return _Resp()

    import httpx

    monkeypatch.setattr(httpx, "Client", _Client)
    out = store.test_model_connectivity("img-v3")
    assert out["ok"] is True
    assert out["error_code"] is None
    assert captured["url"] == "https://api.jiekou.ai/v3/nano-banana-pro-light-t2i"
    assert "model" not in (captured["payload"] or {})
    assert captured["payload"]["size"] == "1x1"


def test_model_connectivity_maps_auth_error_code(monkeypatch):
    from marsagent.config import llm_models_store as store

    monkeypatch.setattr(
        store,
        "get_model_config",
        lambda _mid=None: {
            "model_id": "chat-x",
            "model": "gpt-4o",
            "model_type": "chat",
            "base_url": "https://example.com/v1",
            "api_key": "sk-test",
        },
    )

    class _Resp:
        status_code = 401
        text = '{"error":"invalid api key"}'

    class _Client:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def post(self, url, headers=None, json=None):
            return _Resp()

    import httpx

    monkeypatch.setattr(httpx, "Client", _Client)
    out = store.test_model_connectivity("chat-x")
    assert out["ok"] is False
    assert out["error_code"] == "AUTH_INVALID"
