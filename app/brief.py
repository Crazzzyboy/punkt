"""A small, deterministic view of existing findings, never a second legal analysis.

Only confirmed, source-backed structured values become large numeric headlines.
Uncertain extraction stays visibly uncertain. Full source excerpts remain available
so that compaction cannot silently replace a contract clause with an assertion.
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from .analysis import _AMOUNT, _MONEY, _money_amount as _amount, is_hire
from .source_coverage import source_reading_state, review_warnings, ocr_text_reviewed


FIELD_STATUS = {
    "found": "Найдено", "missing": "Не найдено в тексте",
    "unclear": "Нужно уточнить", "needs_attachment": "Нужно приложение",
    "not_applicable": "Не применимо", "unreadable": "Не удалось прочитать",
    "conflict": "Есть противоречие", "unsupported": "Не проверяется",
}
# Подписи решений те же, что на кнопках простого интерфейса (punkt_v2/static/simple.js, DECISIONS).
FINDING_STATUS = {
    "open": "Ещё не решил", "discuss": "Спрошу контрагента",
    "accepted": "Меня устраивает", "resolved": "Меня устраивает",  # resolved: прежняя кнопка «Не важно»
}
PROFILES = {
    "employment": "Трудовой договор", "services": "Услуги",
    "supply": "Поставка / купля-продажа", "lease": "Аренда или наём", "works": "Подряд",
    "other": "Другой договор", "auto": "Тип определяется",
}
PARTIES = {
    "neutral": "Обе стороны", "employee": "Работник", "employer": "Работодатель",
    "client": "Заказчик", "provider": "Исполнитель", "buyer": "Покупатель",
    "seller": "Поставщик", "tenant": "Арендатор", "landlord": "Арендодатель",
}


def party_names(profile: str, spans: list[dict]) -> dict[str, str]:
    """Как стороны называются в этом договоре, если не так, как в PARTIES: у найма жилья и подряда."""
    if profile == "works":
        return {"provider": "Подрядчик"}
    if profile == "lease" and is_hire(spans):
        return {"tenant": "Наниматель", "landlord": "Наймодатель"}
    return {}


_ORDER = {
    "employment": ("salary", "bonus", "start_date", "probation", "work_schedule", "obligations",
                   "payments", "term", "job_title", "workplace", "parties", "subject", "termination", "local_acts"),
    # Аренда, поставка, подряд: в простом интерфейсе видны первые шесть.
    "lease": ("price", "payments", "deposit", "term", "rent_change", "repairs", "termination", "jurisdiction", "subject", "parties"),
    "supply": ("price", "payments", "deadline", "acceptance", "warranty", "liability", "termination", "jurisdiction", "subject", "parties"),
    "works": ("price", "payments", "deadline", "warranty", "materials", "acceptance", "liability", "termination", "subject", "parties"),
    "default": ("price", "payments", "start_date", "term", "obligations", "termination", "subject", "parties"),
}
_LABELS = {"bonus": "Премия", "start_date": "Начало", "work_schedule": "Рабочее время",
           "probation": "Испытательный срок", "payments": "Оплата", "term": "Срок"}
_DATE = re.compile(r"\b(0?[1-9]|[12]\d|3[01])[./](0?[1-9]|1[0-2])[./](20\d{2})\b")
_COMPONENTS = re.compile(r"\b(?:преми\w*|бонус\w*|оклад\w*|неустойк\w*|штраф\w*|депозит\w*|залог\w*|аванс\w*)\b", re.I)
_KEY_COMPONENT = {"salary": re.compile(r"оклад\w*|тарифн\w*\s+ставк\w*|фиксированн\w*\s+.*?(?:оплат\w*|вознагражден\w*)", re.I),
                  "bonus": re.compile(r"преми\w*|бонус\w*|стимулирующ\w*\s+выплат\w*", re.I),
                  "price": re.compile(r"цен[ауы]|стоимость|арендн\w*\s+плат\w*|\bплат[аыу]\s+за\s+", re.I)}
_COMPACT_KEYS = {*_KEY_COMPONENT, "start_date", "term", "probation", "work_schedule", "payments"}


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return "; ".join(f"{key}: {_text(item)}" for key, item in value.items() if not str(key).startswith("_"))
    if isinstance(value, list):
        return "; ".join(_text(item) for item in value)
    return str(value)


# Номер пункта: «3.1 Срок», «3.1. », «3. », «3) ». Само условие, а не номер: «30 дней», «1.5 года», «31.12.2027 включительно».
_CLAUSE_NUMBER = re.compile(r"(?m)^\s*(?!\d{1,2}\.\d{1,2}\.(?:\d{4}\b|\d{2}\s*г))\d+(?:(?:\.\d+)*[.)]\s+|(?:\.\d+)+\s+(?=[^\W\d_a-zа-яё]|[«\"(_]))")


def _clean(text: str) -> str:
    return " ".join(_CLAUSE_NUMBER.sub("", text).split())


def _clip(text: str, limit: int = 160) -> str:
    text = _clean(text)
    return text if len(text) <= limit else text[:limit - 1].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"


def _format_money(amount: Decimal) -> str:
    raw = format(amount, "f")
    whole, _, fraction = raw.partition(".")
    fraction = fraction.rstrip("0")
    grouped = f"{int(whole):,}".replace(",", " ")
    return grouped + ("," + fraction if fraction else "") + " ₽"


def _money_context(text: str, key: str, wanted: Decimal) -> tuple[str, re.Match] | None:
    """Keep qualifiers inside the matching monetary component, not its neighbour."""
    pattern = _KEY_COMPONENT[key]
    for line in text.splitlines():
        for component in pattern.finditer(line):
            following = _COMPONENTS.search(line, component.end())
            end = following.start() if following else len(line)
            # Include the start of this sentence for "Ежемесячный оклад".
            before = line[:component.start()]
            start = max(before.rfind(". ") + 2 if ". " in before else 0, before.rfind(";") + 1)
            if _COMPONENTS.search(before):
                # An earlier component may have a different payment period.
                # Carry only an adjective attached directly to this component.
                modifier = re.search(r"(?:ежемесячн\w*|ежегодн\w*|почасов\w*)\s+$", before, re.I)
                start = modifier.start() if modifier else component.start()
            fragment = line[start:end]
            for amount in _MONEY.finditer(fragment):
                if _amount(amount) == wanted:
                    return fragment, amount
    return None


def _known_money_text(text: str) -> bool:
    """Recognise complete monetary clauses, never just a numeric substring."""
    # The general amount parser also accepts parenthetical annotations. They
    # may contain conditions, so only plain numeric tokens may be replaced.
    plain_amount = _AMOUNT + r"\s*(?:рублей|рубля|рубль|руб\.?|₽)\.?"
    if any(not re.fullmatch(plain_amount, match[0], re.I) for match in _MONEY.finditer(text)):
        return False
    text = _MONEY.sub("AMOUNT", " ".join(text.split()))
    bound = r"(?:(?:до|от|не более|не менее)\s+)?"
    period = r"(?:\s+(?:в|за(?:\s+один)?)\s+(?:месяц|год|час))?"
    tax = r"(?:\s+(?:(?:до|после)\s+удержания\s+(?:НДФЛ|налога)|без\s+вычета\s+НДФЛ|на\s+руки))?"
    salary = (r"(?:(?:Ежемесячный|Ежегодный|Почасовой)\s+)?оклад(?:\s+работника)?\s+"
              r"(?:составляет|установлен\s+в\s+размере)\s+" + bound + "AMOUNT" + period + tax)
    bonus = (r"(?:Работнику\s+)?(?:может\s+выплачиваться\s+)?премия(?:\s+(?:составляет|в\s+размере))?\s+"
             + bound + "AMOUNT" + period + r"(?:\s+при\s+достижении\s+KPI)?"
             r"(?:\s+по\s+усмотрению\s+работодателя)?(?:\.\s+Выплата\s+премии\s+(?:не\s+)?гарантируется)?")
    price = (r"(?:Цена\s+договора|Стоимость\s+договора|Арендная\s+плата)\s+составляет\s+"
             + bound + "AMOUNT" + period
             + r"(?:\.?\s+(?:НДС\s+не\s+облагается|Без\s+НДС|(?:Включая|В\s+том\s+числе|С\s+уч[её]том)\s+НДС))?")
    return bool(re.fullmatch(r"(?:" + salary + r"(?:,\s+" + bonus + r")?|" + bonus + "|" + price + r")\.?", text, re.I))


def _money_headline(key: str, text: str, normalised: dict) -> tuple[str, str] | None:
    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) > 1:
        values = [_money_headline(key, line, normalised) for line in lines]
        if any(value is None for value in values):
            return None
        unique = list(dict.fromkeys(values))
        if len(unique) == 1:
            return unique[0]
        # Keep different periods/qualifiers visible even when the numeric amount
        # is equal and the upstream normaliser therefore did not flag a conflict.
        details = list(dict.fromkeys(value[1] for value in unique if value[1]))
        details.append("Условия различаются: проверьте источники")
        return " · ".join(dict.fromkeys(value[0] for value in unique)), " · ".join(details)
    if not _known_money_text(text):
        return None
    if normalised.get("currency") != "RUB" or isinstance(normalised.get("amount"), bool):
        return None
    try:
        amount = Decimal(str(normalised["amount"]))
    except (KeyError, InvalidOperation, ValueError):
        return None
    if not amount.is_finite() or amount < 0:
        return None
    context = _money_context(text, key, amount)
    if not context:
        return None
    fragment, match = context
    prefix = fragment[:match.start()]
    if re.search(r"[-−]\s*$", prefix):
        return None
    bound = re.search(r"\b(до|от|не\s+более|не\s+менее)\s*$", prefix, re.I)
    headline = (bound[1].lower() + " " if bound else "") + _format_money(amount)
    lower = fragment.lower()
    periods = [bool(re.search(pattern, lower)) for pattern in (
        r"ежемесяч\w*|в\s+месяц\b|за\s+(?:один\s+)?месяц\b",
        r"ежегод\w*|в\s+год\b|за\s+(?:один\s+)?год\b",
        r"почасов\w*|в\s+час\b|за\s+(?:один\s+)?час\b")]
    if sum(periods) > 1:
        return None
    if periods[0]:
        headline += " / мес."
    elif periods[1]:
        headline += " / год"
    elif periods[2]:
        headline += " / час"
    details = []
    if re.search(r"до\s+удержания\s+(?:налога|ндфл)|без\s+вычета\s+ндфл", lower):
        details.append("До удержания НДФЛ" if "ндфл" in lower else "До удержания налога")
    elif re.search(r"после\s+удержания\s+(?:налога|ндфл)|на\s+руки", lower):
        details.append("После удержания налога")
    if re.search(r"ндс\s+не\s+облагается|без\s+ндс", lower):
        details.append("Без НДС")
    elif re.search(r"(?:включая|в\s+том\s+числе|с\s+уч[её]том)\s+ндс", lower):
        details.append("С учётом НДС")
    if key == "bonus":
        # The upper bound alone is not a factual assertion that no bonus is due.
        if re.search(r"не\s+гарантиру\w*|не\s+гарантирован\w*|негарантирован\w*", text, re.I):
            details.append("Выплата не гарантируется")
        elif normalised.get("conditional") or re.search(r"может\s+выплачиваться|при\s+достижении|по\s+усмотрению", fragment, re.I):
            details.append("Выплата зависит от условий")
        if re.search(r"Выплата\s+премии\s+гарантируется", text, re.I):
            details.append("Выплата гарантируется")
        if re.search(r"при\s+достижении\s+KPI", fragment, re.I):
            details.append("При достижении KPI")
        if re.search(r"по\s+усмотрению\s+работодателя", text, re.I):
            details.append("По усмотрению работодателя")
    return headline, " · ".join(details)


def _date_headline(key: str, text: str) -> tuple[str, str] | None:
    text = " ".join(text.split())
    event = (r"(?:Дата\s+начала\s+(?:работы|оказания\s+услуг|действия)|Начало\s+работы|Договор\s+вступает\s+в\s+силу)\s*:?\s*"
             if key == "start_date" else r"(?:Договор\s+)?действует\s+до\s+")
    bound = r"(?P<bound>не\s+позднее\s+|не\s+ранее\s+|до\s+|с\s+)?" if key == "start_date" else ""
    shape = re.fullmatch(event + bound
                         + _DATE.pattern + r"\.?(?P<term>\s+Договор\s+заключ[её]н\s+на\s+неопредел[её]нный\s+срок\.?)?", text, re.I)
    if not shape:
        return None
    match = _DATE.search(text)
    try:
        value = date(int(match[3]), int(match[2]), int(match[1])).strftime("%d.%m.%Y")
    except ValueError:
        return None
    prefix = (shape["bound"] or "").lower() if key == "start_date" else "до "
    return prefix + value, "На неопределённый срок" if shape["term"] else ""


def _employment_headline(key: str, text: str) -> tuple[str, str] | None:
    # Only complete, unqualified clauses may lose words. Unknown wording keeps
    # the whole excerpt, including conditions after the numeric value.
    text = " ".join(text.split())
    if key == "probation":
        match = re.fullmatch(r"(?:Испытательный\s+срок\s+(?:составляет\s+)?)?"
                             r"(\d+\s+месяц(?:а|ев)?)\.?", text, re.I)
        return (match[1], "По тексту договора") if match else None
    match = re.fullmatch(r"(?:Режим\s+работы:\s*)?(?:(пятидневная\s+рабочая\s+неделя),\s*)?"
                         r"(\d+(?:[,.]\d+)?)\s+час(?:а|ов)?\s+в\s+неделю"
                         r"(?:;\s*выходные\s*[—–:-]\s*(суббота\s+и\s+воскресенье))?\.?", text, re.I)
    if not match:
        return None
    details = []
    if match[1]:
        details.append("Пятидневная неделя")
    if match[3]:
        details.append("Выходные: " + match[3].lower())
    return match[2] + " ч / неделю", " · ".join(details) or "По тексту договора"


def other_sums_note(field: dict, sources: dict[str, dict]) -> str:
    """«В п. 9.2 указана другая сумма»: признак other_sums поля (punkt_v2/fields.py). Пусто, если признака нет."""
    places = [sources[sid] for sid in field.get("other_sums") or [] if sid in sources]
    if not places:
        return ""
    clauses = list(dict.fromkeys(str(s["clause"]) for s in places if s.get("clause")))
    if not clauses:
        return "В другом месте договора указана другая сумма"
    return f"В п. {' и '.join(filter(None, (', '.join(clauses[:-1]), clauses[-1])))} указана другая сумма"


def _compact_field(field: dict, sources: dict[str, dict]) -> dict:
    key, status = str(field.get("key", "")), str(field.get("status", "unclear"))
    if status == "found" and field.get("fill") == "unclear":
        status = "unclear"  # правила пункт нашли, но проверка отклонила ответ модели: на странице и в отчёте это видно
    raw = _text(field.get("value"))
    ids = list(dict.fromkeys(identifier for identifier in field.get("source_ids", []) if identifier in sources))
    result = {"key": key, "label": _LABELS.get(key, field.get("label", key)),
              "value": raw if key in _COMPACT_KEYS else _clip(raw), "detail": "", "status": status,
              "source_ids": ids, "excerpt": raw}
    if status in {"missing", "unreadable", "unsupported", "not_applicable"}:
        result.update(value=FIELD_STATUS[status], detail="" if status == "missing" else _clip(raw))
        return result
    if not ids:
        result.update(status="unclear", detail="Источник не подтверждён")
        return result
    if any(sources[sid].get("quality") == "needs_review" and not ocr_text_reviewed(sources[sid]) for sid in ids):
        result.update(status="unclear", value="Проверьте распознавание", detail=_clip(raw, 100))
        return result
    if status in {"unclear", "conflict"}:
        if key in {"probation", "work_schedule"}:
            result["detail"] = FIELD_STATUS[status]
            return result
        # Keep all amounts visible when their values disagree; never choose one.
        amounts = list(dict.fromkeys(_format_money(_amount(m)) for m in _MONEY.finditer(raw)))
        plain_conflict = all(_known_money_text(line) and re.fullmatch(r"Оклад\s+составляет\s+" + _MONEY.pattern + r"\s+в\s+месяц\.?", line, re.I)
                             for line in raw.splitlines())
        compact_conflict = plain_conflict and 1 < len(amounts) <= 4
        result.update(value=" / ".join(amounts) if compact_conflict else raw,
                      detail="Разные суммы в источниках" if compact_conflict else FIELD_STATUS.get(status, "Нужно уточнить"))
        return result
    compact = None
    if key in _KEY_COMPONENT:
        compact = _money_headline(key, raw, field.get("normalised") or {})
    elif key in {"start_date", "term"}:
        compact = _date_headline(key, raw)
    elif key in {"probation", "work_schedule"}:
        compact = _employment_headline(key, raw)
    elif key == "payments":
        match = re.fullmatch(r"(?:Заработная\s+плата\s+выплачивается\s+)?"
                             r"(\d{1,2}-го\s+и\s+\d{1,2}-го\s+числа)\s+каждого\s+месяца\.?", " ".join(raw.split()), re.I)
        if match:
            compact = (match[1], "Каждого месяца")
    if compact:
        result.update(value=compact[0], detail=compact[1])
    elif len(_clean(raw)) > len(result["value"]):
        result["detail"] = "Короткая выдержка · полное условие в источнике"
    if status == "needs_attachment":
        result["detail"] = " · ".join(item for item in (result["detail"], "Нужно приложение") if item)
    if note := other_sums_note(field, sources):
        result.update(status="unclear", detail=" · ".join(item for item in (note, result["detail"]) if item))
    return result


def visible_findings(findings: list[dict]) -> list[dict]:
    """Без замечаний правил, которые повторила модель (superseded_by, punkt_v2/risks.py). Если человек успел решить
    или написать заметку по такому замечанию, оно остаётся: на странице (simple.js), в «Моём итоге» и в отчёте."""
    shown = {f.get("id") for f in findings if f.get("id")}
    return [f for f in findings if f.get("superseded_by") not in shown
            or f.get("note") or f.get("status", "open") != "open"]


def build_brief(document: dict) -> dict:
    """Return an explicit public projection; exclude chats, history and file paths."""
    sources = {s["id"]: s for s in document.get("spans", []) if isinstance(s, dict) and isinstance(s.get("id"), str)}
    profile = str(document.get("profile", "other"))
    order = _ORDER.get(profile, _ORDER["default"])
    party, names = document.get("party", "neutral"), party_names(profile, list(sources.values()))
    fields = [_compact_field(f, sources) for f in document.get("fields", []) if f.get("status") != "not_applicable"]
    fields.sort(key=lambda f: order.index(f["key"]) if f["key"] in order else len(order))
    findings = []
    for finding in visible_findings(document.get("findings", [])):
        status = finding.get("status", "open")
        if status not in FINDING_STATUS:
            status = "open"
        findings.append({"id": finding.get("id", ""), "title": _text(finding.get("title")),
                         "severity": finding.get("severity", "medium"), "status": status,
                         "status_label": FINDING_STATUS[status], "explanation": _text(finding.get("explanation")),
                         "action": _text(finding.get("question") or finding.get("action")), "note": _text(finding.get("note")),
                         "source_ids": list(dict.fromkeys(s for s in finding.get("source_ids", []) if s in sources))})
    counts = {status: sum(f["status"] == status for f in findings) for status in FINDING_STATUS}
    counts.update(total=len(findings), reviewed=len(findings) - counts["open"], outstanding=counts["open"] + counts["discuss"])
    analysis = document.get("analysis") or {}
    limits = list(dict.fromkeys(_text(w) for w in review_warnings(document) if _text(w)))
    if not limits:
        limits.append("Автоматические замечания требуют проверки с учётом обстоятельств и применимой редакции норм.")
    available_reports = {
        "sol": any(isinstance(document.get(key), dict) and bool(document[key])
                   for key in ("_sol_report", "sol_report")),
        "tk": bool(document.get("clause_audit")) or any(
            isinstance(document.get(key), dict) and any(isinstance(report, dict) and bool(report)
                                                       for report in document[key].values())
            for key in ("_clause_audit_variants", "clause_audit_variants")),
    }
    return {"title": _text(document.get("title", "Договор")), "profile": profile,
            "profile_label": PROFILES.get(profile, profile), "party": party,
            "party_label": names.get(party) or PARTIES.get(party, "Обе стороны"), "party_names": names,
            "version": document.get("version", 1), "updated_at": document.get("updated_at", ""),
            "mode": analysis.get("mode", "не выполнен"), "synthetic": bool(document.get("synthetic")),
            "highlights": fields[:6], "other_fields": fields[6:], "findings": findings,
            "decisions": [dict(f) for f in findings if f["status"] != "open"],
            "notes": _text(document.get("notes")), "questions": [_text(q) for q in document.get("questions", [])],
            "limits": limits, "counts": counts,
            "scope": {"findings": "basic", "available_reports": available_reports},
            "legal_status": (document.get("legal_snapshot") or {}).get("review_status", "unavailable"),
            "semantic_complete": bool(analysis.get("semantic_full_document")) and source_reading_state(document)["complete"]}
