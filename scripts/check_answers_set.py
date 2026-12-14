#!/usr/bin/env python3
"""Самопроверка эталонных ответов data/eval/answers_v2.json.

Только стандартная библиотека. Запуск из корня репозитория:
    python scripts/check_answers_set.py [путь_к_answers.json]

Проверяется:
- ровно те же ID, что в retrieval_v2.json и retrieval_labor.json (без пропусков,
  лишних и повторов);
- у каждой записи заполнены reference_answer, must_include (1-4), must_not_include
  (0-3 для вопросов с ответом, 1-3 для вопросов без ответа), notes, checked_by_human;
- у вопроса без ответа reference_answer говорит «в договоре об этом не сказано»,
  а must_include равен ["нет в договоре"]; у вопроса с ответом такого отказа нет;
- в reference_answer не больше трёх предложений, в текстовых полях нет длинных тире;
- каждое число из must_include встречается в тексте ожидаемых пунктов
  (разбор пунктов берётся из scripts/check_retrieval_set.py);
- notes вопросов из листа data/eval/review/labeling_review.md начинаются со слов
  «ждёт решения владельца». Блоки листа, ID которых нет в наборах вопросов (спорные
  записи эталона условий, fields_v2.json), здесь не проверяются.
Код выхода 0, если ошибок нет, иначе 1.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_retrieval_set as crs  # noqa: E402

ANSWERS = ROOT / "data" / "eval" / "answers_v2.json"
SETS = (ROOT / "data" / "eval" / "retrieval_v2.json",
        ROOT / "data" / "eval" / "retrieval_labor.json")
REVIEW_FILE = ROOT / "data" / "eval" / "review" / "labeling_review.md"
NO_ANSWER_FACT = "нет в договоре"
NO_ANSWER_MARK = "не сказано"
OWNER_MARK = "ждёт решения владельца"
FIELDS = ("id", "reference_answer", "must_include", "must_not_include", "notes",
          "checked_by_human")
NUMBER = re.compile(r"\d{1,3}(?:[  ]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?")
SENTENCE_END = re.compile(r"[.!?](?:\s|$)")


def numbers(text):
    """Числа из текста в нормальном виде: без пробелов, без ведущих нулей."""
    result = set()
    for token in NUMBER.findall(text):
        token = re.sub(r"\s", "", token)
        if not re.search(r"[.,]", token):
            token = token.lstrip("0") or "0"
        result.add(token)
    return result


def review_ids():
    """ID блоков листа проверки разметки: «## 3. guard_keep_documents»."""
    if not REVIEW_FILE.is_file():
        return set()
    text = REVIEW_FILE.read_text(encoding="utf-8-sig")
    return set(re.findall(r"^## \d+\. (\w+)", text, re.M))


def check_item(item, question, errors):
    iid = item.get("id", "?")

    def err(msg):
        errors.append(f"{iid}: {msg}")

    for f in FIELDS:
        if f not in item:
            err(f"нет поля {f}")
    if any(f not in item for f in FIELDS):
        return
    ref, inc, exc = item["reference_answer"], item["must_include"], item["must_not_include"]
    if not isinstance(ref, str) or not ref.strip():
        err("пустой reference_answer")
        return
    if not (isinstance(inc, list) and isinstance(exc, list)
            and all(isinstance(s, str) and s.strip() for s in inc + exc)):
        err("must_include и must_not_include должны быть списками непустых строк")
        return
    if not isinstance(item["notes"], str):
        err("notes должно быть строкой")
    if item["checked_by_human"] is not False:
        err("checked_by_human должно быть false")
    if not 1 <= len(inc) <= 4:
        err(f"must_include: {len(inc)} пунктов, нужно 1-4")
    if len(SENTENCE_END.findall(ref)) > 3:
        err("в reference_answer больше трёх предложений")
    for text in [ref, item["notes"]] + inc + exc:
        if "—" in text or "–" in text:
            err(f"длинное тире в тексте: {text[:60]}")

    if not question["answerable"]:
        if inc != [NO_ANSWER_FACT]:
            err(f"у вопроса без ответа must_include должен быть [{NO_ANSWER_FACT!r}]")
        if NO_ANSWER_MARK not in ref:
            err("у вопроса без ответа нет честного отказа («в договоре об этом не сказано»)")
        if not 1 <= len(exc) <= 3:
            err(f"must_not_include: {len(exc)} пунктов, нужно 1-3 для вопроса без ответа")
        return

    if NO_ANSWER_FACT in inc or NO_ANSWER_MARK in ref:
        err("у вопроса с ответом есть отказ")
    if len(exc) > 3:
        err(f"must_not_include: {len(exc)} пунктов, нужно 0-3")
    doc = ROOT / question["doc"]
    by_clause = crs.clause_texts(doc, crs.read_text(doc)) or {}
    clause_text = " ".join(t for c in question["expected_clauses"] for t in by_clause.get(c, []))
    if not clause_text:
        err("не найден текст ожидаемых пунктов")
        return
    available = numbers(clause_text)
    for fact in inc:
        for num in numbers(fact):
            if num not in available:
                err(f"число {num} из «{fact}» не встречается в ожидаемых пунктах")


def main():
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else ANSWERS
    items = json.loads(path.read_text(encoding="utf-8-sig"))
    questions = {}
    for s in SETS:
        for q in json.loads(s.read_text(encoding="utf-8-sig")):
            questions[q["id"]] = q

    errors = []
    seen = {}
    for item in items:
        iid = item.get("id")
        seen[iid] = seen.get(iid, 0) + 1
    for iid, n in seen.items():
        if n > 1:
            errors.append(f"{iid}: ID повторяется {n} раза")
        if iid not in questions:
            errors.append(f"{iid}: такого вопроса нет в наборах")
    for iid in questions:
        if iid not in seen:
            errors.append(f"{iid}: нет записи в эталонах")
    for item in items:
        if item.get("id") in questions:
            check_item(item, questions[item["id"]], errors)

    sheet = review_ids()
    flagged = {iid for iid in sheet if iid in questions}
    by_id = {i.get("id"): i for i in items}
    for iid in sorted(flagged):
        note = by_id.get(iid, {}).get("notes", "")
        if not str(note).startswith(OWNER_MARK):
            errors.append(f"{iid}: вопрос из labeling_review.md, notes должны начинаться со слов «{OWNER_MARK}»")

    disputed = sum(str(i.get("notes", "")).startswith(OWNER_MARK) for i in items)
    print(f"Записей: {len(items)} (вопросов в наборах: {len(questions)})")
    print(f"с ответом: {sum(q['answerable'] for q in questions.values())}, "
          f"без ответа: {sum(not q['answerable'] for q in questions.values())}")
    print(f"с пометкой «{OWNER_MARK}»: {disputed} "
          f"(в labeling_review.md вопросов этого набора: {len(flagged) if sheet else 'файла нет'}; "
          f"остальные блоки листа: {len(sheet - flagged)})")
    if errors:
        print(f"\nОШИБКИ ({len(errors)}):")
        for e in errors:
            print(" -", e)
        return 1
    print("\nОшибок нет.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
