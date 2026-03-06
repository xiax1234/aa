from pathlib import Path

from marsagent.config import feedback_store as feedback_module
from marsagent.config.feedback_store import FeedbackStore


def test_save_overwrites_existing_feedback_by_session_message_user(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(feedback_module, "FEEDBACK_JSON", tmp_path / "feedback_records.json")
    store = FeedbackStore()
    store.init(None)

    first = store.save(
        {
            "session_id": "sess_a",
            "trace_id": "",
            "message_index": 2,
            "rating": 1,
            "comment": "",
            "username": "admin",
        }
    )
    second = store.save(
        {
            "session_id": "sess_a",
            "trace_id": "",
            "message_index": 2,
            "rating": 0,
            "comment": "撤销",
            "username": "admin",
        }
    )

    assert first["id"] == second["id"]
    assert int(second["rating"]) == 0
    assert second["comment"] == "撤销"
