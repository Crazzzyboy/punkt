"""Сверка цитат, стороны неустойки и границ цены."""
import pytest

from app.analysis import _risks
from punkt_v2 import more_risks, risks
from punkt_v2.fields import check_condition
from punkt_v2.other_sums import disputed_sums, other_sums

from test_more_risks import said, spans_of


@pytest.mark.parametrize("quote, text", [
    ("5% от выручки", "Перечисляет 15% от выручки."),
    ("Платит 1", "Платит 15 рублей."),
    ("Платит … 5% от выручки", "Платит заказчику 15% от выручки."),
    ("Платит 1 [...] рублей", "Платит 15 рублей."),
    ("5% в день", "Пеня 0,5% в день."),
    ("Пеня 1", "Пеня 1.5% в день."),
    ("000 рублей", "Цена 80 000 рублей."),
])
def test_quote_cannot_cut_a_number(quote, text):
    assert more_risks.locate(quote, text) is None


@pytest.mark.parametrize("quote, text, expected", [
    ("5% от выручки", "Было 15% от выручки, стало 5% от выручки.", "5% от выручки"),
    ("Пеня … 0,5% в день", "Пеня составляет 0,5% в день.", "Пеня составляет 0,5% в день"),
    ("80 000 рублей", "4.1. 80\u00a0000 рублей.", "80\u00a0000 рублей"),
    ("Платит 15 … дней", "Платит 15 рублей за 10 дней.", "Платит 15 рублей за 10 дней"),
])
def test_quote_finds_whole_numbers(quote, text, expected):
    start, end = more_risks.locate(quote, text)
    assert start == text.rindex(expected) and text[start:end] == expected


PAY = "Исполнитель перечисляет заказчику 15% от выручки."
FINE = "Исполнитель платит штраф за опоздание."
DOC = {"profile": "services", "spans": spans_of(("4.1", PAY + " " + FINE), ("7.2", "Исполнитель возмещает расходы."))}


class SearchModel:
    provider = "stub"

    def __init__(self, first, second):
        self.first, self.second = first, second
        self.check = None

    def answer(self, schema, system, prompt):
        if schema.__name__ == "Conditions":
            return schema.model_validate({"items": [{"number": 1, **self.first}]})
        self.check = prompt
        return schema.model_validate(self.second)


def test_partial_rate_is_dropped_before_recheck():
    draft = said("4.1", "5% от выручки", "исполнитель")
    model = SearchModel(draft, draft)
    result = more_risks.search(DOC, model)
    assert result.unquoted == 1 and not result.items and model.check is None


@pytest.mark.parametrize("clause, quote", [
    ("7.2", "Исполнитель возмещает расходы."),
    ("4.1", FINE),
    ("4.1", "Неназванное условие"),
    ("4.1", "5% от выручки"),
])
def test_same_side_does_not_confirm_another_place(clause, quote):
    model = SearchModel(said("4.1", PAY, "исполнитель"), said(clause, quote, "исполнитель"))
    result = more_risks.search(DOC, model)
    assert result.rejected == 1 and not result.items


@pytest.mark.parametrize("quote", [PAY, "15% от выручки", "Исполнитель перечисляет … 15%"])
def test_recheck_uses_corrected_place_and_accepts_shorter_quote(quote):
    model = SearchModel(said("7.2", "исполнитель … 15% от выручки", "исполнитель"), said("п. 4.1", quote, "исполнитель"))
    result = more_risks.search(DOC, model)
    assert model.check.endswith(more_risks.PLACE.format(clause="4.1", quote=PAY))
    assert [(i["clause"], i["quote"], i["sides"]) for i in result.items] == [("4.1", PAY, ["provider"])]


def test_recheck_can_shift_both_ends_of_the_quote():
    model = SearchModel(said("4.1", "Исполнитель перечисляет заказчику 15%", "исполнитель"),
                        said("4.1", "заказчику 15% от выручки", "исполнитель"))
    assert len(more_risks.search(DOC, model).items) == 1


def test_recheck_can_quote_one_fragment_of_a_long_condition():
    doc = {"profile": "services", "spans": spans_of(("4.1", "Исполнитель перечисляет заказчику"), ("4.1", "15% от выручки."))}
    model = SearchModel(said("4.1", PAY, "исполнитель"), said("4.1", "15% от выручки", "исполнитель"))
    assert more_risks.search(doc, model).items[0]["source_ids"] == ["s0", "s1"]


def test_identical_words_in_another_clause_are_not_confirmation():
    doc = {"profile": "services", "spans": spans_of(("4.1", PAY), ("7.2", PAY))}
    model = SearchModel(said("4.1", PAY, "исполнитель"), said("7.2", PAY, "исполнитель"))
    assert more_risks.search(doc, model).rejected == 1


def rule_ids(spans):
    return {f["rule_id"] for f in _risks(spans, [], "services", "neutral", [])}


CLIENT = "Заказчик уплачивает неустойку 0,1% за каждый день просрочки."
PROVIDER = "Исполнитель уплачивает неустойку 1% за каждый день просрочки."


def test_advance_does_not_override_the_side_or_trigger_a_comparison():
    spans = spans_of(("4.1", "Заказчик уплачивает аванс 20% и неустойку 0,1% за каждый день просрочки."), ("4.2", PROVIDER))
    assert risks.penalty_loser(spans, "services") is None
    assert "asymmetric_penalty" not in rule_ids(spans)
    answer = {"penalty": {"source_ids": "first", "verdict": "risk", "worse_for": "исполнитель",
                          "why": "Исполнитель платит больше.", "question": "Можно ли снизить ставку?"}}
    result = risks.extract_risks({"spans": spans, "profile": "services"}, risks.StubRisksModel([answer] * 3), party="provider")
    assert any(t["topic"] == "penalty" and t["bears"] == "provider" for t in result.shown)


@pytest.mark.parametrize("first", [CLIENT, "Аванс 1%. " + CLIENT])
def test_separate_rates_are_still_compared(first):
    spans = spans_of(("4.1", first), ("4.2", PROVIDER))
    assert risks.penalty_loser(spans, "services") == "provider"
    assert "asymmetric_penalty" in rule_ids(spans)


def prices(first, second):
    return spans_of(("2.1", f"Цена договора {first} рублей."), ("2.2", f"Цена договора {second} рублей."))


def conflict(spans):
    return check_condition({"status": "conflict", "value": "", "note": ""}, spans, None, "price")


@pytest.mark.parametrize("first, second", [
    ("не менее 80 000", "не более 100 000"),
    ("до 100 000", "от 80 000"),
    ("от 80 000", "до 80 000"),
    ("90 000", "до 100 000"),
])
def test_compatible_prices_are_not_a_conflict(first, second):
    spans = prices(first, second)
    assert disputed_sums("price", spans) == []
    assert other_sums("price", first + " рублей", ["s0"], ["s0", "s1"], spans) == []
    assert conflict(spans).reason == "present_without_value"
    assert "contradictory_amount" not in rule_ids(spans)


@pytest.mark.parametrize("first, second, expected", [
    ("не менее 100 000", "не более 80 000", "не менее 100 000 рублей (п. 2.1); не более 80 000 рублей (п. 2.2)"),
    ("до 80 000", "90 000", "не более 80 000 рублей (п. 2.1); 90 000 рублей (п. 2.2)"),
    ("80 000", "90 000", "80 000 рублей (п. 2.1); 90 000 рублей (п. 2.2)"),
])
def test_conflicting_prices_keep_limits_and_sources(first, second, expected):
    spans = prices(first, second)
    checked = conflict(spans)
    assert (checked.status, checked.value, checked.reason) == ("conflict", expected, None)
    assert "contradictory_amount" in rule_ids(spans)
