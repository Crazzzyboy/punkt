"""Условия моделью в разборе (задача 45): шаг после правил, поля документа, сводка, выгрузки, трассы.

Модель: заглушка условий (fields.StubConditionsModel), сеть не нужна. Файлы читает
настоящий app/parsing.py, как в test_documents_api.py.
"""
from __future__ import annotations

import io
import json
import logging
import threading
from pathlib import Path

import pytest
from docx import Document
from fastapi.testclient import TestClient

from app.storage import Store
from punkt_v2.api import create_app
from punkt_v2.fields import (ABSENT_VALUE, BLANK_VALUE, GROUPS, StubConditionsModel, extract_conditions,
                             to_document_fields)
from punkt_v2.jobs import FIELDS_DONE_WARNING, FIELDS_MODEL_WARNING, RULES_WARNING, Jobs
from punkt_v2.model_boundary import ModelBoundaryError
from punkt_v2.settings import Settings
from punkt_v2.traces import read_spans

from test_documents_api import SAMPLE, upload, wait

# Трудовой договор-форма: оклад оставлен пропуском, остальное заполнено.
FORM = """ТРУДОВОЙ ДОГОВОР
1.1. Работодатель — ООО «Пример», работник — Иванов Иван Иванович.
1.2. Работник принимается на должность бухгалтера в отдел учёта.
2.1. Дата начала работы: 01.02.2027.
3.1. Работнику устанавливается должностной оклад в размере ________ рублей в месяц.
3.2. Зарплату перечисляют 10-го и 25-го числа каждого месяца.
""".encode("utf-8")


class FormModel(StubConditionsModel):
    """Заглушка, которая «видит» пропуск: условие из blank с пропуском в кандидате → blank
    с опорой на этот фрагмент; из absent → «нет». Остальное как у StubConditionsModel
    (present по первому кандидату). last_usage: токены, как у настоящего адаптера."""

    def __init__(self, blank=(), absent=(), replies=(), provider="stub", release: threading.Event | None = None):
        super().__init__(replies)
        self.blank, self.absent, self.provider, self.release = set(blank), set(absent), provider, release
        self.last_usage = {"input_tokens": 1000, "output_tokens": 50}

    def answer(self, schema, system, prompt):
        if self.release is not None:
            self.release.wait(10)
        if not self.replies:
            payload, _ = json.JSONDecoder().raw_decode(prompt.split("ДАННЫЕ:\n", 1)[1])
            texts = {s["id"]: s["text"] for s in payload["sources"]}
            reply = {}
            for condition in payload["conditions"]:
                key = condition["key"]
                gap = next((a for a in condition["candidates"] if "___" in texts[a]), None)
                if key in self.blank and gap:
                    reply[key] = {"source_ids": [gap], "status": "blank", "value": "",
                                  "note": "Уточните размер оклада."}
                elif key in self.absent:
                    reply[key] = {"source_ids": [], "status": "absent", "value": "", "note": ""}
            self.replies = [reply]
        return super().answer(schema, system, prompt)


def make_server(tmp_path, stub, **settings):
    # Риски моделью выключены по умолчанию: заглушка условий не знает их схему (их тесты: test_risks.py).
    settings.setdefault("risks_model", False)
    app = create_app(Settings(data_dir=tmp_path, retriever="legacy", **settings), model=stub)
    client = TestClient(app, base_url="http://127.0.0.1")
    client.__enter__()
    health = client.get("/api/health").json()
    client.headers.update({"X-CSRF-Token": health["csrf_token"], "X-Punkt-Place": health["place"]})
    return client


@pytest.fixture
def servers(tmp_path):
    opened = []

    def start(stub, **settings):
        opened.append(make_server(tmp_path, stub, **settings))
        return opened[-1]
    yield start
    for client in opened:
        client.__exit__(None, None, None)


def settled(client, identifier):
    """Документ после разбора и после шага условий моделью."""
    wait(client, identifier)
    assert client.app.state.runtime.jobs.wait_idle(30)
    return client.get(f"/api/documents/{identifier}").json()


def by_key(items):
    return {f["key"]: f for f in items}


def docx_text(content: bytes) -> str:
    return "\n".join(p.text for p in Document(io.BytesIO(content)).paragraphs)


# --- Поля документа из ответа модели --------------------------------------------

RULES = [
    {"key": "salary", "label": "Оклад", "status": "unclear", "value": "3.1 оклад ____ рублей", "source_ids": ["s1"]},
    {"key": "bonus", "label": "Премия", "status": "found", "value": "премия 10 000 рублей", "source_ids": ["s2"],
     "normalised": {"amount": 10000, "currency": "RUB"}},
    {"key": "probation", "label": "Испытание", "status": "found", "value": "3 месяца", "source_ids": ["s3"]},
    {"key": "term", "label": "Срок", "status": "missing", "value": "Не найдено", "source_ids": []},
    {"key": "liability", "label": "Ответственность", "status": "found", "value": "п. 5", "source_ids": ["s5"]},
    {"key": "jurisdiction", "label": "Споры", "status": "found", "value": "суд", "source_ids": ["s6"]},
    {"key": "price", "label": "Цена", "status": "not_applicable", "value": "оклад и премия", "source_ids": []},
]


def llm(key, status, value="", ids=(), note=""):
    return {"key": key, "label": key, "status": status, "mode": "llm", "reason": None, "value": value, "note": note,
            "source_ids": list(ids), "clauses": [], "rules_status": None}


def rules_view(key, reason, model_status=None):
    view = {"key": key, "label": key, "status": "unclear", "mode": "rules", "reason": reason, "value": "x",
            "note": "", "source_ids": [], "clauses": [], "rules_status": None}
    if model_status:
        view["model_status"] = model_status
    return view


def test_document_fields_keep_old_statuses_and_mark_model():
    conditions = [llm("salary", "blank", ids=["s1"], note="Уточните оклад."),
                  llm("bonus", "present", "премия 10 000 рублей", ["s2"]),
                  llm("term", "absent"),
                  llm("probation", "conflict", "3 или 6 месяцев", ["s3", "s4"]),
                  rules_view("liability", "value_unsupported", model_status="present"),
                  rules_view("jurisdiction", "model_error:model_timeout")]
    fields = by_key(to_document_fields(RULES, conditions))
    # Состав и порядок как у правил: not_applicable не потерян.
    assert [f["key"] for f in to_document_fields(RULES, conditions)] == [f["key"] for f in RULES]
    assert fields["price"] == RULES[-1]
    # Статусы старого словаря (их читают сводка, /classic и выгрузки), значения для людей.
    assert (fields["salary"]["status"], fields["salary"]["value"], fields["salary"]["fill"]) == ("unclear", BLANK_VALUE, "blank")
    assert fields["salary"]["source_ids"] == ["s1"] and fields["salary"]["note"] == "Уточните оклад."
    assert (fields["bonus"]["status"], fields["bonus"]["found_by"]) == ("found", "model")
    assert fields["bonus"]["normalised"]["amount"] == 10000  # правила тоже нашли: крупная цифра остаётся
    assert (fields["term"]["status"], fields["term"]["value"], fields["term"]["source_ids"]) == ("missing", ABSENT_VALUE, [])
    assert (fields["probation"]["status"], fields["probation"]["source_ids"]) == ("conflict", ["s3", "s4"])
    # Модель ответила, проверка отклонила: «неясно», показан результат правил как был.
    assert fields["liability"]["fill"] == "unclear" and fields["liability"]["found_by"] == "rules"
    assert (fields["liability"]["status"], fields["liability"]["value"]) == ("found", "п. 5")
    # Вызов не удался: как без модели.
    assert fields["jurisdiction"]["fill"] is None and fields["jurisdiction"]["model_reason"] == "model_error:model_timeout"
    assert RULES[1]["normalised"] and "fill" not in RULES[0]  # правила не изменены


def test_normalised_dropped_when_rules_did_not_find_it():
    conditions = [llm("bonus", "blank", ids=["s2"])]
    fields = by_key(to_document_fields(RULES, conditions))
    assert "normalised" not in fields["bonus"]


# --- Трасса групп, токены, срок --------------------------------------------------

def test_group_spans_carry_tokens_and_stop_skips_rest(document):
    spans = []

    class Recorder:
        def __init__(self, name, **fields):
            self.fields = {"name": name, **fields}

        def __enter__(self):
            return self.fields

        def __exit__(self, *exc):
            spans.append(self.fields)

    model = FormModel()
    asked = []

    def stop():
        asked.append(1)
        return "timeout" if len(asked) > 2 else None
    result = extract_conditions(document, model, span=Recorder, stop=stop)
    assert result.groups == 2 and result.stopped == "timeout" and len(spans) == 2
    assert spans[0]["name"] == "fields.group" and spans[0]["group"] == GROUPS[0][0]
    assert spans[0]["input_tokens"] == 1000 and spans[0]["output_tokens"] == 50 and spans[0]["attempt"] == 1
    assert (result.input_tokens, result.output_tokens) == (2000, 100)
    late = [f["reason"] for f in result.fields if f["key"] in {k for _, keys in GROUPS[2:] for k in keys}]
    assert "timeout" in late and set(late) <= {"timeout", "no_candidates"}


# --- Разбор с моделью: путь через API ---------------------------------------------

def test_parse_shows_rules_then_model_conditions(servers, tmp_path):
    client = servers(FormModel(blank={"salary"}))
    doc = upload(client, data=FORM)
    doc = settled(client, doc["id"])
    assert doc["status"] == "partial"
    state = doc["analysis"]["fields_model"]
    assert state["state"] == "done" and state["calls"] >= 3 and state["llm_count"] >= 1
    assert state["input_tokens"] == 1000 * state["calls"]
    fields = by_key(doc["fields"])
    salary = fields["salary"]
    assert (salary["fill"], salary["found_by"], salary["value"]) == ("blank", "model", BLANK_VALUE)
    assert any(s["id"] in salary["source_ids"] and s["clause"] == "3.1" for s in doc["spans"])
    # Сводка «Главное в договоре» читает те же поля: оклад виден как «в шаблоне не заполнено».
    highlights = by_key(doc["brief"]["highlights"] + doc["brief"]["other_fields"])
    assert highlights["salary"]["value"] == BLANK_VALUE and highlights["salary"]["status"] == "unclear"
    assert FIELDS_DONE_WARNING in doc["analysis"]["warnings"] and FIELDS_MODEL_WARNING not in doc["analysis"]["warnings"]
    # Выгрузки app/exporting.py не ломаются и показывают условие модели.
    full = client.get(f"/api/documents/{doc['id']}/export?format=docx")
    assert full.status_code == 200 and "Оклад: " + BLANK_VALUE in docx_text(full.content)
    brief = client.get(f"/api/documents/{doc['id']}/export?view=brief&format=docx")
    assert brief.status_code == 200 and BLANK_VALUE in docx_text(brief.content)
    assert client.get("/api/health").json()["fields_model"] is True

    # Трасса: корень jobs.fields и спаны групп с токенами, без текста договора.
    rows = [r for r in read_spans(tmp_path / "logs") if r.get("run_id") == doc["analysis"]["run_id"]]
    groups = [r for r in rows if r["name"] == "fields.group"]
    root = next(r for r in rows if r["name"] == "jobs.fields" and r["parent_span_id"] is None)
    assert len(groups) == state["calls"] and all(r["input_tokens"] == 1000 for r in groups)
    assert root["llm_count"] == state["llm_count"] and root["prompt_version"] == state["prompt_version"]
    assert not any("Иванов" in json.dumps(r, ensure_ascii=False) for r in rows)


def test_flag_off_and_no_model_keep_rules(servers, tmp_path):
    model = FormModel(blank={"salary"})
    client = servers(model, fields_model=False)
    doc = settled(client, upload(client, data=FORM)["id"])
    assert model.prompts == [] and "fields_model" not in doc["analysis"]
    assert not any("found_by" in f for f in doc["fields"])
    assert RULES_WARNING in doc["analysis"]["warnings"]  # модель есть (вопросы), но условия правилами
    assert client.get("/api/health").json()["fields_model"] is False
    fallback = [r.get("fallback") for r in read_spans(tmp_path / "logs") if r["name"] == "jobs.model_gate"]
    assert fallback == ["model_steps_disabled"]


def test_cloud_by_default_takes_any_document(servers, tmp_path):
    """Решение 14.12.2026: пока облако заменяет локальную модель, ему уходит и свой договор."""
    model = FormModel(blank={"salary"}, provider="dev_cloud")
    client = servers(model, provider="dev_cloud", model="stub-cloud", cloud_allowlist=tmp_path / "нет.txt")
    private = settled(client, upload(client, data=FORM)["id"])
    assert private["analysis"]["fields_model"]["state"] == "done" and model.prompts
    assert client.get("/api/health").json()["cloud_any_document"] is True


def test_cloud_gate_skips_private_document(servers, tmp_path):
    """Строгий режим PUNKT_V2_CLOUD_OPEN_DATA_ONLY=1: облаку только открытые наборы и список владельца."""
    model = FormModel(blank={"salary"}, provider="dev_cloud")
    client = servers(model, provider="dev_cloud", model="stub-cloud", cloud_allowlist=tmp_path / "нет.txt",
                     cloud_open_data_only=True)
    assert client.get("/api/health").json()["cloud_any_document"] is False
    private = settled(client, upload(client, data=FORM)["id"])
    assert model.prompts == []
    assert private["analysis"]["fields_model"] == {"state": "skipped", "reason": "cloud_not_allowed"}
    assert RULES_WARNING in private["analysis"]["warnings"]
    # Открытый учебный пример облаку можно.
    open_doc = settled(client, upload(client, path=SAMPLE)["id"])
    assert open_doc["analysis"]["fields_model"]["state"] == "done" and model.prompts


def test_model_errors_leave_rules_and_mark_failed(servers):
    model = FormModel(replies=[ModelBoundaryError("model_timeout")] * 10)
    client = servers(model)
    doc = settled(client, upload(client, data=FORM)["id"])
    state = doc["analysis"]["fields_model"]
    assert state["state"] == "failed" and state["reason"] == "model_error" and state["llm_count"] == 0
    assert all(f.get("found_by") in (None, "rules") and f.get("fill") is None for f in doc["fields"])
    assert RULES_WARNING in doc["analysis"]["warnings"]


def test_deadline_leaves_rules(servers, monkeypatch):
    monkeypatch.setattr("punkt_v2.api.DEFAULT_FIELDS_DEADLINE", 0.0)  # у заглушки (provider stub) срок по умолчанию
    model = FormModel()
    client = servers(model)
    doc = settled(client, upload(client, data=FORM)["id"])
    assert model.prompts == []
    assert doc["analysis"]["fields_model"]["state"] == "done" and doc["analysis"]["fields_model"]["reason"] == "timeout"
    assert {f.get("model_reason") for f in doc["fields"] if f["status"] != "not_applicable"} <= {"timeout", "no_candidates"}


def test_reanalysis_during_model_step_discards_old_result(servers, tmp_path):
    release = threading.Event()
    model = FormModel(blank={"salary"}, release=release)
    client = servers(model)
    first = wait(client, upload(client, data=FORM)["id"])
    assert first["analysis"]["fields_model"]["state"] == "pending"
    # Пока модель отвечает, документ готов: вопросы и выгрузка доступны, условия от правил.
    assert client.get(f"/api/documents/{first['id']}/export?format=docx").status_code == 200
    assert client.post(f"/api/documents/{first['id']}/analyse").status_code == 202
    second = wait(client, first["id"])
    release.set()
    final = settled(client, first["id"])
    assert final["analysis"]["run_id"] == second["analysis"]["run_id"] != first["analysis"]["run_id"]
    assert final["analysis"]["fields_model"]["state"] == "done"
    roots = [r for r in read_spans(tmp_path / "logs") if r["name"] == "jobs.fields" and r["parent_span_id"] is None
             and r.get("run_id") == first["analysis"]["run_id"]]
    assert [r.get("fallback") for r in roots] == ["document_changed"]


def test_restart_marks_pending_step_interrupted(tmp_path):
    store = Store(tmp_path)
    store.put({"id": "d" * 32, "updated_at": "2026-12-13T00:00:00Z", "status": "partial", "fields": [], "analysis": {
        "fields_model": {"state": "pending"}, "warnings": [FIELDS_MODEL_WARNING]}})
    jobs = Jobs(store, logging.getLogger("test-fields-app"))
    jobs.start()
    try:
        analysis = store.get("d" * 32)["analysis"]
        assert analysis["fields_model"] == {"state": "interrupted", "reason": "server_restarted"}
        assert analysis["warnings"] == [RULES_WARNING]
        assert "risks_model" not in analysis
    finally:
        jobs.stop()


def test_settings_flag():
    assert Settings.from_env({}).fields_model is True
    assert Settings.from_env({"PUNKT_V2_FIELDS_MODEL": "0"}).fields_model is False
    with pytest.raises(ValueError):
        Settings.from_env({"PUNKT_V2_FIELDS_MODEL": "нет"})
