"""Смена стороны без нового вызова модели: проверенные ответы лежат в документе (risks.ANSWERS_KEY), сторону применяет код."""
from __future__ import annotations

import json
import threading

import pytest
from fastapi.testclient import TestClient

from punkt_v2 import jobs, risks
from punkt_v2.api import create_app
from punkt_v2.model_boundary import ModelBoundaryError
from punkt_v2.settings import Settings

from test_documents_api import upload, wait
from test_risks import server, settled  # noqa: F401 (server: фикстура)
from test_second_side import CONTRACT, SAID, Answers

ALL = {**SAID, "severance": ("12 окладов", "работодатель")}


def start(server, model=None, party="employee"):  # noqa: F811
    model = model or Answers(ALL)
    client = server(model)
    doc = settled(client, upload(client, data=CONTRACT, profile="employment", party=party)["id"])
    model.prompts.clear()
    return client, model, doc, f"/api/documents/{doc['id']}"


def spy_pick(client):
    modes, calls = client.app.state.modes, []
    pick = modes.pick
    modes.pick = lambda seen: calls.append(seen) or pick(seen)
    return calls


def stored(client, doc):
    return client.app.state.runtime.store.get(doc["id"])


def shown(doc):
    return {f["topic"] for f in doc["findings"] if f["found_by"] == "model"}


def test_switching_the_side_asks_nothing_and_shows_its_findings(server):  # noqa: F811
    client, model, doc, path = start(server)
    assert shown(doc) == {"fines", "bonus_discretion"} and doc["analysis"]["risks_model"]["other_side"] == 1
    assert client.patch(f"{path}/findings/model:fines", json={"status": "discuss", "note": "спросить"}).status_code == 200
    # Место модели не сверяется (в облаке страница без X-Punkt-Place получила бы отказ): договор никуда не уходит.
    picked = spy_pick(client)
    assert client.patch(path, json={"party": "employer"}).status_code == 200 and picked == []
    employer = settled(client, doc["id"])
    assert shown(employer) == {"severance"} and employer["fields"] == doc["fields"]
    step = employer["analysis"]["risks_model"]
    assert (step["state"], step["calls"], step["input_tokens"], step["risk_count"], step["other_side"]) == ("done", 0, 0, 1, 2)
    assert employer["analysis"]["run_id"] != doc["analysis"]["run_id"] and employer["analysis"]["party"] == "employer"
    assert [w for w in employer["analysis"]["warnings"] if "модель" in w.lower()] == [w for w in doc["analysis"]["warnings"] if "модель" in w.lower()]
    client.patch(path, json={"party": "neutral"})
    assert shown(settled(client, doc["id"])) == {"fines", "bonus_discretion", "severance"}
    client.patch(path, json={"party": "employee"})
    back = settled(client, doc["id"])
    fines = next(f for f in back["findings"] if f["id"] == "model:fines")
    assert (fines["status"], fines["note"]) == ("open", "спросить") and shown(back) == shown(doc)
    assert model.prompts == []
    # Для каждой стороны то же, что показал бы новый разбор моделью.
    for party in ("employer", "employee"):
        client.patch(path, json={"party": party})
        saved = settled(client, doc["id"])
        client.post(f"{path}/analyse")
        fresh = settled(client, doc["id"])
        keys = ("title", "explanation", "question", "severity", "source_ids", "legal_basis", "superseded_by")
        assert [[f.get(k) for k in keys] for f in saved["findings"]] == [[f.get(k) for k in keys] for f in fresh["findings"]]
    assert model.prompts


def test_answers_stay_inside_and_go_with_the_contract(server, tmp_path):  # noqa: F811
    client, _, doc, path = start(server)
    saved = stored(client, doc)[risks.ANSWERS_KEY]
    assert len(saved["answers"]) == 14 and not any("rejected_why" in a for a in saved["answers"])
    assert risks.ANSWERS_KEY not in json.dumps(doc) and risks.ANSWERS_KEY.encode() not in client.get(f"{path}/export?format=json").content
    assert client.delete(path).status_code == 200
    assert client.app.state.runtime.store.get(doc["id"]) is None
    with client.app.state.runtime.store.connect() as db:
        rows = [tuple(r) for table in ("documents", "runs") for r in db.execute(f"SELECT * FROM {table}")]
    assert risks.ANSWERS_KEY not in str(rows) and doc["id"] not in str(rows)


@pytest.mark.parametrize("change", [
    lambda d: d.pop(risks.ANSWERS_KEY),                                          # разобран до этой версии
    lambda d: d[risks.ANSWERS_KEY].update(prompt_version="risks-v1.1"),
    lambda d: d[risks.ANSWERS_KEY].update(check_version=3),
    lambda d: d[risks.ANSWERS_KEY].update(source_revision=99),                   # ответы к другому тексту
    lambda d: d[risks.ANSWERS_KEY]["answers"].pop(),                             # список тем сменился
    lambda d: d["analysis"]["risks_model"].update(state="interrupted"),
    lambda d: d["analysis"]["fields_model"].update(state="failed") if "fields_model" in d["analysis"] else d.pop(risks.ANSWERS_KEY),
])
def test_without_fitting_answers_the_model_is_asked_again(server, change):  # noqa: F811
    client, model, doc, path = start(server)
    client.app.state.runtime.store.update(doc["id"], change)
    picked = spy_pick(client)  # договор уйдёт к модели: место на странице сверяется
    assert client.patch(path, json={"party": "employer"}).status_code == 200 and picked == [None]
    assert shown(settled(client, doc["id"])) == {"severance"} and model.prompts
    model.prompts.clear()
    client.patch(path, json={"party": "employee"})  # теперь ответы сохранены
    assert shown(settled(client, doc["id"])) == {"fines", "bonus_discretion"} and model.prompts == []


def test_another_type_needs_a_new_analysis(server):  # noqa: F811
    client, model, doc, path = start(server)
    client.patch(path, json={"profile": "services", "party": "provider"})
    other = settled(client, doc["id"])
    assert other["profile"] == "services" and model.prompts and shown(other) == set()
    assert stored(client, doc)[risks.ANSWERS_KEY]["profile"] == "services"
    model.prompts.clear()
    client.patch(path, json={"profile": "employment", "party": "employee"})
    assert shown(settled(client, doc["id"])) == {"fines", "bonus_discretion"} and model.prompts
    # Тип «другой»: тем нет, сохранять нечего, прежние ответы не остаются.
    client.patch(path, json={"profile": "other", "party": "neutral"})
    settled(client, doc["id"])
    assert risks.ANSWERS_KEY not in stored(client, doc)


def test_unfinished_step_is_not_saved(server):  # noqa: F811
    class Half(Answers):
        def answer(self, schema, system, prompt):
            if "severance" in schema.model_fields:
                raise ModelBoundaryError("model_timeout")
            return super().answer(schema, system, prompt)
    client, model, doc, path = start(server, Half(ALL))
    assert doc["analysis"]["risks_model"]["unchecked"] and risks.ANSWERS_KEY not in stored(client, doc)
    client.patch(path, json={"party": "employer"})
    settled(client, doc["id"])
    assert model.prompts  # у другой стороны ещё есть шанс получить ответ по пропущенным темам


def test_cancel_and_restart_keep_the_answers(server, tmp_path, monkeypatch):  # noqa: F811
    client, model, doc, path = start(server)
    started, hold, analyse = threading.Event(), threading.Event(), jobs.analyse_document

    def slow(*args, **kwargs):
        started.set()
        assert hold.wait(20)
        return analyse(*args, **kwargs)
    monkeypatch.setattr(jobs, "analyse_document", slow)
    client.patch(path, json={"party": "employer"})
    assert started.wait(20)
    assert client.post(f"{path}/cancel").json()["status"] == "cancelling"
    hold.set()
    assert wait(client, doc["id"])["status"] == "cancelled"
    monkeypatch.setattr(jobs, "analyse_document", analyse)
    # Отменили и вернули прежнюю сторону: ответы на месте, модель не нужна.
    client.patch(path, json={"party": "employee"})
    assert shown(settled(client, doc["id"])) == {"fines", "bonus_discretion"} and model.prompts == []
    client.__exit__(None, None, None)
    # После перезапуска даже без модели смена стороны не теряет её замечаний.
    with TestClient(create_app(Settings(data_dir=tmp_path / "d0", retriever="legacy", fields_model=False), model=None),
                    base_url="http://127.0.0.1") as again:
        again.headers["X-CSRF-Token"] = again.get("/api/health").json()["csrf_token"]
        again.patch(path, json={"party": "employer"})
        employer = settled(again, doc["id"])
        assert shown(employer) == {"severance"} and not any("пока не подключена" in w for w in employer["analysis"]["warnings"])
    client.__enter__()  # фикстура закроет сама
