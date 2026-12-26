#!/usr/bin/env python3
"""Самопроверка закрытого набора для итогового замера: data/holdout_final и data/eval/holdout_*.json.

Запуск из корня репозитория: python scripts/check_holdout.py
Модель, сеть и e5 не нужны. Договоры читаются тем же разбором, что в приложении: у DOCX другого текста нет. Проверяется:
- состав: 10 договоров, по два на тип, 7 TXT и 3 DOCX, длина, SHA-256 из provenance.json, договоров нет в других наборах;
- риски: все темы типа из punkt_v2/risks.py за каждую сторону; вердикт, bears, цитата и пункты; список extra;
- вопросы: по 6 на договор, число каждого вида, эталонный ответ, числа из must_include есть в пунктах;
- условия: ключи типа, статусы, числа из value есть в цитатах;
- цитата дословно лежит в своём пункте, а пункт программа называет тем же номером.
Печатает только счёт и места ошибок, без ответов. Код выхода 0, если ошибок нет, иначе 1.
"""
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

from check_answers_set import NO_ANSWER_FACT, NO_ANSWER_MARK, SENTENCE_END, numbers  # noqa: E402
from check_retrieval_set import norm, read_text  # noqa: E402

FOLDER, EVAL = ROOT / "data" / "holdout_final", ROOT / "data" / "eval"
RISKS, QUESTIONS, FIELDS = (EVAL / f"holdout_{name}.json" for name in ("risks", "questions", "fields"))
KINDS = {"no_answer": 12, "false_premise": 8, "conflict": 10, "date": 10, "ordinary": 20}
VERDICTS = ("risk", "no_risk", "unclear")
PREAMBLE = "преамбула"
MIN_WORDS, MAX_WORDS = 4, 30
LONG, SHORT = 15_000, (3_000, 8_000)
MIN_LOOKALIKES, MIN_CONFLICTS, MAX_CONFLICTS_PER_DOC = 20, 6, 2


def read_contract(path):
    """(весь текст, {пункт: текст}, {пункт: числа}) по фрагментам программы. Подпункт «3.2а» входит и в пункт 3.2.

    Числа берутся до склейки строк: иначе соседние ячейки таблицы «350» и «780» стали бы числом 350 780."""
    from eval_answers import parse_spans
    clauses, seen_clause = defaultdict(list), False
    spans = parse_spans(path, "0" * 32)
    for span in spans:
        clause = span.get("clause") or ""
        seen_clause = seen_clause or bool(clause)
        for name in {clause, clause.rstrip("абвгдежзиклмнопрстуфхцчшщэюя")} if clause else ({""} if seen_clause else {PREAMBLE}):
            clauses[name].append(span["text"])
    text = norm(" ".join(s["text"] for s in spans)) if path.suffix == ".docx" else norm(read_text(path))
    return (text, {name: norm(" ".join(parts)) for name, parts in clauses.items()},
            {name: set().union(*map(numbers, parts)) for name, parts in clauses.items()})


def check_quotes(where, pairs, contract, errors):
    """pairs: [(пункты, где может лежать цитата, цитата)]."""
    text, by_clause, _ = contract
    for places, quote in pairs:
        quote = norm(quote)
        errors += [f"{where}: в договоре нет пункта {c}" for c in places if c not in by_clause]
        if not MIN_WORDS <= len(quote.split()) <= MAX_WORDS:
            errors.append(f"{where}: в цитате {len(quote.split())} слов")
        if quote not in text:
            errors.append(f"{where}: цитаты нет в тексте договора")
        elif not any(quote in by_clause.get(c, "") for c in places):
            errors.append(f"{where}: цитаты нет в пунктах {places}")


def check_record(where, record, parties, contract, errors):
    if record["party"] not in parties or record["bears"] not in (*parties, "both", ""):
        errors.append(f"{where}: сторона или bears")
    if record["verdict"] not in VERDICTS or not record["note"] or record["checked_by_human"] is not False:
        errors.append(f"{where}: вердикт, note или checked_by_human")
    if record["verdict"] == "risk" and record["bears"] not in (record["party"], "both"):
        errors.append(f"{where}: риск у стороны, на которую условие не ложится")
    if bool(record["clauses"]) != bool(record["quote"]) or (record["verdict"] != "no_risk" and not record["clauses"]):
        errors.append(f"{where}: пункты и цитата должны быть вместе, у риска обязательны")
    if record["quote"]:
        check_quotes(where, [(record["clauses"], record["quote"])], contract, errors)


def check_risks(data, contracts, errors):
    from punkt_v2.risks import GROUPS, SIDES
    for entry in data["docs"]:
        name, contract, parties = Path(entry["doc"]).stem, contracts[entry["doc"]], SIDES[entry["type"]]
        topics = [t for _, ids in GROUPS[entry["type"]] for t in ids]
        if sorted((i["topic"], i["party"]) for i in entry["items"]) != sorted((t, p) for t in topics for p in parties):
            errors.append(f"{name}: темы и стороны не те, что в программе")
        shared = defaultdict(list)
        for item in entry["items"]:
            check_record(f"{name}.{item['topic']}.{item['party']}", item, parties, contract, errors)
            shared[item["topic"]].append(item)
        for topic, pair in shared.items():
            risky = {i["party"] for i in pair if i["verdict"] == "risk"}
            if any((i["clauses"], i["bears"]) != (pair[0]["clauses"], pair[0]["bears"]) for i in pair):
                errors.append(f"{name}.{topic}: у сторон разные пункты или bears")
            if risky and pair[0]["bears"] != ("both" if len(risky) == 2 else min(risky)):
                errors.append(f"{name}.{topic}: риск не у той стороны, что в bears")
        for number, item in enumerate(entry["extra"], 1):
            if item["topic"] is not None or not item["what"]:
                errors.append(f"{name}.extra{number}: topic или what")
            check_record(f"{name}.extra{number}", item, parties, contract, errors)


def check_questions(items, contracts, errors):
    if len({i["id"] for i in items}) != len(items):
        errors.append("ID вопросов повторяются")
    if Counter(i["kind"] for i in items) != KINDS or set(Counter(i["doc"] for i in items).values()) != {6}:
        errors.append("число вопросов по видам или по договорам")
    for item in items:
        where, facts, bad = item["id"], item["must_include"], item["must_not_include"]
        silent = item["kind"] == "no_answer"
        if item["split"] != "test" or item["checked_by_human"] is not False or item["answerable"] == silent:
            errors.append(f"{where}: split, checked_by_human или answerable")
        if not item["question"].strip() or not 1 <= len(facts) <= 4 or not 1 <= len(bad) <= 3:
            errors.append(f"{where}: вопрос, must_include или must_not_include")
        if len(SENTENCE_END.findall(item["reference_answer"])) > 4 or not item["reference_answer"]:
            errors.append(f"{where}: длина эталонного ответа")
        if silent:
            if item["expected_clauses"] or item["expected_quotes"] or facts != [NO_ANSWER_FACT] or NO_ANSWER_MARK not in item["reference_answer"]:
                errors.append(f"{where}: вопрос без ответа размечен не как отказ")
            continue
        clauses, quotes = item["expected_clauses"], item["expected_quotes"]
        if not clauses or len(clauses) != len(quotes) or NO_ANSWER_MARK in item["reference_answer"]:
            errors.append(f"{where}: пункты и цитаты")
        if item["kind"] == "conflict" and len(set(clauses)) < 2:
            errors.append(f"{where}: у противоречия меньше двух пунктов")
        check_quotes(where, [([c], q) for c, q in zip(clauses, quotes)], contracts[item["doc"]], errors)
        known = set().union(*(contracts[item["doc"]][2].get(c, set()) for c in clauses))
        if numbers(" ".join(facts)) - known:
            errors.append(f"{where}: чисел из must_include нет в пунктах")


def check_fields(data, contracts, errors):
    from punkt_v2.fields import GROUPS, STATUSES, TYPE_GROUPS
    for entry in data["docs"]:
        name, keys = Path(entry["doc"]).stem, [f["key"] for f in entry["fields"]]
        allowed = {k for _, ids in TYPE_GROUPS.get(entry["type"], GROUPS) for k in ids}
        if sorted(keys) != sorted(data["keys"][entry["type"]]) or not set(keys) <= allowed:
            errors.append(f"{name}: ключи условий")
        for field in entry["fields"]:
            where, clauses, quotes = f"{name}.{field['key']}", field["clauses"], field["quotes"]
            if field["status"] not in STATUSES or field["checked_by_human"] is not False or len(clauses) != len(quotes):
                errors.append(f"{where}: статус, checked_by_human или число цитат")
            if (field["status"] == "absent") == bool(clauses) or (field["status"] == "conflict" and len(set(clauses)) < 2):
                errors.append(f"{where}: пункты не подходят к статусу")
            check_quotes(where, [([c], q) for c, q in zip(clauses, quotes)], contracts[entry["doc"]], errors)
            if numbers(field["value"]) - numbers(" ".join(quotes)):
                errors.append(f"{where}: чисел из value нет в цитатах")


def docs_of(path):
    data = json.loads(read_text(path))
    records = data if isinstance(data, list) else data.get("docs") or data.get("items") or []
    return {r["doc"] if isinstance(r, dict) else r for r in records if isinstance(r, str) or "doc" in r}


def check_files(risks, questions, fields, contracts, errors):
    manifest = {f"data/holdout_final/{e['file']}": e for e in json.loads(read_text(FOLDER / "provenance.json"))["files"]}
    kinds = {d["doc"]: d["type"] for d in risks["docs"]}
    if not (set(manifest) == set(kinds) == {q["doc"] for q in questions}) or kinds != {d["doc"]: d["type"] for d in fields["docs"]} \
            or any(q["type"] != kinds.get(q["doc"]) for q in questions):
        errors.append("договоры или их типы в наборах и provenance.json расходятся")
    if any(d["split"] != "test" for d in risks["docs"] + fields["docs"]):
        errors.append("split должен быть test")
    if Counter(kinds.values()) != dict.fromkeys(("employment", "services", "lease", "supply", "works"), 2) \
            or Counter(Path(d).suffix for d in manifest) != {".txt": 7, ".docx": 3}:
        errors.append("состав договоров по типам или форматам")
    others = set().union(*(docs_of(p) for p in EVAL.glob("*.json") if not p.name.startswith("holdout_")))
    for doc, entry in manifest.items():
        if hashlib.sha256((ROOT / doc).read_bytes()).hexdigest() != entry["sha256"]:
            errors.append(f"{doc}: SHA-256 не совпадает")
        if doc in others:
            errors.append(f"{doc}: договор есть в другом наборе")
    lengths = [len(contracts[d][0]) for d in manifest]
    if sum(n > LONG for n in lengths) != 4 or sum(SHORT[0] <= n <= SHORT[1] for n in lengths) != 6:
        errors.append(f"длина договоров: {sorted(lengths)}")


def main():
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    from punkt_v2.risks import SIDES
    from punkt_v2.settings import ensure_reading_font
    ensure_reading_font()
    errors = []
    risks, questions, fields = (json.loads(read_text(p)) for p in (RISKS, QUESTIONS, FIELDS))
    contracts = {d["doc"]: read_contract(ROOT / d["doc"]) for d in risks["docs"]}
    check_files(risks, questions, fields, contracts, errors)
    check_risks(risks, contracts, errors)
    check_questions(questions, contracts, errors)
    check_fields(fields, contracts, errors)

    items = [(d, i) for d in risks["docs"] for i in d["items"]]
    extra = [(d, i) for d in risks["docs"] for i in d["extra"]]
    side = [Counter(), Counter()]
    for source, records in (("темы", items), ("extra", extra)):
        for doc, i in records:
            if i["verdict"] == "risk":
                side[SIDES[doc["type"]].index(i["party"])][source] += 1
    looks = {(d["doc"], i["topic"]) for d, i in items if i["lookalike"]} | {(d["doc"], n) for n, (d, i) in enumerate(extra) if i["lookalike"]}
    conflicts = Counter(q["doc"] for q in questions if q["kind"] == "conflict")
    # Одно условие может попасть в две темы (тема второй стороны рядом с прежней): поровну должно быть условий, а не записей.
    harmful = Counter(n for n, *_ in {(SIDES[d["type"]].index(i["party"]), d["doc"], i["clauses"][0]) if i["bears"] != "both" else
                                      (SIDES[d["type"]].index(i["party"]), d["doc"], i["topic"])
                                      for d, i in items + extra if i["verdict"] == "risk"})
    if harmful[0] != harmful[1]:
        errors.append("невыгодных условий у первой и второй стороны не поровну")
    if len(looks) < MIN_LOOKALIKES or sum(conflicts.values()) < MIN_CONFLICTS or max(conflicts.values()) > MAX_CONFLICTS_PER_DOC:
        errors.append("похожих безобидных условий или противоречий не столько, сколько нужно")
    both = sum(len(v) == 2 for v in ({i["party"] for _, i in items if (_["doc"], i["topic"]) == key and i["verdict"] == "risk"}
                                     for key in {(d["doc"], i["topic"]) for d, i in items}))
    print(f"договоров {len(risks['docs'])}: {dict(Counter(d['type'] for d in risks['docs']))}")
    print(f"записей по темам {len(items)}: {dict(Counter(i['verdict'] for _, i in items))}, с сомнением {sum(bool(i['doubt']) for _, i in items)}")
    print(f"extra {len(extra)}: {dict(Counter(i['verdict'] for _, i in extra))}, с сомнением {sum(bool(i['doubt']) for _, i in extra)}")
    print(f"записей «риск»: первой стороне {sum(side[0].values())} {dict(side[0])}, второй {sum(side[1].values())} {dict(side[1])}")
    print(f"разных невыгодных условий: первой стороне {harmful[0]}, второй {harmful[1]}")
    print(f"похожих на риск, но обычных условий {len(looks)}; тем, где риск у обеих сторон, {both}")
    print(f"вопросов {len(questions)}: {dict(Counter(q['kind'] for q in questions))}; противоречий {sum(conflicts.values())}, на договор не больше {max(conflicts.values())}")
    all_fields = [f for d in fields["docs"] for f in d["fields"]]
    print(f"условий {len(all_fields)}: {dict(Counter(f['status'] for f in all_fields))}")
    if errors:
        print(f"\nОШИБКИ ({len(errors)}):", *errors, sep="\n - ")
        return 1
    print("\nОшибок нет.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
