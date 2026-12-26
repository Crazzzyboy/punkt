#!/usr/bin/env python3
"""Самопроверка отложенного набора «чья сторона»: data/eval/risks_sides_test.json.

Запуск из корня репозитория: python scripts/check_sides_test.py
Модель и сеть не нужны, договоры программой не разбираются. Проверяется:
- тексты data/sides_test совпадают с provenance.json и ни один договор не входит в другие наборы;
- у договора все темы его типа из punkt_v2/risks.py, по записи на каждую сторону;
- вердикт, сторона, bears, ключи и статусы условий допустимы;
- цитата дословно лежит в одном из указанных пунктов, все пункты существуют;
- у обеих сторон одной темы одинаковые пункты, цитата и bears;
- риск не стоит у стороны, на которую условие не ложится (bears);
- числа из value условия есть в указанных пунктах.
Печатает только счёт, самих ответов не показывает. Код выхода 0, если ошибок нет, иначе 1.
"""
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

import check_retrieval_set as crs  # noqa: E402
from check_answers_set import numbers  # noqa: E402
from check_types_set import VARIANT  # noqa: E402

from app.analysis import _PROFILE_FIELDS  # noqa: E402
from punkt_v2.fields import GROUPS as FIELD_GROUPS  # noqa: E402
from punkt_v2.fields import STORED_STATUS  # noqa: E402
from punkt_v2.risks import GROUPS  # noqa: E402
from punkt_v2.type_topics import SECOND_IDS  # noqa: E402

GOLD = ROOT / "data" / "eval" / "risks_sides_test.json"
FOLDER = ROOT / "data" / "sides_test"
PARTIES = {"services": ("client", "provider"), "works": ("client", "provider"), "supply": ("buyer", "seller"),
           "lease": ("tenant", "landlord"), "employment": ("employee", "employer")}
VERDICTS = ("risk", "no_risk", "unclear")
MIN_WORDS, MAX_WORDS = 5, 30
COMMON_FIELDS = {key for _, keys in FIELD_GROUPS for key in keys}


def check_place(where, record, by_clause, errors):
    """Пункты существуют, цитата нужной длины и лежит в одном из них."""
    quote, clauses = crs.norm(record["quote"]), record["clauses"]
    if bool(quote) != bool(clauses):
        errors.append(f"{where}: пункты и цитата должны быть вместе")
    errors += [f"{where}: в договоре нет пункта {c}" for c in clauses if c not in by_clause]
    if not quote:
        return
    if not MIN_WORDS <= len(quote.split()) <= MAX_WORDS:
        errors.append(f"{where}: в цитате {len(quote.split())} слов")
    if not any(quote in text for c in clauses for text in by_clause.get(c, [])):
        errors.append(f"{where}: цитаты нет в указанных пунктах")


def check_items(name, entry, by_clause, errors):
    parties = PARTIES[entry["type"]]
    # Темы второй стороны появились 25.12, после этого набора: здесь их не размечали.
    topics = [t for _, ids in GROUPS[entry["type"]] for t in ids if t not in SECOND_IDS[entry["type"]]]
    pairs = [(i["topic"], i["party"]) for i in entry["items"]]
    if sorted(pairs) != sorted((t, p) for t in topics for p in parties):
        errors.append(f"{name}: темы и стороны не те, что в программе")
    shared = defaultdict(set)
    for item in entry["items"]:
        where = f"{name}.{item['topic']}.{item['party']}"
        shared[item["topic"]].add((tuple(item["clauses"]), item["quote"], item["bears"]))
        if item["verdict"] not in VERDICTS or not item["note"] or item["checked_by_human"] is not False:
            errors.append(f"{where}: вердикт, note или checked_by_human")
        if item["bears"] not in (*parties, "both", ""):
            errors.append(f"{where}: недопустимое bears")
        if item["verdict"] != "no_risk" and not item["clauses"]:
            errors.append(f"{where}: нет пункта")
        if item["verdict"] == "risk" and item["bears"] not in (item["party"], "both"):
            errors.append(f"{where}: риск у стороны, на которую условие не ложится")
        check_place(where, item, by_clause, errors)
    errors += [f"{name}.{t}: у сторон разные пункты, цитата или bears" for t, seen in shared.items() if len(seen) > 1]


def check_fields(name, entry, by_clause, errors):
    # start_date есть в программе не у всех типов; в наборе она размечена у каждого договора.
    allowed = set(_PROFILE_FIELDS.get(entry["type"], COMMON_FIELDS)) | {"start_date"}
    keys = [f["key"] for f in entry["fields"]]
    if len(keys) != len(set(keys)) or not set(keys) <= allowed or "start_date" not in keys:
        errors.append(f"{name}: ключи условий {keys}")
    for field in entry["fields"]:
        where = f"{name}.{field['key']}"
        if field["status"] not in STORED_STATUS.values():
            errors.append(f"{where}: статус {field['status']}")
        if (field["status"] == "missing") == bool(field["clauses"]) or (field["status"] == "found") != bool(field["value"]):
            errors.append(f"{where}: пункты или value не подходят к статусу")
        check_place(where, field, by_clause, errors)
        texts = " ".join(t for c in field["clauses"] for t in by_clause.get(c, []))
        if numbers(field["value"]) - numbers(texts):
            errors.append(f"{where}: чисел из value нет в пунктах")


def check_files(gold, errors):
    manifest = {f"data/sides_test/{e['file']}": e for e in json.loads(crs.read_text(FOLDER / "provenance.json"))}
    if set(manifest) != {d["doc"] for d in gold["docs"]} or len(manifest) != len(gold["docs"]):
        errors.append("договоры набора и provenance.json расходятся")
    others = [p for p in (ROOT / "data" / "eval").glob("*.json") if p != GOLD]
    used = {d["doc"] if isinstance(d, dict) else d for p in others for d in docs_of(json.loads(crs.read_text(p)))}
    for doc, entry in manifest.items():
        if hashlib.sha256((ROOT / doc).read_bytes()).hexdigest() != entry["sha256"]:
            errors.append(f"{doc}: SHA-256 не совпадает")
        if doc in used or entry["source"] in used:
            errors.append(f"{doc}: договор уже есть в другом наборе")


def docs_of(data):
    records = data if isinstance(data, list) else data.get("docs") or data.get("items") or []
    return [r["doc"] for r in records if isinstance(r, dict) and "doc" in r]


def main():
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    gold, errors = json.loads(crs.read_text(GOLD)), []
    check_files(gold, errors)
    for entry in gold["docs"]:
        name = Path(entry["doc"]).stem
        if entry["split"] != "test":
            errors.append(f"{name}: split должен быть test")
        by_clause = crs.labor_clauses(VARIANT.sub("", crs.read_text(ROOT / entry["doc"])))
        check_items(name, entry, by_clause, errors)
        check_fields(name, entry, by_clause, errors)

    items = [i for d in gold["docs"] for i in d["items"]]
    pairs = defaultdict(set)
    for d in gold["docs"]:
        for i in d["items"]:
            pairs[d["doc"], i["topic"]].add(i["verdict"])
    fields = [f for d in gold["docs"] for f in d["fields"]]
    print(f"договоров {len(gold['docs'])}: {dict(Counter(d['type'] for d in gold['docs']))}")
    print(f"записей {len(items)}, разных тем {len({i['topic'] for i in items})}, вердикты {dict(Counter(i['verdict'] for i in items))}")
    for party in dict.fromkeys(i["party"] for i in items):
        print(f"  {party}: {dict(Counter(i['verdict'] for i in items if i['party'] == party))}")
    print(f"зеркальных условий (риск только у одной стороны): {sum(v == {'risk', 'no_risk'} for v in pairs.values())} из {len(pairs)}")
    print(f"спорных записей (doubt): {sum(bool(i['doubt']) for i in items)}")
    print(f"условий {len(fields)}: {dict(Counter(f['status'] for f in fields))}, "
          f"дата начала: {dict(Counter(f['status'] for f in fields if f['key'] == 'start_date'))}")
    if errors:
        print(f"\nОШИБКИ ({len(errors)}):", *errors, sep="\n - ")
        return 1
    print("\nОшибок нет.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
