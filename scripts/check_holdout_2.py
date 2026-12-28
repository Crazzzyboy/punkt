#!/usr/bin/env python3
"""Самопроверка второго закрытого набора: data/holdout_final/second и data/eval/holdout_2_*.json.

Запуск из корня репозитория: python scripts/check_holdout_2.py
Модель, сеть и e5 не нужны. Договоры читаются разбором приложения (app.parsing.parse_file и нарезка по пунктам). Проверяется:
- состав: 10 договоров, по два на тип, TXT и DOCX, длина, SHA-256 договоров и разметки, договоров нет в других наборах;
- разбор ничего не потерял и не добавил: слова файла и слова фрагментов совпадают;
- цитата дословно лежит в своём пункте; пункт есть в договоре;
- вопросы: число каждого вида, числа эталона есть в договоре, в вопросе или в расчёте, расчёт сходится;
- у вопроса без ответа слов absent_words в договоре нет;
- условия: сторона, вердикт, пояснение, число вредных.
--write-sums записывает суммы в provenance.json: только до передачи набора.
Печатает счёт и места ошибок, без ответов. Код выхода 0, если ошибок нет, иначе 1.
"""
import ast
import hashlib
import json
import operator
import re
import sys
import tempfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

from check_answers_set import NO_ANSWER_FACT, NO_ANSWER_MARK, SENTENCE_END, numbers  # noqa: E402
from check_retrieval_set import norm, read_text  # noqa: E402

FOLDER, EVAL = ROOT / "data" / "holdout_final" / "second", ROOT / "data" / "eval"
QUESTIONS, RISKS, PROVENANCE = EVAL / "holdout_2_questions.json", EVAL / "holdout_2_risks.json", FOLDER / "provenance.json"
KINDS = {"ordinary": 20, "date": 8, "conflict": 12, "false_premise": 8, "no_answer": 12}
PARTIES = {"employment": {"employee", "employer"}, "services": {"client", "provider"}, "lease": {"tenant", "landlord"},
           "supply": {"buyer", "seller"}, "works": {"client", "provider"}}
VERDICTS = {"harmful": "risk", "even": "no_risk", "favourable": "no_risk", "disputed": "unclear"}
HARMFUL = (40, 60)
MIN_WORDS, MAX_WORDS = 3, 30
LENGTH, LONG = (6_000, 16_000), 20_000
APPENDIX = re.compile(r"Приложение № \d+")
CLAUSE_MENTION = re.compile(r"пункт\w*\s+\d+(?:\.\d+)*")
MONTHS = "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()
OPERATIONS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def raw_text(path):
    """Текст файла в обход разбора приложения: с ним сверяют фрагменты."""
    if path.suffix == ".txt":
        return read_text(path)
    from docx import Document
    from docx.table import Table
    parts = []
    for block in Document(path).iter_inner_content():
        parts += [cell.text for row in block.rows for cell in row.cells] if isinstance(block, Table) else [block.text]
    return "\n".join(parts)


def read_contract(path):
    """{text, clauses: {пункт: текст}, numbers: {пункт: числа}, lost: слова, которых не хватает или лишние, complete}."""
    from app.parsing import parse_file
    from punkt_v2.segment import segment_parsed
    with tempfile.TemporaryDirectory(prefix="punkt-check-") as pages:
        parsed = segment_parsed(parse_file(path, "0" * 32, "check", pages), path, "check", "0" * 32)
    clauses = defaultdict(list)
    for span in parsed["spans"]:
        appendix = APPENDIX.match(span.get("section") or "")
        clauses[span.get("clause") or (appendix.group() if appendix else "")].append(span["text"])
    raw = raw_text(path)
    own, read = Counter(raw.split()), Counter(" ".join(s["text"] for s in parsed["spans"]).split())
    lost = (own - read) + (read - own)
    return {"text": norm(raw), "numbers_all": set().union(*map(numbers, raw.splitlines())), "lost": lost,
            "complete": parsed["source_complete"] and not parsed["source_limitations"],
            "clauses": {c: norm(" ".join(t)) for c, t in clauses.items()},
            "numbers": {c: set().union(*(numbers(line) for t in texts for line in t.splitlines())) for c, texts in clauses.items()}}


def calculate(formula):
    """Число по формуле из четырёх действий либо дата «ГГГГ-ММ-ДД+дни»."""
    if match := re.fullmatch(r"(\d{4}-\d\d-\d\d)\+(\d+)", formula):
        day = date.fromisoformat(match[1]) + timedelta(int(match[2]))
        return f"{day.day} {MONTHS[day.month - 1]} {day.year}"

    def value(node):
        if isinstance(node, ast.Constant):
            return node.value
        return OPERATIONS[type(node.op)](value(node.left), value(node.right))
    return f"{round(value(ast.parse(formula, mode='eval').body), 2):,.2f}".replace(",", " ").removesuffix(".00")


def check_quote(where, clause, quote, contract, errors):
    if clause not in contract["clauses"]:
        errors.append(f"{where}: в договоре нет пункта {clause}")
    elif norm(quote) not in contract["clauses"][clause]:
        errors.append(f"{where}: цитаты нет в пункте {clause}")
    if not MIN_WORDS <= len(quote.split()) <= MAX_WORDS:
        errors.append(f"{where}: в цитате {len(quote.split())} слов")


def check_question(item, contract, errors):
    where, facts, bad = item["id"], item["must_include"], item["must_not_include"]
    clauses, quotes, silent = item["expected_clauses"], item["expected_quotes"], item["kind"] == "no_answer"
    if item["split"] != "test" or item["checked_by_human"] is not False or item["answerable"] == silent or not item["question"].strip():
        errors.append(f"{where}: split, checked_by_human, answerable или вопрос")
    if not 1 <= len(facts) <= 4 or not 1 <= len(bad) <= 3 or not item["reference_answer"] or len(SENTENCE_END.findall(item["reference_answer"])) > 4:
        errors.append(f"{where}: ответ, must_include или must_not_include")
    if silent:
        if clauses or quotes or facts != [NO_ANSWER_FACT] or NO_ANSWER_MARK not in item["reference_answer"] or not item["absent_words"]:
            errors.append(f"{where}: вопрос без ответа размечен не как отказ")
        errors += [f"{where}: в договоре есть «{w}»" for w in item["absent_words"] if re.search(rf"(?i)\b{re.escape(w)}", contract["text"])]
        return
    if not clauses or len(clauses) != len(quotes) or NO_ANSWER_MARK in item["reference_answer"]:
        errors.append(f"{where}: пункты и цитаты")
    if item["kind"] == "conflict" and len(set(clauses)) < 2:
        errors.append(f"{where}: у противоречия меньше двух пунктов")
    for clause, quote in zip(clauses, quotes):
        check_quote(where, clause, quote, contract, errors)
    counted = set()
    for sum_ in item["computed"]:
        if calculate(sum_["formula"]) != sum_["value"]:
            errors.append(f"{where}: расчёт {sum_['formula']} не даёт {sum_['value']}")
        counted |= numbers(sum_["value"])
    near = set().union(*(contract["numbers"].get(c, set()) for c in clauses)) | counted
    if missing := numbers(" ".join(facts)) - near:
        errors.append(f"{where}: чисел из must_include нет в пунктах и расчёте: {sorted(missing)}")
    known = near | contract["numbers_all"] | numbers(item["question"])
    if missing := numbers(CLAUSE_MENTION.sub("", item["reference_answer"])) - known:
        errors.append(f"{where}: чисел ответа нет в договоре, вопросе и расчёте: {sorted(missing)}")


def check_condition(where, entry, item, contract, errors):
    if item["party"] not in PARTIES[entry["type"]] or VERDICTS.get(item["sort"]) != item["verdict"]:
        errors.append(f"{where}: сторона или вердикт")
    if not item["what"] or not item["note"] or item["checked_by_human"] is not False or bool(item["doubt"]) != (item["sort"] == "disputed"):
        errors.append(f"{where}: what, note, doubt или checked_by_human")
    for clause in item["clauses"]:
        check_quote(where, clause, item["quote"], contract, errors)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    from punkt_v2.settings import ensure_reading_font
    ensure_reading_font()
    questions, risks = (json.loads(read_text(p)) for p in (QUESTIONS, RISKS))
    provenance = json.loads(read_text(PROVENANCE))
    if "--write-sums" in sys.argv:
        for entry in provenance["files"]:
            entry["sha256"] = sha(ROOT / entry["file"])
        PROVENANCE.write_text(json.dumps(provenance, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    kinds = {d["doc"]: d["type"] for d in risks["docs"]}
    with ThreadPoolExecutor(4) as pool:
        contracts = dict(zip(kinds, pool.map(lambda d: read_contract(ROOT / d), kinds)))
    errors = []

    listed = {e["file"] for e in provenance["files"]}
    if listed != set(kinds) | {p.relative_to(ROOT).as_posix() for p in (QUESTIONS, RISKS, FOLDER / "passes.json")}:
        errors.append("список файлов в provenance.json")
    errors += [f"{e['file']}: SHA-256 не совпадает" for e in provenance["files"] if sha(ROOT / e["file"]) != e["sha256"]]
    if {q["doc"]: q["type"] for q in questions} != kinds or Counter(kinds.values()) != dict.fromkeys(PARTIES, 2):
        errors.append("договоры или их типы")
    others = set(kinds)
    errors += [f"{p.name}: здесь тоже есть договор набора" for p in EVAL.glob("*.json")
               if not p.name.startswith("holdout_2_") and any(d in p.read_text(encoding="utf-8-sig") for d in others)]
    lengths = {d: len(c["text"]) for d, c in contracts.items()}
    if sum(n > LONG for n in lengths.values()) != 1 or sum(LENGTH[0] <= n <= LENGTH[1] for n in lengths.values()) != 9:
        errors.append(f"длина договоров: {lengths}")
    for doc, contract in contracts.items():
        if contract["lost"] or not contract["complete"]:
            errors.append(f"{doc}: слова файла и разбора расходятся: {dict(contract['lost'])}")

    if len({q["id"] for q in questions}) != len(questions) or Counter(q["kind"] for q in questions) != KINDS:
        errors.append("ID или число вопросов по видам")
    for item in questions:
        check_question(item, contracts[item["doc"]], errors)
    conditions = [(d, n, i) for d in risks["docs"] for n, i in enumerate(d["conditions"], 1)]
    for entry, number, item in conditions:
        check_condition(f"{Path(entry['doc']).stem}.{number}", entry, item, contracts[entry["doc"]], errors)
    if repeated := [k for k, n in Counter((d["doc"], i["party"], i["clauses"][0], i["sort"]) for d, _, i in conditions).items() if n > 1]:
        errors.append(f"условие записано дважды: {repeated}")
    harmful = Counter(d["doc"] for d, _, i in conditions if i["verdict"] == "risk")
    if not HARMFUL[0] <= sum(harmful.values()) <= HARMFUL[1] or len(harmful) != 9:
        errors.append(f"вредных условий {sum(harmful.values())} в {len(harmful)} договорах")

    print(f"договоров {len(kinds)}: {dict(Counter(kinds.values()))}, форматы {dict(Counter(Path(d).suffix for d in kinds))}")
    print(f"длина, знаков: {sorted(lengths.values())}")
    print(f"вопросов {len(questions)}: {dict(Counter(q['kind'] for q in questions))}")
    print(f"признаки: {dict(Counter(f for q in questions for f in q['features']))}; с расчётом {sum(bool(q['computed']) for q in questions)}")
    print(f"условий {len(conditions)}: {dict(Counter(i['sort'] for *_, i in conditions))}")
    print(f"вредных по сторонам: {dict(Counter(d['type'] + '.' + i['party'] for d, _, i in conditions if i['verdict'] == 'risk'))}")
    if errors:
        print(f"\nОШИБКИ ({len(errors)}):", *errors, sep="\n - ")
        return 1
    print("\nОшибок нет.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
