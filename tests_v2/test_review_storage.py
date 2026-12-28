"""Сохранность договоров, заметок и решений при повторном разборе."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.storage import Store
from punkt_v2 import demo, settings
from punkt_v2.api import create_app
from punkt_v2.risks import StubRisksModel
from punkt_v2.settings import Settings
from test_demo import DEMO, open_demo, ready
from test_documents_api import ask, docx_text, upload, wait
from test_findings_api import decide
from test_ocr_review import as_scan, review
from test_risks import server, settled  # noqa: F401
from test_side_switch import start


def test_default_demo_folder(tmp_path, monkeypatch):
    personal = tmp_path / "v2"
    monkeypatch.setattr(settings, "default_data_dir", lambda: personal)
    assert Settings.from_env({}).resolved_data_dir() == personal
    assert Settings.from_env(DEMO).resolved_data_dir() != personal
    explicit = Settings.from_env({**DEMO, "PUNKT_V2_DEMO": "1", "PUNKT_V2_DATA_DIR": str(tmp_path)})
    assert explicit.resolved_data_dir() == tmp_path.resolve()


def test_demo_refuses_personal_data_before_recovery(tmp_path):
    app = create_app(Settings(data_dir=tmp_path, retriever="legacy"))
    with TestClient(app, base_url="http://127.0.0.1") as client:
        client.headers["X-CSRF-Token"] = client.get("/api/health").json()["csrf_token"]
        identifier = wait(client, upload(client)["id"])["id"]
        store = app.state.runtime.store
        before = store.update(identifier, lambda d: d.update(status="parsing"))
        file = Path(before["files"][0]["_path"])
        content = file.read_bytes()
    (tmp_path / demo.SAVED_NAME).write_text("{}", encoding="utf-8")
    with pytest.raises(RuntimeError, match="PUNKT_V2_DATA_DIR"), open_demo(tmp_path, PUNKT_V2_DEMO="1"):
        pass
    assert store.get(identifier) == before and file.read_bytes() == content


def test_demo_refuses_files_without_database(tmp_path):
    folder = tmp_path / "documents" / "old"
    folder.mkdir(parents=True)
    file = folder / "original.txt"
    file.write_bytes(b"original")
    with pytest.raises(RuntimeError, match="PUNKT_V2_DATA_DIR"), open_demo(tmp_path):
        pass
    assert file.read_bytes() == b"original"


def test_old_demo_volume_and_restart_without_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(demo, "SAMPLES", demo.SAMPLES[:2])
    with open_demo(tmp_path) as client:
        samples = ready(client)
        visitor = wait(client, upload(client)["id"])["id"]
    # Старый том без метки, модель не сохранила разбор.
    with Store(tmp_path).connect() as db:
        db.execute("PRAGMA application_id = 0")
    samples.path.unlink()
    with open_demo(tmp_path, PUNKT_V2_DEMO="1") as client:
        ids = ready(client).ids
        assert len(ids) == 2 and client.get(f"/api/documents/{visitor}").status_code == 404
    with open_demo(tmp_path) as client:
        assert ready(client).ids == ids
    app = create_app(Settings(data_dir=tmp_path, retriever="legacy"))
    with pytest.raises(RuntimeError, match="PUNKT_V2_DATA_DIR"), TestClient(app):
        pass


def rerun(client, doc):
    assert client.post(f"/api/documents/{doc['id']}/analyse").status_code == 202
    return settled(client, doc["id"])


def archived(doc):
    return [f for entry in doc.get("review_history", []) for f in entry["findings"]]


@pytest.mark.parametrize("status,note", [("open", "Сверено с оригиналом, сумма верна"), ("discuss", "")])
def test_confirmed_scan_keeps_review_in_history(server, status, note):
    client = server(None)
    doc = as_scan(client, settled(client, upload(client)["id"])["id"])
    finding = next(f for f in doc["findings"] if f["rule_id"] == "ocr_review")
    assert decide(client, doc, finding, status=status, note=note).status_code == 200
    assert review(client, doc).status_code == 200
    after = rerun(client, doc)
    assert not any(f["rule_id"] == "ocr_review" for f in after["findings"])
    old, = archived(after)
    assert (old["id"], old["source_ids"], old["status"], old["note"]) == (finding["id"], finding["source_ids"], status, note)
    if note:
        assert note in docx_text(client.get(f"/api/documents/{doc['id']}/export").content)
    assert archived(rerun(client, after)) == [old]


def test_unchanged_scan_keeps_note_and_plain_confirmation_adds_no_history(server):
    client = server(None)
    doc = as_scan(client, settled(client, upload(client)["id"])["id"])
    finding = next(f for f in doc["findings"] if f["rule_id"] == "ocr_review")
    assert decide(client, doc, finding, note="Сверить").status_code == 200
    same = rerun(client, doc)
    kept = next(f for f in same["findings"] if f["id"] == finding["id"])
    assert kept["note"] == "Сверить" and not archived(same)
    assert decide(client, same, kept, note="").status_code == 200
    assert review(client, same).status_code == 200
    assert not rerun(client, same).get("review_history")


class Fines(StubRisksModel):
    clauses = ("3.1",)

    def answer(self, schema, system, prompt):
        if "fines" in schema.model_fields and self.clauses:
            payload = json.loads(prompt.split("ДАННЫЕ:\n", 1)[1])
            ids = {s["clause"]: s["id"] for s in payload["sources"]}
            self.replies = [{"fines": {"source_ids": [ids[c] for c in self.clauses], "verdict": "risk",
                                       "severity": "high", "why": "Работнику придётся заплатить штраф."}}]
        return super().answer(schema, system, prompt)


def fine(doc):
    return next(f for f in doc["findings"] if f["id"] == "model:fines")


@pytest.fixture
def reviewed(server):
    model = Fines()
    client = server(model)
    data = ("ТРУДОВОЙ ДОГОВОР\n3.1. За опоздание работник уплачивает штраф 500 рублей.\n"
            "7.2. За потерю пропуска работник уплачивает штраф 50 000 рублей.\n").encode()
    doc = settled(client, upload(client, data=data)["id"])
    assert decide(client, doc, fine(doc), status="accepted", note="За опоздание").status_code == 200
    return client, model, doc


def test_new_clause_opens_a_new_question(reviewed):
    client, model, doc = reviewed
    model.clauses = ("7.2",)
    after = rerun(client, doc)
    new = fine(after)
    assert new["source_ids"] != fine(doc)["source_ids"]
    assert (new["status"], new["note"]) == ("open", "") and new["question"]
    old, = archived(after)
    assert (old["status"], old["note"], old["source_ids"]) == ("accepted", "За опоздание", fine(doc)["source_ids"])
    assert after["review_history"][-1]["run_id"] == doc["analysis"]["run_id"]
    assert archived(rerun(client, after)) == [old]


def test_overlap_is_with_the_original_decision(reviewed):
    client, model, doc = reviewed
    for clauses in (("7.2", "3.1"), ("3.1", "7.2")):
        model.clauses = clauses
        after = rerun(client, doc)
        kept = fine(after)
        assert len(kept["source_ids"]) == 2
        assert (kept["status"], kept["note"]) == ("accepted", "За опоздание")
        assert not archived(after)
    model.clauses = ("7.2",)
    assert fine(rerun(client, doc))["status"] == "open"


def test_new_decision_on_two_clauses_survives_a_shorter_list(reviewed):
    client, model, doc = reviewed
    model.clauses = ("3.1", "7.2")
    both = rerun(client, doc)
    assert decide(client, both, fine(both), status="discuss", note="Оба штрафа").status_code == 200
    model.clauses = ("7.2",)
    after = rerun(client, both)
    assert (fine(after)["status"], fine(after)["note"]) == ("discuss", "Оба штрафа")
    assert not archived(after)


def test_missing_topic_archived_once_and_restored_on_same_sources(reviewed):
    client, model, doc = reviewed
    model.clauses = ()
    after = rerun(client, doc)
    old, = archived(after)
    assert old["note"] == "За опоздание" and archived(rerun(client, doc)) == [old]
    model.clauses = ("3.1",)
    kept = fine(rerun(client, doc))
    assert (kept["status"], kept["note"]) == ("accepted", "За опоздание")


@pytest.mark.parametrize("switch", [False, True])
def test_pending_review_from_old_version_without_sources(reviewed, switch):
    client, model, doc = reviewed
    path = f"/api/documents/{doc['id']}"

    def pending(d):
        d["findings"] = [f for f in d["findings"] if f.get("found_by") != "model"]
        d["_model_decisions"] = {"model:fines": {"status": "accepted", "note": "За опоздание"}}
        d["analysis"]["risks_model"]["state"] = "pending"

    client.app.state.runtime.store.update(doc["id"], pending)
    model.clauses = ("7.2",)
    if switch:
        assert client.patch(path, json={"party": "neutral"}).status_code == 200
        after = settled(client, doc["id"])
    else:
        after = rerun(client, doc)
    assert (fine(after)["status"], fine(after)["note"]) == ("open", "")
    old, = archived(after)
    assert (old["status"], old["note"]) == ("accepted", "За опоздание")
    assert after["review_history"][-1]["party"] == "employee"
    assert "За опоздание" in docx_text(client.get(f"{path}/export").content)


@pytest.mark.parametrize("change", [{"party": "employer"}, {"profile": "services", "party": "client"}])
def test_full_queue_leaves_whole_document_untouched(server, monkeypatch, change):
    client, model, doc, path = start(server)
    assert decide(client, doc, fine(doc), status="accepted", note="Проверено").status_code == 200
    runtime = client.app.state.runtime
    before = runtime.store.get(doc["id"])
    monkeypatch.setattr(runtime.jobs.queue, "full", lambda: True)
    assert client.patch(path, json={**change, "title": "Новое название"}).status_code == 409
    assert runtime.store.get(doc["id"]) == before and not runtime.jobs.busy(doc["id"])
    assert client.patch(path, json={"notes": "Дополнение"}).status_code == 200
    assert model.prompts == []


def test_side_change_archives_answers_only_after_admission(server, monkeypatch):
    client = server(None)
    doc = settled(client, upload(client)["id"])
    path = f"/api/documents/{doc['id']}"
    assert ask(client, doc["id"], "Кто стороны договора?").status_code == 200
    change = {"party": "employer", "notes": "Проверить"}
    runtime = client.app.state.runtime
    before = runtime.store.get(doc["id"])
    with monkeypatch.context() as patch:
        patch.setattr(runtime.jobs.queue, "full", lambda: True)
        assert client.patch(path, json=change).status_code == 409
    assert runtime.store.get(doc["id"]) == before
    changed = client.patch(path, json=change)
    assert changed.status_code == 200 and changed.json()["status"] == "queued"
    after = settled(client, doc["id"])
    assert (after["party"], after["notes"], after["messages"]) == ("employer", "Проверить", [])
    assert after["review_history"][-1]["messages"]
