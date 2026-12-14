#!/usr/bin/env python3
"""Самопроверка размеченного набора вопросов (по умолчанию data/eval/retrieval_v2.json,
другой набор, например data/eval/retrieval_labor.json, передаётся аргументом).

Только стандартная библиотека. Запуск из корня репозитория:
    python scripts/check_retrieval_set.py [путь_к_набору.json]

Для каждого вопроса проверяется:
- файл договора существует;
- у answerable есть пункты и цитаты (поровну), у неотвечаемых списки пустые;
- каждая цитата дословно (после нормализации пробелов и переносов) есть в тексте
  договора, а также в тексте указанного пункта: по processed-JSON госзакупок
  или по строке с номером пункта для синтетических договоров и трудовых шаблонов
  из data/labor/txt (пункт идёт до следующей строки с номером, «а)» даёт «13а»);
- в цитате 5-30 слов;
- ID уникальны, поля и значения split на месте.
Код выхода 0, если ошибок нет, иначе 1.
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SET = ROOT / "data" / "eval" / "retrieval_v2.json"
PROCESSED = ROOT / "data" / "goszakupki" / "processed"
FIELDS = ("id", "split", "doc", "question", "answerable", "expected_clauses",
          "expected_quotes", "topic", "checked_by_human")
SPLITS = ("dev", "test")
MIN_WORDS, MAX_WORDS = 5, 30
SAMPLE_CLAUSE = re.compile(r"^(\d+(?:\.\d+)*)\.\s")
LABOR_NUM = re.compile(r"^\s*(\d+(?:\.\s?\d+)*)\.\*?\s")  # «5.2.», «6. 1.», «2.5.*», «19.»
LABOR_LETTER = re.compile(r"^\s*([а-я])\)\s")  # «ж)» внутри пункта


def norm(text):
    return " ".join(text.split())


def read_text(path):
    return path.read_text(encoding="utf-8-sig")


def labor_clauses(text):
    """Трудовые шаблоны: пункт идёт от строки с номером до следующей такой строки.

    Подпункт «а)» внутри пункта 13 получает номер «13а», при этом его текст
    входит и в пункт 13.
    """
    blocks, parent, current = {}, None, None
    for line in text.splitlines():
        m, letter = LABOR_NUM.match(line), LABOR_LETTER.match(line)
        if m:
            parent = re.sub(r"\s", "", m.group(1))
            current = parent
            blocks.setdefault(parent, []).append([line])
        elif letter and parent:
            current = parent + letter.group(1)
            blocks.setdefault(current, []).append([line])
            blocks[parent][-1].append(line)
        elif parent:
            blocks[current][-1].append(line)
            if current != parent:
                blocks[parent][-1].append(line)
    return {k: [norm(" ".join(b)) for b in v] for k, v in blocks.items()}


def clause_texts(doc_path, text):
    """{номер пункта: [нормализованные тексты]} или None, если разбора нет."""
    if doc_path.parent.parent.name == "labor":
        return labor_clauses(text)
    processed = PROCESSED / (doc_path.stem + ".json")
    if doc_path.parent.name == "txt" and processed.exists():
        data = json.loads(read_text(processed))
        result = {}
        for c in data["clauses"]:
            result.setdefault(c["num"], []).append(norm(c["text"]))
        return result
    if doc_path.parent.name == "samples":
        result = {}
        for line in text.splitlines():
            m = SAMPLE_CLAUSE.match(line)
            if m:
                result.setdefault(m.group(1), []).append(norm(line))
        return result
    return None


def check_item(item, errors):
    iid = item.get("id", "?")

    def err(msg):
        errors.append(f"{iid}: {msg}")

    for f in FIELDS:
        if f not in item:
            err(f"нет поля {f}")
    if any(f not in item for f in FIELDS):
        return
    if item["split"] not in SPLITS:
        err(f"split должен быть dev или test, а не {item['split']!r}")
    if not item["question"].strip():
        err("пустой вопрос")
    clauses, quotes = item["expected_clauses"], item["expected_quotes"]

    if not item["answerable"]:
        if clauses or quotes:
            err("неотвечаемый вопрос с непустыми пунктами или цитатами")
        doc_ok = (ROOT / item["doc"]).is_file()
        if not doc_ok:
            err(f"нет файла договора {item['doc']}")
        return

    if not clauses or not quotes:
        err("answerable без пунктов или цитат")
    if len(clauses) != len(quotes):
        err(f"пунктов {len(clauses)}, цитат {len(quotes)}: нужно по одной цитате на пункт")

    doc_path = ROOT / item["doc"]
    if not doc_path.is_file():
        err(f"нет файла договора {item['doc']}")
        return
    text = norm(read_text(doc_path))
    by_clause = clause_texts(doc_path, read_text(doc_path))
    if by_clause is None:
        err("для этого файла нет разбора по пунктам (ожидался processed-JSON или sample)")
    for clause, quote in zip(clauses, quotes):
        q = norm(quote)
        words = len(q.split())
        if not MIN_WORDS <= words <= MAX_WORDS:
            err(f"цитата пункта {clause}: {words} слов, нужно {MIN_WORDS}-{MAX_WORDS}")
        if q not in text:
            err(f"цитата пункта {clause} не найдена в тексте договора: {q[:70]}...")
            continue
        if by_clause is None:
            continue
        if clause not in by_clause:
            err(f"в договоре нет пункта {clause}")
        elif not any(q in t for t in by_clause[clause]):
            err(f"цитата не лежит в тексте пункта {clause}: {q[:70]}...")


def main():
    if not sys.stdout.isatty():  # в файл или конвейер всегда UTF-8
        sys.stdout.reconfigure(encoding="utf-8")
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_SET
    items = json.loads(read_text(path))
    errors = []
    ids = Counter(i.get("id") for i in items)
    for iid, n in ids.items():
        if n > 1:
            errors.append(f"{iid}: ID повторяется {n} раза")
    for item in items:
        check_item(item, errors)

    print(f"Вопросов: {len(items)}  (answerable: {sum(i['answerable'] for i in items)},"
          f" без ответа: {sum(not i['answerable'] for i in items)})")
    print("split:", dict(Counter(i["split"] for i in items)))
    print("topic:", dict(Counter(i["topic"] for i in items)))
    print("многопунктовых:", sum(len(i["expected_clauses"]) > 1 for i in items))
    docs = Counter(Path(i["doc"]).stem for i in items)
    print(f"документов: {len(docs)}")
    for d, n in sorted(docs.items()):
        print(f"  {d}: {n}")
    if errors:
        print(f"\nОШИБКИ ({len(errors)}):")
        for e in errors:
            print(" -", e)
        return 1
    print("\nОшибок нет.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
