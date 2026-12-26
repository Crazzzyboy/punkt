"""Две модели рядом по готовым отчётам: без сети и без вызовов модели.

    python scripts/compare_models.py reports/final_eval_final.json reports/final_eval_server_<модель>_final.json
    python scripts/compare_models.py reports/final_eval_final.json Результат_проверки_server_<модель>.json --out reports/compare.md

Принимает сводку final_eval.py (отчёты частей лежат рядом с ней) и файл сокомандника от team_check.py (отчёты
внутри). Сравниваются только части, которые есть у обеих, и только записи, измеренные у обеих: иначе сбой сети
у одной модели выглядел бы как её ошибка. Последний столбец показывает, на скольких записях модели разошлись.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import types_sets  # noqa: E402

READY = ("done", "incomplete", "limit")


def load(path: Path) -> dict:
    """{model, code, titles: {часть: название}, reports: {часть: отчёт}}"""
    data = json.loads(path.read_text(encoding="utf-8"))
    inside = data.get("reports")  # файл сокомандника
    summary = data["summary"] if inside is not None else data
    if not summary:
        raise SystemExit(f"{path.name}: здесь только проба, сравнивать нечего. Нужен полный замер.")
    parts = [p for p in summary["parts"] if p["status"] in READY and p["report"]]
    reports = inside if inside is not None else {
        p["part"]: json.loads((path.parent / p["report"]).with_suffix(".json").read_text(encoding="utf-8")) for p in parts}
    return {"model": summary["model"], "code": summary["code"], "titles": {p["part"]: p["title"] for p in parts}, "reports": reports}


def answers(row: dict) -> tuple:
    run, yes = row["runs"][0], row["answerable"]
    return row["id"], {"прошли проверки кодом": run["passed"],
                       "процитированы все нужные пункты": run["recall"] == 1 if yes else None,
                       "честный отказ, когда ответа нет": None if yes else run["refused"],
                       "ответ модели годен по форме": not run["final_model_error"]}


def risks(row: dict) -> tuple:
    return (row["doc"], row["topic"]), {"найден риск": row["shown"] if row["gold"] == "risk" else None,
                                        "нет ложной тревоги": not row["shown"] if row["gold"] == "no_risk" else None,
                                        "ответ модели годен по форме": not str(row["reason"]).startswith("model_error")}


def fields(row: dict) -> tuple:
    return (row["doc"], row["key"]), {"«есть или нет» верно": row["found_ok"], "точный статус": row["status_ok"],
                                      "верный пункт": row["clause_ok"],
                                      "ответ модели годен по форме": not str(row["reason"]).startswith("model_error")}


VIEWS = {"answers": answers, "risks": risks, "fields": fields}


def compare(one: dict, two: dict) -> list[dict]:
    """Строка на часть и показатель: верных у каждой из общих записей и на скольких лучше только одна."""
    table = []
    for part, title in one["titles"].items():
        view = VIEWS.get(part.partition("_")[0])  # смысл ответов оценивает судья, у своего сервера его нет
        if view is None or part not in two["titles"]:
            continue
        first, second = ({key: marks for row in side["reports"][part]["rows"] if not row.get("fault") for key, marks in [view(row)]}
                         for side in (one, two))
        shared = [k for k in first if k in second]
        for name in next(iter(first.values()), {}):
            pairs = [(bool(first[k][name]), bool(second[k][name])) for k in shared if None not in (first[k][name], second[k][name])]
            if pairs:
                table.append({"part": title, "metric": name, "n": len(pairs), "one": sum(a for a, _ in pairs), "two": sum(b for _, b in pairs),
                              "only_one": sum(a and not b for a, b in pairs), "only_two": sum(b and not a for a, b in pairs)})
    return table


def render(one: dict, two: dict, table: list[dict]) -> str:
    lines = ["# Сравнение двух моделей", "",
             f"А: {one['model']}, код `{one['code']}`. Б: {two['model']}, код `{two['code']}`. Скрипт `scripts/compare_models.py`.", "",
             "| часть | показатель | А | Б | верно только у А / только у Б |", "|---|---|---|---|---|"]
    lines += [f"| {r['part']} | {r['metric']} | {r['one']}/{r['n']} | {r['two']}/{r['n']} | {r['only_one']} / {r['only_two']} |" for r in table]
    return "\n".join(lines + ["", "Сравнены только записи, измеренные у обеих моделей. Наборы маленькие и прогон один, поэтому разница в "
                              "один-два ответа ничего не доказывает. Промпты настраивали под qwen3.5-9b: другой модели они могут подходить хуже. "
                              "Проверки кодом не говорят, верен ли ответ по смыслу."]) + "\n"


def main() -> None:
    types_sets.utf8_output()
    parser = argparse.ArgumentParser(description="Таблица сравнения двух моделей из готовых отчётов.")
    parser.add_argument("one", type=Path, help="сводка или файл сокомандника, модель А")
    parser.add_argument("two", type=Path, help="то же, модель Б")
    parser.add_argument("--out", type=Path, default=None, help="записать таблицу ещё и в файл .md")
    options = parser.parse_args()
    one, two = load(options.one), load(options.two)
    if not (table := compare(one, two)):
        sys.exit("Общих частей нет: сравнивать нечего.")
    text = render(one, two, table)
    print(text)
    if options.out:
        options.out.write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
