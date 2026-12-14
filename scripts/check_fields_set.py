#!/usr/bin/env python3
"""Самопроверка эталона ключевых условий (data/eval/fields_v2.json).

Только стандартная библиотека. Запуск из корня репозитория:
    python scripts/check_fields_set.py [путь_к_эталону.json] [--partial]

--partial: не требовать все 11 документов (для проверки одного документа при
разметке); остальные проверки те же.

Что проверяется:
- в наборе ровно те документы, что в retrieval_v2.json и retrieval_labor.json
  (11 штук), без повторов; тип документа верный (services или employment);
- у каждого документа ровно те ключи, что положены его типу, без пропусков и повторов;
- status из present / blank / absent / conflict;
- present, blank, conflict: есть пункты, цитат поровну с пунктами (у conflict не
  меньше двух), каждая цитата 5-30 слов, дословно (после нормализации пробелов) лежит
  в тексте договора и в тексте указанного пункта; пункт «преамбула» означает текст до
  первого пронумерованного пункта (цитата ищется во всём тексте и стоит до пункта 1.1);
- blank: в цитате есть признак пропуска: «___», «-----», «(указать ...)», «(дата)» или невыбранный вариант «А/Б»;
- absent: пунктов, цитат и значения нет;
- числа из value есть в цитатах;
- checked_by_human равно false (человек эталон не проверял), поля note текстовые.
Код выхода 0, если ошибок нет, иначе 1.
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from check_answers_set import numbers  # noqa: E402
from check_retrieval_set import clause_texts, norm, read_text  # noqa: E402

DEFAULT_SET = ROOT / "data" / "eval" / "fields_v2.json"
QUESTION_SETS = (ROOT / "data" / "eval" / "retrieval_v2.json", ROOT / "data" / "eval" / "retrieval_labor.json")
STATUSES = ("present", "blank", "absent", "conflict")
WITH_QUOTES = ("present", "blank", "conflict")
PREAMBLE = "преамбула"
MIN_WORDS, MAX_WORDS = 5, 30
FIELD_KEYS = ("key", "status", "clauses", "quotes", "value", "note", "checked_by_human")
# признаки пропуска: «___», подсказка «(указать ...)», «(дата)», невыбранный вариант «А/Б»
BLANK = re.compile(r"_{3,}|-{4,}|\(указ|\(дата\)|(?<=\w)/(?=\w)")


def expected_docs():
    docs = set()
    for path in QUESTION_SETS:
        docs |= {i["doc"] for i in json.loads(read_text(path))}
    return docs


def check_doc(entry, keys_by_type, errors):
    doc = entry.get("doc", "?")

    def err(key, msg):
        errors.append(f"{Path(doc).stem}.{key}: {msg}" if key else f"{Path(doc).stem}: {msg}")

    typ = entry.get("type")
    if typ not in keys_by_type:
        err(None, f"type должен быть одним из {list(keys_by_type)}, а не {typ!r}")
        return
    path = ROOT / doc
    if not path.is_file():
        err(None, f"нет файла договора {doc}")
        return
    raw = read_text(path)
    text = norm(raw)
    by_clause = clause_texts(path, raw)
    if by_clause is None:
        err(None, "для этого файла нет разбора по пунктам")
        return
    first_clause = min((text.find(t[0]) for t in by_clause.values() if t and t[0] in text), default=len(text))

    fields = entry.get("fields", [])
    found_keys = [f.get("key") for f in fields]
    for k, n in Counter(found_keys).items():
        if n > 1:
            err(k, f"ключ повторяется {n} раза")
    want = keys_by_type[typ]
    for k in want:
        if k not in found_keys:
            err(k, "нет записи")
    for k in found_keys:
        if k not in want:
            err(k, f"лишний ключ для типа {typ}")

    for f in fields:
        key = f.get("key", "?")
        missing = [x for x in FIELD_KEYS if x not in f]
        if missing:
            err(key, f"нет полей {missing}")
            continue
        status, clauses, quotes, value = f["status"], f["clauses"], f["quotes"], f["value"]
        if status not in STATUSES:
            err(key, f"status {status!r}, нужен один из {STATUSES}")
            continue
        if f["checked_by_human"] is not False:
            err(key, "checked_by_human должен быть false")
        if not isinstance(f["note"], str) or not isinstance(value, str):
            err(key, "note и value должны быть строками")
            continue
        if not isinstance(clauses, list) or not isinstance(quotes, list):
            err(key, "clauses и quotes должны быть списками")
            continue
        if status == "absent":
            if clauses or quotes or value:
                err(key, "absent: пункты, цитаты и value должны быть пустыми")
            continue
        if not clauses:
            err(key, f"{status} без пунктов")
        if len(clauses) != len(quotes):
            err(key, f"пунктов {len(clauses)}, цитат {len(quotes)}: нужно по одной цитате на пункт")
        if status == "conflict" and len(clauses) < 2:
            err(key, "conflict требует не меньше двух пунктов с цитатами")
        if status == "blank" and value:
            err(key, "blank: value должен быть пустым")
        for clause, quote in zip(clauses, quotes):
            q = norm(quote)
            words = len(q.split())
            if not MIN_WORDS <= words <= MAX_WORDS:
                err(key, f"цитата пункта {clause}: {words} слов, нужно {MIN_WORDS}-{MAX_WORDS}")
            if q not in text:
                err(key, f"цитата пункта {clause} не найдена в тексте договора: {q[:70]}...")
                continue
            if clause == PREAMBLE:
                if text.find(q) >= first_clause:
                    err(key, f"цитата «преамбулы» стоит после первого пункта: {q[:70]}...")
            elif clause not in by_clause:
                err(key, f"в договоре нет пункта {clause}")
            elif not any(q in t for t in by_clause[clause]):
                err(key, f"цитата не лежит в тексте пункта {clause}: {q[:70]}...")
        if status == "blank" and not any(BLANK.search(q) for q in quotes):
            err(key, "blank: в цитатах нет признака пропуска (___, -----, (указать, (дата), А/Б)")
        if value:
            lost = numbers(value) - numbers(" ".join(quotes))
            if lost:
                err(key, f"числа {sorted(lost)} из value не встречаются в цитатах")


def main():
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    partial = "--partial" in sys.argv
    path = Path(args[0]) if args else DEFAULT_SET
    data = json.loads(read_text(path))
    keys_by_type = data["keys"]
    errors = []
    docs = data["docs"]
    names = Counter(d.get("doc") for d in docs)
    for name, n in names.items():
        if n > 1:
            errors.append(f"{name}: документ повторяется {n} раза")
    if not partial:
        want = expected_docs()
        for d in sorted(want - set(names)):
            errors.append(f"нет документа {d}")
        for d in sorted(set(names) - want):
            errors.append(f"документ {d} не входит в наборы вопросов")
    for entry in docs:
        check_doc(entry, keys_by_type, errors)

    total = Counter()
    for entry in docs:
        for f in entry.get("fields", []):
            total[f.get("status")] += 1
    print(f"Документов: {len(docs)}  записей: {sum(total.values())}")
    print("по статусам:", dict(total))
    for entry in docs:
        c = Counter(f.get("status") for f in entry.get("fields", []))
        print(f"  {Path(entry.get('doc', '?')).stem} ({entry.get('type')}): {dict(c)}")
    if errors:
        print(f"\nОШИБКИ ({len(errors)}):")
        for e in errors:
            print(" -", e)
        return 1
    print("\nОшибок нет.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
