#!/usr/bin/env python3
"""Самопроверка набора «стороны»: одно условие оценено за каждую сторону договора.

    python scripts/check_sides_set.py [data/eval/risks_sides.json]

Что проверяется: договор есть, его тип код определяет так же, как в наборе; коды тем, сторон и полей
есть в программе (punkt_v2/risks.py, app/analysis.py); у темы ровно две записи, по одной на сторону, с общими
пунктом, цитатой и bears; цитата дословно лежит в одном из указанных пунктов; вердикты не спорят с bears
(кого условие обременяет, у того и риск); числа значения поля есть в его пунктах; в наборе есть зеркальные
случаи: у темы риск бывает и у одной стороны, и у другой. Код выхода 0, если ошибок нет, иначе 1.
"""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from check_answers_set import numbers  # noqa: E402
from check_retrieval_set import labor_clauses, norm, read_text  # noqa: E402

from app.analysis import _extract_fields, _profile  # noqa: E402
from punkt_v2.fields import STORED_STATUS  # noqa: E402
from punkt_v2.risks import GROUPS, SIDES  # noqa: E402
from punkt_v2.type_topics import SECOND_IDS  # noqa: E402

DEFAULT_SET = ROOT / "data" / "eval" / "risks_sides.json"
VERDICTS = ("risk", "no_risk", "unclear")


def check_topic(where, items, sides, clauses, errors):
    if sorted(i["party"] for i in items) != sorted(sides):
        errors.append(f"{where}: нужны две записи, по одной на сторону {sides}")
        return
    first = items[0]
    if any(i[k] != first[k] for i in items for k in ("clauses", "quote", "bears")):
        errors.append(f"{where}: у двух сторон разные пункты, цитата или bears")
    if any(i["verdict"] not in VERDICTS or not i.get("note") for i in items) or first["bears"] not in (*sides, "both"):
        errors.append(f"{where}: вердикт, bears или note")
    for clause in first["clauses"]:
        if clause not in clauses:
            errors.append(f"{where}: в договоре нет пункта {clause}")
    if not first["quote"] or not any(norm(first["quote"]) in text for c in first["clauses"] for text in clauses.get(c, [])):
        errors.append(f"{where}: цитаты нет в пунктах {first['clauses']}: {first['quote'][:60]}")
    risky = {i["party"] for i in items if i["verdict"] == "risk"}
    if risky and first["bears"] != ("both" if len(risky) == 2 else risky.pop()):
        errors.append(f"{where}: риск не у той стороны, что в bears ({first['bears']})")


def check(data, errors):
    risky = defaultdict(set)
    for entry in data["docs"]:
        name, kind, path = Path(entry["doc"]).stem, entry["type"], ROOT / entry["doc"]
        if kind not in SIDES or not path.is_file():
            errors.append(f"{name}: неизвестный тип или нет файла")
            continue
        text = read_text(path)
        spans = [{"id": str(n), "text": line, "clause": ""} for n, line in enumerate(text.splitlines()) if line.strip()]
        if _profile(spans, "auto") != kind:
            errors.append(f"{name}: код определяет тип {_profile(spans, 'auto')}, в наборе {kind}")
        clauses = labor_clauses(text)
        by_topic = defaultdict(list)
        for item in entry["items"]:
            by_topic[item["topic"]].append(item)
            if item["verdict"] == "risk":
                risky[kind, item["topic"]].add(item["party"])
        for topic, items in by_topic.items():
            if topic not in {t for _, ids in GROUPS[kind] for t in ids}:
                errors.append(f"{name}.{topic}: такой темы у типа {kind} нет")
            check_topic(f"{name}.{topic}", items, SIDES[kind], clauses, errors)
        known = {f["key"] for f in _extract_fields(spans, kind)}
        for f in entry["fields"]:
            where = f"{name}.{f['key']}"
            if f["key"] not in known or f["status"] not in STORED_STATUS.values():
                errors.append(f"{where}: ключ или статус")
            lost = numbers(f["value"]) - numbers(" ".join(t for c in f["clauses"] for t in clauses.get(c, [])))
            if lost or not (f["clauses"] or f["status"] == "missing"):
                errors.append(f"{where}: числа {sorted(lost)} не из пунктов {f['clauses']}")
    return risky


def main():
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    data, errors = json.loads(read_text(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_SET)), []
    risky = check(data, errors)
    mirrored = sum(len(sides) == 2 for sides in risky.values())
    items = [i for d in data["docs"] for i in d["items"]]
    print(f"договоров {len(data['docs'])} ({dict(Counter(d['type'] for d in data['docs']))}), записей {len(items)}: "
          f"{dict(Counter(i['verdict'] for i in items))}; условий {sum(len(d['fields']) for d in data['docs'])}; "
          f"тем, где риск бывает у каждой стороны, {mirrored} из {len(risky)}")
    if not mirrored and any(topic not in SECOND_IDS[kind] for kind, topic in risky):  # темы второй стороны зеркальными не бывают
        errors.append("нет ни одной темы, где риск бывает и у одной стороны, и у другой")
    for e in errors:
        print(" -", e)
    print("Ошибок нет." if not errors else f"ОШИБКИ: {len(errors)}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
