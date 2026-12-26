"""Independent audit regressions for grounding, ambiguity and visible edits.

These doubles challenge acceptance boundaries; they are not LLM or legal
quality evaluations.
"""
from copy import deepcopy

import pytest

from app.analysis import analyse_document, answer_question, describe_edit_changes, suggest_edit


def source(text, identifier="independent-source"):
    return {"id": identifier, "document_id": "audit-document", "file_id": "audit-file",
            "file_name": "synthetic-audit.txt", "page": 1, "clause": "1.1", "text": text,
            "original_text": text, "bbox": [0.1, 0.1, .9, .3], "revision": 1, "quality": "normal"}


class ModelDouble:
    model = "test-double-not-inference"
    def __init__(self, output):
        self.output, self.calls = output, 0
    def health(self):
        return {"available": True}
    def generate_json(self, *args):
        self.calls += 1
        return deepcopy(self.output)


def edit_for(original, proposed):
    item = source(original)
    finding = {"id": "audit-finding", "rule_id": "unilateral_change", "source_ids": [item["id"]],
               "title": "Уточнить процедуру", "explanation": "Synthetic boundary fixture", "action": "Согласовать процедуру"}
    model = ModelDouble({"proposed": proposed, "rationale": "Уточнена процедура исполнения.", "source_ids": ["s1"]})
    return suggest_edit([item], finding, model)


@pytest.mark.parametrize("proposed", [
    "Заказчик уплачивает неустойку за просрочку. Срок оплаты — 10 календарных дней.",
    "Заказчик уплачивает неустойку 0,5% за просрочку. Срок оплаты — 10 рабочих дней.",
    "Заказчик уплачивает неустойку 0,5% за просрочку. Срок оплаты — 10 календарных дней. Напоминание направляется за 10 календарных дней.",
])
def test_original_percentage_day_basis_and_occurrences_must_survive(proposed):
    original = "Заказчик уплачивает неустойку 0,5% за просрочку. Срок оплаты — 10 календарных дней."
    edit = edit_for(original, proposed)
    assert edit["mode"] == "template"
    assert edit["validation_failures"]
    assert edit["proposed"].startswith(original)


@pytest.mark.parametrize("original,proposed", [
    ("Срок составляет один год.", "Срок составляет два года."),
    ("Услуги оплачиваются в размере 100 долларов.", "Услуги оплачиваются в размере 100 евро."),
    ("Срок оплаты составляет 5 банковских дней.", "Срок оплаты составляет 5 календарных дней."),
    ("Цена услуги составляет 50 000 рублей.", "Цена услуги составляет 50 000 рублей. Количество отчётов — 2."),
])
def test_numeric_guard_covers_spelled_durations_currencies_and_small_parameters(original, proposed):
    edit = edit_for(original, proposed)
    assert edit["mode"] == "template"
    assert "unsupported_numeric_parameter" in edit["validation_failures"]


def test_equivalent_number_formatting_does_not_disable_generation():
    original = "Сторона уплачивает неустойку 0,50%. Срок оплаты — 30 календарных дней."
    proposed = "Сторона уплачивает неустойку 0.5%. Срок оплаты — 30 календарных дней. Уведомление направляется способом [согласовать]."
    edit = edit_for(original, proposed)
    assert edit["mode"] == "llm"
    assert edit["change_review"]["numeric_preservation"] == "passed"
    assert edit["change_review"]["status"] == "unverified"


@pytest.mark.parametrize("replacement", [
    "Исполнитель уплачивает неустойку 0,5% за просрочку.",
    "Заказчик уплачивает неустойку 0,5% за просрочку. Заказчик обязан передать исключительные права исполнителю.",
])
def test_roles_and_new_obligations_are_explicit_diff_not_semantically_verified(replacement):
    original = "Заказчик уплачивает неустойку 0,5% за просрочку."
    edit = edit_for(original, replacement)
    assert edit["mode"] == "llm" and edit["status"] == "proposed"
    review = edit["change_review"]
    assert review["status"] == "unverified" and review["requires_review"]
    assert review["basis"] == "server_diff"
    assert any(s["kind"] == "added" for s in review["segments"])
    assert "".join(s["text"] for s in review["segments"] if s["kind"] != "added") == original
    assert "".join(s["text"] for s in review["segments"] if s["kind"] != "removed") == replacement


@pytest.mark.parametrize("original,proposed,granularity", [
    ("", "Новая обязанность.", "detailed"),
    ("Исходный текст", "", "detailed"),
    ("Работник не обязан\nплатить.", "Работник обязан\nплатить.", "detailed"),
    ("Одинаково.", "Одинаково.", "detailed"),
    ("Начало " + "повтор " * 10000 + " конец", "Начало " + "другое " * 10000 + " конец", "coarse"),
# Без ids pytest кладёт весь текст в имя теста и в переменную окружения, а на Windows её предел 32 767 знаков.
], ids=["added", "removed", "modal", "same", "long"])
def test_diff_is_lossless_for_unicode_whitespace_empty_and_bounded_long_input(original, proposed, granularity):
    review = describe_edit_changes(original, proposed)
    assert review["granularity"] == granularity
    assert "".join(s["text"] for s in review["segments"] if s["kind"] in {"equal", "removed"}) == original
    assert "".join(s["text"] for s in review["segments"] if s["kind"] in {"equal", "added"}) == proposed
    assert review["numeric_preservation"] == "not_checked"


@pytest.mark.parametrize("arguments", [(None, "text"), ("text", []), ("text", "text", "semantic_passed"), ("text", "text", [])])
def test_diff_rejects_invalid_input(arguments):
    with pytest.raises(ValueError, match="invalid_edit_change_input"):
        describe_edit_changes(*arguments)


@pytest.mark.parametrize("profile,key,text", [
    ("employment", "salary", "Оклад составляет 100 000 рублей. Оклад составляет 120 000 рублей."),
    ("employment", "bonus", "Премия составляет 30 000 рублей или 50 000 рублей."),
    ("services", "price", "Цена договора составляет 100 000 рублей. Цена договора составляет 120 000 рублей."),
    ("employment", "salary", "Оклад составляет 100 000 рублей в месяц. Оклад составляет 100 000 рублей в год."),
    ("employment", "salary", "Оклад составляет 100 000 рублей до удержания НДФЛ. Оклад составляет 100 000 рублей на руки."),
])
def test_same_span_multiple_values_or_qualifiers_never_choose_first(profile, key, text):
    result = analyse_document([source(text)], profile=profile)
    field = next(f for f in result["fields"] if f["key"] == key)
    assert field["status"] == "unclear"
    assert "normalised" not in field
    assert field["source_ids"] == ["independent-source"]


def test_itemized_tax_and_bonus_do_not_become_additional_total_prices():
    result = analyse_document([source("Цена договора составляет 120 000 рублей, в том числе НДС 20 000 рублей. Аванс составляет 30 000 рублей.")], profile="services")
    field = next(f for f in result["fields"] if f["key"] == "price")
    assert field["status"] == "found"
    assert field["normalised"] == {"amount": 120000, "currency": "RUB"}


def test_same_span_salary_conflict_has_sources_and_blocks_confident_qa():
    item = source("Оклад составляет 100 000 рублей. Оклад составляет 120 000 рублей.")
    result = analyse_document([item], profile="employment")
    conflict = next(f for f in result["findings"] if f["rule_id"] == "contradictory_amount")
    assert conflict["source_ids"] == [item["id"]]
    model = ModelDouble({"answer": "Оклад составляет 100 000 рублей.", "source_ids": ["s1"], "insufficient": False, "legal_refs": []})
    answer = answer_question([item], "Какой оклад?", model, profile="employment")
    assert model.calls == 0
    assert answer["mode"] == "extractive" and "требует проверки" in answer["answer"]
    assert answer["citations"][0]["text"] == item["text"]


@pytest.mark.parametrize("answer", ["Срок оплаты — 10 рабочих дней.", "Срок оплаты — 10 банковских дней.", "Срок оплаты — 10 дней."])
def test_qa_cannot_change_or_drop_explicit_day_basis(answer):
    item = source("Срок оплаты составляет 10 календарных дней.")
    model = ModelDouble({"answer": answer, "source_ids": ["s1"], "insufficient": False, "legal_refs": []})
    result = answer_question([item], "Какой срок оплаты?", model, profile="services")
    assert result["mode"] == "extractive"
    assert "10 календарных дней" in result["answer"]


def test_extractive_pay_retains_upper_bound_and_tax_basis():
    item = source("Оклад составляет 120 000 рублей до удержания НДФЛ. Премия до 60 000 рублей выплачивается по решению работодателя.")
    result = answer_question([item], "Какой оклад и премия?", profile="employment")
    assert "до 60 000" in result["answer"].lower()
    assert "до удержания ндфл" in result["answer"].lower()
    assert "не складываются" in result["answer"]


def test_absent_evidence_does_not_call_model_or_invent_sources():
    model = ModelDouble({"answer": "Разрешено.", "source_ids": [], "insufficient": False, "legal_refs": []})
    result = answer_question([source("Цена договора 50 000 рублей.")], "Сколько спутников у Нептуна?", model, profile="services")
    assert result["mode"] == "unavailable" and result["citations"] == []
    assert model.calls == 0
