"""Вторая сумма того же условия: модель назвала один оклад, а в другом пункте стоит другой.

Правила (app/analysis.py:_extract_fields) видят все суммы условия, но ответ модели их заменяет.
Здесь сравнение кодом: есть ли в пунктах правил, на которые модель не сослалась, сумма,
которую не объясняют ни значение модели, ни её пункты. Значение и статус условия не меняются:
результат уходит в отдельный признак поля other_sums (punkt_v2/fields.py:to_document_fields).

Лучше промолчать, чем поднять ложную тревогу: суммы с разным периодом («в месяц» и «в год»), доплаты,
авансы, штрафы, цена этапа или единицы второй суммой условия не считаются.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import combinations

from app.analysis import _component_amounts, _component_contexts, _money, _money_qualifiers, folded
from app.source_coverage import ocr_unconfirmed

MONEY_KEYS = frozenset({"salary", "bonus", "price"})
_SENTENCE_END = re.compile(r"(?<!руб)\.\s+(?=[А-ЯЁ])|[;\n]")
# Слово перед суммой: она о другом («аванс 30% цены договора, то есть 30 000 рублей», «доплата к окладу»).
_ANOTHER_SUBJECT = re.compile(
    r"\b(?:доплат|надбавк|компенсац|аванс|предоплат|задат[ок]|неустойк|штраф|пен[яию]\b|депозит|залог|обеспеч|коммунальн"
    r"|убытк|возмещ|задолженност|индексац|страхов|мрот\b|минимальн\w* размер|не\s+(?:ниже|выше)\b|превы[шс])|%|процент", re.I)
# Условие названо прямо («оклад составляет»): слова до него уже не о сумме.
_NAMED_DIRECTLY = re.compile(r"\b(?:оклад|ставка|премия|бонус|цена|стоимость|плата)\b", re.I)
# Иначе («коэффициент к окладу составляет …») сумма его, только если стоит сразу за ним: «с окладом 60 000 рублей».
_RIGHT_AFTER = re.compile(r"(?:\s+(?:работник\w*|договора|контракта|услуг|работ|товара))*\s*(?:в\s+(?:размере|сумме)|[-–—:])?\s*"
                          r"(?:до|от|не\s+(?:более|менее))?\s*", re.I)
# Цена части, а не всего договора.
_PART = re.compile(r"\bэтап|\bпарти[ияюей]|\b(?:в|за)\s+(?:день|сутки|смену)\b|\bединиц|\bштук|\bшт\b|\bкв\.|квадратн|\bм2|м²|\bдополнительн"
                   r"|\bза\s+(?:один|одну|одно|кажд\w+)\s+(?!месяц|год|час|календарн)", re.I)
# Другая сумма по делу: на испытательный срок, со второго года, с коэффициентом, при условии.
_OTHER_CASE = re.compile(r"испыта|коэффициент|уч[её]том|\bпосле\b|\bесли\b|\bв\s+случае\b|\bпри\s+(?:услов|достиж|выполн)|повыш|увелич|индекс"
                         r"|\bсо?\s+(?:\d|втор|след|трет|январ|феврал|март|апрел|ма[яй]\b|июн|июл|август|сентябр|октябр|ноябр|декабр)", re.I)
# Виды премии: у квартальной и разовой суммы разные, и это не противоречие.
_KINDS = tuple(re.compile(p, re.I) for p in (
    r"квартал", r"\bгодов|по\s+итогам\s+(?:\w+\s+){0,2}года", r"разов|единовремен", r"юбиле|праздн|наставнич|конкурс"))
_VAT = re.compile(r"\bндс\b(?!\s+не\s+облагается)", re.I)
_INCOME_TAX = re.compile(r"\bндфл\b|\bналог|на\s+руки", re.I)
# Какую долю большей суммы составляет меньшая: цена без НДС и сам НДС; оклад на руки и сам НДФЛ.
_VAT_SHARES = tuple(share for rate in (5, 7, 10, 18, 20, 22) for share in (100 / (100 + rate), rate / (100 + rate), rate / 100))
_INCOME_TAX_SHARES = tuple(share for rate in (13, 15, 18, 20, 22, 30) for share in (1 - rate / 100, rate / 100))


@dataclass(frozen=True)
class _Sum:
    amount: float
    periods: tuple  # month, year, hour
    bound: str  # upper («до», «не более»), lower («от», «не менее») или пусто
    kinds: tuple
    tax_shares: tuple


def _described(amount: float, before: str, after: str, text: str) -> _Sum:
    periods, _, bound = _money_qualifiers(before + " " + after, before)
    shares = (_VAT_SHARES if _VAT.search(text) else ()) + (_INCOME_TAX_SHARES if _INCOME_TAX.search(text) else ())
    return _Sum(amount, periods, bound, tuple(bool(k.search(before + " " + after)) for k in _KINDS), shares)


def _condition_sums(text: str, key: str, right_after: bool = True) -> list[_Sum]:
    """Суммы самого условия в пункте, без доплат, авансов и цен отдельных частей. right_after=False: между «арендной
    платы» и суммой может стоять «составляет»."""
    ends = {m["start"]: m["end"] for m in _money(text)}
    contexts = list(_component_contexts(text, key))
    result = []
    for found in _component_amounts(text, key):
        at = found["_start"]
        word, start, end = next((match, s, e) for match, s, e in contexts if match.start() <= at < e)
        previous = max((e for s, e in ends.items() if s < at), default=0)
        direct = _NAMED_DIRECTLY.search(word[0])
        if right_after and not direct and not _RIGHT_AFTER.fullmatch(text[word.end():at]):
            continue
        sentence = _SENTENCE_END.split(text[max(previous, word.start()) if direct else previous:at])[-1]
        before = _SENTENCE_END.split(text[start:at])[-1]
        after = _SENTENCE_END.split(text[ends[at]:end])[0]
        if _ANOTHER_SUBJECT.search(sentence) or _PART.search(before + " " + after):
            continue
        result.append(_described(found["amount"], before, after, text))
    return result


def _tax_apart(a: _Sum, b: _Sum) -> bool:
    """Одна и та же сумма с налогом и без него либо сам налог: 100 000 без НДС, 120 000 с НДС, НДС 20 000."""
    low, high = sorted((a.amount, b.amount))
    return any(abs(low - high * share) <= 1 for share in a.tax_shares + b.tax_shares)


def _within(limit: _Sum, other: _Sum) -> bool:
    """В предел укладывается сумма или встречная граница."""
    return limit.bound != other.bound and (limit.bound == "upper" and other.amount <= limit.amount
                                           or limit.bound == "lower" and other.amount >= limit.amount)


def _whole_term(monthly: _Sum, total: _Sum) -> bool:
    """Плата за месяц и цена за весь срок: 50 000 в месяц и 600 000 всего."""
    return (monthly.periods == ("month",) and not total.periods and total.amount > monthly.amount > 0
            and total.amount % monthly.amount == 0)


def _agree(a: _Sum, b: _Sum, key: str) -> bool:
    return (a.amount == b.amount or bool(a.periods and b.periods and a.periods != b.periods) or a.kinds != b.kinds
            or ("hour" in a.periods) != ("hour" in b.periods)
            or _within(a, b) or _within(b, a) or _tax_apart(a, b)
            or key == "price" and (_whole_term(a, b) or _whole_term(b, a)))


def disputed_sums(key: str, spans: Sequence[dict]) -> list[str]:
    """Разные суммы одного и того же условия, прямо названные в двух пунктах: «78 000 рублей в месяц (п. 7.1)» и
    «87 000 рублей в месяц (п. 13.2)». Пусто: спора нет или он не доказан.

    Только цена и оклад. Цена и аванс, цена месяца и всего срока, сумма с НДС и без него, оклад на испытательный срок
    спором не считаются; пункт с несколькими суммами или с оговоркой тоже: лучше промолчать."""
    if key not in ("price", "salary"):
        return []
    named = [(s, sums[0]) for s in spans if not ocr_unconfirmed(s) and not _OTHER_CASE.search(s["text"])
             and len(sums := _condition_sums(s["text"], key, right_after=False)) == 1]
    if all(_agree(a, b, key) for (_, a), (_, b) in combinations(named, 2)):
        return []
    period = {("month",): " в месяц", ("year",): " в год", ("hour",): " в час"}
    bound = {"lower": "не менее ", "upper": "не более ", "": ""}
    return [bound[x.bound] + f"{x.amount:,}".replace(",", " ").replace(".", ",") + " рублей" + period.get(x.periods, "")
            + (f" (п. {s['clause']})" if s.get("clause") else "") for s, x in named]


def other_sums(key: str, value: str, cited_ids: list[str], rules_ids: list[str], spans: list[dict]) -> list[str]:
    """ID пунктов правил, на которые модель не сослалась и где у того же условия другая сумма."""
    if key not in MONEY_KEYS:
        return []
    by_id = {s["id"]: s for s in folded([s for s in spans if not ocr_unconfirmed(s)])}
    known = [_described(m["amount"], value[:m["start"]], value[m["end"]:], value) for m in _money(value)]
    for i in cited_ids:
        if i in by_id:
            # У пункта подробностей больше, чем у короткого значения модели: «80 000 рублей» без «в месяц».
            known += (cited := _condition_sums(by_id[i]["text"], key))
            known = [k for k in known if k in cited or k.amount not in {c.amount for c in cited}]
    if not known:
        return []
    return [i for i in rules_ids if i in by_id and i not in cited_ids
            and any(not any(_agree(k, s, key) for k in known) for s in _condition_sums(by_id[i]["text"], key))]
