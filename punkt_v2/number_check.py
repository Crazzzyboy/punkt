"""Числа в тексте модели: сверка вместе с единицей.

Опора текста модели это процитированные пункты договора. Правила:
- срок, процент, сумма и доля (1/300) должны быть в договоре с той же единицей. Запись может
  отличаться: «три месяца» и «3 (трёх) месяцев», «10 процентов» и «10%», «500 тыс. рублей» и
  «500 000 руб.», «3-месячный» и «3 месяца»; вид дней («рабочих») можно опустить, но не подменить;
- дата сравнивается целиком: «30 июня 2027 года», «30.06.2027» и «30 июня 2027 г.» одно и то же, другой день, месяц
  или год нет. Дату можно назвать короче, чем в договоре («30 июня», «июнь 2027», «в 2027 году»), но не полнее;
- период ставки не подменяется: «0,1% в день» при «0,1% в месяц» не проходит;
- число без известной единицы («5 экземпляров») должно быть в договоре таким же числом без единицы;
  единицу договора можно только опустить («штраф 500 000 за случай»);
- число из правовой нормы темы разрешено только с единицей из нормы и только там, где его не принять
  за условие договора: в сравнении, верном для чисел договора («6 месяцев дольше 3 месяцев»), рядом с
  числом договора и словами «вместо», «допустимо не более», а в вопросе контрагенту ещё и в просьбе
  («сократить до 3 месяцев»). Номера статей, частей, законов и даты из нормы не разрешают ничего.

Чего проверка не видит: числа словами без единицы («двух раз»), «за месяц» без слов об уведомлении,
к чему в договоре относится верное число.

Ответы на вопросы сверяет answer_check.py теми же числами этого модуля. Условия проверяет answer_text_safe: те же правила
и ещё строгое сравнение из app/analysis.py (_safe_model_text), где числа словами считаются, а «14 дней» при «14 рабочих
днях» не проходит. Запись чисел у обеих проверок одна (_written, one_writing).
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from itertools import combinations

from app.analysis import _GROUPED_AMOUNT, _NUMBER_WORDS, _numeric_fact_matches, _quote_claims_supported, _safe_model_text

_WORDS = {**_NUMBER_WORDS, "одну": 1, "одним": 1, "одному": 1, "двум": 2, "двумя": 2, "трем": 3, "тремя": 3,
          "четырем": 4, "четырьмя": 4, "пятью": 5, "шестью": 6, "семью": 7, "восемью": 8, "девятью": 9, "десятью": 10,
          "полтора": 1.5, "полутора": 1.5, "сто": 100}
_WORD = "(?:" + "|".join(sorted(_WORDS, key=len, reverse=True)) + ")"
_UNIT = r"(?:дн[а-я]*|день|месяц[а-я]*|лет|год[а-я]*|час(?!т)[а-я]*|недел[а-я]*)\b"  # «час», но не «часть»
_BASIS = r"(?:(?:рабоч|календарн|банковск)[а-я]*\s+)?"
# «3 полных месяца», «3 и более дней»: слова между числом и единицей на величину не влияют.
_FILLER = (r"(?:(?:(?:и|или)\s+(?:более|менее)|(?:полн|последн|последующ|первы|предыдущ|предшествующ|оплачиваем"
           r"|дополнительн)[а-я]*)\s+)*")
_SCALE = {"тыс": 1_000, "мил": 1_000_000, "млн": 1_000_000, "млр": 1_000_000_000}
_ADJECTIVES = {"дневн": "дней", "месячн": "месяцев", "недельн": "недель", "летн": "лет", "годичн": "лет", "часов": "часов"}
_ONE = r"(месяца?|года?|недел[юи]|день|дня)\b"

# Дата в одной записи: «2027-06-30», неизвестная часть знаками «?»: «????-06-30», «2027-06-??», «2027-??-??».
_MONTHS = ("январ", "феврал", "март", "апрел", "ма", "июн", "июл", "август", "сентябр", "октябр", "ноябр", "декабр")
_MONTH = (r"(?P<month>(?:январ|феврал|апрел|июн|июл|сентябр|октябр|ноябр|декабр)(?=(?:[ьяюе]|ем)\b)"
          r"|(?:март|август)(?=(?:а|е|у|ом)?\b)|ма(?=(?:[йяюе]|ем)\b))[а-я]*")
_YEAR = r"(?P<year>(?:19|20)\d\d)(?!\d)(?:\s*(?:г\b\.?|год[а-я]*))?"
_DAY = r"(?<![\d.,])[«\"“]?\s?(?P<day>0?[1-9]|[12]\d|3[01])\s?[»\"”]?(?:\s?-?\s?(?:го|ого|е|ое|й|ый))?"
_DATE_TOKEN = re.compile(r"(?:\d{4}|\?{4})-(?:\d\d|\?\?)-(?:\d\d|\?\?)")


def _date_token(match: re.Match) -> str:
    part = {"year": None, "month": None, "day": None, **match.groupdict()}
    month = part["month"] or "??"
    if not month[0].isdigit() and month != "??":
        month = str(_MONTHS.index(month) + 1)
    return f"{part['year'] or '????'}-{month.zfill(2)}-{(part['day'] or '??').zfill(2)}"


# «До десятого числа», «на первом этаже»: порядковое слово цифрой, только у числа месяца и этажа.
_ORDINALS = {word: n for n, word in enumerate((
    "перв", "втор", "трет", "четверт", "пят", "шест", "седьм", "восьм", "девят", "десят", "одиннадцат", "двенадцат", "тринадцат",
    "четырнадцат", "пятнадцат", "шестнадцат", "семнадцат", "восемнадцат", "девятнадцат", "двадцат"), 1)} | {"тридцат": 30}
_ORDINAL = r"(?:(?:двадцать|тридцать)\s+)?(?:" + "|".join(sorted(_ORDINALS, key=len, reverse=True)) + r")(?:ь?(?:его|ему|ем|е|им|и)|ого|ому|ом|ое|ый|ой|ым|ые|ых)"


def _ordinal(match: re.Match) -> str:
    *tens, word = match[0].split()
    stem = max((o for o in _ORDINALS if word.startswith(o)), key=len)
    return str(({"двадцать": 20, "тридцать": 30}[tens[0]] if tens else 0) + _ORDINALS[stem])


_WRITING = (
    (re.compile(rf"(?<!\w){_ORDINAL}(?=\s+(?:(?:и|или|до|по)\s+{_ORDINAL}\s+)?(?:числ|этаж))"), _ordinal),
    (re.compile(r"(?<=\d)\s*\((?:[а-я]+\s*){1,4}\)"), ""),                                   # «28 (двадцать восемь)»
    (re.compile(r"(?<![\d./-])(?P<day>0?[1-9]|[12]\d|3[01])(?P<dot>[./])(?P<month>0?[1-9]|1[0-2])(?P=dot)" + _YEAR), _date_token),
    (re.compile(r"(?<![\w-])(?P<year>(?:19|20)\d\d)-(?P<month>0[1-9]|1[0-2])-(?P<day>0[1-9]|[12]\d|3[01])(?!\d)"), _date_token),
    (re.compile(rf"{_DAY}\s?{_MONTH}(?:\s+{_YEAR})?"), _date_token),
    (re.compile(rf"(?<![а-я]){_MONTH}\s+{_YEAR}"), _date_token),
    (re.compile(r"(?<![\w.])(?P<year>(?:19|20)\d\d)\s*(?:г\b\.?|год[а-я]*)"), _date_token),   # год даты, а не срок
    (re.compile(rf"(?<!\w)(\d+|{_WORD})(?:-?(?:х|ти|и)[- ]?|-)?({'|'.join(_ADJECTIVES)})[а-я]*"),
     lambda m: f"{m[1]} {_ADJECTIVES[m[2]]}"),                                                # «3-месячный», «двухнедельный»
    (re.compile(r"(?<=\d)\s?-\s?(?:х|ти|и|го|ми|м|й|ой|ый|ая|я|ое|е)\b"), ""),                 # «3-х», «15-го»
    (re.compile(r"(?<!\w)(?:месячн|недельн|годичн)[а-я]*(?=\s+срок)"),
     lambda m: "1 " + {"м": "месяц", "н": "неделя", "г": "год"}[m[0][0]]),                    # «в месячный срок»
    (re.compile(r"\bполугода\b|\bполгода\b"), "6 месяцев"), (re.compile(r"\bполмесяца\b"), "0.5 месяца"),
    (re.compile(rf"(?<!\w){_WORD}(?:\s+{_WORD})?(?=\s*(?:\(\d+\)\s*)?{_FILLER}{_BASIS}(?:{_UNIT}|процент|тысяч|миллион|миллиард|%))"),
     lambda m: f"{sum(_WORDS[w] for w in m[0].split()):g}"),
    (re.compile(r"(?<=\d)\s*\(\d+\)"), ""),                                                   # «трёх (3) дней»
    (re.compile(rf"(?<=\d)\s+{_FILLER}(?={_BASIS}{_UNIT})"), " "),
    (re.compile(r"(?<=\d)\s*процент(?:а|ов|ы|ам|ами)?\b"), "%"),
    (re.compile(r"(\d{1,3}(?: \d{3})+|\d+)(?:[.,](\d+))?\s*(тыс|млн|миллион|млрд|миллиард)[а-я]*\.?"),
     lambda m: f"{float(m[1].replace(' ', '') + '.' + (m[2] or '0')) * _SCALE['млр' if m[3] == 'миллиард' else m[3][:3]]:.0f}"),
    (re.compile(rf"\b(через|в\s+течение)\s+(?=(?:месяца?|года?|недел[юи])\b)"), r"\1 1 "),
    (re.compile(rf"\b((?:предупре|уведом|извест|извещ)[а-я]*[^.;]{{0,60}}?\bза\s+)(?={_ONE})"), r"\g<1>1 "),
)
# Только у договора: «за месяц», «каждый день», «один раз в месяц» это 1 месяц, 1 день, и «1 раз» словом.
# «с 1 марта по 30 июня 2027 г.»: год второй даты относится и к первой.
_CONTRACT_ONLY = ((re.compile(r"\?{4}(-(\d\d)-\d\d\s*(?:по|до|и|[-–—])\s*)(\d{4})(?=-(\d\d)-\d\d)"),
                   lambda m: f"{m[3] if m[2] <= m[4] else '????'}{m[1]}{m[3]}"),
                  (re.compile(rf"\bза\s+(?={_ONE})"), "за 1 "), (re.compile(rf"\bкажд[а-я]+\s+(?={_ONE})"), "1 "),
                  (re.compile(rf"\b(?:один|1)\s+раз\s+в\s+(?={_ONE}|месяц|год)"), "1 раз в 1 "),
                  (re.compile(rf"(?<!\w){_WORD}(?=\s+раза?\b)"), lambda m: f"{_WORDS[m[0]]:g}"))


@dataclass(frozen=True)
class Fact:
    """Число текста: unit это day, week, month, year, hour, %, share, валюта, date или "" (единица неизвестна)."""

    value: float | str
    unit: str
    basis: str  # working | banking | calendar | "": вид дней
    start: int
    end: int

    @property
    def days(self) -> tuple[str, float] | None:
        """Величина для сравнения «больше, меньше»; рабочие дни с календарными не сравниваются."""
        if self.unit in ("%", "share"):
            return self.unit, float(self.value)
        scale = {"hour": 1 / 24, "day": 1, "week": 7, "month": 30.5, "year": 366}.get(self.unit)  # год = 12 месяцев
        return (self.basis if self.basis in ("working", "banking") else "", self.value * scale) if scale else None


def _written(text: str, contract: bool = False) -> str:
    """Текст, где одна величина всегда записана одинаково. Только для сверки, не для показа."""
    text = re.sub(r"[ \u00a0\u202f]+", " ", re.sub("[\u2010\u2011]", "-", text.lower().replace("ё", "е")))
    for pattern, new in _WRITING + (_CONTRACT_ONLY if contract else ()):
        text = pattern.sub(new, text)
    return text


def _facts(text: str) -> list[Fact]:
    """Числа записанного _written текста по порядку."""
    facts = []

    def share(match: re.Match) -> str:
        if int(match[2]):
            facts.append(Fact(int(match[1]) / int(match[2]), "share", "", *match.span()))
            return " " * len(match[0])
        return match[0]

    def day(match: re.Match) -> str:
        facts.append(Fact(match[0], "date", "", *match.span()))
        return " " * len(match[0])

    text = _DATE_TOKEN.sub(day, text)
    text = re.sub(r"(?<![\d/.])(\d+)\s?/\s?(\d+)(?![\d/])", share, text)
    for fact, start, end in _numeric_fact_matches(text):
        kind, value, *rest = fact
        if kind == "date":
            facts.append(Fact(value, "date", "", start, end))
            continue
        unit = {"percent": "%", "number": ""}.get(kind) if kind != "duration" and not rest else rest[0]
        basis = rest[1] if kind == "duration" and rest[1] != "unspecified" else ""
        facts.append(Fact(float(value), unit, basis, start, end))
    return sorted(facts, key=lambda f: f.start)


# «6 месяцев вместо 3», «от 3 до 6 месяцев»: единица у соседнего числа.
_AFTER_UNIT = re.compile(r"\s*,?\s*(?:вместо|против|чем|а\s+не)\s+(?:[а-я]+\s+){0,2}")
_BEFORE_UNIT = re.compile(r"\s*(?:до\s+|[-–—]\s*)")


_CLAUSE_BEFORE = re.compile(r"(?:пункт[а-я]*|\bпп?\.)\s*(?:[\d.]+(?:\s*,|\s+и)\s*)*$")  # тире после номера пункта это не диапазон


def _with_shared_units(facts: list[Fact], text: str) -> list[Fact]:
    result = list(facts)
    for i, fact in enumerate(facts):
        if fact.unit or _CLAUSE_BEFORE.search(text[:fact.start]):
            continue
        before, after = result[i - 1] if i else None, facts[i + 1] if i + 1 < len(facts) else None
        if before and before.unit not in ("", "date") and _AFTER_UNIT.fullmatch(text[before.end:fact.start]):
            result[i] = replace(fact, unit=before.unit, basis=before.basis)
        elif after and after.unit not in ("", "date") and _BEFORE_UNIT.fullmatch(text[fact.end:after.start]):
            result[i] = replace(fact, unit=after.unit, basis=after.basis)
    return result


def _read(text: str, contract: bool = False) -> tuple[str, list[Fact]]:
    text = _written(text, contract)
    return text, _with_shared_units(_facts(text), text)


# После числа нет своего слова-единицы: «штраф 500 000 за случай», «Цена, руб.: 1 000».
_NO_UNIT_AFTER = re.compile(r"\s*(?:$|[^\w\s]|(?:за|в|во|и|с|от|до|на|при|а|но|или|без|по|вместо|к|не|р)\b)")


def _same_basis(mine: str, other: str) -> bool:
    """Вид дней можно опустить; «календарных» и просто «дней» одно и то же."""
    return mine == other or not mine or (mine == "calendar" and not other)


def _same_date(mine: str, other: str) -> bool:
    """Дату договора можно назвать короче («в 2027 году» при «30.06.2027»), но не полнее и не иначе."""
    return all(a in ("?", b) for a, b in zip(mine, other))


_LONG = ("month", "year")  # их длина в днях разная
_MONEY_HEADER = re.compile(r"[а-я]\s*[,(]\s*(?:в\s+)?(?:руб|₽)")  # графа «Цена, руб.»


_CELL = re.compile(r"\s*\d[\d ]*(?:[.,]\d+)?\s*;?\s*")  # в строке одно число: ячейка таблицы


def _ruble_cell(text: str, at: int, *, bare: bool) -> bool:
    """В таблице сверяем графу. Вне таблицы bare разрешает число без единицы."""
    has_header = _MONEY_HEADER.search(text)
    if bare and not has_header:
        return True
    lines, i = text.split("\n"), text.count("\n", 0, at)
    kinds = "".join("n" if _CELL.fullmatch(line) else "t" for line in lines)
    end = kinds.find("t", i)
    if end < 0:
        end = len(kinds)
    row = re.search(r"tn{2,}$", kinds[:end])
    if i == end or not row:
        return bare
    rows = re.search(f"(?:{row[0]})+$", kinds[:end])
    if rows[0] == row[0] and not re.match(f"{row[0]}(?!n)", kinds[end:]):
        return bare
    width = len(row[0]) - 1
    headers = lines[max(0, rows.start() - width):rows.start()]
    if len(headers) == width and any(_MONEY_HEADER.search(h) for h in headers):
        return bool(_MONEY_HEADER.search(headers[i - end]))
    return bare or (i == end - 1 and not has_header)


def months_named(text: str) -> set[str]:
    """Месяцы, названные без числа: «за сентябрь». «5 сентября» и «5-го сентября» это день."""
    return {m["month"] for m in re.finditer(rf"(?<![а-я])(?<!\d )(?<!го ){_MONTH}", text.lower())}


def _in_contract(fact: Fact, text: str, contract: list[Fact], contract_text: str) -> bool:
    if fact.unit == "date":
        return any(_same_date(fact.value, c.value if c.unit == "date" else f"{c.value:g}-??-??")
                   for c in contract if c.unit in ("date", ""))
    same = [c for c in contract if c.value == fact.value]
    if any(c.unit == fact.unit and _same_basis(fact.basis, c.basis) for c in same):
        return True
    # «две недели» и «14 дней», «год» и «12 месяцев»; но не «61 день» и «2 месяца»: в месяце не ровно 30,5 дня.
    if fact.days and any(c.days == fact.days and (c.unit in _LONG) == (fact.unit in _LONG) for c in contract):
        return True
    if not fact.unit:
        return bool(same) and bool(_NO_UNIT_AFTER.match(text, fact.end) or _CLAUSE_BEFORE.search(text[:fact.start]))
    # Сумма из таблицы или графы, где валюта стоит в заголовке.
    return (fact.unit == "RUB" and (fact.value >= 100 or bool(_MONEY_HEADER.search(contract_text)))
            and any(not c.unit and _ruble_cell(contract_text, c.start, bare=bool(_NO_UNIT_AFTER.match(contract_text, c.end))) for c in same))


def norm_facts(basis: str) -> list[Fact]:
    """Величины нормы с единицами. Ссылки стоят в скобках («(ч. 5 ст. 70 ТК РФ)») и отбрасываются целиком,
    число без единицы не берётся."""
    _, facts = _read(re.sub(r"\([^()]*\b(?:ст|п|ч)\.\s*\d[^()]*\)", "", basis))
    return [f for f in facts if f.unit not in ("", "date")]


# «Реже» значит промежуток длиннее: «раз в месяц реже, чем каждые полмесяца».
_MORE = r"превы[шс][а-я]*|дольше|длиннее|больше|более|свыше|выше|реже|позже|позднее"
_LESS = r"меньше|менее|короче|ниже|чаще|раньше"
# Что может стоять между словом сравнения и числом нормы: «превышает допустимый для рядовой должности (3 месяца)».
_GAP = (r"(?:,?\s+(?:чем|кажд|в|и|для|допустим|разреш|максимальн|минимальн|предел|предельн|лимит|норм|положен|требуем|обычн"
        r"|стандартн|разумн|установленн|гарантированн|законн|срок|период|продолжительност|размер|рядов|должност"
        r"|испытательн|испытани|основн|ежегодн|отпуск)[а-я]*){0,7}[\s(]*$")
_COMPARED = re.compile(rf"(?<![а-я])(?:(?P<more>{_MORE})|(?P<less>{_LESS})){_GAP}")
_NOT_BEFORE = re.compile(r"(?<![а-я])(?:не|ни|нельзя)\s+(?:(?:мо[жг]|долж|буд)[а-я]*\s+)?$")
# Слова, которые называют число нормой, а не условием договора.
_NORM_NAMED = re.compile(r"(?<![а-я])(?:вместо|против|(?:допустим|разрешенн|положен|максимум|минимум|норм|лимит|требуем)[а-я]*"
                         rf"(?:\s+(?:не\s+)?(?:{_MORE}|{_LESS}))?|не\s+(?:может|долж[а-я]+)\s+(?:быть\s+)?(?:{_MORE}|{_LESS})){_GAP}")
_CONTRACT_WORD = re.compile(r"договор|соглашени|контракт|услови|пункт")
_REQUEST = re.compile(r"(?<![а-я])(?:прос(?:им|ьба)|прошу|можно\s+ли|можем\s+ли|готовы\s+ли|возможно\s+ли|подтвердите|предлага[а-я]+"
                      r"|давайте|нельзя\s+ли)(?![а-я])")
_REQUESTED = re.compile(rf"(?<![а-я])(?:до|на|(?:не\s+)?(?:буд[а-я]+\s+)?(?:{_MORE}|{_LESS})|установить|предусмотреть|закрепить"
                        rf"|предоставить|указать){_GAP}")


def _norm_allowed(fact: Fact, text: str, stated: list[Fact], contract: list[Fact], request: bool) -> bool:
    """Число нормы в тексте нельзя принять за условие договора (см. начало файла).

    stated: числа договора, названные в этой же фразе; contract: числа пунктов по теме."""
    before, size = text[:fact.start], fact.days
    if size is None:
        return False
    if request and _REQUEST.search(before) and _REQUESTED.search(before):
        return True

    def comparable(facts: list[Fact]) -> list[Fact]:
        return [f for f in facts if f.days and f.days[0] == size[0] and f.days[1] != size[1]]
    near = comparable(stated)
    compared = _COMPARED.search(before)
    if compared and not _NOT_BEFORE.search(before[:compared.start()]):
        named = [f for f in near if f.end <= compared.start()][-1:] or near[:1]
        # В самой фразе числа договора нет: сравнение должно быть верно для всех чисел пункта.
        values = named or [f for f in contract if f.days and f.days[0] == size[0]]
        return bool(values) and all((f.days[1] > size[1]) if compared["more"] else (f.days[1] < size[1]) for f in values)
    marker = _NORM_NAMED.search(before)
    if not marker or not near:
        return False
    previous = max((f.end for f in near if f.end <= marker.start()), default=0)
    return not _CONTRACT_WORD.search(before[previous:])


# Период ставки или платы: «0,1% за каждый день», «500 рублей в месяц», «10% годовых»; «30% в день подписания» это срок.
_PERIOD = re.compile(r"\b(?:(?:за|в)\s+(?:1\s+)?(?P<kind>(?:[а-я]+(?:ый|ий|ой|ую|юю|ое|ее)\s+){0,3})(?P<unit>день|сутки|неделю|месяц|квартал|год)\b"
                     r"(?!,?\s+(?:указанн|установленн|определенн|следующ|когда|подпис|заключ|оплат|выплат|поступл|получ|сдач|передач|приемк|поставк|отгруз|начал|оконч|увольн|прекращ|расторж))"
                     r"|(?P<adverb>ежедневн|еженедельн|ежемесячн|ежеквартальн|ежегодн|годовых))")
_PERIOD_UNIT = {"сутки": "день", "ежедневн": "день", "еженедельн": "неделю", "ежемесячн": "месяц", "ежеквартальн": "квартал",
                "ежегодн": "год", "годовых": "год"}
_RATE_START = re.compile(r"(?P<size>" + _GROUPED_AMOUNT + r"|\d+(?:[.,]\d+)?)\s*(?P<of>%|руб)")
_RATE_TAIL = re.compile(r"[а-я]*\.?[^.;%\n]{0,160}")


def _rate_periods(text: str) -> dict[tuple[float, str], set[tuple[str, str]]]:
    """Процент или сумма → периоды, названные после них в той же фразе: (0.1, "%") → {("день", "рабоч")}."""
    found: dict[tuple[float, str], set[tuple[str, str]]] = {}
    text = _written(text)
    rates = list(_RATE_START.finditer(text))
    for i, rate in enumerate(rates):
        end = rates[i + 1].start() if i + 1 < len(rates) else len(text)
        tail = _RATE_TAIL.match(text, rate.end(), end)[0]
        for m in _PERIOD.finditer(tail.split(", а ", 1)[0]):
            unit = m["unit"] or m["adverb"]
            basis = re.search("рабоч|банковск", m["kind"] or "")
            size = float("".join(rate["size"].split()).replace(",", "."))
            found.setdefault((size, rate["of"]), set()).add((_PERIOD_UNIT.get(unit, unit), basis[0] if basis else ""))
    return found


def rate_periods_supported(text: str, contract: str) -> bool:
    """«0,1% в день» не подтверждается пунктом «0,1% в месяц» или «за каждый рабочий день». Период, которого
    у этой величины в договоре нет вовсе, здесь не судим."""
    known = _rate_periods(contract)
    return all(rate not in known or periods <= known[rate] for rate, periods in _rate_periods(text).items())


def numbers_supported(text: str, contract: str, norm: str = "", about: re.Pattern | None = None,
                      request: bool = False) -> bool:
    """Каждое число фразы есть в договоре с той же единицей или это число нормы, названное нормой.

    contract: процитированные пункты; norm: правовая опора темы; about: слова темы, по ним
    выбираются предложения договора для сравнения с нормой; request: фраза из вопроса контрагенту."""
    written, facts = _read(text)
    if not facts:
        return True
    if not request and not rate_periods_supported(text, contract):  # в вопросе контрагенту можно просить другой период
        return False
    contract_text, known = _read(contract, contract=True)
    stated, other = [], []
    for fact in facts:
        (stated if _in_contract(fact, written, known, contract_text) else other).append(fact)
    if not other:
        return True
    allowed = norm_facts(norm) if norm else []
    if not all(any((n.value, n.unit) == (f.value, f.unit) and _same_basis(f.basis, n.basis) for n in allowed) for f in other):
        return False
    on_topic = [p for p in re.split(r"[;\n]|(?<=[а-я)%]\.)\s", contract) if about and about.search(p)]
    return all(_norm_allowed(f, written, stated, _read("\n".join(on_topic), contract=True)[1] or known, request) for f in other)


# --- Условие: строгая проверка (fields.check_condition) ---

_CLOCK = re.compile(r"(?<![\d.:,])([01]?\d|2[0-3]):([0-5]\d)(?![\d:])")
_TIME_UNIT = r"(?=(?:дн|день|недел|месяц|год|лет|час(?!т)|минут))"
_IMPLICIT_ONE = re.compile(r"\b(за|через|в\s+течение)\s+(?=(?:месяца?|года?|недел[юи]|день|дня|часа?)\b)")
_ONE_UNIT = re.compile(r"(?<![\w-])(?:один|одна|одно|одну|одного|одной)\s+" + _TIME_UNIT)  # но «одна из сторон»
_SMALL = {word: n for word, n in _NUMBER_WORDS.items() if 2 <= n <= 10}
_SMALL_WORD = re.compile(r"(?<![\w-])(" + "|".join(_SMALL) + r")(?=\s+[а-я])")
_TENS_BEFORE = re.compile(r"(?:дцат\w*|сорок\w*|десят\w*|девяност\w*)\s*$")  # «двадцать восемь»: не трогаем
# Модель сама считает места договора: «указаны два разных срока», «два условия по авансу».
_OWN_COUNT = re.compile(r"(?<![\w.,-])(?P<count>" + "|".join(_SMALL) + r"|[2-9])\s+(?=(?P<kind>(?:[а-я]+(?:ых|их|ые|ие)\s+){0,2}"
                        r"(?P<noun>услови|срок|дат|размер|сумм|пункт|положени|значени|вариант|ставк|цен|мест)[а-я]*))")


def one_writing(text: str, contract: bool = False) -> str:
    """Числа одной записью для строгого сравнения, не для показа. Дата заменена словом: её целиком сверяет numbers_supported."""
    text = _DATE_TOKEN.sub("дата", _written(text, contract))
    text = _CLOCK.sub(lambda m: f"{int(m[1])} час {m[2]} мин", text)
    text = re.sub(r"(?<=\d)-(?=(?:час|минут|дн|ден|недел|месяц|лет|год|календарн|рабоч))", " ", text)
    text = re.sub(r"(?<=\d )календарн[а-я]*\s+(?=дн|день)", "", text)  # «14 календарных дней» и «14 дней» одно и то же
    text = _SMALL_WORD.sub(lambda m: m[0] if _TENS_BEFORE.search(text[:m.start()]) else str(_SMALL[m[1]]), text)
    return _IMPLICIT_ONE.sub(r"\1 1 ", _ONE_UNIT.sub("1 ", text))


def without_own_count(text: str, support: str) -> str:
    """Убрать счёт самой модели («указаны два разных срока»). Если пункт сам считает то же («в два срока»), это число.

    Насчитать можно не больше, чем процитировано мест (support: каждое с новой строки): «три срока» по двум пунктам не пройдут."""
    plain = support.lower().replace("ё", "е")
    places = sum(bool(line.strip()) for line in plain.split("\n"))

    def drop(match: re.Match) -> str:
        counted = rf"(?<![\w.,-])(?:{_WORD}|\d+)\s+(?:\([а-я ]+\)\s*)?(?:[а-я]+(?:ых|их|ые|ие)\s+){{0,2}}{match['noun']}"
        count = _SMALL.get(match["count"].lower()) or int(match["count"])
        return match[0] if count > places or re.search(counted, plain) else ""
    if not re.search(r"указа[нл]|назван|разн|вариант|противореч|в\s+договор\w*\s+(?:есть\s+)?(?:дв[ае]|три|[23])\b", text, re.I):
        return text
    return re.sub(_OWN_COUNT.pattern, drop, text.replace("ё", "е"), flags=re.I)


# Ставка: «0,1% от цены за каждый день». «За каждый рабочий день» сюда не попадает: это другая ставка.
_RATE = re.compile(r"(?P<rate>\d+(?:[.,]\d+)?)\s*(?:%|процент[а-я]*)[^.;%]{0,120}?(?P<per>\s(?:за|в)\s+(?:кажд[а-я]+\s+)?"
                   r"(?:календарн[а-я]+\s+)?(?P<unit>день|неделю|месяц|год))\b", re.I)


def without_rate_unit(text: str, support: str) -> str:
    """Убрать «за день» из «0,1% за день», если у этого же процента в опоре «за каждый день»: одна и та же ставка.

    Сроком в один день это не считается ни в тексте, ни в опоре: «в течение 1 дня» такой пункт не подтвердит."""
    def rate(match: re.Match) -> tuple[float, str]:
        return float(match["rate"].replace(",", ".")), match["unit"].lower()
    known = {rate(m) for m in _RATE.finditer(_written(support))}
    return _RATE.sub(lambda m: m[0][:-len(m["per"])] if rate(m) in known else m[0], text)


def answer_text_safe(text: str, support: str) -> bool:
    """Числа, номера пунктов и цитаты текста есть в процитированных пунктах, ссылок и инструкций нет.

    Цитаты сверяются с исходным текстом дословно, до приведения чисел к одной записи.
    Правовые слова (legal_words.py) и оговорки сумм проверяются отдельно."""
    if not _quote_claims_supported(text, support):
        return False
    text = without_rate_unit(without_own_count(text, support), support)
    return (_safe_model_text(re.sub("[«»“”\"]", " ", one_writing(text)), one_writing(support), has_law=True)
            and numbers_supported(text, support))


def numbers_disagree(texts: Iterable[str]) -> bool:
    """В двух пунктах величины одного вида (дата, срок, процент, сумма) разные и ни одной общей: 24 и 12 месяцев."""
    kinds = []
    for text in texts:
        found: dict[str, set] = {}
        for fact in _read(text, contract=True)[1]:
            if fact.unit:
                term = fact.days if fact.unit not in ("%", "share") else None
                found.setdefault("term" if term else fact.unit, set()).add(term if term else fact.value)
        kinds.append(found)

    def same(kind: str, a, b) -> bool:
        return _same_date(a, b) or _same_date(b, a) if kind == "date" else a == b
    return any(not any(same(kind, a, b) for a in one[kind] for b in other[kind])
               for one, other in combinations(kinds, 2) for kind in one.keys() & other.keys())


def full_dates(text: str) -> list[str]:
    """Полные даты текста по порядку: «30 апреля 2027 года» и «30.04.2027» дают «2027-04-30»."""
    return [token for token in _DATE_TOKEN.findall(_written(text)) if "?" not in token]


def names_date(text: str, date: str) -> bool:
    """Названа ли дата в тексте, хотя бы без года."""
    return any(token[5:] == date[5:] and token[:4] in ("????", date[:4]) for token in _DATE_TOKEN.findall(_written(text)))
