from unittest.mock import patch

from marsagent.config.llm_config import get_llm, llm_request_context


def test_get_llm_uses_context_model_override():
    with patch("marsagent.config.llm_config.get_active_model_id", return_value="default"), \
         patch("marsagent.config.llm_config.get_model_config", return_value={"supports_multimodal": True}), \
         patch("marsagent.config.llm_config._get_llm_cached", return_value=object()) as mock_cached:
        with llm_request_context(model_id="model_b"):
            _ = get_llm()
        mock_cached.assert_called_once()
        assert mock_cached.call_args.args[0] == "model_b"


def test_get_llm_fallback_to_multimodal_model():
    def _fake_get_model_config(model_id=None):
        if model_id == "text_only":
            return {"supports_multimodal": False}
        return {"supports_multimodal": True}

    with patch("marsagent.config.llm_config.get_active_model_id", return_value="text_only"), \
         patch("marsagent.config.llm_config.get_model_config", side_effect=_fake_get_model_config), \
         patch(
             "marsagent.config.llm_config.list_models",
             return_value=[{"model_id": "text_only", "supports_multimodal": False}, {"model_id": "vision_pro", "supports_multimodal": True}],
         ), \
         patch("marsagent.config.llm_config._get_llm_cached", return_value=object()) as mock_cached:
        _ = get_llm(multimodal_required=True)
        mock_cached.assert_called_once()
        assert mock_cached.call_args.args[0] == "vision_pro"
