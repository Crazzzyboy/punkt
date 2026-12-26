#!/usr/bin/env python3
"""Самопроверка наборов для аренды, поставки и подряда: data/eval/*_types.json и docs/NEW_TYPES.md.

Только стандартная библиотека. Запуск из корня репозитория:
    python scripts/check_types_set.py

Что проверяется:
- fields_types.json: те же правила, что у scripts/check_fields_set.py (ключи по типу, статусы,
  дословные цитаты в указанном пункте, пропуск в blank);
- risks_types.json: у договора ровно темы его типа; вердикт risk, no_risk или unclear; у risk и
  unclear есть пункт и цитата; цитата дословно лежит в одном из указанных пунктов;
- questions_types.json: правила scripts/check_retrieval_set.py и check_answers_set.py (цитаты,
  отказ у вопросов без ответа, числа эталонного ответа есть в пунктах);
- один и тот же договор отнесён к одной части (dev или test) во всех трёх файлах, test есть у
  каждого типа, у каждого типа 8-10 вопросов и 2 из них без ответа;
- checked_by_human везде false;
- каждая цитата закона в docs/NEW_TYPES.md дословно есть в data/legal/new_types_articles.json;
- контрольные суммы текстов data/lease совпадают с provenance.json.
Код выхода 0, если ошибок нет, иначе 1.
"""
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import check_answers_set as cas  # noqa: E402
import check_fields_set as cfs  # noqa: E402
import check_retrieval_set as crs  # noqa: E402

EVAL = ROOT / "data" / "eval"
TYPES = ("lease", "supply", "works")
SPLITS = ("dev", "test")
VERDICTS = ("risk", "no_risk", "unclear")
MIN_WORDS, MAX_WORDS = 5, 30
# «Вариант 1. <39> 4.1. Работа…»: в федеральных формах номер пункта стоит после номера варианта.
VARIANT = re.compile(r"^\s*Вариант\s+(?:N\s*)?\d+\.\s*(?:<\d+>\s*)?(?=\d+\.\d)", re.M)
base_clause_texts = crs.clause_texts


def clause_texts(path, text):
    """Пункты договора: разбор check_retrieval_set плюс пункты, которых в нём нет.

    data/lease разбирается как трудовые формы. В processed-JSON госзакупок нет номеров у разделов
    из одного абзаца, а у fed_restavraciya потеряны разделы V-XI: недостающие номера берутся
    из текста договора.
    """
    if path.parent.name != "txt":
        return base_clause_texts(path, text)
    from_text = crs.labor_clauses(VARIANT.sub("", text))
    if path.parent.parent.name == "lease":
        return from_text
    result = {k: v for k, v in (base_clause_texts(path, text) or {}).items() if k}
    for num, blocks in from_text.items():
        result.setdefault(num, []).extend(blocks)
    return result


# Проверки старых наборов вызываются с расширенным разбором; сами они и их файлы не меняются.
crs.clause_texts = cfs.clause_texts = clause_texts


def load(name):
    return json.loads(crs.read_text(EVAL / name))


def check_risks(data, errors):
    topics = data["topics"]
    for entry in data["docs"]:
        name, path = Path(entry["doc"]).stem, ROOT / entry["doc"]
        if entry["type"] not in TYPES or not path.is_file():
            errors.append(f"{name}: неизвестный тип или нет файла")
            continue
        found = [t["topic"] for t in entry["topics"]]
        if found != topics[entry["type"]]:
            errors.append(f"{name}: темы {found}, ожидались {topics[entry['type']]}")
        by_clause = clause_texts(path, crs.read_text(path))
        for t in entry["topics"]:
            where = f"{name}.{t['topic']}"
            quote, words = crs.norm(t["quote"]), len(t["quote"].split())
            if t["verdict"] not in VERDICTS or t["checked_by_human"] is not False or not t["note"]:
                errors.append(f"{where}: вердикт, note или checked_by_human")
            if t["verdict"] != "no_risk" and not (t["clauses"] and quote):
                errors.append(f"{where}: {t['verdict']} без пункта или цитаты")
            if bool(t["clauses"]) != bool(quote):
                errors.append(f"{where}: пункты и цитата должны быть вместе")
            for clause in t["clauses"]:
                if clause not in by_clause:
                    errors.append(f"{where}: в договоре нет пункта {clause}")
            if quote and not MIN_WORDS <= words <= MAX_WORDS:
                errors.append(f"{where}: в цитате {words} слов")
            if quote and not any(quote in text for c in t["clauses"] for text in by_clause.get(c, [])):
                errors.append(f"{where}: цитаты нет в пунктах {t['clauses']}: {quote[:60]}")


def check_questions(items, errors):
    for iid, n in Counter(i["id"] for i in items).items():
        if n > 1:
            errors.append(f"{iid}: ID повторяется")
    for item in items:
        crs.check_item(item, errors)
        cas.check_item(item, item, errors)
    for kind in TYPES:
        part = [i for i in items if i["type"] == kind]
        silent = sum(not i["answerable"] for i in part)
        if not 8 <= len(part) <= 10 or silent != 2:
            errors.append(f"{kind}: вопросов {len(part)}, без ответа {silent}; нужно 8-10 и 2")


def check_splits(fields, risks, questions, errors):
    split = defaultdict(set)
    for doc, kind, part in ([(d["doc"], d["type"], d["split"]) for d in fields["docs"] + risks["docs"]]
                            + [(q["doc"], q["type"], q["split"]) for q in questions]):
        split[doc].add((kind, part))
    for doc, values in split.items():
        if len(values) != 1 or next(iter(values))[1] not in SPLITS:
            errors.append(f"{doc}: в наборах разные тип или часть {sorted(values)}")
    if {d["doc"] for d in fields["docs"]} != {d["doc"] for d in risks["docs"]}:
        errors.append("в fields_types.json и risks_types.json разные договоры")
    count = Counter(next(iter(v)) for v in split.values())
    for kind in TYPES:
        if not count[(kind, "test")]:
            errors.append(f"{kind}: нет договоров в test")
    return count


def check_law(errors):
    text = crs.read_text(ROOT / "docs" / "NEW_TYPES.md")
    articles = json.loads(crs.read_text(ROOT / "data" / "legal" / "new_types_articles.json"))["articles"]
    quotes = re.findall(r"^> \[(.+?)\] «(.+)»$", text, re.M)
    if len(quotes) != len(re.findall(r"^> ", text, re.M)):
        errors.append("docs/NEW_TYPES.md: цитата не в виде «> [код статья] «текст»»")
    for key, quote in quotes:
        source = crs.norm(" ".join(articles.get(key, {}).get("paragraphs", [])))
        if crs.norm(quote) not in source:
            errors.append(f"docs/NEW_TYPES.md: цитаты нет в статье {key}: {quote[:60]}")
    return len(quotes)


def check_lease_files(errors):
    folder = ROOT / "data" / "lease"
    entries = json.loads(crs.read_text(folder / "provenance.json"))
    for e in entries:
        if hashlib.sha256((folder / e["file"]).read_bytes()).hexdigest() != e["sha256"]:
            errors.append(f"data/lease/{e['file']}: SHA-256 не совпадает с provenance.json")
    if {e["file"] for e in entries} != {f"txt/{p.name}" for p in (folder / "txt").iterdir()}:
        errors.append("data/lease: файлы и provenance.json расходятся")


def main():
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    errors = []
    fields, risks, questions = load("fields_types.json"), load("risks_types.json"), load("questions_types.json")
    for entry in fields["docs"]:
        cfs.check_doc(entry, fields["keys"], errors)
    check_risks(risks, errors)
    check_questions(questions, errors)
    count = check_splits(fields, risks, questions, errors)
    laws = check_law(errors)
    check_lease_files(errors)

    for kind in TYPES:
        for part in SPLITS:
            f = Counter(x["status"] for d in fields["docs"] if (d["type"], d["split"]) == (kind, part) for x in d["fields"])
            r = Counter(x["verdict"] for d in risks["docs"] if (d["type"], d["split"]) == (kind, part) for x in d["topics"])
            q = [x for x in questions if (x["type"], x["split"]) == (kind, part)]
            print(f"{kind} {part}: договоров {count[(kind, part)]}, условия {dict(f)}, риски {dict(r)}, "
                  f"вопросов {len(q)} (без ответа {sum(not x['answerable'] for x in q)})")
    print(f"цитат закона в docs/NEW_TYPES.md: {laws}")
    if errors:
        print(f"\nОШИБКИ ({len(errors)}):")
        for e in errors:
            print(" -", e)
        return 1
    print("\nОшибок нет.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
