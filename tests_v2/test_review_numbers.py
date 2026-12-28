"""Сверка чисел в ответах и расчётах. Без сети."""
import pytest

from punkt_v2.answer_check import answer_remarks
from punkt_v2.calculator import FAILED, CalcError, count, other_price
from punkt_v2.model_boundary import StubModel
from punkt_v2.number_check import numbers_supported, rate_periods_supported
from punkt_v2.qa_graph import build_qa_graph
from punkt_v2.retrieval import Retrieved
from test_answer_check import AMOUNT_LAST, CUT, PIECE, clause
from test_calculator import DOCUMENT, HALL, HOURS, RENT, calculation, n


def total(formula, numbers, sources, question="Сколько?"):
    result = count(numbers, [{"formula": formula}], question, sources)
    return result.text.replace("\u00a0", " ")


PRICE = n(10000, "рублей", "s1")
RATE = n(2, "%", "s1")
DAYS = n(2, "дня", "question")
FINE = {"s1": "Цена 10 000 рублей. Пеня 2% за каждый день."}


@pytest.mark.parametrize("numbers", [[PRICE, RATE, DAYS], [DAYS, PRICE, RATE], [PRICE, RATE, DAYS, DAYS]])
def test_percent_and_days_with_the_same_value(numbers):
    assert total("10000 * 2% * 2", numbers, FINE, "Какая пеня за 2 дня?") == "Расчёт: 10 000 × 2% × 2 = 400 рублей."


def test_plain_factor_cannot_be_a_percent():
    with pytest.raises(CalcError):
        total("10000 * 2", [PRICE, RATE], FINE)
    assert total("10000 * 2%", [PRICE, RATE, RATE], FINE).endswith("= 200 рублей.")


def test_only_distinct_operands_are_ambiguous():
    sources = {"s1": "Плата 2 000 рублей. Сбор 2 рубля."}
    fee = n(2, "рубля", "s1")
    with pytest.raises(CalcError):
        total("2 + 2", [fee, n(2, "тыс. рублей", "s1")], sources)
    assert total("2 + 2", [fee, fee], sources).endswith("= 4 рубля.")


DATES = "Срок аренды с 1 сентября 2027 года по 30 июня 2028 года."


def rent(months, text):
    return total(f"13500 * {months}", [RENT, n(months, "месяцев", "s1")],
                 {"s1": text, "s2": "Плата 13 500 рублей в месяц."})


@pytest.mark.parametrize("months, text", [
    (9, "9. " + DATES), (12, "12. " + DATES), (9, DATES + " Помещение № 9."),
    (9, "9. Порядок оплаты."), (9, "Согласно п. 9 договора."), (2.1, "2.1. Порядок оплаты."), (1.5, "1.5 Срок аренды."),
])
def test_clause_numbers_and_bare_numbers_do_not_prove_a_term(months, text):
    with pytest.raises(CalcError):
        rent(months, text)


@pytest.mark.parametrize("months, text, expected", [
    (10, "9. " + DATES, "135 000"), (9, "9. " + DATES + " Скидка на 9 месяцев.", "121 500"),
    (12, DATES + " Продление на 1 год.", "162 000"), (1.5, "1.5 месяца аренды.", "20 250"),
    (1.5, "1.5 МЕСЯЦА аренды.", "20 250"), (10, "01.09.2027 по 30.06.2028", "135 000"),
])
def test_dated_term_and_separate_explicit_duration(months, text, expected):
    assert rent(months, text).endswith(f"= {expected} рублей.")


def test_bare_number_with_dates_is_not_a_day_count():
    sources = {"s1": DATES + " Помещение № 9. На выезд даётся 3 дня.", "s2": "Плата 500 рублей в день."}
    price = n(500, "рублей", "s2")
    with pytest.raises(CalcError):
        total("500 * 9", [price, n(9, "дней", "s1")], sources)
    assert total("500 * 3", [price, n(3, "дня", "s1")], sources).endswith("= 1 500 рублей.")


def ask(texts, question, *replies):
    spans = [{**span, "text": text, "original_text": text} for span, text in zip(DOCUMENT["spans"], texts)]
    model = StubModel(replies)
    graph = build_qa_graph(model, retriever=lambda q, s, limit, doc: Retrieved(s[:limit], "e5"))
    answer = graph.invoke({"question": question, "document": {**DOCUMENT, "spans": spans}})["answer"]
    assert answer["mode"] == "llm"
    return answer["answer"].replace("\u00a0", " "), [c["text"] for c in answer["citations"]], len(model.calls)


HIRE = ["Аренда зала стоит 1 250 рублей за час.", "Пакет на три часа стоит 3 400 рублей.", "Уборка стоит 200 рублей."]
PARTIAL = {"status": "partial", "source_ids": ["s1"], "needs_calculation": True, "answer": "Час стоит 1 250 рублей, всего 9 999 рублей."}
HOURLY = calculation("1250 * 3", [HALL, HOURS])
PACKAGE = {"source_ids": ["s2"], "needs_calculation": False, "answer": "Пакет стоит 3 400 рублей."}
ASK = "Сколько стоит зал на три часа?"


def test_corrected_answer_drops_old_total_and_its_citation():
    assert ask(HIRE, ASK, PARTIAL, HOURLY, PACKAGE) == (PACKAGE["answer"], [HIRE[1]], 3)


def test_valid_partial_answer_keeps_its_total():
    draft = {**PARTIAL, "answer": "Час стоит 1 250 рублей."}
    text, cited, calls = ask(HIRE, ASK, draft, HOURLY)
    assert text.endswith("1 250 × 3 = 3 750 рублей.") and cited == [HIRE[0]] and calls == 2


def test_corrected_answer_gets_its_own_checked_total():
    draft = {**PACKAGE, "needs_calculation": True}
    reply = calculation("3400 + 200", [n(3400, "рублей", "s2"), n(200, "рублей", "s3")])
    text, cited, calls = ask(HIRE, "Сколько за три часа и уборку?", PARTIAL, HOURLY, draft, reply)
    assert text == PACKAGE["answer"] + "\nРасчёт: 3 400 + 200 = 3 600 рублей."
    assert cited == HIRE[1:] and calls == 4


def test_corrected_answer_checks_the_price_again():
    text, _, calls = ask(HIRE, ASK, PARTIAL, HOURLY, {**PACKAGE, "needs_calculation": True}, HOURLY)
    assert text == PACKAGE["answer"] + "\n" + FAILED and calls == 4


def test_no_old_total_when_both_calculation_calls_are_used():
    bad = calculation("1300 * 3", [n(1300, "рублей", "s1"), HOURS])
    text, cited, calls = ask(HIRE, ASK, PARTIAL, bad, HOURLY, {**PACKAGE, "needs_calculation": True})
    assert text == PACKAGE["answer"] + "\n" + FAILED and cited == [HIRE[1]] and calls == 4


def test_the_checked_total_stays_when_only_the_words_change():
    bad = calculation("1300 * 3", [n(1300, "рублей", "s1"), HOURS])
    text, cited, calls = ask(HIRE, ASK, PARTIAL, HOURLY, {**PARTIAL, "answer": "Час стоит 1 250 рублей."}, bad)
    assert text.endswith("1 250 × 3 = 3 750 рублей.") and cited == [HIRE[0]] and calls == 4


@pytest.mark.parametrize("answer", [
    "Пакет стоит 3 400 рублей.", "Час стоит 1 250 рублей, пакет 3 400 рублей.",  # другая цена и вторая цена
    "Цена указана в договоре."])
def test_the_old_total_is_not_shown_with_another_answer(answer):
    bad = calculation("1300 * 3", [n(1300, "рублей", "s1"), HOURS])
    text, _, _ = ask(HIRE, ASK, PARTIAL, HOURLY, {**PARTIAL, "source_ids": ["s1", "s2"], "answer": answer}, bad)
    assert text == answer + "\n" + FAILED


HOUR = "Цена 1\u200b500 рублей за час."


def test_whole_price_after_retry_and_original_quote():
    def hours(price):
        return calculation(f"{price} * 2", [n(price, "рублей", "s1"), n(2, "часа", "question")])

    draft = {"answer": "Час стоит 1 500 рублей.", "needs_calculation": True}
    text, cited, calls = ask([HOUR], "Сколько за 2 часа?", draft, hours(500), hours(1500))
    assert text.endswith("1 500 × 2 = 3 000 рублей.") and cited == [HOUR] and calls == 3


def test_other_price_compares_whole_amounts():
    contract = HOUR + " Другой тариф 1 250 рублей за час."
    counted = count([HALL, HOURS], [{"formula": "1250 * 3"}], ASK, {"s1": contract})
    assert other_price("Час стоит 1 500 рублей.", counted, contract)
    assert other_price(HOUR, counted, "Час стоит 1 500 рублей.")
    assert not other_price("Час стоит 1\u200b250 рублей.", counted, contract)


@pytest.mark.parametrize("support", ["", "2 часа; 19 800 рублей"])
def test_last_quantity_is_not_a_price(support):
    assert answer_remarks("Шкаф стоит 150 рублей.", "", [AMOUNT_LAST], counted=support)
    assert not answer_remarks("Шкаф стоит 9 900 рублей.", "", [AMOUNT_LAST], counted=support)


def test_calculation_uses_the_price_column():
    table = {"s1": AMOUNT_LAST["text"]}
    quantity = n(150, "штук", "s1")
    with pytest.raises(CalcError):
        total("150 + 150", [n(150, "рублей", "s1")], table)
    assert total("9900 * 150", [n(9900, "рублей", "s1"), quantity], table).endswith("= 1 485 000 рублей.")


def test_price_column_can_be_last_or_one_of_several():
    table = clause("2", "Товар\nКоличество\nЦена, руб.\nСтул\n500\n1 700\nШкаф\n150\n9 900")
    assert answer_remarks("Стул стоит 500 рублей.", "", [table])
    assert not answer_remarks("Стул стоит 1 700 рублей, шкаф 9 900 рублей.", "", [table])
    assert not answer_remarks("Чайник: 620 рублей и 480 рублей.", "", [PIECE])
    assert not answer_remarks("Аккумуляторы стоят 732 000 рублей.", "", [CUT])
    assert numbers_supported("Цена 500 рублей.", "Цена, руб.: 500")


@pytest.mark.parametrize("first, second", [
    ("Разовый взнос 3 000 рублей", "плата 10 000 рублей"),
    ("Сбор 500 рублей в день", "пеня 0,5%"),
    ("Пеня 2% в день", "плата 10 000 руб."),
])
def test_second_rate_in_contract_and_answer(first, second):
    contract = f"{first}, {second} в месяц."
    cited = [clause("2", contract)]
    assert answer_remarks(f"{second} в день.", "", cited)
    assert not numbers_supported(f"{first}, {second} в день.", contract)
    assert not answer_remarks(f"{second} в месяц.", "", cited)
    assert numbers_supported(contract, contract)


def test_period_stops_at_the_next_rate():
    contract = "Сбор 500 рублей в год, плата 10 000рублей в месяц."
    assert not rate_periods_supported("Сбор 500 рублей в месяц.", contract)
    assert rate_periods_supported("Сбор 500 рублей в год.", contract)
