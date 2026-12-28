"""Точные сверки ответа на вопрос и замечания, с которыми его возвращают модели.

Код проверяет только то, что можно сверить точно: приложен ли пункт, есть ли в приложенных пунктах каждое число с его
единицей и периодом, каждая дата, номер пункта и цитата, нет ли в ответе ссылки и команды для ИИ. Верно ли понят смысл,
код не судит: правила на словах чаще прятали верный ответ, чем ловили неверный (замер 27.12.2026, docs/V2_DESIGN.md, раздел 37).
Поэтому пункты, на которые модель сослалась, всегда показаны рядом с ответом.

Каждое несовпадение названо словами: модель получает их и один раз отвечает заново (qa_graph.py)."""
from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import replace

from app.analysis import _INJECTION, _quote_claims_supported, normalise
from app.retrieval import strip_invisible

from .number_check import Fact, _in_contract, _read, rate_periods_supported, without_own_count

_CLAUSE = re.compile(r"(?:пункт[а-я]*|\bпп?\.)\s*(\d+(?:\.\d+)*[а-я]?)(?![\w%])", re.I)
# Номера, которые приложенный пункт называет сам: в начале своей строки и в ссылках «пункты 3.1, 3.2 и 4».
_OWN_NUMBER = re.compile(r"^\s*(\d+(?:\.\d+)*[а-я]?)[.)]?\s+(?=[«\"(]?[А-ЯЁA-Z])", re.M)
_CLAUSE_LIST = re.compile(r"(?:пункт[а-я]*|\bпп?\.)\s*((?:\d+(?:\.\d+)*[а-я]?(?:\s*(?:,|и|[-–—])\s*(?=\d))?)+)", re.I)
_QUOTED = re.compile(r"[«“„\"]([^«»“”„\"]+)[»”“\"]")
MARK_LEFT = "в тексте осталась пометка источника: назови пункт словами"


def attach_named(text: str, cited: list[dict], candidates: Sequence[dict]) -> list[dict]:
    """Пункты, которые ответ назвал номером, но не приложил. Номер, который в договоре не один, не прикладываем."""
    known, added = {s.get("clause") for s in cited}, []
    for number in dict.fromkeys(_CLAUSE.findall(text)):
        same = [s for s in candidates if s.get("clause") == number]
        if number not in known and len(same) == 1:
            added += same
    return added


def _kind(fact: Fact) -> str:
    """Вид величины: срок в днях и в месяцах один вид, рубли, проценты и даты разные."""
    return "time" if fact.unit in ("hour", "day", "week", "month", "year") else fact.unit


def answer_remarks(text: str, question: str, cited: list[dict], candidates: Sequence[dict] = (), counted: str = "") -> list[str]:
    """Что в ответе не сошлось с приложенными пунктами (cited). Пусто: ответ можно показать.

    candidates: что видела модель, с коротким ID в поле alias, чтобы назвать место, где число стоит на самом деле.
    counted: числа расчёта (calculator.Counted.support), их уже проверил и посчитал код.
    Число, которое есть только в вопросе, проходит, если ответ рядом называет величину того же вида из приложенного пункта:
    «5 000, а не 10 000». Одно «да, 10 000» при 5 000 в пункте не проходит ни в первый раз, ни после повтора."""
    text, question = strip_invisible(text), strip_invisible(question)
    if not text.strip():
        return ["ответ пустой"]
    if not cited:
        return ["не приложен ни один пункт (source_ids пуст)"]
    remarks, support = [], "\n".join(strip_invisible(s["text"]) for s in cited)
    if forbidden(text):  # остальных замечаний нет: в них попали бы слова этого ответа
        return ["в ответе есть ссылка или команда, их быть не должно"]
    clauses = {s.get("clause") for s in cited} | set(_OWN_NUMBER.findall(support))
    clauses |= {n for named in _CLAUSE_LIST.findall(support) for n in re.findall(r"\d+(?:\.\d+)*[а-я]?", named)}
    for number in dict.fromkeys(_CLAUSE.findall(text)):
        if not {number, number.rstrip("абвгдежзиклмнопрстуфхцчшщэюя")} & clauses:
            remarks.append(f"пункт {number} назван, но не приложен")
    said = normalise(f"{support}\n{question}")  # слово из вопроса ответ вправе повторить в кавычках
    if not _quote_claims_supported(text, support) or any(normalise(q) not in said for q in _QUOTED.findall(text)):
        remarks.append("фразы в кавычках нет в приложенных пунктах дословно")
    if not rate_periods_supported(text, support):
        remarks.append("период ставки или платы не тот, что в приложенных пунктах: проверь, за день, за месяц или за год")
    written, facts = _read(without_own_count(_CLAUSE.sub(" ", text), support))
    contract, known = _read(re.sub(r"\n(?=\s*\d)", ";\n", support), contract=True)  # ячейки таблицы: у числа «780» своя строка
    if counted:
        result, more = _read(counted, contract=True)
        contract, known = contract + ";\n" + result, known + [replace(f, start=f.start + len(contract) + 2, end=f.end + len(contract) + 2) for f in more]
    asked, asked_facts = _read(question, contract=True)
    from_contract = {_kind(f) for f in facts if _in_contract(f, written, known, contract)}
    for fact in facts:
        if _in_contract(fact, written, known, contract):
            continue
        if _in_contract(fact, written, asked_facts, asked):
            if _kind(fact) not in from_contract:
                remarks.append(f"число «{written[fact.start:fact.end].strip()}» взято из вопроса, в приложенных пунктах его нет: если в договоре другое, "
                               "назови то, что в договоре, и скажи, что в вопросе неверно; если такого нет вовсе, скажи это")
            continue
        size = " ".join(written[fact.start:fact.end + 14].split()[:3]).strip(" .,;:)")
        where = [s for s in candidates if (read := _read(s["text"], contract=True)) and _in_contract(fact, written, read[1], read[0])]
        remarks.append(f"числа «{size}» нет в приложенных пунктах" + (
            ", оно стоит в " + " и ".join(s["alias"] for s in where[:3]) + ": приложи нужный пункт" if where else " и нигде в источниках"))
    return remarks


def forbidden(text: str) -> bool:
    """Ссылка или команда для ИИ: такого текста нет ни в ответе, ни в повторном запросе."""
    return bool(re.search(r"https?://|www\.", strip_invisible(text), re.I) or _INJECTION.search(text))


def fix_note(draft: dict, remarks: Sequence[str]) -> str:
    """Приписка к запросу при повторе: прежний ответ модели и что в нём не сошлось. Ответ с командой не повторяется."""
    before = "" if forbidden(draft["answer"]) else (
        "\nТвой предыдущий ответ: " + json.dumps({k: draft[k] for k in ("source_ids", "status", "answer")}, ensure_ascii=False))
    remarks = [r for r in remarks if not forbidden(r)] or ["ответ не сошёлся с источниками"]
    return (before + "\nПроверка нашла в нём ошибки:\n- " + "\n- ".join(remarks)
            + "\nОтветь на вопрос заново и исправь их. Каждое число бери из источника и приложи этот источник в source_ids. "
              "Если замечание неверно, оставь верное.")
