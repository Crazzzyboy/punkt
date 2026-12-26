"""Решения по замечаниям: PATCH /api/documents/{id}/findings/{finding_id} и «Мой итог».

Модель не вызывается: замечания строят правила app/analysis.py. Решения по замечаниям
модели и их перенос при смене стороны проверяет tests_v2/test_risks.py.
"""
from __future__ import annotations

from pathlib import Path

from app.brief import build_brief
from test_documents_api import docx_text, server, upload, wait  # noqa: F401 (server: фикстура)

ROOT = Path(__file__).resolve().parents[1]
RISKY_A = ROOT / "data" / "samples" / "employment_risky_a.txt"


def decide(client, doc, finding, **values):
    expected = {key: finding["edit_tokens"][key] for key in values}
    return client.patch(f"/api/documents/{doc['id']}/findings/{finding['id']}", json={**values, "expected": expected})


def test_decision_and_note_go_to_personal_summary(server):
    doc = wait(server, upload(server, path=RISKY_A)["id"])
    finding = next(f for f in doc["findings"] if f.get("action"))
    saved = decide(server, doc, finding, status="discuss", note="Спросить на собеседовании")
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert (body["id"], body["status"], body["note"]) == (finding["id"], "discuss", "Спросить на собеседовании")
    assert body["edit_tokens"]["status"] != finding["edit_tokens"]["status"]
    stored = next(f for f in server.get(f"/api/documents/{doc['id']}").json()["findings"] if f["id"] == finding["id"])
    assert (stored["status"], stored["note"]) == ("discuss", "Спросить на собеседовании")
    brief = docx_text(server.get(f"/api/documents/{doc['id']}/export?view=brief&format=docx").content)
    assert "Моё решение: Спрошу контрагента" in brief
    assert "Вопрос контрагенту: " + finding["question"] in brief
    assert "Моя заметка: Спросить на собеседовании" in brief
    # Снять решение: снова «Ещё не решил».
    again = decide(server, doc, body, status="open")
    assert again.status_code == 200 and again.json()["status"] == "open"


def test_decision_is_guarded(server):
    doc = wait(server, upload(server, path=RISKY_A)["id"])
    finding = doc["findings"][0]
    path = f"/api/documents/{doc['id']}/findings/{finding['id']}"
    assert decide(server, doc, finding, status="accepted").status_code == 200
    # Второе окно со старым токеном не перезаписывает решение молча.
    stale = decide(server, doc, finding, status="resolved")
    assert stale.status_code == 409 and stale.json()["detail"]["code"] == "edit_conflict"
    assert server.patch(path, json={"expected": {}}).status_code == 422
    assert server.patch(path, json={"status": "maybe"}).status_code == 422
    assert server.patch(path, json={"status": "open", "extra": 1}).status_code == 422
    assert server.patch(path, json={"note": "x" * 6001}).status_code == 422
    assert server.patch(path, json={"note": "строка\x07"}).status_code == 422
    assert server.patch(f"/api/documents/{doc['id']}/findings/nope", json={"status": "open"}).status_code == 404
    assert server.patch("/api/documents/" + "b" * 32 + f"/findings/{finding['id']}", json={"status": "open"}).status_code == 404
    assert server.patch(path, json={"status": "open"}, headers={"X-CSRF-Token": ""}).status_code == 403


def test_side_change_rereads_resets_decisions_keeps_notes(server):
    doc = wait(server, upload(server, path=RISKY_A, profile="auto", party="neutral")["id"])
    assert doc["party"] == "neutral" and doc["profile"] == "employment"
    finding = doc["findings"][0]
    decided = decide(server, doc, finding, status="discuss", note="уточнить").json()
    # Смена стороны с токеном: сервер сам ставит разбор заново.
    changed = server.patch(f"/api/documents/{doc['id']}",
                           json={"party": "employee", "expected": {"party": doc["edit_tokens"]["party"]}})
    assert changed.status_code == 200 and changed.json()["status"] == "queued"
    again = wait(server, doc["id"])
    assert again["party"] == "employee" and again["analysis"]["run_id"] != doc["analysis"]["run_id"]
    # Решение принималось за другую сторону: оно уходит в историю и сбрасывается, заметка остаётся
    # (app/review_history.py:archive_review, как в app/main.py).
    kept = next(f for f in again["findings"] if f["id"] == finding["id"])
    assert (kept["status"], kept["note"]) == ("open", "уточнить")
    assert again["review_history"][-1]["findings"][0]["status"] == "discuss"
    # Токен от прежнего разбора больше не подходит: сторона входит в контекст токена.
    assert decide(server, again, decided, status="accepted").status_code == 409
    # Тип договора и сторона вместе, одним запросом.
    both = server.patch(f"/api/documents/{doc['id']}", json={
        "profile": "services", "party": "client",
        "expected": {"profile": again["edit_tokens"]["profile"], "party": again["edit_tokens"]["party"]}})
    assert both.status_code == 200
    final = wait(server, doc["id"])
    assert (final["profile"], final["party"]) == ("services", "client")


def test_personal_summary_skips_rules_finding_repeated_by_model(document):
    """Замечание правил с superseded_by простой интерфейс не показывает: в «Моём итоге» его тоже нет."""
    document["findings"] = [
        {"id": "model:probation", "title": "Испытательный срок", "found_by": "model", "status": "discuss"},
        {"id": "rule-probation", "title": "Испытание", "found_by": "rules", "superseded_by": "model:probation"},
        {"id": "rule-orphan", "title": "Без пары", "found_by": "rules", "superseded_by": "model:gone"},
    ]
    brief = build_brief(document)
    assert [f["id"] for f in brief["findings"]] == ["model:probation", "rule-orphan"]
    assert brief["counts"]["total"] == 2 and brief["findings"][0]["status_label"] == "Спрошу контрагента"
