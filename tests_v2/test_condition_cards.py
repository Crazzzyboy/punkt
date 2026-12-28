"""Карточки условий и норма закона: ошибки прохода в браузере 27.12.2026."""
from __future__ import annotations

import pytest

from app.analysis import answer_question, is_hire
from punkt_v2 import risks
from punkt_v2.fields import StubConditionsModel, build_candidates, check_condition, extract_conditions, without_label
from punkt_v2.retrieval import Retrieved


def spans(*texts):
    return [{"id": f"s{n}", "file_id": "f", "clause": t.split(". ")[0] if t[0].isdigit() else "", "text": t, "quality": "ok", "page": 1}
            for n, t in enumerate(texts, 1)]


# --- Наём или аренда ---

ROOM = ("1. Комната площадью 14 кв. м находится в трёхкомнатной квартире по адресу: г. Томск, ул. Кедровый Лог, д. 11, кв. 27.",
        "2. Хозяйка может поднять плату в любом месяце на любую сумму.")


@pytest.mark.parametrize("texts", [
    ("ДОГОВОР НАЙМА КОМНАТЫ", "Я, Валенкина Агриппина Робертовна (Хозяйка), сдаю комнату, а я, Горихвостов Мирон Денисович (Жилец), снимаю её.", *ROOM),
    ("ДОГОВОР", "Валенкина Агриппина Робертовна (Хозяйка) сдаёт, а Горихвостов Мирон Денисович (Жилец) снимает комнату.", *ROOM),
    ("ДОГОВОР НАЙМА КОМНАТЫ", "ООО «Общежитие» (Хозяин) сдаёт, а Горихвостов Мирон Денисович (Жилец) снимает комнату.", *ROOM),
    ("ДОГОВОР АРЕНДЫ", "Арендодатель: Валенкина А. Р. Арендатор: Горихвостов Мирон Денисович.", "1. Сдаётся квартира 38 кв. м."),
])
def test_home_for_a_citizen_is_hire_whatever_the_parties_are_called(texts):
    assert is_hire(spans(*texts))
    basis = {t.id: t.basis for t in risks.topics_for("lease", risks.variant_of("lease", spans(*texts)))}
    assert "ст. 682 ГК РФ" in basis["rent_change"] and "ст. 687 ГК РФ" in basis["unilateral_refusal"]
    assert not any("ст. 614 ГК" in b or "ст. 619 ГК" in b for b in basis.values())


@pytest.mark.parametrize("texts", [
    ("ДОГОВОР АРЕНДЫ", "Арендодатель: Валенкина Агриппина Робертовна. Арендатор: Горихвостов Мирон Денисович.", "1. Сдаётся нежилое помещение 20 кв. м под мастерскую."),
    ("ДОГОВОР АРЕНДЫ ГАРАЖА", "Арендатор: Горихвостов Мирон Денисович, г. Томск, Кедровый Лог, дом 11, квартира 127.", "1. Сдаётся гараж."),
    ("ДОГОВОР АРЕНДЫ КВАРТИРЫ", "Арендодатель: Валенкина Агриппина Робертовна. Арендатор: ООО «Завод», в лице директора.", "1. Квартира для работников."),
    ("ДОГОВОР НАЙМА", "Валенкина Агриппина Робертовна (Владелица) и Горихвостов Мирон Денисович (Мастер).", "1. Сдаётся токарный станок."),
    ("ДОГОВОР", "ООО «Дом» (Владелец) и ООО «Завод» (Пользователь).", "1. Сдаётся квартира для командированных."),
])
def test_other_rent_keeps_the_rent_norms(texts):
    assert not is_hire(spans(*texts)) and risks.variant_of("lease", spans(*texts)) == "lease"


# --- Отбор пунктов ---

def test_section_titles_do_not_take_the_places_of_clauses():
    """Поиск отдавал четыре заголовка, и пункт об ущербе до модели не доходил: «Ответственность» не нашлась."""
    texts = spans("1. Работа", "1.1. Вы лепите посуду.", "2. Эскизы и имя", "2.1. Эскизы остаются у Мастерской.", "3. Отпуск, болезнь, увольнение",
                  "3.1. Отпуск 28 дней.", "4. Печь для себя", "4.1. Печь включает мастер.", "5. Остальное",
                  "5.1. Если Вы сломали инструмент, Вы возмещаете ущерб.")

    def titles_first(query, found, limit, document):
        return Retrieved(sorted(found, key=lambda s: len(s["text"]) > 32 or s["clause"].count("."))[:limit], "e5")
    got = build_candidates(["liability"], texts, {}, {}, lambda q, found, limit, d: titles_first(q, found, 5, d), "employment")
    assert "5.1" in [s["clause"] for s in got["liability"]]
    assert not {"1", "2", "3", "4", "5"} & {s["clause"] for s in got["liability"]}


# --- Проверка оклада ---

MONTHLY = {"id": "s1", "clause": "3.1", "quality": "ok", "text": "3.1. Ежемесячный оклад работника составляет 120 000 рублей до удержания НДФЛ."}


def salary(value, text=MONTHLY["text"], key="salary"):
    return check_condition({"status": "present", "value": value, "note": ""}, [{**MONTHLY, "text": text}], None, key).reason


def test_salary_without_the_word_monthly_is_confirmed():
    assert salary("Оклад 120 000 рублей до удержания НДФЛ.") is None
    assert salary("Ежемесячный оклад 120 000 рублей до удержания НДФЛ.") is None
    for wrong in ("Оклад 130 000 рублей до удержания НДФЛ", "Оклад 120 000 рублей на руки", "Оклад 120 000 рублей в год до удержания НДФЛ",
                  "Оклад до 120 000 рублей до удержания НДФЛ"):
        assert salary(wrong) == "value_unsupported", wrong
    yearly = "3.1. Ежегодный оклад работника составляет 1 200 000 рублей до удержания НДФЛ."
    assert salary("Оклад 1 200 000 рублей до удержания НДФЛ", yearly) == "value_unsupported"  # год опускать нельзя
    assert salary("Плата 95 000 рублей с НДФЛ", "Арендная плата 95 000 рублей в месяц.", "price") == "value_unsupported"


# --- Подпись в значении ---

def test_label_is_not_repeated_in_the_value():
    texts = spans("1.1. Договор найма. Хозяйка сдаёт комнату.", "3. Договор действует с 1 сентября 2027 года до 30 июня 2028 года.")

    class Model(StubConditionsModel):
        def answer(self, schema, system, prompt):
            self.replies = [{"term": {"value": "Срок: с 1 сентября 2027 года до 30 июня 2028 года", "source_ids": ["s1"]}}] if "term" in schema.model_fields else []
            return super().answer(schema, system, prompt)
    document = {"id": "d", "profile": "lease", "files": [], "spans": texts}
    result = extract_conditions(document, Model(), retriever=lambda q, found, limit, d: Retrieved(found[1:], "e5"), profile="lease")
    assert next(f for f in result.fields if f["key"] == "term")["value"] == "с 1 сентября 2027 года до 30 июня 2028 года"


def test_only_the_own_label_is_dropped():
    assert without_label("Срок поставки: 5 дней", "Срок поставки") == "5 дней"
    for value in ("Кружка: 180 рублей", "Срок:", "в 10:30", "Срок до 31.12.2027"):
        assert without_label(value, "Срок и окончание") == value


# --- Ответ о зарплате без модели ---

def test_pay_answer_without_model_has_no_clause_numbers_or_double_dots():
    texts = spans(MONTHLY["text"], "3.2. Работнику может выплачиваться премия до 60 000 рублей в месяц при достижении KPI по усмотрению "
                  "работодателя. Выплата премии не гарантируется.")
    answer = answer_question(texts, "Какая у меня зарплата?", profile="employment")
    assert answer["answer"].startswith("Оклад: Ежемесячный оклад работника составляет 120 000 рублей до удержания НДФЛ. Премия: Работнику")
    assert ".." not in answer["answer"] and "3.1." not in answer["answer"] and "3.2." not in answer["answer"]
    assert [c["text"] for c in answer["citations"]] == [s["text"] for s in texts]  # цитаты дословные
