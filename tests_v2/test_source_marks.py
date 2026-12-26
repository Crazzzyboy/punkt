"""Служебные пометки фрагментов в тексте модели (punkt_v2/source_marks.py). Фразы взяты из замера 23.12.2026."""
from __future__ import annotations

import pytest

from punkt_v2.source_marks import clean_saved, drop_marked_sentences, strip_source_marks

ALIASES = ["s1", "s2", "s3", "s4", "s5", "s10"]


@pytest.mark.parametrize("text, expected", [
    ("Премия не гарантируется (s1). Условия (s2, s5) меняются.", "Премия не гарантируется. Условия меняются."),
    ("Срок (источник s5, пункт 6.2) не указан.", "Срок (пункт 6.2) не указан."),
    ("Согласно пункту 2.4 (источник s1) и п. 2.2 (источник s10) срок 5 лет.", "Согласно пункту 2.4 и п. 2.2 срок 5 лет."),
    ("Согласно источнику s1, срок 6 месяцев.", "Согласно договору, срок 6 месяцев."),
    ("В источнике s1 указан предел. Источник s2 (пункт 3.3) его повторяет.",
     "В договоре указан предел. Договор (пункт 3.3) его повторяет."),
    ("После подписания (источники: s3, s4).", "После подписания."),
    ("Срок не указан (пропуск в s5), сроки (пропуски в s2, s10).", "Срок не указан (пропуск), сроки (пропуски)."),
    ("По основаниям кодекса (с1, s4) отказ возможен.", "По основаниям кодекса отказ возможен."),
])
def test_marks_are_cut(text, expected):
    assert strip_source_marks(text, ALIASES) == (expected, True)


@pytest.mark.parametrize("text", [
    "Работа с 1 по 5 число, с1 января.", "Кабель марки s12 и узел s1.5.", "Счёт (с 1 января) открыт.",
    "Оплата за 5 дней (п. 2.1).", "Источник финансирования не указан.",
])
def test_real_words_and_numbers_stay(text):
    assert strip_source_marks(text, ALIASES) == (text, True)


def test_mark_that_is_a_word_of_the_contract_stays():
    text = "Поставляется кресло класса S1 (S1)."
    assert strip_source_marks(text, ALIASES, "Кресло класса S1, 5 штук.") == (text, True)


def test_bare_mark_is_reported_and_its_sentence_dropped():
    assert strip_source_marks("Как указано в s1, срок 5 дней.", ALIASES)[1] is False
    assert drop_marked_sentences("Штраф велик (s1). См. также s2. Уточните срок.", ALIASES) == "Штраф велик. Уточните срок."


def test_saved_document_is_shown_without_marks():
    """Разобрано до чистки: пометки лежат в базе, список ID того вызова не сохранён."""
    doc = {"spans": [{"id": "x", "text": "Кресло класса S7, 5 штук."}],
           "fields": [{"key": "warranty", "found_by": "model", "value": "5 дней (s3) / 3 дня (s5)", "note": "s5: 1 месяц, s8: за плату."},
                      {"key": "price", "found_by": "model", "value": "Кресло (S7)", "note": "Нет суммы (s2). Уточните с 1 января."},
                      {"key": "term", "found_by": "rules", "value": "Поле (s2)"}],
           "findings": [{"found_by": "model", "severity": "high", "explanation": "Срок мал (s4).", "action": "Почему (s4)?", "note": "моё (s4)"}]}
    shown = clean_saved(doc)
    assert [(f["value"], f.get("note")) for f in shown["fields"]] == [
        ("5 дней / 3 дня", ""), ("Кресло (S7)", "Нет суммы. Уточните с 1 января."), ("Поле (s2)", None)]
    assert shown["findings"][0] == {**doc["findings"][0], "explanation": "Срок мал.", "action": "Почему?"}
    assert "(s3)" in doc["fields"][0]["value"]  # хранилище не меняется
