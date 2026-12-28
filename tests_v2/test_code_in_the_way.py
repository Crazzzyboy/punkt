"""Где код зря мешал модели (27.12.2026): верный ответ теперь проходит, похожий неверный по-прежнему отклоняется."""
from __future__ import annotations

import io
import json
import re
from pathlib import Path

import pytest
from docx import Document

from app.analysis import _extract_fields
from app.brief import build_brief
from app.exporting import export_brief, export_report, plain
from punkt_v2.fields import LIMIT_RULES, StubConditionsModel, check_condition, extract_conditions, to_document_fields
from punkt_v2.jobs import FIELDS_DONE_WARNING
from punkt_v2.model_boundary import StubModel
from punkt_v2.other_sums import disputed_sums
from punkt_v2.answer_check import answer_remarks
from punkt_v2.qa_graph import LIMIT_NOT_FOUND, LIMIT_NOT_FOUND_DOUBT, build_qa_graph, doubtful_answer
from punkt_v2.retrieval import Retrieved
from punkt_v2.risks import clean_model_text


def clause(number: str, text: str) -> dict:
    return {"id": "s-" + number, "clause": number, "text": f"{number}. {text}"}


def reason(value: str, *cited: dict, key: str = "price", status: str = "present") -> str | None:
    return check_condition({"status": status, "value": value, "note": ""}, list(cited), None, key).reason


# --- Записи НДС ---

INCLUDED, EXEMPT = "Цена работ 2 960 000 рублей, в том числе НДС.", "Цена услуг 2 960 000 рублей. НДС не облагается."
SILENT = "Цена работ 2 960 000 рублей."


@pytest.mark.parametrize("answer, contract, good", [
    ("2 960 000 рублей, в т.ч. НДС", INCLUDED, True),
    ("2 960 000 рублей, в т. ч. НДС. Цена твёрдая.", INCLUDED + " Цена твёрдая.", True),
    ("2 960 000 руб. с НДС", INCLUDED, True),
    ("2 960 000 рублей (НДС включён)", INCLUDED, True),
    ("Коробка стоит 21 руб. 40 коп. с НДС.", "Коробка стоит 21 рубль 40 копеек, НДС включён.", True),
    ("2 960 000 рублей без НДС", INCLUDED, False),
    ("2 960 000 рублей плюс НДС", INCLUDED, False),
    ("2 960 000 рублей с НДС", EXEMPT, False),
    ("2 960 000 рублей, в т.ч. НДС", EXEMPT, False),
    # Договор о налоге молчит: добавлять его нельзя, а сказать, что он не назван, можно.
    ("2 960 000 рублей с НДС", SILENT, False),
    ("2 960 000 рублей, в т.ч. НДС", SILENT, False),
    ("2 960 000 рублей. НДС включён.", SILENT, False),
    ("2 960 000 рублей", SILENT, True),
    ("2 960 000 рублей, НДС не указан", SILENT, True),
    ("2 960 000 рублей, не указано, с НДС или без НДС", SILENT, True),
    ("Срок не указан, цена 2 960 000 рублей с НДС", SILENT, False),
])
def test_vat_is_the_same_in_any_writing_and_is_never_added(answer, contract, good):
    cited = clause("3.1", contract)
    assert (reason(answer, cited) is None) is good


# --- Порядковые слова ---

@pytest.mark.parametrize("answer, contract, good", [
    ("до 10 числа", "Плату переводят до десятого числа.", True),
    ("не позднее 21-го числа", "Плату переводят не позднее двадцать первого числа.", True),
    ("10 и 25 числа", "Зарплата выплачивается десятого и двадцать пятого числа.", True),
    ("до десятого числа", "Плату переводят до 10-го числа.", True),
    ("помещение на 1 этаже", "Помещение на первом этаже.", True),
    ("до 15 числа", "Плату переводят до десятого числа.", False),
    ("до 1 числа", "Плату переводят до двадцать первого числа.", False),
    ("10 и 20 числа", "Зарплата выплачивается десятого и двадцать пятого числа.", False),
    ("помещение на 2 этаже", "Помещение на первом этаже.", False),
    ("1 сторона платит", "Первая сторона платит до десятого числа.", False),  # не число месяца и не этаж: слово остаётся словом
])
def test_ordinal_words_of_a_day_and_a_floor_are_numbers(answer, contract, good):
    cited = clause("2.1", contract)
    assert (reason(answer, cited, key="payments") is None) is good
    if good:  # ответу на вопрос та же запись числа тоже подходит
        assert not answer_remarks(answer, "", [cited])


# --- Противоречие, которое видит и код ---

PAY, OTHER_PAY = clause("7.1", "Работнику устанавливается оклад 78 000 рублей в месяц до удержания налога."), clause("13.2", "Для справок принимается оклад 87 000 рублей в месяц.")


@pytest.mark.parametrize("value", ["78 000 / 87 000", ""])
def test_two_salaries_stay_a_dispute_when_the_value_is_rejected(value):
    checked = check_condition({"status": "conflict", "value": value, "note": "Какой оклад верный?"}, [PAY, OTHER_PAY], None, "salary")
    assert (checked.status, checked.reason, checked.value, checked.note) == (
        "conflict", None, "78 000 рублей в месяц (п. 7.1); 87 000 рублей в месяц (п. 13.2)", "Какой оклад верный?")


@pytest.mark.parametrize("key, first, second", [
    ("price", "Цена договора 100 000 рублей.", "Аванс от цены договора составляет 30 000 рублей."),
    ("price", "Цена договора 100 000 рублей.", "Стоимость услуг за первый этап 40 000 рублей."),
    ("price", "Стоимость услуг за месяц 18 400 рублей.", "Цена договора 220 800 рублей."),
    ("price", "Цена договора 100 000 рублей без НДС.", "Цена договора 120 000 рублей с НДС 20%."),
    ("price", "Цена договора 100 000 рублей.", "Если услуги нужны срочно, цена договора 150 000 рублей."),
    ("price", "Цена договора 268 000 рублей.", "Цену договора Исполнитель вправе изменить раз в квартал, предупредив за 5 дней."),
    ("salary", "Оклад 70 000 рублей в месяц.", "На период испытания оклад 60 000 рублей в месяц."),
    ("salary", "Оклад 70 000 рублей в месяц.", "Надбавка к окладу составляет 10 000 рублей в месяц."),
    ("term", "Договор действует 12 месяцев.", "О расторжении предупреждают за 30 дней."),
])
def test_different_things_are_not_a_dispute(key, first, second):
    """Мнимый спор: значение модели не подошло, а в пунктах не две суммы одного условия."""
    assert disputed_sums(key, [clause("1.1", first), clause("1.2", second)]) == []
    checked = check_condition({"status": "conflict", "value": "999 рублей", "note": ""}, [clause("1.1", first), clause("1.2", second)], None, key)
    assert checked.reason == "value_unsupported"


def test_both_places_of_a_dispute_are_on_the_page_and_in_the_exports(document):
    """«Оклад: не найдено — Есть противоречие» не бывает: видны обе суммы и их пункты, даже если пункт длинный."""
    long = clause("13.2", "Для справок в банк принимаются такие сведения. " * 12 + "Оклад составляет 87 000 рублей в месяц. Прочее.")
    spans = [{**document["spans"][0], **PAY}, {**document["spans"][0], **long}]
    doc = {**document, "spans": spans, "profile": "employment"}
    rules = _extract_fields(spans, "employment")
    reply = {"salary": {"source_ids": ["s1", "s2"], "status": "conflict", "value": "78 000 / 87 000"}}
    result = extract_conditions(doc, StubConditionsModel([reply] * 8), rules_fields=rules, profile="employment",
                                retriever=lambda question, found, limit, _: Retrieved(found, "legacy"))
    stored = {**doc, "title": "Договор", "version": 1, "fields": to_document_fields(rules, result.fields, spans), "findings": []}
    salary = next(f for f in stored["fields"] if f["key"] == "salary")
    assert (salary["status"], salary["fill"], salary["source_ids"]) == ("conflict", "conflict", ["s-7.1", "s-13.2"])
    shown = next(f for f in build_brief(stored)["highlights"] if f["key"] == "salary")
    texts = [shown["excerpt"], export_brief(stored, "txt")[0].decode("utf-8"), export_report(stored, "html")[0].decode("utf-8")]
    for export in (export_brief, export_report):
        texts.append("\n".join(p.text for p in Document(io.BytesIO(export(stored, "docx")[0])).paragraphs))
    for text in texts:
        assert "78 000 рублей" in text and "87 000 рублей" in text
        assert "п. 7.1" in text and "п. 13.2" in text and "Оклад: не найдено" not in text
    assert all("Есть противоречие" in text for text in texts[1:])


# --- Обрубки пояснений ---

@pytest.mark.parametrize("said, shown", [
    ("В данном случае условие не нарушает закон, но требует уточнения.", ""),
    ("Наймодатель расторгает договор в случаях, которые трактуют широко (например, «нарушает обязательства по договору»).", ""),
    # Правовой вывод отрезан, а сама мысль цела.
    ("Работодатель меняет место работы один, что противоречит закону.", "Работодатель меняет место работы один."),
])
def test_a_sentence_cut_in_the_middle_is_not_shown(said, shown):
    assert clean_model_text(said, "5.1. Работодатель вправе изменить место работы.") == (shown, True)


# --- Решение кода не названо решением модели ---

def test_the_check_is_not_called_the_model():
    page = (Path(__file__).parents[1] / "punkt_v2" / "static" / "simple.js").read_text(encoding="utf-8")
    for text in (page, FIELDS_DONE_WARNING, LIMIT_RULES):
        assert not re.search(r"одель не подтвердила|она не подтвердила|не дала проверенного", text)
    # Фраза уже сохранена в разобранных раньше договорах: в отчёте она новая.
    assert plain("Ключевые условия уточнила модель; то, что она не подтвердила, показано по правилам.") in FIELDS_DONE_WARNING


# --- «Не нашла», а в тексте ответ ---

VISIT = clause("4.5", "Наймодатель входит в дом когда сочтёт нужным, в том числе ночью, без звонка и предупреждения.")
QUIET = clause("5.2", "С 23 до 7 часов нельзя шуметь.")
SHIPPING = clause("5.1", "Поставщик вправе переносить срок отгрузки неограниченное число раз. Перенос срока просрочкой не считается.")
VISIT_Q, FINE_Q = "За сколько часов хозяйка обязана предупредить, что придёт?", "Какой штраф заплатит поставщик, если перенесёт отгрузку?"
VISIT_A = "Нет информации, за сколько часов хозяйка предупреждает. Наймодатель вправе входить в дом без предупреждения (пункт 4.5)."


def ask(document, spans, question, answer, *sources):
    """Граф вопроса с моделью, которая ответила not_found. sources: номера пунктов, которые она приложила."""
    doc = {**document, "profile": "other", "spans": [{**document["spans"][0], **s} for s in spans]}
    aliases = {s["clause"]: f"s{n + 1}" for n, s in enumerate(spans)}  # договор короткий: порядок поиска задан ниже
    model = StubModel([{"status": "not_found", "answer": answer, "source_ids": [aliases[c] for c in sources]}])
    graph = build_qa_graph(model, retriever=lambda q, found, limit, _: Retrieved(found, "legacy"))
    return graph.invoke({"question": question, "document": doc})["answer"]


@pytest.mark.parametrize("question, answer, sources, shown", [
    (VISIT_Q, VISIT_A, (), ["4.5"]),  # пункт назван номером, но не приложен
    (VISIT_Q, VISIT_A.replace(" (пункт 4.5)", ""), ("4.5",), ["4.5"]),
    (FINE_Q, "Штраф не указан. Поставщик вправе переносить срок отгрузки неограниченное число раз.", ("5.1",), ["5.1"]),
])
def test_an_unsure_answer_is_shown_with_its_clauses(document, question, answer, sources, shown):
    got = ask(document, [QUIET, VISIT, SHIPPING], question, answer, *sources)
    clauses = [c["clause"] for c in got["citations"]]
    assert got["doubt"] == answer and clauses[:len(shown)] == shown
    assert sorted(clauses) == ["4.5", "5.1", "5.2"]  # найденные места остаются видны, приложенное не повторяется
    assert got["mode"] == "extractive" and LIMIT_NOT_FOUND_DOUBT in got["limitations"] and LIMIT_NOT_FOUND not in got["limitations"]
    assert "сомневается" in got["answer"] and answer in got["answer"]  # то же видно в «Полном отчёте»


@pytest.mark.parametrize("question, answer, sources", [
    (VISIT_Q, "В договоре нет информации о том, за сколько часов хозяйка обязана предупредить.", ()),
    (VISIT_Q, "Нет информации о визитах хозяйки. Указано только, что с 23 до 7 часов нельзя шуметь.", ("5.2",)),
    # Фраза верна, но не о том, о чём спросили.
    ("Есть ли в доме интернет?", "Об интернете ничего не сказано. Поставщик вправе переносить срок отгрузки неограниченное число раз.", ("5.1",)),
    # Числа нет в пункте: обычная проверка ответа такое не пропускает.
    (VISIT_Q, "Точно не указано. Наймодатель входит в дом без звонка, предупредив за 24 часа.", ("4.5",)),
    # Своими словами, пункт этого не говорит.
    (FINE_Q, "Штраф не указан. Поставщик заплатит покупателю убытки, упущенную выгоду и расходы.", ("5.1",)),
    (VISIT_Q, "Точно не указано. Наймодатель вправе входить в дом без предупреждения (пункт 9.9).", ()),
])
def test_an_honest_refusal_stays_a_refusal(document, question, answer, sources):
    got = ask(document, [QUIET, VISIT, SHIPPING], question, answer, *sources)
    assert "doubt" not in got and LIMIT_NOT_FOUND in got["limitations"] and answer not in got["answer"]


def test_an_unsure_answer_keeps_the_places_of_a_refusal(document):
    """Модель пишет «условия о животных нет», а запрет стоит в соседнем пункте: его видно, как при обычном отказе."""
    clean = clause("7.1", "Арендатор обязан содержать помещение в чистоте и порядке.")
    spans = [QUIET, clause("6.1", "Животных держать в доме запрещено."), VISIT, SHIPPING, SHIPPING | {"id": "s-5.3", "clause": "5.3"}, clean]
    question, said = "Можно ли арендатору держать кошку в помещении?", "Условия о животных в договоре нет. Арендатор обязан содержать помещение в чистоте и порядке."
    refusal = ask(document, spans, question, "В договоре этого нет.")
    unsure = ask(document, spans, question, said, "7.1")
    places = [c["clause"] for c in refusal["citations"]]
    assert "doubt" not in refusal and "6.1" in places and "7.1" not in places and len(places) == 4
    assert unsure["doubt"] == said and [c["clause"] for c in unsure["citations"]] == ["7.1", *places]
    assert "Животных держать в доме запрещено" in unsure["answer"]


def test_an_unsure_answer_shows_the_other_end_date(document):
    """Вторая дата окончания видна, даже если поиск поставил её пункт последним."""
    first = clause("3.1", "Работы завершаются до 30.06.2027, если Заказчик передал площадку и материалы.")
    spans = [first, QUIET, VISIT, SHIPPING, SHIPPING | {"id": "s-5.3", "clause": "5.3"}, clause("9.1", "Срок окончания работ 15 августа 2027 г.")]
    said = "О задержке материалов ничего не сказано. Работы завершаются до 30.06.2027, если Заказчик передал площадку и материалы."
    got = ask(document, spans, "Когда закончатся работы, если задержат материалы?", said, "3.1")
    assert got["doubt"] == said and [c["clause"] for c in got["citations"]][:2] == ["3.1", "9.1"]


def test_a_list_of_everything_looked_at_is_not_a_source(document):
    many = [clause(f"7.{n}", f"Наймодатель входит в дом без предупреждения, случай номер {n}.") for n in range(1, 6)]
    got = ask(document, many, VISIT_Q, "Точно не указано. Наймодатель входит в дом без предупреждения.", *(s["clause"] for s in many))
    assert "doubt" not in got


def test_saved_refusals_of_the_model_stay_refusals():
    """Все сохранённые отказы на вопросы, ответа на которые в договоре нет: ни один не показан как ответ."""
    root, checked = Path(__file__).parents[1], 0
    for path in (root / "reports").glob("answers_eval_*.json"):
        for row in json.loads(path.read_text(encoding="utf-8"))["rows"]:
            for run in row["runs"]:
                draft = run.get("draft") or {}
                if row["answerable"] or draft.get("status") != "not_found":
                    continue
                cited = [{"id": str(n), **q} for n, q in enumerate(draft["quotes"])]
                assert doubtful_answer(draft, row["question"], cited, cited) == [], (path.name, row["id"])
                checked += 1
    assert checked >= 100


def test_a_dispute_without_a_value_shows_both_clauses(document):
    """Прочие условия: спор видит _contradict, значения модель не дала. Раньше в отчёте стояло «не найдено»."""
    spans = [{**document["spans"][0], **clause("6.1", "Гарантийный срок на работы 24 месяца.")},
             {**document["spans"][0], **clause("8.4", "Гарантийный срок на работы 12 месяцев.")}]
    doc = {**document, "spans": spans, "profile": "works", "title": "Договор", "version": 1, "findings": []}
    rules = _extract_fields(spans, "works")
    reply = {"warranty": {"source_ids": ["s1", "s2"], "status": "conflict", "value": ""}}
    result = extract_conditions(doc, StubConditionsModel([reply] * 8), rules_fields=rules, profile="works",
                                retriever=lambda question, found, limit, _: Retrieved(found, "legacy"))
    doc["fields"] = to_document_fields(rules, result.fields, spans)
    report = export_report(doc, "html")[0].decode("utf-8")
    assert re.search(r"Гарантия: 6\.1\. Гарантийный срок на работы 24 месяца\.\s+8\.4\. .*12 месяцев\. — Есть противоречие", report)
