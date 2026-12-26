"""Оценка сторон: кому невыгодно условие договора (набор data/eval/risks_sides.json, проверка целостности check_sides_set.py).

Запуск из корня репозитория:
  python scripts/eval_sides.py --model aitunnel:qwen3.5-9b --cache .runtime/eval/cache --max-rub 5
  python scripts/eval_sides.py --file data/eval/risks_second_side.json ...   # темы второй стороны, настроечный набор
  python scripts/eval_sides.py --model stub          # обвязка без сети
  python scripts/eval_sides.py --file data/eval/risks_sides_test.json --open-test ...   # отложенный набор, один раз на готовой версии

Каждый договор проверяется дважды, за одну сторону и за другую, как если бы их выбрали на странице. Считается:
- верный вердикт для выбранной стороны: замечание показано тогда и только тогда, когда условие ей невыгодно;
- пропуски: условие невыгодно этой стороне, замечания нет;
- ложные замечания там, где условие этой стороне выгодно (невыгодно оно другой), и отдельно там, где оно ровное;
- обе стороны верно: по теме верны оба ответа, за каждую сторону;
- назван верно тот, кого условие обременяет (поле bears; у версий, где модель его не заполняет, не считается);
- условия из поля fields: статус, значение и противоречие самому себе («не указана» рядом с найденным значением); условия,
  которых программа у этого типа договора не показывает, не считаются.
Итог считается дважды: по всем записям и без записей, где разметчик сомневался (непустое поле doubt).
"""
from __future__ import annotations

import json
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import types_sets  # noqa: E402
from eval_risks import load, make_model, model_rows, pct, unlabelled_lines  # noqa: E402

DEV_SET = ROOT / "data" / "eval" / "risks_sides.json"
REPORTS = ROOT / "reports"
# Слова «условия нет» в значении или приписке к условию, которое найдено.
SAYS_MISSING = re.compile(r"не\s+(?:указан|назван|определ|установлен|заполнен|найден|прописан)|отсутству|требуется\s+уточн|нужно\s+уточнить"
                          r"|необходимо\s+(?:уточнить|указать)|уточните", re.I)


def read_set(path: Path, docs=(), open_test: bool = False) -> dict:
    """Набор из файла. Договоры части test отдаются только с open_test: это решают не по имени файла, а по полю split."""
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    data["docs"] = [d for d in data["docs"] if not docs or Path(d["doc"]).stem in docs]
    if not data["docs"]:
        raise SystemExit(f"В наборе нет таких договоров: {', '.join(docs)}")
    if not open_test and any(d["split"] != "dev" for d in data["docs"]):
        raise SystemExit("В наборе есть отложенные договоры: их открывают один раз, на готовой версии, с флагом --open-test.")
    return data


def by_party(gold: dict) -> dict:
    """Набор в виде, который понимает eval_risks: договор, проверенный за одну сторону, это отдельная запись.
    Сначала все договоры за первую сторону: запрос за вторую тот же, и ответ возьмётся из кэша."""
    docs = []
    for entry in gold["docs"]:
        for number, party in enumerate(dict.fromkeys(i["party"] for i in entry["items"])):
            docs.append((number, {"doc": entry["doc"], "type": entry["type"], "party": party,
                                  "topics": [{"doubt": "", **i} for i in entry["items"] if i["party"] == party]}))
    return {"docs": [doc for _, doc in sorted(docs, key=lambda pair: pair[0])]}


def with_mirror(rows: list[dict], gold: dict) -> list[dict]:
    """К записи добавляется эталонное bears: по нему видно, выгодно условие этой стороне или ровное."""
    bears = {(Path(d["doc"]).stem, i["topic"], i["party"]): i["bears"] for d in gold["docs"] for i in d["items"]}
    risky = {(Path(d["doc"]).stem, i["topic"]) for d in gold["docs"] for i in d["items"] if i["verdict"] == "risk"}
    return [{**r, "gold_bears": bears[r["doc"], r["topic"], r["party"]], "one_sided": (r["doc"], r["topic"]) in risky} for r in rows]


def summarize(rows: list[dict]) -> dict:
    rows = [r for r in rows if not r["fault"]]
    decided = [r for r in rows if r["gold"] != "unclear"]
    risk, clean = [r for r in decided if r["gold"] == "risk"], [r for r in decided if r["gold"] == "no_risk"]
    good, fair = [r for r in clean if r["one_sided"]], [r for r in clean if not r["one_sided"]]
    pairs = defaultdict(list)
    for r in decided:
        pairs[r["doc"], r["topic"]].append(r["shown"] == (r["gold"] == "risk"))
    named = [r for r in decided if r["one_sided"] and r["bears"]]
    return {"right": [sum(r["shown"] == (r["gold"] == "risk") for r in decided), len(decided)],
            "found": [sum(r["shown"] for r in risk), len(risk)],
            "false_favourable": [sum(r["shown"] for r in good), len(good)],
            "false_even": [sum(r["shown"] for r in fair), len(fair)],
            "both_right": [sum(all(v) for v in pairs.values() if len(v) == 2), sum(len(v) == 2 for v in pairs.values())],
            "bears": [sum(r["bears"] == r["gold_bears"] for r in named), len(named)],
            "words_replaced": [sum(r["reason"] == "why_replaced" for r in rows), sum(r["shown"] for r in rows)],
            "no_answer": [sum(str(r["reason"]).startswith("model_error") for r in rows), len(rows)]}


def without_topic(gold: dict) -> dict[str, int]:
    """Невыгодные условия, для которых в программе нет темы (список extra, есть в holdout_risks.json): по сторонам.
    Программа о них не спрашивает, поэтому каждое такое условие это её пропуск."""
    found = {"first": 0, "second": 0}
    for entry in gold["docs"]:
        parties = list(dict.fromkeys(i["party"] for i in entry["items"]))
        for item in entry.get("extra", []):
            if item["verdict"] == "risk":
                found["first" if item["party"] == parties[0] else "second"] += 1
    return found


def without_topic_line(result: dict) -> str:
    missed, (found, total) = sum(result.get("without_topic", {}).values()), result["summary"]["found"]
    return (f"Невыгодных условий, для которых в программе нет темы: {missed} (первой стороне {result['without_topic']['first']}, "
            f"второй {result['without_topic']['second']}). С ними найдено {pct(found, total + missed)}." if missed else "")


def field_rows(gold, loaded, model, retriever, registry, workers) -> tuple[list[dict], dict, list[str]]:
    """Условия договора: один раз на договор, от стороны они не зависят."""
    from concurrent.futures import ThreadPoolExecutor

    from eval_fields import value_match
    from punkt_v2.fields import extract_conditions, to_document_fields
    documents = {entry["doc"]: (document, rules) for entry, document, rules in loaded}
    entries = [entry for entry in gold["docs"] if entry["fields"]]  # условий в эталоне нет: модель о них не спрашиваем

    def one(entry):
        document, rules = documents[entry["doc"]]
        result = extract_conditions(document, model, retriever=retriever, registry=registry, rules_fields=rules["fields"],
                                    profile=entry["type"])
        shown = {f["key"]: f for f in to_document_fields(rules["fields"], result.fields, document["spans"])}
        return result, shown

    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(one, entries))
    rows, skipped = [], []
    for entry, (result, shown) in zip(entries, results):
        for item in entry["fields"]:
            got = shown.get(item["key"])
            if got is None or got["status"] == "not_applicable":  # у этого типа программа такого условия не показывает
                skipped.append(f"{Path(entry['doc']).stem}.{item['key']}")
                continue
            words = f"{got['value']} {got.get('note') or ''}"
            found = got["status"] == "found"
            rows.append({"doc": Path(entry["doc"]).stem, "key": item["key"], "gold": item["status"], "gold_value": item["value"],
                         "status": got["status"], "value": got["value"], "note": got.get("note") or "", "reason": got.get("model_reason"),
                         "fault": types_sets.fault_of(got.get("model_reason")), "doubt": bool(item.get("doubt")), "status_ok": got["status"] == item["status"],
                         "value_ok": value_match(got["value"], item["value"]) if found and item["value"] else None,
                         "contradicts": item["status"] == "found" and bool(SAYS_MISSING.search(words))})
    usage = {key: sum(getattr(r, key) for r, _ in results) for key in ("calls", "input_tokens", "output_tokens")}
    return rows, usage, skipped


def summarize_fields(rows: list[dict]) -> dict:
    rows = [r for r in rows if not r["fault"]]
    values = [r for r in rows if r["value_ok"] is not None]
    return {"status": [sum(r["status_ok"] for r in rows), len(rows)], "value": [sum(r["value_ok"] for r in values), len(values)],
            "contradicts": [sum(r["contradicts"] for r in rows), len(rows)]}


NAMES = {"right": "верный вердикт для выбранной стороны", "found": "найдено: условие невыгодно этой стороне, замечание показано",
         "false_favourable": "ложное замечание: условие этой стороне выгодно, невыгодно оно другой",
         "false_even": "ложное замечание: условие ровное для обеих сторон", "both_right": "по теме верны оба ответа, за каждую сторону",
         "bears": "верно назван тот, кого условие обременяет", "words_replaced": "показано с готовым текстом: слова модели отклонены",
         "no_answer": "негодных ответов"}
FIELD_NAMES = {"status": "условия: статус верен", "value": "условия: значение верно", "contradicts": "условия: ответ противоречит сам себе"}


def sure(rows: list[dict]) -> list[dict]:
    return [r for r in rows if not r["doubt"]]


def write_md(path: Path, result: dict) -> None:
    usage = result["usage"]
    both = [(result[a], result[b]) for a, b in (("summary", "fields_summary"), ("summary_sure", "fields_summary_sure"))]
    rows, fields = [r for r in result["rows"] if not r["fault"]], result["field_rows"]
    lines = [f"# Стороны договора: `{result['model']}`", "",
             f"Создано `scripts/eval_sides.py`, набор `{result['source']}`, промпты `{result['prompts'][0]}` и `{result['prompts'][1]}`. Договоров "
             f"{len({r['doc'] for r in rows})}, каждый проверен за обе стороны. Договоры выдуманы, разметку сделал ИИ, юрист её не проверял. "
             f"Не измерено из-за сети или облака: {result['not_measured']}. Вызовов {usage['calls']}, стоимость по таблице цен "
             f"{usage.get('cost_rub', 0)} ₽.", ""]
    if result["fields_skipped"]:
        lines += ["Не считались условия, которых программа у этого типа не показывает: " + ", ".join(result["fields_skipped"]) + ".", ""]
    lines += ["| | все записи | без записей, где разметчик сомневался |", "|---|---|---|"]
    lines += [f"| {label} | " + " | ".join(pct(*s[key]) for s, _ in both) + " |" for key, label in NAMES.items()]
    lines += [f"| {label} | " + " | ".join(pct(*f[key]) for _, f in both) + " |" for key, label in FIELD_NAMES.items()]
    if text := without_topic_line(result):
        lines += ["", text]
    lines += ["", "## По типам договоров", "", "| | верный вердикт | найдено | ложные, где выгодно | ложные на ровных |", "|---|---|---|---|---|"]
    for kind, part in result["by_type"].items():
        lines.append(f"| {kind} | " + " | ".join(pct(*part[k]) for k in ("right", "found", "false_favourable", "false_even")) + " |")
    lines += ["", "## Ошибки", "", "| договор | тема | сторона | эталон | вердикт модели | показано | кому хуже: эталон / модель | слова модели |",
              "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        if r["gold"] != "unclear" and r["shown"] != (r["gold"] == "risk"):
            lines.append(f"| {r['doc']} | {r['topic']} | {r['party']} | {r['gold']} | {r['verdict']} | {'да' if r['shown'] else 'нет'} "
                         f"{r['reason'] or ''} | {r['gold_bears']} / {r['bears'] or '–'} | {r['why']} |")
    lines += ["", "## Условия с ошибкой", "", "| договор | условие | эталон | показано | приписка | причина |", "|---|---|---|---|---|---|"]
    for r in fields:
        if not r["status_ok"] or r["value_ok"] is False or r["contradicts"]:
            lines.append(f"| {r['doc']} | {r['key']} | {r['gold_value']} | {r['status']}: {r['value']} | {r['note']} | {r['reason'] or ''} |")
    lines += ["", "## Все показанные замечания", ""]
    lines += [f"- **{r['doc']} / {r['topic']} / за сторону {r['party']}** (эталон {r['gold']}): {r['why']} Вопрос: {r['question']}"
              for r in rows if r["shown"]]
    lines += unlabelled_lines(usage)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def main():
    import argparse
    types_sets.start_script()
    from punkt_v2.settings import ensure_reading_font
    ensure_reading_font()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", required=True)
    parser.add_argument("--file", type=Path, default=DEV_SET, help="файл набора; без флага настроечный")
    parser.add_argument("--open-test", action="store_true", help="разрешить отложенные договоры (split: test): один раз, на готовой версии")
    parser.add_argument("--docs", nargs="*", default=[], help="только договоры с этими именами (без пути и расширения)")
    parser.add_argument("--retriever", choices=("e5", "legacy"), default="e5")
    parser.add_argument("--workers", type=int, default=1, help="сколько договоров обрабатывать одновременно")
    parser.add_argument("--tag", default="", help="суффикс имени отчёта")
    types_sets.add_run_arguments(parser)
    options = parser.parse_args()
    from eval_fields import make_model as fields_model
    from eval_fields import price_pair
    from punkt_v2 import fields, risks
    from punkt_v2.model_boundary import OpenDataRegistry
    gold, registry = read_set(options.file, options.docs, options.open_test), OpenDataRegistry.from_dirs()
    started = time.monotonic()
    loaded, retriever, keep = load(by_party(gold), options.retriever, options.workers, options.index_dir)
    model = make_model(options.model, **types_sets.run_options(options))
    rows, usage = model_rows(loaded, model, retriever, registry, options.workers)
    rows = with_mirror(rows, gold)
    # У заглушки свой класс для условий, у настоящей модели он один.
    conditions, extra, skipped = field_rows(gold, loaded, fields_model("stub") if options.model == "stub" else model, retriever, registry, options.workers)
    for key, value in extra.items():
        usage[key] += value
    if price := price_pair(options.model):
        usage["cost_rub"] = round((usage["input_tokens"] * price[0] + usage["output_tokens"] * price[1]) / 1e6, 2)
    faults = [r["fault"] for r in rows + conditions if r["fault"]]
    if len(faults) == len(rows) + len(conditions):
        types_sets.finish(faults, len(faults), "записи, отчёт не записан")
    result = {"model": options.model, "source": types_sets.source_name(options.file), "prompts": [risks.PROMPT_VERSION, fields.PROMPT_VERSION],
              "not_measured": len(faults), "summary": summarize(rows), "fields_summary": summarize_fields(conditions),
              "summary_sure": summarize(sure(rows)), "fields_summary_sure": summarize_fields(sure(conditions)), "fields_skipped": skipped,
              "without_topic": without_topic(gold),
              "by_type": {k: summarize([r for r in rows if r["type"] == k]) for k in dict.fromkeys(r["type"] for r in rows)},
              "usage": usage, "seconds": round(time.monotonic() - started, 1), "rows": rows, "field_rows": conditions}
    name = re.sub(r"[^\w.-]+", "_", options.model) + f"_{options.file.stem}" + (f"_{options.tag}" if options.tag else "")
    REPORTS.mkdir(exist_ok=True)
    out = REPORTS / f"sides_eval_{name}.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    write_md(out.with_suffix(".md"), result)
    s, f = result["summary"], result["fields_summary"]
    print(f"{options.model}: верно за сторону {pct(*s['right'])}, найдено {pct(*s['found'])}, ложные где выгодно {pct(*s['false_favourable'])}, "
          f"ложные на ровных {pct(*s['false_even'])}, оба ответа верны {pct(*s['both_right'])}, кого обременяет {pct(*s['bears'])}; "
          f"условия: статус {pct(*f['status'])}, значение {pct(*f['value'])}, противоречат себе {pct(*f['contradicts'])}; "
          f"вызовов {usage['calls']}, {usage.get('cost_rub', '?')} ₽")
    if keep is not None:
        keep.cleanup()
    types_sets.finish(faults, len(rows) + len(conditions), "записи")


if __name__ == "__main__":
    main()
