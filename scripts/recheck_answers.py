"""Сохранённые ответы модели на вопросы через проверку нынешнего кода, без вызова модели и поиска.

    python scripts/recheck_answers.py reports/answers_eval_<…>.json [ещё отчёты] --out reports/answers_recheck.md

В отчёте eval_answers.py лежит ответ модели до проверки (draft) и пункты, на которые она сослалась. Здесь они ещё раз
идут через точные сверки answer_check.py, без повтора. Верен ли ответ по смыслу, скрипт не знает: новые пропущенные
и отклонённые ответы напечатаны целиком, чтобы их прочитал человек.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

from eval_answers import load_document  # noqa: E402
from punkt_v2.answer_check import answer_remarks, attach_named  # noqa: E402
from punkt_v2.source_marks import strip_source_marks  # noqa: E402


def recheck(run: dict, question: str, spans: list[dict]) -> bool:
    """Прошёл бы ответ модели проверку сейчас. spans: все пункты договора."""
    cited = [dict(quote) for quote in run["draft"]["quotes"]]
    seen = [s for s in spans if s.get("clause") in run["found_clauses"]]
    aliases = {f"s{n + 1}": "" for n in range(len(run["found_clauses"]))}
    text, clean = strip_source_marks(run["draft"]["answer"], aliases, "\n".join(s["text"] for s in cited))
    return clean and not answer_remarks(text, question, cited + attach_named(text, cited, seen))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("reports", type=Path, nargs="+")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    table, details, documents = [], [], {}
    for path in args.reports:
        total = before = now = 0
        for row in json.loads(path.read_text(encoding="utf-8"))["rows"]:
            for run in row["runs"]:
                if not run.get("draft") or run["draft"]["status"] == "not_found":
                    continue
                if row["doc"] not in documents:
                    documents[row["doc"]] = load_document(row["doc"])[0]["spans"]
                passes = recheck(run, row["question"], documents[row["doc"]])
                total, before, now = total + 1, before + bool(run["verified"]), now + passes
                if not passes or not run["verified"]:
                    state = "отклонён" if not passes else "теперь проходит"
                    details.append(f"- `{row['id']}`, **{state}**. {row['question']} Ответ модели: {run['draft']['answer']}")
        table.append(f"| [{path.stem}]({path.name}) | {total} | {before} | {now} |")
    lines = ["# Ответы модели через проверку нынешнего кода", "",
             "`scripts/recheck_answers.py`: сохранённые ответы, модель и поиск заново не вызывались. Верность по смыслу скрипт не оценивает.", "",
             "| отчёт | ответов модели | прошли при замере | проходят сейчас |", "|---|---|---|---|", *table, "",
             "## Ответы, которые были или остались отклонены", "", *details]
    args.out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
