"""Оценка рисков: правила (app/analysis.py) против модели (punkt_v2/risks.py) на data/eval/risks_v2.json.

Запуск из корня репозитория:
  python scripts/eval_risks.py --model aitunnel:qwen3.5-9b --price 17 25 [--k 3 --k-docs a.txt b.txt]
  python scripts/eval_risks.py --model stub          # обвязка без сети
  python scripts/eval_risks.py --set types --model aitunnel:qwen3.5-9b   # аренда, поставка, подряд, часть dev

Что считается (записи эталона с вердиктом risk или no_risk; unclear отдельно):
- найдено рисков (recall): эталон risk, замечание показано;
- точность (precision): из показанных замечаний эталон risk;
- ложные тревоги: эталон no_risk, замечание показано; отдельно на официальных формах
  (data/labor, data/goszakupki), где ловушек не закладывали;
- верный пункт: у найденного риска процитирован эталонный пункт или текст с эталонной цитатой;
- вердикт модели до проверки кодом и доля рисков, отклонённых проверкой;
- pass^k (--k): запись верна во всех k прогонах (показано замечание тогда и только тогда,
  когда эталон risk); pass@1: средняя доля верных записей за прогон.
Правила считаются по замечаниям, у которых есть тема (risks.RULE_TOPICS); у остальных тем у
правил нет проверки, их «нет» засчитывается как «не показано».
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from types_sets import Progress, fault_of  # noqa: E402

GOLD = ROOT / "data" / "eval" / "risks_v2.json"
REPORTS = ROOT / "reports"


def normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace(" ", " ")).strip().lower()


def clause_ok(cited: list[dict], item: dict) -> bool:
    from eval_fields import clause_match
    quote = normalise(item.get("quote") or "")[:60]
    return any(any(clause_match(s.get("clause") or "", g) for g in item["clauses"])
               or (quote and quote in normalise(s["text"])) for s in cited)


def make_model(spec: str, **run):
    from punkt_v2.risks import StubRisksModel
    if spec == "stub":
        return StubRisksModel()
    from eval_fields import make_model as by_spec  # те же ворота в облако и та же Ollama
    return by_spec(spec, **run)


def load(gold, retriever_name, workers=1, index_dir=None):
    """Документы эталона в формате хранилища, правила и (при e5) индекс поиска: один раз на все прогоны."""
    from app.analysis import analyse_document
    from eval_answers import load_document
    retriever, keep = None, None
    if retriever_name == "e5":
        from punkt_v2.retrieval import E5Encoder, E5Search
        encoder = E5Encoder().load_now()
        if encoder.state != "ready":
            sys.exit(f"e5 недоступен: {encoder.message}")
        keep = tempfile.TemporaryDirectory(prefix="punkt-risks-e5-")
        retriever = E5Search(encoder, index_dir or Path(keep.name))
    loaded = []
    with ThreadPoolExecutor(workers) as pool:  # разбор каждого файла и так идёт отдельным процессом
        parsed = list(pool.map(lambda entry: load_document(entry["doc"])[0], gold["docs"]))
    for entry, document in zip(gold["docs"], parsed):
        document.update(profile=entry["type"], party=entry["party"])
        if retriever is not None:
            retriever.build_index(document)
        rules = analyse_document(document["spans"], profile=entry["type"], party=entry["party"], legal_pack=None, llm=None)
        loaded.append((entry, document, rules))
    return loaded, retriever, keep


def rules_rows(loaded):
    from punkt_v2.risks import rule_topic_ids
    rows = []
    for entry, document, rules in loaded:
        by_id = {s["id"]: s for s in document["spans"]}
        flagged = defaultdict(list)
        for finding in rules["findings"]:
            for topic in rule_topic_ids(finding.get("rule_id", "")):
                flagged[topic] += [by_id[i] for i in finding.get("source_ids", []) if i in by_id]
        for item in entry["topics"]:
            shown = item["topic"] in flagged
            rows.append(row(entry, item, shown, flagged.get(item["topic"], []), verdict=None, reason=None))
    return rows


def row(entry, item, shown, cited, verdict, reason, why="", question="", repaired=False, rejected_why="", bears=None):
    official = not entry["doc"].startswith("data/samples/")
    return {"doc": Path(entry["doc"]).stem, "type": entry["type"], "official": official, "topic": item["topic"],
            "gold": item["verdict"], "doubt": bool(item["doubt"]), "shown": shown, "verdict": verdict,
            "reason": reason, "clauses": [s.get("clause") or "" for s in cited],
            "clause_ok": clause_ok(cited, item) if shown and item["verdict"] == "risk" else None,
            "why": why, "question": question, "repaired": repaired, "rejected_why": rejected_why,
            "party": entry["party"], "bears": bears,  # bears: кого условие обременяет, по словам модели
            "fault": fault_of(reason)}


def model_rows(loaded, model, retriever, registry, workers=1):
    from punkt_v2.risks import extract_risks
    rows, usage = [], {"calls": 0, "input_tokens": 0, "output_tokens": 0, "seconds": 0.0, "errors": [], "unlabelled": []}

    progress = Progress("договоры", len(loaded))

    def extract(item):
        entry, document, rules = item
        started = time.monotonic()
        result = extract_risks(document, model, retriever=retriever, registry=registry, rules_findings=rules["findings"],
                               profile=entry["type"], party=entry["party"])
        progress.step()
        return result, time.monotonic() - started

    with ThreadPoolExecutor(workers) as pool:  # договоры независимы; счётчик токенов у модели свой в каждом потоке
        results = list(pool.map(extract, loaded))
    for (entry, document, rules), (result, seconds) in zip(loaded, results):
        usage["seconds"] += seconds
        usage["calls"] += result.calls
        usage["input_tokens"] += result.input_tokens
        usage["output_tokens"] += result.output_tokens
        usage["errors"] += result.errors
        by_id = {s["id"]: s for s in document["spans"]}
        got = {t["topic"]: t for t in result.topics}
        labelled = {item["topic"] for item in entry["topics"]}
        usage["unlabelled"] += [f"{Path(entry['doc']).stem} / {t['topic']} / {entry['party']}: {t['why']}"
                                for t in result.shown if t["topic"] not in labelled]
        for item in entry["topics"]:
            t = got[item["topic"]]
            cited = [by_id[i] for i in t["source_ids"] if i in by_id]
            # twin: то же условие уже показано прежней темой, человек его видит.
            rows.append(row(entry, item, t["shown"] or t["reason"] == "twin", cited, t["verdict"], t["reason"], t["why"], t["question"],
                            t["reason"] == "why_repaired", t.get("rejected_why", ""), t.get("bears")))
    usage["seconds"] = round(usage["seconds"], 1)
    return rows, usage


def unlabelled_lines(usage: dict) -> list[str]:
    """Замечания по темам, которых в эталоне договора нет (темы второй стороны появились позже наборов): не ошибка, читать глазами."""
    found = usage.get("unlabelled") or []
    return ["", f"## Показано по темам вне эталона: {len(found)}", "", "В счёт не входят: в наборе эти темы не размечены.", "",
            *(f"- {line}" for line in found)] if found else []


def pct(a, b):
    return f"{100 * a / b:.0f}% ({a}/{b})" if b else "–"


def summarize(rows):
    """Только измеренные темы: где вызов сорвали сеть или облако, о модели сказать нечего (поле fault)."""
    rows = [r for r in rows if not r.get("fault")]
    decided = [r for r in rows if r["gold"] in ("risk", "no_risk")]
    risk = [r for r in decided if r["gold"] == "risk"]
    clean = [r for r in decided if r["gold"] == "no_risk"]
    shown = [r for r in decided if r["shown"]]
    tp = [r for r in risk if r["shown"]]
    said_risk = [r for r in rows if r["verdict"] == "risk" and r["reason"] not in ("other_side", "first_side", "twin")]  # скрыто, но не отказ проверки
    return {
        "items": len(rows), "decided": len(decided),
        "recall": [len(tp), len(risk)],
        "precision": [len(tp), len(shown)],
        "false_alarms": [sum(r["shown"] for r in clean), len(clean)],
        "false_alarms_official": [sum(r["shown"] for r in clean if r["official"]), sum(r["official"] for r in clean)],
        "clause": [sum(bool(r["clause_ok"]) for r in tp), len(tp)],
        "unclear_shown": [sum(r["shown"] for r in rows if r["gold"] == "unclear"), sum(r["gold"] == "unclear" for r in rows)],
        "verdict_raw": [sum(r["verdict"] == r["gold"] for r in rows if r["verdict"]), sum(bool(r["verdict"]) for r in rows)],
        "rejected": [sum(not r["shown"] for r in said_risk), len(said_risk)],
        "repaired": [sum(r["repaired"] for r in rows if r["shown"]), sum(r["shown"] for r in rows)],
        # Замечание верное по пункту, а объяснение отклонено: показан готовый текст темы.
        "replaced": [sum(r["reason"] == "why_replaced" for r in rows), sum(r["shown"] for r in rows)],
        # Негодный ответ модели (обрезание, лишний вызов, схема): вердикта не было, это не ошибка смысла.
        "no_answer": [sum(str(r["reason"]).startswith("model_error") for r in rows), len(rows)],
        "no_answer_risk": [sum(str(r["reason"]).startswith("model_error") for r in risk), len(risk)],
        "no_doubt_recall": [sum(r["shown"] for r in risk if not r["doubt"]), sum(not r["doubt"] for r in risk)],
    }


def correct(r):
    return r["gold"] == "unclear" or r["shown"] == (r["gold"] == "risk")


def by_type(rows):
    return {kind: summarize([r for r in rows if r["type"] == kind]) for kind in dict.fromkeys(r["type"] for r in rows)}


def write_md(path, spec, retriever_name, rules_sum, model_runs, usage, k_info, seconds, source="data/eval/risks_v2.json"):
    rows = model_runs[0]
    m, r = summarize(rows), rules_sum["overall"]
    lines = [f"# Риски моделью: `{spec}`, поиск `{retriever_name}`", "",
             f"Создано `scripts/eval_risks.py`. Модуль `punkt_v2/risks.py` (темы из кода, structured output + SGR, "
             f"проверка кодом), версия промпта `{usage['prompt_version']}`. Эталон `{source}`: "
             f"{len({x['doc'] for x in rows})} договоров, {len(rows)} записей; разметку сделал ИИ, "
             f"человек не проверял (`checked_by_human: false`), спорные места в `data/eval/review/`. "
             f"Время прогона {seconds} с, из них модель {usage['seconds']} с.", ""]
    lost = [x for x in rows if x.get("fault")]
    if lost:
        lines += [f"**Не измерено {len(lost)} из {len(rows)} тем: ответ не получен из-за сети или облака "
                  f"({', '.join(sorted({x['fault'] for x in lost}))}).** В столбце «модель» их нет, это не ошибки модели.", ""]
    lines += ["## Итог (первый прогон)", "",
             "| метрика | модель | правила |", "|---|---|---|"]
    names = [("recall", "найдено рисков (эталон risk → замечание показано)"),
             ("precision", "точность: из показанных замечаний эталон risk"),
             ("false_alarms", "ложные тревоги: эталон no_risk, замечание показано"),
             ("false_alarms_official", "ложные тревоги на официальных формах"),
             ("clause", "верный пункт у найденного риска"),
             ("no_doubt_recall", "найдено рисков без сомнений в разметке"),
             ("unclear_shown", "эталон unclear, замечание показано (не ошибка, справочно)")]
    for key, label in names:
        lines.append(f"| {label} | {pct(*m[key])} | {pct(*r[key])} |")
    lines += [f"| вердикт модели до проверки совпал с эталоном | {pct(*m['verdict_raw'])} | – |",
              f"| «риск» модели отклонён проверкой кодом | {pct(*m['rejected'])} | – |",
              f"| вердикта не было: негодный ответ (обрезан или не по схеме) | {pct(*m['no_answer'])} | – |",
              f"| показано с вырезанным текстом (правовой вывод, иероглифы) | {pct(*m['repaired'])} | – |",
              f"| показано с готовым текстом темы: объяснение модели отклонено | {pct(*m['replaced'])} | – |", ""]
    lines.append(f"Вызовов модели {usage['calls']}, токенов на входе {usage['input_tokens']}, на выходе "
                 f"{usage['output_tokens']}" + (f", стоимость {usage['cost_rub']} ₽ (цена {usage['price_rub_per_mtok'][0]:g}/"
                                                f"{usage['price_rub_per_mtok'][1]:g} ₽ за 1 млн токенов)" if "cost_rub" in usage else "")
                 + f". Ошибки модели: {len(usage['errors'])} ({', '.join(sorted(set(usage['errors']))) or 'нет'}).")
    lines += ["", "## По типам договоров", "", "| | модель: найдено | модель: точность | модель: ложные | правила: найдено | правила: ложные |",
              "|---|---|---|---|---|---|"]
    mt, rt = by_type(rows), rules_sum["by_type"]
    labels = {"employment": "трудовые (взгляд работника)", "services": "услуги (обе стороны)", "lease": "аренда и наём (взгляд арендатора)",
              "supply": "поставка (взгляд покупателя)", "works": "подряд (взгляд заказчика)"}
    for kind, label in ((k, labels[k]) for k in mt):
        lines.append(f"| {label} | {pct(*mt[kind]['recall'])} | {pct(*mt[kind]['precision'])} | "
                     f"{pct(*mt[kind]['false_alarms'])} | {pct(*rt[kind]['recall'])} | {pct(*rt[kind]['false_alarms'])} |")
    if k_info:
        lines += ["", f"## Стабильность: {k_info['k']} прогона на {len(k_info['docs'])} договорах", "",
                  f"Договоры: {', '.join(k_info['docs'])}. Запись верна, если замечание показано тогда и только тогда, "
                  "когда эталон risk (unclear засчитывается всегда).", "",
                  f"- pass@1 (средняя доля верных записей за прогон): {k_info['pass1']:.0%}",
                  f"- pass^{k_info['k']} (запись верна во всех прогонах): {pct(*k_info['passk'])}",
                  f"- найдено рисков по прогонам: {', '.join(pct(*x) for x in k_info['recalls'])}",
                  f"- ложные тревоги по прогонам: {', '.join(pct(*x) for x in k_info['false'])}",
                  f"- записи, где прогоны разошлись: {k_info['flaky'] or 'нет'}"]
    rows = [x for x in rows if not x.get("fault")]
    lines += ["", "## Ошибки модели (первый прогон)", "", "| договор | тема | эталон | вердикт модели | показано | причина | пункты |",
              "|---|---|---|---|---|---|---|"]
    for x in rows:
        wrong = x["gold"] != "unclear" and x["shown"] != (x["gold"] == "risk")
        if wrong or (x["verdict"] == "risk" and not x["shown"]):
            lines.append(f"| {x['doc']} | {x['topic']} | {x['gold']}{' (спорно)' if x['doubt'] else ''} | {x['verdict']} | "
                         f"{'да' if x['shown'] else 'нет'} | {x['reason'] or ''} | {', '.join(x['clauses'])} |")
    lines += ["", "## Показанные замечания модели (первый прогон)", ""]
    for x in rows:
        if x["shown"]:
            lines.append(f"- **{x['doc']} / {x['topic']}** (эталон {x['gold']}, п. {', '.join(x['clauses'])}): {x['why']} "
                         f"Вопрос: {x['question']}")
    lines += unlabelled_lines(usage)
    lines += ["", "Как читать. Точность и ложные тревоги считаются только по записям с вердиктом эталона risk или no_risk. "
              "Официальные формы (Роструд, Минтруд, Минобрнауки, госзакупки) без заложенных нарушений: ложная тревога "
              "на них прямо означает шум для пользователя. У правил есть проверки только для пяти тем (испытание, "
              "премия, одностороннее изменение, односторонний отказ, неустойка), поэтому их «найдено» ограничено.", ""]
    path.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))


def main():
    import argparse
    import types_sets
    types_sets.start_script()
    from eval_fields import price_pair
    from punkt_v2.settings import ensure_reading_font
    ensure_reading_font()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", required=True)
    parser.add_argument("--retriever", choices=("e5", "legacy"), default="e5")
    parser.add_argument("--price", nargs=2, type=float, metavar=("ВХОД", "ВЫХОД"))
    parser.add_argument("--k", type=int, default=1, help="сколько прогонов на --k-docs для pass^k")
    parser.add_argument("--k-docs", nargs="*", default=[], help="имена файлов договоров (без пути) для повторов")
    parser.add_argument("--workers", type=int, default=1, help="сколько договоров обрабатывать одновременно")
    parser.add_argument("--tag", default="", help="суффикс имени отчёта, чтобы не затирать прежний")
    types_sets.add_arguments(parser)
    options = parser.parse_args()
    if options.k > 1 and options.cache:
        parser.error("--k с --cache не имеет смысла: повтор вернёт тот же сохранённый ответ")
    from punkt_v2.model_boundary import OpenDataRegistry
    from punkt_v2.risks import PROMPT_VERSION
    gold, suffix, source = json.loads(GOLD.read_text(encoding="utf-8")), "", "data/eval/risks_v2.json"
    if options.set_name == "types":
        gold, source = types_sets.load("risks_types", options.split, options.docs), "data/eval/risks_types.json"
        suffix = f"_types_{options.split or 'dev'}"
    started = time.monotonic()
    loaded, retriever, keep = load(gold, options.retriever, options.workers, options.index_dir)
    rules = rules_rows(loaded)
    rules_sum = {"overall": summarize(rules), "by_type": by_type(rules)}
    model, registry = make_model(options.model, **types_sets.run_options(options)), OpenDataRegistry.from_dirs()
    rows, usage = model_rows(loaded, model, retriever, registry, options.workers)
    faults = [r["fault"] for r in rows if r["fault"]]
    if len(faults) == len(rows):
        types_sets.finish(faults, len(rows), "темы, отчёт не записан")
    runs, k_info = [rows], None
    if options.k > 1 and options.k_docs:
        subset = [x for x in loaded if Path(x[0]["doc"]).name in options.k_docs]
        first = [r for r in rows if r["doc"] in {Path(x[0]["doc"]).stem for x in subset}]
        repeats = [first]
        for _ in range(options.k - 1):
            more, extra = model_rows(subset, model, retriever, registry)
            repeats.append(more)
            for key in ("calls", "input_tokens", "output_tokens"):
                usage[key] += extra[key]
            usage["errors"] += extra["errors"]
        items = list(zip(*repeats))
        flaky = sorted({f"{a['doc']}/{a['topic']}" for a, *rest in items if any(b["shown"] != a["shown"] for b in rest)})
        k_info = {"k": options.k, "docs": [Path(x[0]["doc"]).stem for x in subset],
                  "pass1": sum(sum(map(correct, run)) / len(run) for run in repeats) / len(repeats),
                  "passk": [sum(all(map(correct, group)) for group in items), len(items)],
                  "recalls": [summarize(run)["recall"] for run in repeats],
                  "false": [summarize(run)["false_alarms"] for run in repeats], "flaky": ", ".join(flaky)}
    usage["prompt_version"] = PROMPT_VERSION
    price = options.price or price_pair(options.model)
    if price:
        usage["price_rub_per_mtok"] = price
        usage["cost_rub"] = round((usage["input_tokens"] * price[0] + usage["output_tokens"] * price[1]) / 1e6, 2)
    seconds = round(time.monotonic() - started, 1)
    name = re.sub(r"[^\w.-]+", "_", options.model) + suffix + (f"_{options.tag}" if options.tag else "")
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / f"risks_eval_{name}.json").write_bytes((json.dumps(
        {"model": options.model, "retriever": options.retriever, "not_measured": len(faults), "summary": summarize(rows), "by_type": by_type(rows),
         "rules": rules_sum, "usage": usage, "k": k_info, "rows": rows, "rules_rows": rules},
        ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    write_md(REPORTS / f"risks_eval_{name}.md", options.model, options.retriever, rules_sum, runs, usage, k_info, seconds, source)
    s, r = summarize(rows), rules_sum["overall"]
    print(f"{options.model}: найдено {pct(*s['recall'])} (правила {pct(*r['recall'])}), точность {pct(*s['precision'])} "
          f"(правила {pct(*r['precision'])}), ложные {pct(*s['false_alarms'])} (правила {pct(*r['false_alarms'])}), "
          f"на формах {pct(*s['false_alarms_official'])}, пункт {pct(*s['clause'])}, отклонено {pct(*s['rejected'])}; "
          f"вызовов {usage['calls']}, {usage.get('cost_rub', '?')} ₽" + (f"; pass^{k_info['k']} {pct(*k_info['passk'])}" if k_info else ""))
    if keep is not None:
        keep.cleanup()
    types_sets.finish(faults, len(rows), "темы")


if __name__ == "__main__":
    main()
