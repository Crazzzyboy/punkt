"""Лист для человека по смыслу ответов и сравнение судьи с людьми.

Запуск из корня репозитория:
    python scripts/meaning_review.py build --run reports/answers_eval_qwen3.5-9b_e5.json
    python scripts/meaning_review.py compare
    python scripts/meaning_review.py compare лист_1.md лист_2.md   # два человека: ещё и их согласие между собой

build собирает data/eval/review/meaning_review.md (40 пар) и ключ meaning_key.json. Около
трети ответов намеренно испорчены по meaning_broken.json; в листе об этом сказано общей
фразой, без пометок у самих пар, и вердиктов судьи там нет. Заполненный лист build не
затирает (нужен --force).
compare читает лист, берёт вердикты судьи из reports/meaning_eval_<прогон>.json (настоящие
ответы) и reports/meaning_judge_check.json (испорченные) и считает по каждому критерию:
согласие, каппу Коэна, долю пойманных ошибок (человек «нет» и судья «нет») и долю ложных
придирок (человек «да», судья «нет»). «Не уверен» и пустые ответы в счёт не идут.
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from eval_meaning import CHECK, CRITERIA, KEY, cases_from_run, frac  # noqa: E402

REVIEW = ROOT / "data" / "eval" / "review"
SHEET = REVIEW / "meaning_review.md"
BROKEN = REVIEW / "meaning_broken.json"
REPORT = ROOT / "reports" / "meaning_judge_vs_people"
SIZE = 40
QUESTIONS = {"grounded": "Всё, что сказано в ответе, следует из показанных цитат?",
             "correct": "Ответ верно отвечает на заданный вопрос?"}
HINT = "(да / нет / не уверен):"
INTRO = f"""# Проверка смысла ответов

{SIZE} пар «вопрос и ответ». Часть ответов верная, часть содержит ошибки. По вашим ответам мы узнаем, можно ли доверять автоматической проверке. Время: около 40 минут.

Как заполнять:

1. Прочитайте вопрос, ответ и цитаты.
2. После двоеточия в каждой из двух строк напишите **да**, **нет** или **не уверен**.
3. Первый вопрос только про цитаты: если в ответе есть хоть одно утверждение, которого нет в цитатах, пишите «нет», даже если оно похоже на правду. Полнота здесь не важна.
4. Второй вопрос про пользу: верно ли человек поймёт договор по этому ответу и получил ли он ответ на всё, о чём спросил. Если цитат мало, загляните в договор, файл указан.

Отвечайте сами, без подсказки ИИ. Другие файлы `meaning_…` в этой папке и отчёты `reports/meaning_…` до конца проверки не открывайте. Готовый лист сохраните на том же месте, затем `python scripts/meaning_review.py compare`.
"""


# --- Сборка листа ------------------------------------------------------------------

def build_items(cases: list[dict], broken: list[dict], docs: dict[str, str], size: int = SIZE, seed: int = 28) -> list[dict]:
    """40 случаев: испорченные по списку и настоящие. Вопрос, у которого взяли чужой ответ,
    в лист не попадает: одинаковый текст в двух местах выдал бы порчу."""
    by_id = {c["id"]: c for c in cases}
    donors = {b["from"] for b in broken if "from" in b}
    missing = ({b["id"] for b in broken} | donors) - by_id.keys()
    if missing:
        raise SystemExit(f"В прогоне нет ответа модели на вопросы: {', '.join(sorted(missing))}")
    items = []
    for b in broken:
        source = by_id[b["from"]] if "from" in b else by_id[b["id"]] | {"answer": b["answer"]}
        items.append({"id": b["id"], "doc": docs[b["id"]], "question": by_id[b["id"]]["question"],
                      "answer": source["answer"], "quotes": source["quotes"], "broken": b["kind"], "breaks": b["breaks"]})
    used = {b["id"] for b in broken} | donors
    rest = [c for c in cases if c["id"] not in used]
    chooser = random.Random(seed)
    if len(rest) < size - len(items):
        raise SystemExit("Настоящих ответов в прогоне не хватает на лист.")
    items += [{"id": c["id"], "doc": docs[c["id"]], "question": c["question"], "answer": c["answer"],
               "quotes": c["quotes"], "broken": None, "breaks": []} for c in chooser.sample(rest, size - len(items))]
    chooser.shuffle(items)
    return [{"n": n} | item for n, item in enumerate(items, 1)]


def render_sheet(items: list[dict]) -> str:
    lines = [INTRO]
    for item in items:
        lines += [f"## {item['n']}", "", f"**Вопрос:** {item['question']}", "",
                  f"**Ответ:** {' '.join(item['answer'].split())}", "", "**Цитаты:**", ""]
        for quote in item["quotes"]:
            lines += [f"> **{'п. ' + quote['clause'] if quote['clause'] else 'без номера'}.** "
                      + " ".join(quote["text"].split()), ">"]
        lines[-1] = ""
        lines += [f"Договор: `{item['doc']}`", ""] + [f"- {text} {HINT} " for text in QUESTIONS.values()] + [""]
    return "\n".join(lines)


# --- Чтение листа и сравнение --------------------------------------------------------

def parse_sheet(text: str) -> dict[int, dict[str, bool | None]]:
    """Ответы человека: номер пары → {критерий: да/нет, None для «не уверен» и пустого}."""
    answers: dict[int, dict[str, bool | None]] = {}
    for part in re.split(r"(?m)^## (?=\d+\s*$)", text)[1:]:
        number = int(re.match(r"\d+", part)[0])
        answers[number] = {}
        for criterion, question in QUESTIONS.items():
            match = re.search(re.escape(question + " " + HINT) + r"[ \t]*(.*)", part)
            if match is None:
                raise SystemExit(f"Пара {number}: строка «{question}» изменена, ответ не прочитать.")
            word = match[1].strip().strip("*_.").lower()
            if word not in ("", "да", "нет", "не уверен", "не уверена"):
                raise SystemExit(f"Пара {number}: непонятный ответ «{match[1].strip()}», нужно да, нет или не уверен.")
            answers[number][criterion] = {"да": True, "нет": False}.get(word)
    return answers


def kappa(pairs: list[tuple[bool, bool]]) -> float | None:
    """Каппа Коэна: согласие сверх случайного. None, если обе стороны ставили одно и то же."""
    if not pairs:
        return None
    n = len(pairs)
    observed = sum(a == b for a, b in pairs) / n
    first, second = sum(a for a, _ in pairs) / n, sum(b for _, b in pairs) / n
    expected = first * second + (1 - first) * (1 - second)
    return None if expected == 1 else round((observed - expected) / (1 - expected), 3)


def agreement(pairs: list[tuple[bool, bool]]) -> dict:
    """pairs: (человек, судья). Ошибка: человек сказал «нет»."""
    return {"agree": {"yes": sum(a == b for a, b in pairs), "total": len(pairs)}, "kappa": kappa(pairs),
            "caught": {"yes": sum(not a and not b for a, b in pairs), "total": sum(not a for a, _ in pairs)},
            "nitpicks": {"yes": sum(a and not b for a, b in pairs), "total": sum(a for a, _ in pairs)}}


def judge_verdicts(key: dict) -> dict[int, dict]:
    """Вердикты судьи к парам листа: испорченные из проверки судьи, настоящие из прогона.
    Текст ответа сверяется: вердикт чужого прогона к листу не относится."""
    run = json.loads((ROOT / "reports" / key["run"].replace("answers_eval", "meaning_eval")).read_text(encoding="utf-8"))
    check = json.loads(CHECK.with_name(CHECK.name + ".json").read_text(encoding="utf-8"))
    real, spoiled = ({r["id"]: r for r in source["rows"]} for source in (run, check))
    verdicts = {}
    for item in key["items"]:
        row = (spoiled if item["broken"] else real).get(item["id"])
        if row is None or row["answer"] != item["answer"]:
            raise SystemExit(f"Пара {item['n']}: нет вердикта судьи на этот текст ответа, повторите scripts/eval_meaning.py.")
        verdicts[item["n"]] = {c: row[c]["verdict"] for c in CRITERIA}
    return verdicts


def compare(people: dict[int, dict], judge: dict[int, dict]) -> dict:
    result = {}
    for criterion in CRITERIA:
        pairs = [(people[n][criterion], judge[n][criterion]) for n in judge
                 if people.get(n, {}).get(criterion) is not None and judge[n][criterion] is not None]
        result[criterion] = agreement(pairs) | {
            "skipped": sum(people.get(n, {}).get(criterion) is None for n in judge),
            "disagree": [n for n in judge if None not in (people.get(n, {}).get(criterion), judge[n][criterion])
                         and people[n][criterion] != judge[n][criterion]]}
    return result


def shown(value: float | None) -> str:
    return "не считается" if value is None else f"{value:.2f}"


def write_md(sheets: list[dict], people: dict | None, path: Path) -> None:
    lines = ["# Судья против людей", "", f"Скрипт `scripts/meaning_review.py compare`, {time.strftime('%Y-%m-%d %H:%M')}. "
             "Пойманная ошибка: человек и судья сказали «нет». Ложная придирка: человек сказал «да», судья «нет». "
             "«Не уверен» и пустые ответы в счёт не вошли.", ""]
    for sheet in sheets:
        lines += [f"## {sheet['name']}", "", "| критерий | согласие | каппа Коэна | поймано ошибок | ложных придирок "
                  "| без ответа | разошлись в парах |", "|---|---|---|---|---|---|---|"]
        for c, title in CRITERIA.items():
            r = sheet["result"][c]
            lines.append(f"| {title} | {frac(r['agree'])} | {shown(r['kappa'])} | {frac(r['caught'])} | {frac(r['nitpicks'])} | "
                         f"{r['skipped']} | {', '.join(map(str, r['disagree'])) or 'нет'} |")
        lines.append("")
    if people:
        lines += ["## Два человека между собой", "", "| критерий | согласие | каппа Коэна |", "|---|---|---|"]
        lines += [f"| {CRITERIA[c]} | {frac(r['agree'])} | {shown(r['kappa'])} |" for c, r in people.items()] + [""]
    path.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Лист для человека и согласие судьи с людьми.")
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build")
    build.add_argument("--run", type=Path, required=True)
    build.add_argument("--force", action="store_true", help="пересобрать, даже если лист уже заполняют")
    check = commands.add_parser("compare")
    check.add_argument("sheets", nargs="*", type=Path, default=[SHEET])
    args = parser.parse_args()
    if args.command == "build":
        if SHEET.is_file() and not args.force and any(
                v is not None for a in parse_sheet(SHEET.read_text(encoding="utf-8")).values() for v in a.values()):
            sys.exit("Лист уже заполняют. Чтобы пересобрать и потерять ответы, добавьте --force.")
        report = json.loads(args.run.read_text(encoding="utf-8"))
        items = build_items(cases_from_run(report), json.loads(BROKEN.read_text(encoding="utf-8"))["items"],
                            {r["id"]: r["doc"] for r in report["rows"]})
        KEY.write_text(json.dumps({"about": "Ключ к meaning_review.md: до заполнения листа не открывать.",
                                   "run": args.run.name, "items": items}, ensure_ascii=False, indent=1) + "\n",
                       encoding="utf-8", newline="\n")
        SHEET.write_text(render_sheet(items), encoding="utf-8", newline="\n")
        print(f"Лист: {len(items)} пар, испорчено {sum(bool(i['broken']) for i in items)}.")
        return
    filled = [(path, parse_sheet(path.read_text(encoding="utf-8"))) for path in args.sheets]
    if not any(v is not None for _, answers in filled for a in answers.values() for v in a.values()):
        sys.exit("Лист ещё не заполнен: сравнивать не с чем.")
    judge = judge_verdicts(json.loads(KEY.read_text(encoding="utf-8")))
    sheets = [{"name": path.name, "result": compare(answers, judge)} for path, answers in filled]
    people = None
    if len(filled) == 2:
        (_, one), (_, two) = filled
        people = {c: agreement([(one[n][c], two[n][c]) for n in one.keys() & two.keys()
                                if None not in (one[n][c], two[n][c])]) for c in CRITERIA}
    write_md(sheets, people, REPORT.with_name(REPORT.name + ".md"))
    print(REPORT.with_name(REPORT.name + ".md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
