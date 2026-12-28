#!/usr/bin/env python3
"""Самопроверка третьего закрытого набора (обычные договоры): data/holdout_final/third и data/eval/holdout_3_*.json.

Запуск из корня репозитория: python scripts/check_holdout_3.py
Код приложения, модель и сеть не нужны: файлы читаются напрямую (python-docx и UTF-8). Проверяется:
- состав: 10 договоров нужных типов, пять DOCX и пять TXT, длина, SHA-256, договоров нет в других наборах;
- договор: пункты идут по порядку, ссылки на пункты ведут на существующие, таблицы с ценами сходятся, суммы равны суммам прописью;
- вопросы: число каждого вида, цитата дословно лежит в своём пункте, числа эталона есть в пунктах или в расчёте, расчёт сходится;
- у вопроса без ответа слов absent_words в договоре нет;
- условия: сторона, вердикт, пояснение, цитата, число по договорам.
--write-sums записывает суммы в provenance.json: только до передачи набора.
Печатает счёт и места ошибок. Код выхода 0, если ошибок нет, иначе 1.
"""
import ast
import hashlib
import json
import operator
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FOLDER, EVAL = ROOT / "data" / "holdout_final" / "third", ROOT / "data" / "eval"
QUESTIONS, RISKS, PROVENANCE = EVAL / "holdout_3_questions.json", EVAL / "holdout_3_risks.json", FOLDER / "provenance.json"
TYPES = {"employment": 3, "services": 2, "lease": 2, "works": 2, "supply": 1}
KINDS = {"ordinary": 32, "calc": 8, "no_answer": 10}
PARTIES = {"employment": {"employee", "employer"}, "services": {"client", "provider"}, "lease": {"tenant", "landlord"},
           "supply": {"buyer", "seller"}, "works": {"client", "provider"}}
VERDICTS = {"harmful": "risk", "even": "no_risk", "disputed": "unclear"}
LENGTH = (3_300, 12_000)
CLAUSE = re.compile(r"(\d+(?:\.\d+)+)\. ")
SECTION = re.compile(r"(\d+)\. \D")
APPENDIX = re.compile(r"Приложение № \d+")
NUMBER = re.compile(r"\d+(?: \d{3})+|\d+(?:,\d+)?")
OPERATIONS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
WORDS = {w: n for n, w in enumerate("ноль один два три четыре пять шесть семь восемь девять десять".split())} | {
    "одна": 1, "две": 2, "двух": 2, "трех": 3, "одного": 1, "четырнадцать": 14, "двадцать": 20, "тридцать": 30, "сорок": 40,
    "шестьдесят": 60, "семьдесят": 70, "восемьдесят": 80, "сто": 100, "триста": 300, "шестьсот": 600, "восемьсот": 800}


def norm(text):
    return " ".join(text.replace("ё", "е").replace("Ё", "Е").replace("\u00a0", " ").split())


def numbers(text):
    return {n.replace(" ", "") for n in NUMBER.findall(norm(text))}


def in_words(phrase):
    """«двадцать одна тысяча шестьсот» -> 21600; незнакомое слово -> KeyError."""
    total = part = 0
    for word in phrase.lower().split():
        if word.startswith("тысяч"):
            total, part = total + (part or 1) * 1000, 0
        else:
            part += WORDS[word]
    return total + part


def read_contract(path):
    """{text, clauses: {пункт: текст}, order: пункты по порядку, tables}."""
    tables = []
    if path.suffix == ".txt":
        lines = path.read_bytes().decode("utf-8").splitlines()
    else:
        from docx import Document
        from docx.table import Table
        lines = []
        for block in Document(path).iter_inner_content():
            if isinstance(block, Table):
                rows = [[cell.text for cell in row.cells] for row in block.rows]
                tables.append(rows)
                lines += [" ".join(row) for row in rows]
            else:
                lines.append(block.text)
    clauses, order, now = defaultdict(list), [], ""
    for line in lines:
        if match := CLAUSE.match(line):
            now = match[1]
            order.append(now)
        elif match := APPENDIX.match(line):
            now = match[0]
        elif SECTION.match(line):
            now = ""
        clauses[now].append(line)
    return {"text": norm("\n".join(lines)), "clauses": {c: norm(" ".join(t)) for c, t in clauses.items()}, "order": order, "tables": tables}


def money(cell):
    return int(cell.replace(" ", ""))


def check_contract(name, contract, errors):
    order = [tuple(map(int, c.split("."))) for c in contract["order"]]
    seen = set()
    for clause in order:
        before = (*clause[:-1], clause[-1] - 1)
        if clause in seen or clause[-1] > 1 and before not in seen:
            errors.append(f"{name}: пункт {clause} повторяется или идёт не по порядку")
        seen.add(clause)
    for reference in re.findall(r"пункт\w* (\d+(?:\.\d+)+)", contract["text"]):
        if reference not in contract["clauses"]:
            errors.append(f"{name}: ссылка на пункт {reference}, которого нет")
    for number, phrase in re.findall(r"(\d+(?: \d{3})*) \(([а-я ]+)\)", contract["text"]):
        if money(number) != in_words(phrase):
            errors.append(f"{name}: {number} и прописью «{phrase}»")
    for rows in contract["tables"]:
        if rows[0][-1] != "Сумма, руб.":
            continue
        *items, total = rows[1:]
        if any(int(r[1]) * money(r[2]) != money(r[3]) for r in items) or sum(money(r[3]) for r in items) != money(total[3]):
            errors.append(f"{name}: таблица с ценами не сходится")
        if not re.search(rf"(?:составляет|цена) [^.]*{total[3]}", contract["text"]):
            errors.append(f"{name}: итог таблицы {total[3]} не назван в договоре")


def calculate(formula):
    def value(node):
        return node.value if isinstance(node, ast.Constant) else OPERATIONS[type(node.op)](value(node.left), value(node.right))
    return f"{round(value(ast.parse(formula, mode='eval').body), 2):,.2f}".replace(",", " ").removesuffix(".00")


def check_quote(where, clause, quote, contract, errors):
    if norm(quote) not in contract["clauses"].get(clause, ""):
        errors.append(f"{where}: цитаты нет в пункте {clause}")
    if not 3 <= len(quote.split()) <= 30:
        errors.append(f"{where}: в цитате {len(quote.split())} слов")


def check_question(item, contract, errors):
    where, clauses, silent = item["id"], item["expected_clauses"], item["kind"] == "no_answer"
    if item["split"] != "test" or item["checked_by_human"] is not False or item["answerable"] == silent or not item["question"].strip():
        errors.append(f"{where}: split, checked_by_human, answerable или вопрос")
    if not item["reference_answer"] or not item["must_include"] or not item["must_not_include"] or bool(item["computed"]) != (item["kind"] == "calc"):
        errors.append(f"{where}: ответ, must_include, must_not_include или computed")
    if silent:
        if clauses or not item["absent_words"]:
            errors.append(f"{where}: вопрос без ответа размечен не как отказ")
        errors += [f"{where}: в договоре есть «{w}»" for w in item["absent_words"] if re.search(rf"(?i)\b{re.escape(w)}", contract["text"])]
        return
    if not clauses or len(clauses) != len(item["expected_quotes"]):
        errors.append(f"{where}: пункты и цитаты")
    for clause, quote in zip(clauses, item["expected_quotes"]):
        check_quote(where, clause, quote, contract, errors)
    counted = set()
    for sum_ in item["computed"]:
        if calculate(sum_["formula"]) != sum_["value"]:
            errors.append(f"{where}: расчёт {sum_['formula']} не даёт {sum_['value']}")
        counted |= numbers(sum_["value"])
        known = numbers(contract["text"] + " " + item["question"]) | {"100"}
        if missing := set(re.findall(r"\d+", sum_["formula"])) - known - {"5", "10"}:
            errors.append(f"{where}: чисел формулы нет в договоре и вопросе: {sorted(missing)}")
    near = set().union(*(numbers(contract["clauses"].get(c, "")) for c in clauses)) | counted
    if missing := numbers(" ".join(item["must_include"])) - near:
        errors.append(f"{where}: чисел из must_include нет в пунктах и расчёте: {sorted(missing)}")
    if missing := numbers(item["reference_answer"]) - counted - numbers(contract["text"] + " " + item["question"]):
        errors.append(f"{where}: чисел ответа нет в договоре, вопросе и расчёте: {sorted(missing)}")


def check_condition(where, entry, item, contract, errors):
    if item["party"] not in PARTIES[entry["type"]] or VERDICTS.get(item["sort"]) != item["verdict"]:
        errors.append(f"{where}: сторона или вердикт")
    if not item["what"] or not item["note"] or item["checked_by_human"] is not False or bool(item["doubt"]) != (item["sort"] == "disputed"):
        errors.append(f"{where}: what, note, doubt или checked_by_human")
    for clause in item["clauses"]:
        check_quote(where, clause, item["quote"], contract, errors)
    for clause in re.findall(r"пункт\w* (\d+(?:\.\d+)+)", item["note"] + item["doubt"]):
        if clause not in contract["clauses"]:
            errors.append(f"{where}: в пояснении пункт {clause}, которого нет")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    questions, risks, provenance = (json.loads(p.read_text(encoding="utf-8")) for p in (QUESTIONS, RISKS, PROVENANCE))
    if "--write-sums" in sys.argv:
        for entry in provenance["files"]:
            entry["sha256"] = sha(ROOT / entry["file"])
        PROVENANCE.write_text(json.dumps(provenance, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    types = {d["doc"]: d["type"] for d in risks["docs"]}
    contracts = {d: read_contract(ROOT / d) for d in types}
    errors = []

    on_disk = {p.relative_to(ROOT).as_posix() for p in FOLDER.iterdir() if p != PROVENANCE}
    if {e["file"] for e in provenance["files"]} != on_disk | {p.relative_to(ROOT).as_posix() for p in (QUESTIONS, RISKS)}:
        errors.append("список файлов в provenance.json")
    errors += [f"{e['file']}: SHA-256 не совпадает" for e in provenance["files"] if sha(ROOT / e["file"]) != e["sha256"]]
    if {q["doc"]: q["type"] for q in questions} != types or Counter(types.values()) != TYPES:
        errors.append("договоры или их типы")
    if Counter(Path(d).suffix for d in types) != {".docx": 5, ".txt": 5}:
        errors.append("форматы: нужно пять DOCX и пять TXT")
    errors += [f"{p.name}: здесь тоже есть договор набора" for p in EVAL.glob("*.json")
               if not p.name.startswith("holdout_3_") and any(d in p.read_text(encoding="utf-8-sig") for d in types)]
    lengths = {Path(d).stem: len(c["text"]) for d, c in contracts.items()}
    errors += [f"{d}: длина {n}" for d, n in lengths.items() if not LENGTH[0] <= n <= LENGTH[1]]
    for doc, contract in contracts.items():
        check_contract(Path(doc).stem, contract, errors)

    if len({q["id"] for q in questions}) != len(questions) or Counter(q["kind"] for q in questions) != KINDS:
        errors.append("ID или число вопросов по видам")
    if set(Counter(q["doc"] for q in questions).values()) != {5}:
        errors.append("на договор нужно пять вопросов")
    for item in questions:
        check_question(item, contracts[item["doc"]], errors)
    conditions = [(d, i) for d in risks["docs"] for i in d["conditions"]]
    for entry, item in conditions:
        check_condition(f"{Path(entry['doc']).stem} {item['clauses'][0]}", entry, item, contracts[entry["doc"]], errors)
    for entry in risks["docs"]:
        sorts = Counter(i["sort"] for i in entry["conditions"])
        if not 2 <= sorts["even"] <= 4 or sorts["harmful"] > 5:
            errors.append(f"{entry['doc']}: условий {dict(sorts)}")
        if len({i["clauses"][0] for i in entry["conditions"]}) != len(entry["conditions"]):
            errors.append(f"{entry['doc']}: пункт записан дважды")

    print(f"договоров {len(types)}: {dict(Counter(types.values()))}, форматы {dict(Counter(Path(d).suffix for d in types))}")
    print(f"длина, знаков: {lengths}")
    print(f"вопросов {len(questions)}: {dict(Counter(q['kind'] for q in questions))}")
    print(f"условий {len(conditions)}: {dict(Counter(i['sort'] for _, i in conditions))}")
    print(f"вредных по сторонам: {dict(Counter(i['party'] for _, i in conditions if i['verdict'] == 'risk'))}")
    print(f"вредных по договорам: { {Path(d['doc']).stem: sum(i['verdict'] == 'risk' for i in d['conditions']) for d in risks['docs']} }")
    if errors:
        print(f"\nОШИБКИ ({len(errors)}):", *errors, sep="\n - ")
        return 1
    print("\nОшибок нет.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
