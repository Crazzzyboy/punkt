"""Пробный прогон моделей-кандидатов: какой метод структурированного ответа работает.

Запуск из корня репозитория (облако AITunnel, ключ AITUNNEL_KEY в окружении или .env):
    python scripts/probe_models.py
    python scripts/probe_models.py --models qwen3.5-9b,gpt-oss-20b --methods function_calling

Каждая модель отвечает на одни и те же 5 вопросов (PROBE_IDS: три вопроса с ответом
из разных наборов, один трудовой, один без ответа) каждым методом. Граф, поиск e5 и
проверки те же, что в scripts/eval_answers.py. Пишет reports/model_probe.json и .md:
доля ответов, прошедших схему, прошедших verify, время, токены и стоимость.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import eval_answers as ea  # noqa: E402
from eval_retrieval import set_reading_font  # noqa: E402

from punkt_v2.model_boundary import OpenDataRegistry  # noqa: E402
from punkt_v2.retrieval import E5Encoder, E5Search  # noqa: E402

# Класс «пошла бы на ноутбуке 16 ГБ без видеокарты» и эталон сильнее (решение владельца 12.12).
LOCAL_CLASS = ("qwen3.5-9b", "gpt-oss-20b", "mistral-nemo", "llama-3.2-3b-instruct")
REFERENCE = ("qwen3.7-plus", "gpt-5.4-mini")
PROBE_IDS = ("emp_salary_dates", "svc_prepayment", "ads_acceptance_deadline", "lab_b_probation", "emp_vacation_none")
METHODS = ("function_calling", "json_schema")


def probe(model_name: str, method: str, items, references, load, retriever, registry) -> dict:
    """Один кандидат, один метод: сводка по 5 вопросам."""
    started = time.monotonic()
    try:
        model = ea.make_model(model_name, "dev_cloud", "aitunnel", method)
        rows = ea.evaluate(items, references, model, 1, load=load, retriever=retriever, registry=registry)
    except Exception as exc:  # noqa: BLE001. Кандидат без ключа или с ошибкой адаптера: в отчёт, дальше
        return {"model": model_name, "method": method, "error": type(exc).__name__}
    total = ea.summarize(rows)
    runs = [r for row in rows for r in row["runs"]]
    tokens = {k: total[k] for k in ("input_tokens", "output_tokens")}
    return {"model": model_name, "method": method, "class": "local" if model_name in LOCAL_CLASS else "reference",
            "questions": len(rows), "model_runs": total["model_runs"], "model_calls": total["model_calls"],
            "schema_ok": total["schema_ok_runs"], "statuses": total["draft_statuses"],
            "verify_runs": total["verify_runs"], "verified": total["verified_runs"],
            "passed": sum(r["passed"] for r in runs),
            "unanswerable_not_found": sum(r.get("draft_status") == "not_found"
                                          for row in rows if not row["answerable"] for r in row["runs"]),
            "errors": sorted({e for r in runs for e in r["boundary_errors"]}),
            "seconds_per_answer": total["seconds_per_answer"], "seconds": round(time.monotonic() - started, 1),
            "tokens": tokens, "cost_rub": ea.cost_rub(model_name, tokens)}


def write_md(results: list[dict], path: Path) -> None:
    lines = ["# Пробный прогон моделей-кандидатов", "",
             f"{time.strftime('%Y-%m-%d %H:%M')}, скрипт `scripts/probe_models.py`, облако AITunnel. "
             f"Вопросы: {', '.join(PROBE_IDS)} (последний без ответа). Граф, поиск e5 и проверки как в "
             "`scripts/eval_answers.py`; модель видит только найденные фрагменты открытых договоров.", "",
             "«Схема»: вызовов, где ответ прошёл `accept_structured_reply` и Pydantic-схему (с одним повтором "
             "при ошибке схемы), из вопросов, где модель звали. «verify»: ответы answered/partial, прошедшие "
             "проверку кодом (цитаты, числа, суммы). «Прошёл»: итог оценки (цитата нужного пункта или отказ).", "",
             "| модель | класс | метод | схема | verify | прошёл | not_found на вопросе без ответа | ошибки границы "
             "| с на ответ | токены ввод / вывод | ₽ |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        if "error" in r:
            lines.append(f"| {r['model']} | | {r['method']} | ошибка запуска `{r['error']}` | | | | | | | |")
            continue
        lines.append(f"| {r['model']} | {'ноутбук' if r['class'] == 'local' else 'эталон'} | {r['method']} | "
                     f"{r['schema_ok']}/{r['model_runs']} | {r['verified']}/{r['verify_runs']} | "
                     f"{r['passed']}/{r['questions']} | {r['unanswerable_not_found']}/1 | "
                     f"{', '.join(r['errors']) or 'нет'} | {ea.fmt(r['seconds_per_answer'])} | "
                     f"{r['tokens']['input_tokens']} / {r['tokens']['output_tokens']} | {r['cost_rub']} |")
    lines += ["", "Цены AITunnel, ₽ за 1 млн токенов (ввод / вывод), aitunnel.ru/models на 12.12.2026:", ""]
    lines += [f"- `{m}`: {p[0]} / {p[1]}" for m, p in ea.PRICES_RUB.items()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Пробный прогон моделей-кандидатов на 5 вопросах.")
    parser.add_argument("--models", default=",".join(LOCAL_CLASS + REFERENCE))
    parser.add_argument("--methods", default=",".join(METHODS))
    args = parser.parse_args()
    set_reading_font()
    encoder = E5Encoder().load_now()
    if encoder.state != "ready":
        sys.exit(f"e5 недоступен: {encoder.message}")
    items = [i for i in ea.load_items() if i["id"] in PROBE_IDS]
    references = {a["id"]: a for a in json.loads(ea.ANSWERS.read_text(encoding="utf-8"))}
    registry = OpenDataRegistry.from_dirs()  # только открытые наборы: список владельца здесь не нужен
    with tempfile.TemporaryDirectory(prefix="punkt-probe-e5-") as index_dir:
        retriever = E5Search(encoder, Path(index_dir))
        cache: dict[str, tuple[dict, str]] = {}

        def load(doc_path: str) -> tuple[dict, str]:
            # Документ разбирается и индексируется один раз на все модели.
            if doc_path not in cache:
                cache[doc_path] = ea.load_document(doc_path)
                retriever.build_index(cache[doc_path][0])
            return cache[doc_path]

        results = []
        for name in args.models.split(","):
            for method in args.methods.split(","):
                result = probe(name, method, items, references, load, retriever, registry)
                results.append(result)
                print(json.dumps({k: result.get(k) for k in ("model", "method", "schema_ok", "verified",
                                                              "passed", "errors", "seconds_per_answer", "error")},
                                 ensure_ascii=False), flush=True)
    ea.REPORTS.mkdir(exist_ok=True)
    (ea.REPORTS / "model_probe.json").write_text(json.dumps(results, ensure_ascii=False, indent=1),
                                                 encoding="utf-8", newline="\n")
    write_md(results, ea.REPORTS / "model_probe.md")
    print("Отчёты: reports/model_probe.json, reports/model_probe.md")


if __name__ == "__main__":
    main()
