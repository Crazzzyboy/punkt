#!/usr/bin/env python3
"""Нынешние ответы на вопросы (A) против новой версии (G) и новой версии со второй проверкой (D) на одном наборе.

    python scripts/compare_answers.py run --set набор.json --docs-root папка --work папка --env ../punkt/.env --max-rub 100
    python scripts/compare_answers.py decide --set набор.json --work папка      # когда в оценки.json стоят оценки

run: каждая версия берётся из своего коммита (VERSIONS) и отвечает на все вопросы по три раза. В одном повторе версии
начинают с одного и того же первого ответа модели, поэтому разница между ними только в проверке. Одинаковый запрос второй
раз не оплачивается, и прерванный запуск продолжается с того же места. В папке --work остаются:
- лист.md: все разные ответы по вопросам, без имени версии, рядом эталон; порядок по хэшу;
- оценки.json: по строке на ответ, сюда вписывают «верно» или «неверно»;
- answers_<версия>.json: полные ответы с именами версий. До оценки их не открывать.
decide: средние по версиям и вывод по правилу data/eval/answers_choice_rule.md. Без всех оценок не считает.

Набор: список записей с полями id, doc, question, answerable, expected_clauses, reference_answer (как holdout_questions.json);
doc считается от --docs-root. Настоящие договоры (data/real) отправить нельзя. Верность решает тот, кто читает лист."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import pickle
import subprocess
import sys
import threading
import time
import zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODEL, CLOUD, REPEATS = "qwen3.5-9b", "aitunnel", 3
VERSIONS = {"A": ("7409678", False), "G": ("6b6bb15", False), "D": ("6b6bb15", True), "C": ("178f8f0", False)}  # коммит, вторая проверка моделью
# Правило решения: data/eval/answers_choice_rule.md. Записано до запуска, после него не меняется.
MORE_RIGHT, MORE_WRONG, LESS_HONEST = 2, 1, 1
CALC_RIGHT, CALC_WRONG, CALC_HONEST = 2, -2, 1  # C (калькулятор) против G: data/eval/answers_calc_rule.md
RIGHT, WRONG, HONEST, LOST = "верный", "неверный", "честное нет", "только пункты"


def read(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write(path: Path, value) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


# --- Одна версия: отдельный процесс, punkt_v2 и app берутся из её папки -----------------

class Saved:
    """Ответы модели на диске: тот же запрос в том же повторе второй раз не оплачивается. Рядом токены и секунды."""

    def __init__(self, inner, folder: Path, cloud_fault):
        self.inner, self.folder, self.cloud_fault = inner, folder, cloud_fault
        self.provider, self.name = inner.provider, inner.name
        self.locks, self.guard = {}, threading.Lock()
        folder.mkdir(parents=True, exist_ok=True)

    def answer(self, schema, system, prompt, log):
        from punkt_v2.model_boundary import ModelBoundaryError
        shape = json.dumps(schema.model_json_schema(), ensure_ascii=False, sort_keys=True)
        path = self.folder / (hashlib.sha256("\0".join((shape, system, prompt)).encode()).hexdigest() + ".json")
        with self.guard:
            lock = self.locks.setdefault(path.name, threading.Lock())
        with lock:
            if path.is_file():
                saved = read(path)
            else:
                started, saved = time.monotonic(), {}
                try:
                    saved["reply"] = self.inner.answer(schema, system, prompt).model_dump()
                except ModelBoundaryError as exc:
                    if self.cloud_fault(exc.code):  # сеть, лимит, потолок расходов: это не ответ модели
                        raise
                    saved.update(error=exc.code, retryable=exc.retryable, hint=exc.hint)
                saved.update(usage=dict(self.inner.last_usage), seconds=round(time.monotonic() - started, 2))
                tmp = path.with_suffix(".tmp")
                tmp.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
                tmp.replace(path)
        log.append({"kind": schema.__name__, **saved["usage"], "seconds": saved["seconds"], "error": saved.get("error")})
        if "error" in saved:
            raise ModelBoundaryError(saved["error"], retryable=saved["retryable"], hint=saved.get("hint", ""))
        return schema.model_validate(saved["reply"])


class Logged:
    """Одна пара «вопрос, повтор»: свой счёт вызовов."""

    def __init__(self, inner: Saved):
        self.inner, self.provider, self.name, self.calls = inner, inner.provider, inner.name, []

    def answer(self, schema, system, prompt):
        return self.inner.answer(schema, system, prompt, self.calls)


class Offline:
    """Без сети и денег: только сохранённые ответы, недостающий ответ останавливает вопрос."""

    provider, name, last_usage = "stub", MODEL, {}

    def answer(self, *_):
        from punkt_v2.model_boundary import ModelBoundaryError
        raise ModelBoundaryError("model_connection_error")


def one_version(args) -> None:
    root, work = Path(args.root), Path(args.work)
    sys.path[:0] = [str(root), str(root / "scripts")]
    import eval_answers
    import types_sets
    from punkt_v2.model_boundary import OpenDataRegistry
    from punkt_v2.qa_graph import build_qa_graph
    from punkt_v2.retrieval import E5Encoder, E5Search
    from punkt_v2.settings import ensure_reading_font
    ensure_reading_font()
    eval_answers.ROOT = Path(args.docs_root).resolve()
    encoder = E5Encoder().load_now()
    if encoder.state != "ready":
        sys.exit(f"e5 недоступен: {encoder.message}")
    retriever, items, docs = E5Search(encoder, work / "e5"), read(args.set), {}
    (work / "docs").mkdir(exist_ok=True)
    for name in dict.fromkeys(i["doc"] for i in items):
        saved = work / "docs" / (hashlib.sha256(name.encode()).hexdigest()[:16] + ".pkl")
        if not saved.is_file():
            saved.write_bytes(pickle.dumps(eval_answers.load_document(name)[0]))
        docs[name] = pickle.loads(saved.read_bytes())
        retriever.build_index(docs[name])
    cloud = Offline() if args.offline else types_sets.cloud_model(CLOUD, MODEL, ledger=work / "spending.sqlite3", max_rub=args.max_rub)
    models = [Saved(cloud, work / f"replies_{n}", types_sets.cloud_fault) for n in range(args.repeats)]
    options = {"review": True} if args.review else {}

    def ask(job) -> dict:
        item, n = job
        model = Logged(models[n])
        state = build_qa_graph(model, OpenDataRegistry(frozenset(), any_document=True), retriever=retriever, **options).invoke(
            {"question": item["question"], "document": docs[item["doc"]]})
        answer = state["answer"]
        return {"id": item["id"], "repeat": n, "mode": answer["mode"], "answer": answer["answer"], "doubt": answer.get("doubt"),
                "clauses": [c.get("clause", "") for c in answer["citations"]], "limitations": answer["limitations"],
                "draft": state.get("draft"), "calculation": state.get("calculation"), "error": state.get("model_error"), "calls": model.calls}
    with ThreadPoolExecutor(args.workers) as pool:
        rows = list(pool.map(ask, [(i, n) for n in range(args.repeats) for i in items]))
    write(work / f"answers_{args.one}.json", rows)
    faults = [r["id"] for r in rows if types_sets.cloud_fault(r["error"])]
    calls = [c for r in rows for c in r["calls"]]
    print(f"{args.one}: ответов {len(rows)}, вызовов на ответ {len(calls) / len(rows):.2f}, "
          f"секунд {sum(c['seconds'] for c in calls) / len(rows):.1f}, без ответа модели {len(faults)}", flush=True)
    if faults:
        sys.exit(f"Нет ответа из-за сети, облака или потолка расходов: {', '.join(sorted(set(faults)))}. Запустите ту же команду ещё раз.")


# --- Лист для чтения вслепую и вывод ----------------------------------------------------

def shown(row: dict) -> str:
    """Что увидел человек."""
    if row["mode"] == "llm":
        return row["answer"]
    return "[МОДЕЛЬ СОМНЕВАЕТСЯ] " + row["doubt"] if row["doubt"] else f"[{LOST}]"


def key(row: dict) -> str:
    clauses = sorted(set(row["clauses"])) if row["mode"] == "llm" else ""
    return hashlib.sha256(f"{row['id']}|{shown(row)}|{clauses}".encode()).hexdigest()[:8]


def grade(row: dict, item: dict, grades: dict[str, str]) -> str:
    if shown(row) == f"[{LOST}]":
        return LOST if item["answerable"] else HONEST
    if grades[key(row)] == "неверно":
        return WRONG
    return RIGHT if item["answerable"] else HONEST


def write_sheet(items: list[dict], rows: list[dict], work: Path) -> int:
    answers: dict[str, dict[str, dict]] = {}
    for row in rows:
        if shown(row) != f"[{LOST}]":
            answers.setdefault(row["id"], {})[key(row)] = row
    lines = ["# Лист для чтения вслепую", "",
             "Какая версия ответила, здесь не видно. Оценку впишите в `оценки.json`: «верно» или «неверно».", "",
             "- Неверно и тогда, когда названа одна сторона спора, не поправлена ошибка в вопросе или придумано противоречие.",
             "- Вопрос без ответа в договоре: верно, если сказано, что в договоре этого нет.",
             "- Побочная подробность эталона, о которой не спрашивали, не обязательна.", ""]
    for item in items:
        if item["id"] in answers:
            lines += [f"## {item['id']}. {item['question']}", "", f"Эталон: {item.get('reference_answer') or 'нет'} Пункты: {', '.join(item['expected_clauses']) or 'нет'}.", ""]
            lines += [f"- `{k}` {' '.join(shown(row).split())} (п. {', '.join(sorted(set(filter(None, row['clauses'])))) or 'нет'})" for k, row in sorted(answers[item["id"]].items())]
            lines.append("")
    (work / "лист.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")
    old = read(work / "оценки.json") if (work / "оценки.json").is_file() else {}
    keys = [k for found in answers.values() for k in sorted(found)]
    write(work / "оценки.json", {k: old.get(k, "") for k in keys})
    return len(keys)


def averages(items: list[dict], rows: list[dict], grades: dict[str, str]) -> dict:
    by_id, repeats = {i["id"]: i for i in items}, sorted({r["repeat"] for r in rows})
    tables = [Counter(grade(r, by_id[r["id"]], grades) for r in rows if r["repeat"] == n) for n in repeats]
    return {name: [t[name] for t in tables] for name in (RIGHT, WRONG, LOST, HONEST)}


def mean(values: list[int]) -> float:
    return sum(values) / len(values)


def take_new(old: dict, new: dict, base: str = "A", right: int = MORE_RIGHT, wrong: int = MORE_WRONG, honest: int = LESS_HONEST) -> dict[str, bool]:
    """Три условия правила; новая версия берётся, если выполнены все."""
    e = 1e-9
    return {f"верных не меньше, чем у {base} плюс {right}": mean(new[RIGHT]) + e >= mean(old[RIGHT]) + right,
            f"неверных не больше, чем у {base} {'плюс' if wrong >= 0 else 'минус'} {abs(wrong)}": mean(new[WRONG]) - e <= mean(old[WRONG]) + wrong,
            f"честных «нет» не меньше, чем у {base} минус {honest}": mean(new[HONEST]) + e >= mean(old[HONEST]) - honest}


def decide(args) -> None:
    work, items = Path(args.work), read(args.set)
    grades = read(work / "оценки.json")
    bad = [k for k, v in grades.items() if v not in ("верно", "неверно")]
    if bad:
        sys.exit(f"Не оценено {len(bad)} из {len(grades)}: {', '.join(bad[:10])}. Впишите «верно» или «неверно».")
    found = {}
    print(f"Вопросов {len(items)}, с ответом в договоре {sum(i['answerable'] for i in items)}. По повторам и в среднем:")
    for name in VERSIONS:
        if (work / f"answers_{name}.json").is_file():
            rows = read(work / f"answers_{name}.json")
            found[name], calls = averages(items, rows, grades), [c for r in rows for c in r["calls"]]
            print(f"{name}: " + "; ".join(f"{k} {', '.join(map(str, v))} (в среднем {mean(v):.1f})" for k, v in found[name].items())
                  + f"; вызовов {len(calls) / len(rows):.2f}, секунд {sum(c['seconds'] for c in calls) / len(rows):.1f}")
    if "C" in found and "G" in found:
        for part in dict.fromkeys(i["set"] for i in items if "set" in i):  # несколько наборов в одном листе
            ids = [i for i in items if i.get("set") == part]
            for name in ("G", "C"):
                rows = [r for r in read(work / f"answers_{name}.json") if r["id"] in {i["id"] for i in ids}]
                print(f"  {part}, {name}: " + "; ".join(f"{k} {mean(v):.1f}" for k, v in averages(ids, rows, grades).items()))
        checks = take_new(found["G"], found["C"], "G", CALC_RIGHT, CALC_WRONG, CALC_HONEST)
        print("\nC против G:\n" + "\n".join(f"- {'да ' if ok else 'НЕТ'} {text}" for text, ok in checks.items()))
        print("\nРЕШЕНИЕ: " + ("берём C." if all(checks.values()) else "остаётся G."))
        return
    for name in found:
        if name != "A":
            checks = take_new(found["A"], found[name])
            print(f"\n{name} против A:\n" + "\n".join(f"- {'да ' if ok else 'НЕТ'} {text}" for text, ok in checks.items()))
    print("\nРЕШЕНИЕ: " + ("берём G." if all(take_new(found["A"], found["G"]).values()) else "оставляем A."))


def prepare(name: str, commit: str, work: Path) -> Path:
    """Код версии из коммита: в рабочей копии могут быть незаписанные правки."""
    commit = subprocess.run(["git", "rev-parse", commit], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()
    folder = work / f"code_{commit[:10]}"
    if not folder.is_dir():
        data = subprocess.run(["git", "archive", "--format=zip", commit, "app", "punkt_v2", "scripts", "data"], cwd=ROOT, check=True, capture_output=True).stdout
        zipfile.ZipFile(io.BytesIO(data)).extractall(folder)
    print(f"{name}: коммит {commit[:10]}", flush=True)
    return folder


def run(args) -> None:
    work, items = Path(args.work).resolve(), read(args.set)
    work.mkdir(parents=True, exist_ok=True)
    for item in items:
        path = Path(args.docs_root, item["doc"]).resolve()
        if "real" in path.parts or not path.is_file():
            sys.exit(f"Договор нельзя отправить или его нет: {item['doc']}")
    env = {**os.environ, "PYTHONUTF8": "1"}
    if not args.offline:
        sys.path.insert(0, str(ROOT))
        from punkt_v2.models import CLOUDS, read_dotenv_value
        variable = CLOUDS[CLOUD].key_variable
        env[variable] = read_dotenv_value(variable, args.env) or sys.exit(f"В {args.env} нет {variable}.")
    roots = dict(pair.split("=", 1) for pair in args.root)
    for name in args.versions.split(","):
        commit, review = VERSIONS[name]
        root = Path(roots[name]).resolve() if name in roots else prepare(name, commit, work)
        command = [sys.executable, __file__, "one", "--one", name, "--root", root, "--set", args.set, "--docs-root", args.docs_root, "--work", work,
                   "--repeats", args.repeats, "--workers", args.workers, "--max-rub", args.max_rub, *(["--review"] if review else []), *(["--offline"] if args.offline else [])]
        if subprocess.run([str(part) for part in command], env=env).returncode:
            sys.exit(f"Версия {name} не закончена.")
    rows = [r for name in VERSIONS if (work / f"answers_{name}.json").is_file() for r in read(work / f"answers_{name}.json")]
    print(f"Разных ответов в листе: {write_sheet(items, rows, work)}. {work / 'лист.md'}")
    if (work / "spending.sqlite3").is_file():
        import sqlite3
        with sqlite3.connect(work / "spending.sqlite3") as db:
            print(f"Расход: {(db.execute('SELECT SUM(micro_rub) FROM calls').fetchone()[0] or 0) / 1e6:.2f} ₽")


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name, function in (("run", run), ("one", one_version), ("decide", decide)):
        sub = commands.add_parser(name)
        sub.set_defaults(function=function)
        sub.add_argument("--set", type=Path, required=True)
        sub.add_argument("--work", type=Path, required=True)
        if name == "decide":
            continue
        sub.add_argument("--docs-root", type=Path, required=True, help="от этой папки считается doc в наборе")
        sub.add_argument("--max-rub", type=float, default=100.0, help="потолок на всё, что записано в папке --work")
        sub.add_argument("--repeats", type=int, default=REPEATS)
        sub.add_argument("--workers", type=int, default=10)
        sub.add_argument("--offline", action="store_true", help="только сохранённые ответы, без сети и денег")
        if name == "run":
            sub.add_argument("--env", type=Path, default=ROOT / ".env")
            sub.add_argument("--versions", default=",".join(VERSIONS))
            sub.add_argument("--root", action="append", default=[], help="версия=папка с кодом вместо коммита, для проверки")
        else:
            sub.add_argument("--one", required=True)
            sub.add_argument("--root", required=True)
            sub.add_argument("--review", action="store_true")
    args = parser.parse_args()
    args.function(args)


if __name__ == "__main__":
    main()
