"""Журнал событий app/observability.py: его пишут punkt_v2/jobs.py и punkt_v2/api.py."""
import pytest


@pytest.mark.parametrize("name", ["analysis_started", "analysis_finished"])
@pytest.mark.parametrize("intent", ["clause_audit", "PRIVATE_UNKNOWN_INTENT"])
def test_actual_event_json_keeps_trusted_audit_intent_and_suppresses_private_payload(tmp_path, name, intent):
    import json
    from app.observability import event, make_logger

    logger = make_logger(tmp_path)
    event(logger, name, run_id="owned-run", document_id="owned-document", intent=intent,
          prompt="PRIVATE_SOURCE_CANARY", source_text="PRIVATE_SOURCE_CANARY",
          unknown_private_field="PRIVATE_SOURCE_CANARY")
    for handler in logger.handlers:
        handler.flush()
    raw = (tmp_path / "events.jsonl").read_text()
    row = json.loads(raw)
    assert row["event"] == name and row["run_id"] == "owned-run"
    assert row["document_id"] == "owned-document"
    assert "PRIVATE_SOURCE_CANARY" not in raw
    if intent == "clause_audit":
        assert row["intent"] == "clause_audit"
    else:
        assert "intent" not in row and "PRIVATE_UNKNOWN_INTENT" not in raw
