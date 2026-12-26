"""Замечания, какими их видит человек (documents.shown_document): сверка с «Главным», вопросы контрагенту, решения."""
from __future__ import annotations

import re
import threading
from pathlib import Path

import pytest

from punkt_v2.model_boundary import ModelBoundaryError
from punkt_v2.documents import shown_document
from punkt_v2.risks import SIDES, TOPIC, counterparty_question

from test_documents_api import docx_text, upload, wait
from test_fields_app import FormModel, servers, settled  # noqa: F401 (servers: фикстура)
from test_risks import RISKY_A, PlantedModel

ROOT = Path(__file__).resolve().parents[1]
# Предмет и срок сказаны словами, которых правила не знают.
SERVICES = """1. Исполнитель моет окна заказчика.
2. Цена услуг 100 000 рублей.
3. Услуги идут весь 2027 год.
4. Заказчик вправе в одностороннем порядке изменить объём услуг.
""".encode("utf-8")
BOTH = "В тексте договора не нашлось: предмет, срок и окончание."


def services(client):
    return upload(client, data=SERVICES, profile="services", party="client")["id"]


def missing(doc):
    return next((f for f in doc["findings"] if f["rule_id"] == "missing_key_term"), None)


def exports(client, doc):
    return [docx_text(client.get(f"/api/documents/{doc['id']}/export?format=docx{view}").content) for view in ("&view=brief", "")]


def patch(client, doc, finding, **values):
    return client.patch(f"/api/documents/{doc['id']}/findings/{finding['id']}", json=values)


def test_finding_goes_when_the_model_found_everything(servers):
    release = threading.Event()
    client = servers(FormModel(release=release))
    before = wait(client, services(client))
    finding = missing(before)
    assert finding["explanation"].startswith(BOTH)  # до модели: как сказали правила
    release.set()
    doc = settled(client, before["id"])
    assert missing(doc) is None and {f["key"]: f["status"] for f in doc["fields"]}["subject"] == "found"
    assert doc["brief"]["counts"]["total"] == len(doc["findings"]) == len(before["findings"]) - 1
    assert not any("Не все ключевые условия" in text for text in exports(client, doc))
    # Снятое замечание не принимает заметку молча: страница перенесёт её в «Мои заметки» (rescueDrafts).
    assert patch(client, doc, finding, note="спросить").status_code == 404


def test_shorter_finding_keeps_decision_and_note(servers):
    release = threading.Event()
    client = servers(FormModel(absent=("term",), release=release))
    before = wait(client, services(client))
    assert patch(client, before, missing(before), status="discuss", note="моё").status_code == 200
    release.set()

    def check(doc, status):
        left = missing(doc)
        assert left["explanation"].startswith("В тексте договора не нашлось: срок и окончание.")
        assert (left["id"], left["status"], left["note"]) == (missing(before)["id"], status, "моё")
        assert left["question"] == "В договоре не нашли: срок и окончание. Где это указано?"
        for text in exports(client, doc):
            assert "не нашлось: срок и окончание." in text and "не нашлось: предмет" not in text and "моё" in text
    doc = settled(client, before["id"])
    check(doc, "discuss")
    assert "Вопрос контрагенту: В договоре не нашли: срок и окончание. Где это указано?" in exports(client, doc)[0]
    client.post(f"/api/documents/{doc['id']}/analyse")  # повторный разбор
    check(settled(client, doc["id"]), "discuss")
    client.patch(f"/api/documents/{doc['id']}", json={"party": "provider"})  # другая сторона: решение снимается, как у всех
    check(settled(client, doc["id"]), "open")


@pytest.mark.parametrize("model", [None, "failed"])
def test_without_the_model_finding_stays_as_rules_wrote_it(servers, model):
    client = servers(model and FormModel(replies=[ModelBoundaryError("model_unavailable")] * 9))
    finding = missing(settled(client, services(client)))
    assert finding["explanation"].startswith(BOTH)
    assert finding["question"] == "В договоре не нашли: предмет, срок и окончание. Где это указано?"


def test_every_rule_has_its_own_question():
    rules = set(re.findall(r'_finding\("(\w+)"', (ROOT / "app" / "analysis.py").read_text(encoding="utf-8")))
    assert len(rules) == 11
    for rule in rules:
        for profile in ("employment", "services", "lease", "supply", "works", "other"):
            question = counterparty_question({"rule_id": rule, "title": "Не найдено: Приложение № 1"}, profile)
            assert question.endswith("?") and len(question) <= 120, (rule, question)
            assert "Можете пояснить" not in question, rule  # общий вопрос: для правил, которых уже нет
            assert not re.search(r"Проверьте|Уточните|Согласуйте|распознан", question), question
    assert counterparty_question({"rule_id": "probation_review"}, "employment") == TOPIC["employment", "probation"].question
    assert "«Приложение № 1»" in counterparty_question({"rule_id": "missing_attachment", "title": "Не найдено: Приложение № 1"}, "lease")
    # Правило об изменении условий не о плате: вопрос аренды про плату к нему не подходит.
    assert "плат" not in counterparty_question({"rule_id": "unilateral_change"}, "lease")
    # Чистка сохранённого текста могла убрать вопрос модели целиком: тогда вопрос темы.
    assert counterparty_question({"found_by": "model", "topic": "fines", "action": ""}, "employment") == TOPIC["employment", "fines"].question


def test_marked_findings_of_model_and_rules_are_both_questions(servers):
    client = servers(PlantedModel(), risks_model=True, fields_model=False)
    doc = settled(client, upload(client, path=RISKY_A)["id"])
    fines = next(f for f in doc["findings"] if f["id"] == "model:fines")
    rule = next(f for f in doc["findings"] if f["found_by"] == "rules" and not f.get("superseded_by"))
    for finding in (fines, rule):
        assert patch(client, doc, finding, status="discuss").status_code == 200
    brief = exports(client, doc)[0]
    assert brief.count("Вопрос контрагенту: ") == 2
    assert "Вопрос контрагенту: Можно ли убрать штраф?" in brief and f"Вопрос контрагенту: {rule['question']}" in brief
    assert rule["question"] != rule["action"]


@pytest.mark.parametrize("profile, text, hidden_for", [
    ("services", "Заказчик вправе в одностороннем порядке изменить объём услуг.", "client"),
    ("lease", "Арендодатель вправе в одностороннем порядке изменять плату без согласия Арендатора.", "landlord"),
    ("lease", "Наймодатель вправе в одностороннем порядке изменять плату.", "landlord"),
    ("services", "Заказчик вправе в одностороннем порядке изменить объём. Исполнитель вправе в одностороннем порядке изменить цену.", None),
    ("services", "Стороны вправе в одностороннем порядке изменить реквизиты. Заказчик вправе изменить адрес.", None),
    ("services", "Цена может быть изменена в одностороннем порядке.", None),
    # Право у заказчика есть, но не на изменение условий: чьё право менять, из пункта не видно.
    ("services", "Условия изменяются в одностороннем порядке. Заказчик вправе проверять ход услуг.", None),
])
def test_rule_about_changes_is_not_shown_to_the_side_that_has_the_right(profile, text, hidden_for):
    finding = {"id": "risk-1", "rule_id": "unilateral_change", "title": "Условия могут менять в одностороннем порядке", "source_ids": ["s1"]}
    doc = {"profile": profile, "spans": [{"id": "s1", "text": text}], "fields": [], "findings": [finding]}
    for party in (*SIDES[profile], "neutral", "seller"):  # seller: сторона осталась от другого типа
        assert bool(shown_document({**doc, "party": party})["findings"]) is (party != hidden_for), party
        other = {**doc, "party": party, "findings": [{**finding, "rule_id": "auto_renewal"}]}
        assert shown_document(other)["findings"]


def test_old_status_reads_as_the_new_button(servers):
    client = servers(None)
    doc = settled(client, services(client))
    assert patch(client, doc, missing(doc), status="resolved").json()["status"] == "resolved"  # старое значение принимается
    for text, mark in zip(exports(client, doc), ("Моё решение: ", "решение: ")):
        assert mark + "Меня устраивает" in text and "Не важно" not in text and "Вопрос контрагенту" not in text
