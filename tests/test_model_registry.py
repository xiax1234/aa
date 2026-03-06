from marsagent.config.model_registry import get_model_config, list_models, set_active_model_id


def test_model_registry_has_default_model():
    models = list_models()
    assert isinstance(models, list)
    assert len(models) >= 1
    cfg = get_model_config()
    assert cfg.get("model_name")


def test_set_active_model_invalid_returns_false():
    assert set_active_model_id("___not_exists___") is False

