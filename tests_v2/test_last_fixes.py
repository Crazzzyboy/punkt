"""Ошибки прохода с нуля 26.12.2026: значение условия, пункт вместо «не найдено», цена за месяц и за срок, «Мой итог»."""
from __future__ import annotations

import json

import pytest

from app.analysis import _extract_fields, _risks
from app.brief import build_brief
from app.exporting import export_brief, export_report
from punkt_v2.fields import StubConditionsModel, extract_conditions, to_document_fields
from punkt_v2.number_check import answer_text_safe

PENALTY = ("6.1. За просрочку исполнения обязательств виновная сторона уплачивает другой стороне 0,1% от цены "
           "неисполненного обязательства за каждый день просрочки, но не более 10% этой цены.")


def test_rate_per_day_is_the_same_as_per_each_day():
    assert answer_text_safe("0,1% от цены за день, но не более 10%", PENALTY)
    assert answer_text_safe("0,1% за день", "Пеня 0,1% за каждый календарный день просрочки.")
    assert answer_text_safe("0,5% за день; 2 процента в месяц", "Пеня 0,5 (ноль целых пять десятых) процента долга за каждый день, "
                            "но не более 10%. Проценты: 2% в месяц.")
    # Другая единица, другой вид дней, чужой процент и срок ставкой не подтверждаются.
    assert not answer_text_safe("10% за день", PENALTY)
    assert not answer_text_safe("предупредить за день", PENALTY)
    assert not answer_text_safe("оплатить в течение 1 дня", PENALTY)
    assert not answer_text_safe("0,1% от цены за месяц", PENALTY)
    assert not answer_text_safe("0,1% за день", "Пеня 0,1% за каждый рабочий день просрочки.")
    assert not answer_text_safe("оплата в течение месяца", "Акт подписывают в течение каждого месяца.")


def document(*texts: str) -> dict:
    spans = [{"id": f"s{n}", "text": text, "clause": text.split(". ")[0], "page": 1, "file_id": "f", "file_name": "a.txt"}
             for n, text in enumerate(texts)]
    return {"id": "d", "title": "Договор", "version": 1, "profile": "supply", "party": "neutral", "spans": spans,
            "files": [{"id": "f", "name": "a.txt", "sha256": "0"}]}


def merged(doc: dict, value: str, status: str = "present") -> dict:
    """Ответственность в поле документа, когда модель сослалась на п. 6.1."""
    class Model(StubConditionsModel):
        def answer(self, schema, system, prompt):
            if "liability" in schema.model_fields:
                # Опора: псевдоним пункта с процентами в этом запросе.
                sources = json.JSONDecoder().raw_decode(prompt.split("ДАННЫЕ:\n", 1)[1])[0]["sources"]
                alias = next(s["id"] for s in sources if "0,1%" in s["text"])
                self.replies = [{"liability": {"source_ids": [alias], "status": status, "value": value, "note": ""}}]
            return super().answer(schema, system, prompt)

    rules = _extract_fields(doc["spans"], "supply")
    assert next(f for f in rules if f["key"] == "liability")["status"] == "missing"  # слова «неустойка» в пункте нет
    result = extract_conditions(doc, Model(), rules_fields=rules, profile="supply",
                                retriever=lambda query, spans, limit, document: type("Found", (), {"spans": spans})())
    return next(f for f in to_document_fields(rules, result.fields, doc["spans"]) if f["key"] == "liability")


def test_supported_penalty_is_shown_as_found():
    field = merged(document("1.1. Поставщик передаёт товар.", PENALTY), "0,1% от цены за день, но не более 10%")
    assert (field["status"], field["fill"], field["source_ids"]) == ("found", "present", ["s1"])


@pytest.mark.parametrize("value", ["0,5% за день", ""])
def test_rejected_value_keeps_the_clause_the_model_named(value):
    doc = document("1.1. Поставщик передаёт товар.", PENALTY)
    field = merged(doc, value)
    assert (field["status"], field["fill"], field["source_ids"]) == ("unclear", "unclear", ["s1"])
    assert field["value"] == PENALTY and "0,5%" not in field["value"]  # текст пункта, а не слова модели
    brief = build_brief({**doc, "fields": [field]})["highlights"][0]
    assert (brief["status"], brief["excerpt"], brief["source_ids"]) == ("unclear", PENALTY, ["s1"])


def test_absent_condition_is_still_not_found():
    field = merged(document("1.1. Поставщик передаёт товар.", PENALTY), "", status="absent")
    assert (field["status"], field["source_ids"]) == ("missing", [])


def test_brief_marks_a_condition_the_model_did_not_confirm():
    """Правила пункт нашли, проверка ответ модели отклонила: пометка есть и в полном отчёте, и в «Моём итоге»."""
    doc = document("2.1. Срок поставки 30 дней.")
    doc["fields"] = [{"key": "term", "label": "Срок", "status": "found", "value": "Срок поставки 30 дней.", "source_ids": ["s0"],
                      "found_by": "rules", "fill": "unclear", "note": "", "model_reason": "value_unsupported"}]
    line = "Срок: Срок поставки 30 дней. — Нужно уточнить"
    assert line in export_brief(doc, "txt")[0].decode("utf-8")
    assert line in export_report({**doc, "findings": []}, "html")[0].decode("utf-8")
    del doc["fields"][0]["fill"]  # без модели правилам верим как раньше
    assert "Нужно уточнить" not in export_brief(doc, "txt")[0].decode("utf-8")


def different_sums(*texts: str) -> bool:
    spans = [{"id": f"s{n}", "text": text, "clause": str(n), "page": 1} for n, text in enumerate(texts)]
    return any(f["rule_id"] == "contradictory_amount" for f in _risks(spans, [], "services", "neutral", []))


def test_price_for_a_month_and_for_the_whole_term_is_not_a_contradiction():
    month = "Стоимость услуг за один месяц составляет 18 400 рублей"
    assert not different_sums(month + ", за весь срок договора 220 800 рублей. НДС не облагается.")
    assert not different_sums(month + ".", "Общая стоимость услуг за весь срок договора 220 800 рублей.")
    assert different_sums(month + ", за весь срок договора 220 000 рублей.")  # итог не сходится с ценой за месяц
    assert different_sums(month + ".", "Стоимость услуг за один месяц составляет 36 800 рублей.")
    assert different_sums(month + ", за весь срок договора 220 800 рублей.", "Цена услуг за весь срок 184 000 рублей.")


@pytest.mark.parametrize("value, shown", [
    ("30 дней, перенос без согласия покупателя", "30 дней, перенос без согласия покупателя"),
    ("12 месяцев со дня подписания накладной", "12 месяцев со дня подписания накладной"),
    ("5.1. Гарантийный срок 12 месяцев.", "Гарантийный срок 12 месяцев."), ("5) Гарантия 12 месяцев.", "Гарантия 12 месяцев.")])
def test_my_summary_keeps_the_number_a_value_starts_with(value, shown):
    """«30 » в начале значения это срок, а не номер пункта: в «Моём итоге» стояло «Срок поставки: дней»."""
    doc = document("5.1. Гарантийный срок 12 месяцев.")
    doc["fields"] = [{"key": "warranty", "label": "Гарантия", "status": "found", "value": value, "source_ids": ["s0"]}]
    assert f"Гарантия: {shown}" in export_brief(doc, "txt")[0].decode("utf-8")
