"""Риски моделью (punkt_v2/risks.py) и шаг рисков в разборе (punkt_v2/jobs.py), задача 47.

Модель: заглушка, сеть не нужна. Файлы в путь API читает настоящий app/parsing.py.
"""
from __future__ import annotations

import io
import json
import re
from pathlib import Path

import pytest
from docx import Document
from fastapi.testclient import TestClient

from punkt_v2.api import create_app
from punkt_v2.jobs import RULES_WARNING
from punkt_v2.model_boundary import ModelBoundaryError, OpenDataRegistry
from punkt_v2.risks import (GROUPS, SOURCES, TOPIC_BY_ID, TOPICS, StubRisksModel, basis_refs, check_risk,
                            clean_model_text, extract_risks, finding_id, make_group_schema, model_basis, safe_text,
                            to_document_findings, topics_for)
from punkt_v2.settings import Settings
from punkt_v2.traces import read_spans

from test_documents_api import upload, wait

ROOT = Path(__file__).resolve().parents[1]
RISKY_A = ROOT / "data" / "samples" / "employment_risky_a.txt"


def span(sid, clause, text, **extra):
    return {"id": sid, "file_id": "f" * 32, "file_name": "д.txt", "page": 1, "clause": clause, "text": text,
            "quality": "ok", "revision": 1, **extra}


def risky_document():
    spans = [span("s-prob", "2.2", "Работнику устанавливается испытательный срок продолжительностью 6 месяцев."),
             span("s-pay", "3.3", "Заработная плата выплачивается один раз в месяц, 15-го числа."),
             span("s-fine", "5.1", "За опоздание работник уплачивает штраф 1 000 рублей за каждый случай."),
             span("s-sec", "6.1", "Работник обязуется не разглашать коммерческую тайну работодателя.")]
    return {"id": "a" * 32, "profile": "employment", "party": "employee", "source_revision": 1,
            "files": [{"id": "f" * 32, "name": "д.txt", "sha256": "0" * 64}], "spans": spans}


# --- Темы и правовые опоры ---------------------------------------------------------

def test_topics_have_checked_basis_and_one_group():
    assert len({t.id for t in TOPICS}) == len(TOPICS)
    for profile, groups in GROUPS.items():
        grouped = [t for _, ids in groups for t in ids]
        assert sorted(grouped) == sorted(t.id for t in TOPICS if t.profile == profile)
        assert len(grouped) == len(set(grouped))
    for topic in TOPICS:
        # У каждой опоры ссылка на статью и источник сверки из списка; вопрос темы без чисел.
        assert basis_refs(topic), topic.id
        assert topic.source in SOURCES.values()
        assert re.compile(topic.keywords, re.I)
        # Модели опора даётся без номеров статей: их она переписала бы в свой текст.
        assert not re.search(r"ст\.\s*\d|ТК\s+РФ|ГК\s+РФ|АПК\s+РФ", model_basis(topic)), topic.id
    assert [t.id for t in topics_for("employment")][:2] == ["probation", "vacation"]
    assert topics_for("supply") == []


def test_schema_is_sgr_with_group_literal():
    schema = make_group_schema(["probation", "vacation"], ["s1", "s2"])
    sub = schema.model_fields["probation"].annotation
    assert list(sub.model_fields) == ["source_ids", "verdict", "severity", "why", "question"]
    good = {"source_ids": ["s1"], "verdict": "risk", "severity": "high", "why": "x", "question": ""}
    schema.model_validate({"probation": good, "vacation": {**good, "verdict": "no_risk"}})
    with pytest.raises(Exception):
        schema.model_validate({"probation": {**good, "source_ids": ["s9"]}, "vacation": good})
    with pytest.raises(Exception):
        schema.model_validate({"probation": {**good, "verdict": "maybe"}, "vacation": good})


# --- Проверка кодом ----------------------------------------------------------------

def draft(**values):
    return {"source_ids": [], "verdict": "risk", "severity": "high", "why": "", "question": "", **values}


def test_check_risk_rules():
    prob, fine = risky_document()["spans"][0], risky_document()["spans"][2]
    topic = TOPIC_BY_ID["probation"]
    assert not check_risk(draft(verdict="no_risk"), [], topic).shown
    assert check_risk(draft(why="Долго."), [], topic).reason == "no_sources"
    # Опора без слов темы: модель приписала риск чужому пункту.
    assert check_risk(draft(why="Испытание долгое."), [fine], topic).reason == "sources_off_topic"
    assert check_risk(draft(why="Испытание долгое."), [{**prob, "quality": "needs_review"}], topic).reason == "ocr_needs_review"
    assert check_risk(draft(why=""), [prob], topic).reason == "why_missing"
    # Числа из опоры темы («3 месяца») и из пункта («6 месяцев») можно; чужое число нельзя.
    ok = check_risk(draft(why="Испытание 6 месяцев дольше трёх месяцев.", question="Почему 6 месяцев?"), [prob], topic)
    assert ok.shown and ok.reason is None and ok.question == "Почему 6 месяцев?"
    assert check_risk(draft(why="Испытание 9 месяцев."), [prob], topic).reason == "why_unsupported"
    # В опоре «трёх месяцев» словами: модель пишет цифрой, это то же число.
    assert check_risk(draft(why="Испытание 6 месяцев дольше 3 месяцев."), [prob], topic).shown
    # Правовой вывод модели вырезается; ссылки и чужие числа в вопросе: вопрос темы из кода.
    cut = check_risk(draft(why="Испытание 6 месяцев слишком долгое, что противоречит ст. 70 ТК РФ.",
                           question="См. http://x.ru"), [prob], topic)
    assert cut.shown and cut.reason == "why_repaired" and "ст." not in cut.why and cut.question == topic.question
    assert check_risk(draft(why="Это незаконно."), [prob], topic).reason == "why_unsupported"


def test_clean_model_text():
    assert clean_model_text("Срок 3 дня мал. Тут 法定 сбой.", "за 3 календарных дня") == ("Срок 3 дня мал.", True)
    assert clean_model_text("Смотри п. 4.1 договора.", "текст") == ("", True)
    # «ст. 249» не рвёт фразу на части: вывод вырезан целиком.
    text, changed = clean_model_text("Работник вернёт всю стоимость обучения, что противоречит ст. 249 ТК РФ.",
                                     "возвращает полную стоимость обучения")
    assert text == "Работник вернёт всю стоимость обучения." and changed
    assert safe_text("Штраф 500000 рублей.", "штраф 500 000 рублей") and not safe_text("Штраф 600 рублей.", "штраф 500 рублей")


# --- Путь на заглушке ----------------------------------------------------------------

def test_stub_path_groups_tokens_and_stop():
    document = risky_document()
    model = StubRisksModel([{"probation": {"source_ids": "first", "verdict": "risk", "why": "Испытание 6 месяцев долгое."}}])
    model.last_usage = {"input_tokens": 500, "output_tokens": 20}
    spans = []

    class Recorder:
        def __init__(self, name, **fields):
            self.fields = {"name": name, **fields}

        def __enter__(self):
            return self.fields

        def __exit__(self, *exc):
            spans.append(self.fields)
    result = extract_risks(document, model, span=Recorder)
    assert result.calls == result.groups == len(model.prompts) == len(spans)
    assert all(s["name"] == "risks.group" and s["input_tokens"] == 500 for s in spans)
    by = {t["topic"]: t for t in result.topics}
    assert by["probation"]["shown"] and by["probation"]["clauses"] == ["2.2"]
    assert not by["vacation"]["shown"] and by["vacation"]["verdict"] in ("no_risk", None)
    # Модель видит опору без статей; текст договора идёт только в промпт, не в спаны.
    assert "ч. 5 ст. 70" not in model.prompts[0] and "Срок испытания не может превышать" in model.prompts[0]
    stopped = extract_risks(document, StubRisksModel(), stop=lambda: "timeout")
    assert stopped.calls == 0 and stopped.stopped == "timeout"
    assert {t["reason"] for t in stopped.topics} <= {"timeout", "no_candidates"}


def test_errors_and_cloud_gate():
    document = risky_document()
    failed = extract_risks(document, StubRisksModel([ModelBoundaryError("model_timeout")] * 9))
    assert not failed.shown and all((t["reason"] or "").startswith(("model_error", "no_candidates")) for t in failed.topics)

    class Cloud(StubRisksModel):
        provider = "dev_cloud"
    gated = extract_risks(document, Cloud(), registry=OpenDataRegistry(frozenset()))
    assert gated.calls == 0 and {t["reason"] for t in gated.topics} == {"cloud_not_allowed"}


def test_document_findings_ids_decisions_and_superseded():
    document = risky_document()
    model = StubRisksModel([{"probation": {"source_ids": "first", "verdict": "risk", "severity": "high",
                                           "why": "Испытание 6 месяцев долгое.", "question": "Почему так долго?"}}])
    result = extract_risks(document, model)
    rules = [{"id": "risk-1", "rule_id": "probation_review", "title": "Проверьте испытание", "severity": "high",
              "explanation": "x", "action": "y", "source_ids": ["s-prob"], "status": "open", "note": ""}]
    findings = to_document_findings(rules, result, {finding_id("probation"): {"status": "discuss", "note": "моё"}})
    model_finding = findings[0]
    assert model_finding["id"] == "model:probation" and model_finding["found_by"] == "model"
    assert (model_finding["status"], model_finding["note"]) == ("discuss", "моё")  # решение пользователя перенесено
    assert model_finding["action"] == "Почему так долго?" and model_finding["legal_refs"] == ["ч. 5 ст. 70 ТК РФ", "ч. 6 ст. 70 ТК РФ"]
    assert model_finding["legal_basis"] == TOPIC_BY_ID["probation"].basis and model_finding["source_ids"] == ["s-prob"]
    assert findings[1]["superseded_by"] == "model:probation" and findings[1]["found_by"] == "rules"
    assert rules[0].get("superseded_by") is None  # правила не изменены на месте


# --- Шаг рисков через API ---------------------------------------------------------------

class PlantedModel(StubRisksModel):
    """Отмечает риск темы, если у кандидата темы есть её «заложенное» слово (как увидела бы модель)."""

    PLANTED = {"fines": ("штраф", "Работник платит деньги за опоздание, это прямые потери.", "Можно ли убрать штраф?"),
               "vacation": ("24 календарных", "Отпуск 24 дня короче 28 дней.", "")}

    def answer(self, schema, system, prompt):
        payload, _ = json.JSONDecoder().raw_decode(prompt.split("ДАННЫЕ:\n", 1)[1])
        texts = {s["id"]: s["text"] for s in payload["sources"]}
        reply = {}
        for topic in payload["topics"]:
            word, why, question = self.PLANTED.get(topic["id"], (None, "", ""))
            hit = next((a for a in topic["candidates"] if word and word in texts[a]), None)
            if hit:
                reply[topic["id"]] = {"source_ids": [hit], "verdict": "risk", "severity": "high", "why": why,
                                      "question": question}
        self.replies = [reply]
        self.last_usage = {"input_tokens": 700, "output_tokens": 30}
        return super().answer(schema, system, prompt)


@pytest.fixture
def server(tmp_path):
    clients = []

    def start(model, **settings):
        # Свой каталог данных у каждого сервера: второй сервер на тот же каталог не запустится (замок).
        data_dir = tmp_path / f"d{len(clients)}"
        client = TestClient(create_app(Settings(data_dir=data_dir, retriever="legacy", fields_model=False, **settings),
                                       model=model), base_url="http://127.0.0.1")
        client.__enter__()
        client.headers["X-CSRF-Token"] = client.get("/api/health").json()["csrf_token"]
        clients.append(client)
        return client
    yield start
    for client in clients:
        client.__exit__(None, None, None)


def settled(client, identifier):
    wait(client, identifier)
    assert client.app.state.runtime.jobs.wait_idle(30)
    return client.get(f"/api/documents/{identifier}").json()


def docx_text(content: bytes) -> str:
    return "\n".join(p.text for p in Document(io.BytesIO(content)).paragraphs)


def test_risks_step_through_api(server, tmp_path):
    client = server(PlantedModel())
    assert client.get("/api/health").json()["risks_model"] is True
    doc = settled(client, upload(client, path=RISKY_A)["id"])
    state = doc["analysis"]["risks_model"]
    assert state["state"] == "done" and state["calls"] == 3 and state["risk_count"] == 2
    assert state["input_tokens"] == 2100 and state["topics"] == 11
    by_id = {f["id"]: f for f in doc["findings"]}
    fines, vacation = by_id["model:fines"], by_id["model:vacation"]
    spans = {s["id"]: s for s in doc["spans"]}
    assert [spans[i]["clause"] for i in fines["source_ids"]] == ["5.1"]
    assert fines["action"] == "Можно ли убрать штраф?" and vacation["action"] == TOPIC_BY_ID["vacation"].question
    assert fines["legal_basis"].startswith("За дисциплинарный проступок") and fines["found_by"] == "model"
    # Правила остаются (с пометкой), сводка и выгрузки видят замечания модели.
    assert any(f.get("found_by") == "rules" for f in doc["findings"])
    assert "model:fines" in {f["id"] for f in doc["brief"]["findings"]}
    assert any("Риски по списку тем проверила модель" in w for w in doc["analysis"]["warnings"])
    full = docx_text(client.get(f"/api/documents/{doc['id']}/export?format=docx").content)
    assert "Штрафы для работника" in full and "Правовая ссылка: ст. 192 ТК РФ" in full and "Можно ли убрать штраф?" in full
    brief = client.get(f"/api/documents/{doc['id']}/export?view=brief&format=docx")
    assert brief.status_code == 200 and "Штрафы для работника" in docx_text(brief.content)
    assert client.get("/classic").status_code == 200
    # Трасса: корень jobs.risks и спаны групп с токенами, без текста договора.
    rows = [r for r in read_spans(tmp_path / "d0" / "logs") if r.get("run_id") == doc["analysis"]["run_id"]]
    root = next(r for r in rows if r["name"] == "jobs.risks" and r["parent_span_id"] is None)
    groups = [r for r in rows if r["name"] == "risks.group"]
    assert root["llm_count"] == 2 and len(groups) == 3 and all(r["input_tokens"] == 700 for r in groups)
    assert not any("опоздание" in json.dumps(r, ensure_ascii=False) for r in rows)


def test_decisions_survive_reanalysis(server):
    client = server(PlantedModel())
    doc = settled(client, upload(client, path=RISKY_A)["id"])

    def decide(d):
        for f in d["findings"]:
            if f["id"] == "model:fines":
                f.update(status="discuss", note="спросить при встрече")
    client.app.state.runtime.store.update(doc["id"], decide)
    assert client.post(f"/api/documents/{doc['id']}/analyse").status_code == 202
    again = settled(client, doc["id"])
    fines = next(f for f in again["findings"] if f["id"] == "model:fines")
    assert (fines["status"], fines["note"]) == ("discuss", "спросить при встрече")
    assert again["analysis"]["run_id"] != doc["analysis"]["run_id"]


def test_decision_route_on_model_finding_and_superseded_rules(server):
    client = server(PlantedModel())
    doc = settled(client, upload(client, path=RISKY_A)["id"])
    fines = next(f for f in doc["findings"] if f["id"] == "model:fines")
    saved = client.patch(f"/api/documents/{doc['id']}/findings/model:fines",
                         json={"status": "discuss", "expected": {"status": fines["edit_tokens"]["status"]}})
    assert saved.status_code == 200 and saved.json()["status"] == "discuss"
    brief = docx_text(client.get(f"/api/documents/{doc['id']}/export?view=brief&format=docx").content)
    assert "Моё решение: Спрошу контрагента" in brief and "Вопрос контрагенту: Можно ли убрать штраф?" in brief
    # Смена стороны: разбор заново; решение сбрасывается (оно было за другую сторону), заметка остаётся.
    noted = client.patch(f"/api/documents/{doc['id']}/findings/model:fines",
                         json={"note": "при встрече", "expected": {"note": saved.json()["edit_tokens"]["note"]}})
    assert noted.status_code == 200
    changed = client.patch(f"/api/documents/{doc['id']}",
                           json={"party": "employer", "expected": {"party": doc["edit_tokens"]["party"]}})
    assert changed.status_code == 200
    again = settled(client, doc["id"])
    fines = next(f for f in again["findings"] if f["id"] == "model:fines")
    assert again["party"] == "employer" and (fines["status"], fines["note"]) == ("open", "при встрече")


def test_flag_off_profile_and_failure(server):
    off = server(PlantedModel(), risks_model=False)
    doc = settled(off, upload(off, path=RISKY_A)["id"])
    assert "risks_model" not in doc["analysis"] and not any(f["id"].startswith("model:") for f in doc["findings"])


def test_unsupported_profile_and_model_failure(server):
    model = PlantedModel()
    client = server(model)
    supply = settled(client, upload(client, path=RISKY_A, profile="supply", party="buyer")["id"])
    assert supply["analysis"]["risks_model"] == {"state": "skipped", "reason": "profile_not_supported"}
    assert model.prompts == []

    class Broken(StubRisksModel):
        def answer(self, schema, system, prompt):
            raise ModelBoundaryError("model_timeout")
    broken = server(Broken())
    failed = settled(broken, upload(broken, path=RISKY_A)["id"])
    assert failed["analysis"]["risks_model"]["state"] == "failed"
    assert not any(f["id"].startswith("model:") for f in failed["findings"])
    assert RULES_WARNING in failed["analysis"]["warnings"]


def test_risks_flag():
    assert Settings.from_env({}).risks_model is True
    assert Settings.from_env({"PUNKT_V2_RISKS_MODEL": "0"}).risks_model is False
    with pytest.raises(ValueError):
        Settings.from_env({"PUNKT_V2_RISKS_MODEL": "да"})
