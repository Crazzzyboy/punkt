#!/usr/bin/env python3
"""Базовая линия «условия»: что правила БЕЗ модели находят по эталону data/eval/fields_v2.json.

Запуск из корня репозитория (окружение punkt/.venv):
    python scripts/eval_fields.py

Каждый документ разбирается как в приложении (app.parsing.parse_file, затем
app.analysis.analyse_document(..., llm=None), профиль auto, сторона neutral), как в
scripts/eval_answers.py и punkt_v2/jobs.py. Модель и сеть не вызываются.
Пишет reports/fields_eval_rules.json и .md.

Что сравнивается по каждому ключу (key) каждого документа:
- статус: «найдено» у правил (found, unclear, needs_attachment) против эталона
  (present, blank, conflict = условие есть; absent = условия нет). Статусы правил missing и
  not_applicable считаются «не найдено». Для blank правила не различают
  «заполнено» и «пропуск»: любой их found на blank засчитывается как «нашли место»;
- пункт: среди ключей, где эталон нашёл условие и правила тоже, совпадает ли
  хотя бы один из её фрагментов-источников с эталонным пунктом (тот же номер, или
  один является родителем другого, как «5.2» и «5.2.1» или «13» и «13к»); «преамбула»
  совпадает с фрагментом без номера пункта;
- профиль: определили ли правила тип документа (services или employment).
Ключ price у трудового договора в эталоне не размечается: правила отдают
not_applicable, это не ошибка.
"""
import json
import os
import re
import sys
import tempfile
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
GOLD = ROOT / "data" / "eval" / "fields_v2.json"
REPORTS = ROOT / "reports"
FOUND = {"found", "unclear", "needs_attachment"}
PROFILE = {"services": "services", "employment": "employment"}
FAIL_SHOWN = 12


def set_reading_font():
    os.environ.setdefault("PUNKT_READING_FONT", next(
        (p for p in ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/DejaVuSans.ttf",
                     "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf") if Path(p).is_file()), ""))


def clause_key(c):
    return re.sub(r"[\s.]+$", "", (c or "").strip())


def clause_match(found, gold):
    """Найденный номер пункта против эталонного: равны или один родитель другого."""
    o, g = clause_key(found), clause_key(gold)
    if gold == "преамбула":
        return not o
    if not o or not g:
        return False
    return o == g or g.startswith(o + ".") or o.startswith(g + ".") or \
        (g.startswith(o) and g[len(o):].isalpha()) or (o.startswith(g) and o[len(g):].isalpha())


def analyse(doc_path):
    """Разбор и нарезка как в punkt_v2/jobs.py, затем правила без модели."""
    from app.analysis import analyse_document
    from app.parsing import parse_file
    from punkt_v2.segment import segment_parsed
    path = ROOT / doc_path
    with tempfile.TemporaryDirectory(prefix="punkt-fields-") as pages:
        result = parse_file(path, "fields_eval", "eval", pages)
        try:  # как в jobs.py: сбой нарезки оставляет фрагменты парсера
            result = segment_parsed(result, path, "eval", "fields_eval")
        except Exception as exc:  # noqa: BLE001. Как в jobs.py: остаются фрагменты парсера, но сбой виден
            print(f"ВНИМАНИЕ: нарезка не удалась для {doc_path}: {exc!r}", file=sys.stderr)
        spans = result["spans"]
    for s in spans:
        s["file_name"] = path.name
        s.setdefault("original_text", s["text"])
        s.setdefault("revision", 1)
    result = analyse_document(spans, profile="auto", party="neutral", legal_pack=None, llm=None)
    clause_by_id = {s["id"]: s.get("clause") or "" for s in spans}
    return result["profile"], {f["key"]: (f["status"], [clause_by_id.get(i, "") for i in f["source_ids"]])
                               for f in result["fields"]}


def evaluate(gold):
    rows, profiles = [], []
    for entry in gold["docs"]:
        profile, rules = analyse(entry["doc"])
        profiles.append({"doc": entry["doc"], "expected": entry["type"], "got": profile,
                         "ok": profile == PROFILE[entry["type"]]})
        for f in entry["fields"]:
            status, rules_clauses = rules[f["key"]]
            gold_found = f["status"] != "absent"
            old_found = status in FOUND
            row = {"doc": Path(entry["doc"]).stem, "type": entry["type"], "key": f["key"],
                   "grules_status": f["status"], "grules_clauses": f["clauses"],
                   "rules_status": status, "rules_clauses": sorted(set(rules_clauses)),
                   "status_ok": gold_found == old_found, "clause_ok": None}
            if gold_found and old_found:
                row["clause_ok"] = any(clause_match(o, g) for o in rules_clauses for g in f["clauses"])
            rows.append(row)
    return rows, profiles


def pct(a, b):
    return "-" if not b else f"{100 * a / b:.0f}% ({a}/{b})"


def summarize(rows):
    def one(sub):
        both = [r for r in sub if r["clause_ok"] is not None]
        return {"n": len(sub),
                "status_ok": sum(r["status_ok"] for r in sub),
                "gold_found": sum(r["grules_status"] != "absent" for r in sub),
                "found_ok": sum(r["grules_status"] != "absent" and r["rules_status"] in FOUND for r in sub),
                "gold_absent": sum(r["grules_status"] == "absent" for r in sub),
                "absent_ok": sum(r["grules_status"] == "absent" and r["rules_status"] not in FOUND for r in sub),
                "both_found": len(both), "clause_ok": sum(bool(r["clause_ok"]) for r in both)}
    by_key = defaultdict(list)
    for r in rows:
        by_key[r["key"]].append(r)
    return {"overall": one(rows), "by_key": {k: one(v) for k, v in by_key.items()},
            "by_type": {t: one([r for r in rows if r["type"] == t]) for t in ("services", "employment")},
            "by_doc": {d: one([r for r in rows if r["doc"] == d]) for d in dict.fromkeys(r["doc"] for r in rows)}}


def table(title, data, first):
    lines = [f"| {first} | записей | статус верен | условие есть: найдено | условия нет: не найдено | пункт верен (оба нашли) |",
             "|---|---|---|---|---|---|"]
    for k, s in data.items():
        lines.append(f"| {k} | {s['n']} | {pct(s['status_ok'], s['n'])} | {pct(s['found_ok'], s['gold_found'])} | "
                     f"{pct(s['absent_ok'], s['gold_absent'])} | {pct(s['clause_ok'], s['both_found'])} |")
    return [f"### {title}", ""] + lines + [""]


def write_md(path, rows, profiles, summary, gold, seconds):
    s = summary["overall"]
    parser = "разбор `app.parsing.parse_file` и нарезка `punkt_v2.segment.segment_parsed` (как в приложении без модели)"
    out = ["# Базовая линия «условия»: правила без модели против эталона", "",
           "Создано `scripts/eval_fields.py`. Эталон `data/eval/fields_v2.json` написал ИИ-исполнитель по тексту договоров, "
           "человек его не проверял (`checked_by_human: false`). Правила: `app.analysis.analyse_document(..., llm=None)`, "
           f"профиль auto; {parser}. Время прогона {seconds} с.", "",
           f"Документов {len(profiles)}, записей {s['n']}. Статус верен в {pct(s['status_ok'], s['n'])}; "
           f"из {s['gold_found']} условий, которые есть в договоре, найдено {pct(s['found_ok'], s['gold_found'])}; "
           f"из {s['gold_absent']} условий, которых нет, правильно «не найдено» в {pct(s['absent_ok'], s['gold_absent'])}; "
           f"пункт совпал у {pct(s['clause_ok'], s['both_found'])} из случаев, где условие нашли обе стороны.", "",
           "Как читать: «статус верен» это совпадение «условие есть / нет» у эталона и у правил; "
           "эталонные `present`, `blank`, `conflict` считаются «есть». «Пункт верен» значит, что хотя бы один источник "
           "правил лежит в эталонном пункте (или в его родителе или потомке). Правила отдают найденное как "
           "фрагменты исходного текста, а не как значение, поэтому значения (суммы, сроки) здесь не сравниваются. "
           "Проверка пункта мягкая: у правил на ключ приходится до четырёх источников, засчитывается любой. "
           "Точность по источникам (сколько из них лишние) не считается. Условий «нет» в эталоне всего 17, из них 14 в двух "
           "неполных документах (`44_ddd_usloviya`, `44_ventilyaciya_usloviya`), поэтому долю «верно не найдено» читать осторожно.", "",
           "## Профиль документа", "", "| Документ | эталон | правила |", "|---|---|---|"]
    for p in profiles:
        out.append(f"| {Path(p['doc']).stem} | {p['expected']} | {p['got']}{'' if p['ok'] else ' (ошибка)'} |")
    out.append("")
    out += table("По ключам", summary["by_key"], "ключ")
    out += table("По типам", summary["by_type"], "тип")
    out += table("По документам", summary["by_doc"], "документ")
    out += ["## Статусы правил против эталона", "",
            "| статус эталона | " + " | ".join(sorted({r['rules_status'] for r in rows})) + " |",
            "|---|" + "---|" * len({r['rules_status'] for r in rows})]
    rules_statuses = sorted({r["rules_status"] for r in rows})
    for g in ("present", "blank", "conflict", "absent"):
        c = Counter(r["rules_status"] for r in rows if r["grules_status"] == g)
        out.append(f"| {g} ({sum(c.values())}) | " + " | ".join(str(c.get(o, 0)) for o in rules_statuses) + " |")
    out.append("")
    false_pos = [r for r in rows if r["grules_status"] == "absent" and r["rules_status"] in FOUND]
    misses = [r for r in rows if r["grules_status"] != "absent" and r["rules_status"] not in FOUND]
    wrong_clause = [r for r in rows if r["clause_ok"] is False]
    for title, items in (("Ложные находки (эталон: условия нет)", false_pos),
                         ("Пропуски (эталон: условие есть)", misses),
                         ("Найдено, но не тот пункт", wrong_clause)):
        out += [f"## {title}: {len(items)}", ""]
        if items:
            out += ["| документ | ключ | эталон | пункты эталона | правила | пункты правил |", "|---|---|---|---|---|---|"]
            for r in items[:FAIL_SHOWN * 3]:
                out.append(f"| {r['doc']} | {r['key']} | {r['grules_status']} | {', '.join(r['grules_clauses']) or '-'} | "
                           f"{r['rules_status']} | {', '.join(r['rules_clauses']) or '-'} |")
            if len(items) > FAIL_SHOWN * 3:
                out.append(f"\n(показаны первые {FAIL_SHOWN * 3}, полный список в `{path.with_suffix('.json').name}`)")
        out.append("")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


# --- Условия моделью (punkt_v2/fields.py) ----------------------------------------

STATUS_COLUMNS = ("present", "blank", "absent", "conflict", "unclear")
STEM = 5  # слово сравнивается по первым 5 буквам: «оказания» и «оказанию» совпадут


def make_model(spec):
    """Модель по строке --model: stub | aitunnel:<имя> | neuraldeep:<имя> | ollama:<имя>."""
    from punkt_v2.fields import StubConditionsModel
    if spec == "stub":
        return StubConditionsModel()
    kind, _, name = spec.partition(":")
    if not name:
        raise SystemExit(f"--model {spec}: нужно stub, aitunnel:<модель>, neuraldeep:<модель> или ollama:<модель>")
    from punkt_v2 import models
    if kind in models.CLOUDS:
        return models.make_cloud_model(kind, name)
    if kind == "ollama":
        from punkt_v2.settings import Settings
        return models.make_ollama_model(Settings.from_env().ollama_url, name)
    raise SystemExit(f"неизвестный провайдер: {kind}")


class Counting:
    """Обёртка модели: вызовы, токены (если адаптер их отдаёт), коды ошибок, время."""

    def __init__(self, inner):
        self.inner, self.provider, self.name = inner, inner.provider, inner.name
        self.calls, self.input_tokens, self.output_tokens, self.seconds = 0, 0, 0, 0.0

    def answer(self, schema, system, prompt):
        self.calls += 1
        started = time.monotonic()
        try:
            return self.inner.answer(schema, system, prompt)
        finally:
            self.seconds += time.monotonic() - started
            usage = getattr(self.inner, "last_usage", None) or {}
            self.input_tokens += usage.get("input_tokens", 0)
            self.output_tokens += usage.get("output_tokens", 0)


def value_match(pred, gold):
    """Значение модели против эталонного: числа эталона все есть у модели и половина
    его слов (по основе) тоже. Эталон пустой: не сравниваем (None)."""
    from check_answers_set import numbers
    if not gold.strip():
        return None
    if numbers(gold) - numbers(pred):
        return False
    words = lambda t: {w[:STEM] for w in re.findall(r"\w+", t.lower().replace("ё", "е")) if len(w) >= 3}
    g = words(gold)
    return bool(g) and len(g & words(pred)) / len(g) >= 0.5


def evaluate_model(gold, model, retriever_name):
    from app.analysis import analyse_document
    from eval_answers import load_document
    from punkt_v2.fields import extract_conditions
    from punkt_v2.model_boundary import OpenDataRegistry
    retriever, index_dir = None, None
    if retriever_name == "e5":
        from punkt_v2.retrieval import E5Encoder, E5Search
        encoder = E5Encoder().load_now()
        if encoder.state != "ready":
            sys.exit(f"e5 недоступен: {encoder.message}")  # без тихого отката, как в eval_answers
        index_dir = tempfile.TemporaryDirectory(prefix="punkt-fields-e5-")
        retriever = E5Search(encoder, Path(index_dir.name))
    registry = OpenDataRegistry.from_dirs()
    counting = Counting(model)
    rows, docs = [], []
    for entry in gold["docs"]:
        document, _ = load_document(entry["doc"])
        if retriever is not None:
            retriever.build_index(document)  # как jobs.py после нарезки
        rules = analyse_document(document["spans"], profile="auto", party="neutral", legal_pack=None, llm=None)
        calls_before, chars = counting.calls, 0
        started = time.monotonic()
        result = extract_conditions(document, counting, retriever=retriever, registry=registry,
                                    rules_fields=rules["fields"], profile=rules["profile"])
        docs.append({"doc": Path(entry["doc"]).stem, "type": entry["type"], "profile": result.profile,
                     "calls": counting.calls - calls_before, "groups": result.groups,
                     "prompt_chars": result.prompt_chars, "errors": result.errors,
                     "seconds": round(time.monotonic() - started, 1)})
        clause_by_id = {s["id"]: s.get("clause") or "" for s in document["spans"]}
        rules_by_key = {f["key"]: f for f in rules["fields"]}
        got = {f["key"]: f for f in result.fields}
        for f in entry["fields"]:
            g = got.get(f["key"])
            rules_status = rules_by_key[f["key"]]["status"]
            rules_clauses = sorted({clause_by_id.get(i, "") for i in rules_by_key[f["key"]]["source_ids"]})
            gold_found = f["status"] != "absent"
            status = g["status"] if g else "unclear"
            # Что видит пользователь: ответ модели или, при unclear, результат правил.
            shown_found = status in ("present", "blank", "conflict") if status != "unclear" else rules_status in FOUND
            shown_clauses = g["clauses"] if g and g["mode"] == "llm" else rules_clauses
            row = {"doc": Path(entry["doc"]).stem, "type": entry["type"], "key": f["key"],
                   "grules_status": f["status"], "grules_clauses": f["clauses"], "gold_value": f["value"],
                   "status": status, "mode": g["mode"] if g else "rules", "reason": g["reason"] if g else "missing",
                   "model_status": g.get("model_status") if g else None,
                   "value": g["value"] if g and g["mode"] == "llm" else "", "note": g["note"] if g else "",
                   "clauses": shown_clauses, "rules_status": rules_status,
                   "candidate_clauses": result.candidate_clauses.get(f["key"], []),
                   "status_ok": status == f["status"], "found_ok": shown_found == gold_found, "clause_ok": None,
                   "clause_precise": None, "value_ok": None, "candidate_ok": None}
            if gold_found:
                row["candidate_ok"] = any(clause_match(c, gc) for c in row["candidate_clauses"] for gc in f["clauses"])
            if gold_found and shown_found and shown_clauses:
                row["clause_ok"] = any(clause_match(c, gc) for c in shown_clauses for gc in f["clauses"])
            if gold_found and row["mode"] == "llm" and shown_clauses:
                row["clause_precise"] = all(any(clause_match(c, gc) for gc in f["clauses"]) for c in shown_clauses)
            if f["status"] == "present" and status == "present":
                row["value_ok"] = value_match(row["value"], f["value"])
            rows.append(row)
    if index_dir is not None:
        index_dir.cleanup()
    usage = {"calls": counting.calls, "input_tokens": counting.input_tokens,
             "output_tokens": counting.output_tokens, "model_seconds": round(counting.seconds, 1)}
    return rows, docs, usage


def summarize_model(rows):
    def share(items, key):
        values = [r[key] for r in items if r[key] is not None]
        return sum(bool(v) for v in values), len(values)

    def one(sub):
        return {"n": len(sub), "status4": share(sub, "status_ok"), "found": share(sub, "found_ok"),
                "absent_ok": share([r for r in sub if r["grules_status"] == "absent"], "found_ok"),
                "blank_ok": share([r for r in sub if r["grules_status"] == "blank"], "status_ok"),
                "clause": share(sub, "clause_ok"), "clause_precise": share(sub, "clause_precise"),
                "value": share(sub, "value_ok"), "candidates": share(sub, "candidate_ok"),
                "llm": sum(r["mode"] == "llm" for r in sub)}
    by_key = defaultdict(list)
    for r in rows:
        by_key[r["key"]].append(r)
    matrix = {g: dict(Counter(r["status"] for r in rows if r["grules_status"] == g))
              for g in ("present", "blank", "absent", "conflict")}
    return {"overall": one(rows), "by_key": {k: one(v) for k, v in by_key.items()},
            "by_type": {t: one([r for r in rows if r["type"] == t]) for t in ("services", "employment")},
            "matrix": matrix, "reasons": dict(Counter(r["reason"] for r in rows if r["reason"]))}


def frac(pair):
    return pct(*pair)


def write_model_md(path, model_name, retriever_name, rows, docs, summary, usage, rules_summary, seconds):
    s = summary["overall"]
    calls = [d["calls"] for d in docs]
    lines = [f"# Условия моделью: `{model_name}`, поиск `{retriever_name}`", "",
             "Создано `scripts/eval_fields.py --model`. Модуль `punkt_v2/fields.py` (structured output + SGR, проверка кодом). "
             "Эталон `data/eval/fields_v2.json` (134 записи, 11 документов) написал ИИ-исполнитель, человек его не проверял. "
             f"Версия промпта и схемы `{usage['prompt_version']}`. Время прогона {seconds} с, из них модель "
             f"{usage['model_seconds']} с.", "",
             "## Итог", "",
             "| метрика | модель | правила |", "|---|---|---|",
             f"| статус из четырёх (present/blank/absent/conflict) верен | {frac(s['status4'])} | не различают |",
             f"| «есть / нет» верно (что видит пользователь; unclear = результат правил) | {frac(s['found'])} | "
             f"{pct(rules_summary['status_ok'], rules_summary['n'])} |",
             f"| из условий «нет» показано «нет» | {frac(s['absent_ok'])} | "
             f"{pct(rules_summary['absent_ok'], rules_summary['gold_absent'])} |",
             f"| из «в шаблоне пропуск» статус blank | {frac(s['blank_ok'])} | 0 (не различают) |",
             f"| пункт верен (оба нашли, хотя бы один источник в эталонном пункте) | {frac(s['clause'])} | "
             f"{pct(rules_summary['clause_ok'], rules_summary['both_found'])} |",
             f"| все пункты-источники модели в эталоне (строже, только ответы модели) | {frac(s['clause_precise'])} | - |",
             f"| значение совпало (present у обоих, эталон со значением) | {frac(s['value'])} | не сравнивается |",
             f"| потолок: эталонный пункт среди кандидатов | {frac(s['candidates'])} | - |",
             f"| ответ модели принят проверкой кодом | {pct(s['llm'], s['n'])} | - |", "",
             f"Вызовов модели {usage['calls']} (на договор {min(calls)}–{max(calls)}, в среднем {sum(calls) / len(calls):.1f}), "
             f"токенов на входе {usage['input_tokens']}, на выходе {usage['output_tokens']}"
             + (f", стоимость {usage['cost_rub']} ₽ (цена {usage['price_rub_per_mtok'][0]:g}/"
                f"{usage['price_rub_per_mtok'][1]:g} ₽ за 1 млн токенов вход/выход). " if "cost_rub" in usage else ". ")
             + f"Промпт на договор в среднем {sum(d['prompt_chars'] for d in docs) // len(docs)} знаков.", "",
             "Как читать. «Статус из четырёх» строгий: unclear всегда ошибка. «Есть / нет» сравним с базовой линией правил "
             "(`fields_eval_rules.md`): там unclear правил считался «найдено», здесь unclear модуля показывает результат правил. "
             "Значение совпало: все числа эталона есть в значении модели и не меньше половины слов эталона (по первым "
             f"{STEM} буквам). Потолок: нашёл ли поиск (e5 по описанию условия + фрагменты правил) эталонный пункт вообще.", "",
             "## Матрица статусов (строки эталон, столбцы модуль)", "",
             "| эталон | " + " | ".join(STATUS_COLUMNS) + " |", "|---|" + "---|" * len(STATUS_COLUMNS)]
    for g, counts in summary["matrix"].items():
        lines.append(f"| {g} ({sum(counts.values())}) | " + " | ".join(str(counts.get(c, 0)) for c in STATUS_COLUMNS) + " |")
    lines += ["", "Причины unclear: " + (", ".join(f"{k} {v}" for k, v in sorted(summary["reasons"].items())) or "нет") + ".", ""]
    for title, data, first in (("По ключам", summary["by_key"], "ключ"), ("По типам", summary["by_type"], "тип")):
        lines += [f"## {title}", "", f"| {first} | записей | статус из 4 | есть/нет | пункт | значение | потолок | принято |",
                  "|---|---|---|---|---|---|---|---|"]
        for k, v in data.items():
            lines.append(f"| {k} | {v['n']} | {frac(v['status4'])} | {frac(v['found'])} | {frac(v['clause'])} | "
                         f"{frac(v['value'])} | {frac(v['candidates'])} | {v['llm']} |")
        lines.append("")
    lines += ["## По документам", "", "| документ | вызовов | промпт, знаков | время, с | ошибки модели |", "|---|---|---|---|---|"]
    for d in docs:
        lines.append(f"| {d['doc']} | {d['calls']} | {d['prompt_chars']} | {d['seconds']} | {', '.join(d['errors']) or '-'} |")
    wrong = [r for r in rows if not r["status_ok"]]
    lines += ["", f"## Статус не совпал: {len(wrong)}", "",
              "| документ | ключ | эталон | модуль | причина | пункты эталона | пункты модуля |", "|---|---|---|---|---|---|---|"]
    for r in wrong:
        lines.append(f"| {r['doc']} | {r['key']} | {r['grules_status']} | {r['status']}"
                     f"{' (модель: ' + r['model_status'] + ')' if r['model_status'] else ''} | {r['reason'] or '-'} | "
                     f"{', '.join(r['grules_clauses']) or '-'} | {', '.join(r['clauses']) or '-'} |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main_model(gold, spec, retriever_name, price=None):
    model = make_model(spec)
    started = time.monotonic()
    rows, docs, usage = evaluate_model(gold, model, retriever_name)
    from punkt_v2.fields import PROMPT_VERSION
    usage["prompt_version"] = PROMPT_VERSION
    if price:
        usage["price_rub_per_mtok"] = price
        usage["cost_rub"] = round((usage["input_tokens"] * price[0] + usage["output_tokens"] * price[1]) / 1e6, 2)
    seconds = round(time.monotonic() - started, 1)
    summary = summarize_model(rows)
    rules_path = REPORTS / "fields_eval_rules.json"
    rules_summary = json.loads(rules_path.read_text(encoding="utf-8"))["summary"]["overall"]
    name = re.sub(r"[^\w.-]+", "_", spec)
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / f"fields_eval_{name}.json").write_text(json.dumps(
        {"model": spec, "retriever": retriever_name, "summary": summary, "usage": usage, "docs": docs, "rows": rows},
        ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    write_model_md(REPORTS / f"fields_eval_{name}.md", spec, retriever_name, rows, docs, summary, usage,
                   rules_summary, seconds)
    s = summary["overall"]
    print(f"{spec}: статус из 4 {frac(s['status4'])}, есть/нет {frac(s['found'])}, нет→нет {frac(s['absent_ok'])}, "
          f"blank {frac(s['blank_ok'])}, пункт {frac(s['clause'])}, значение {frac(s['value'])}, "
          f"потолок {frac(s['candidates'])}; вызовов {usage['calls']}, токенов {usage['input_tokens']}+"
          f"{usage['output_tokens']}, {usage.get('cost_rub', '?')} ₽; отчёт reports/fields_eval_{name}.md")


def main():
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    set_reading_font()
    gold = json.loads(GOLD.read_text(encoding="utf-8-sig"))
    args = sys.argv[1:]
    if args:
        import argparse
        parser = argparse.ArgumentParser(description="Оценка условий: правила (без аргументов) или модель.")
        parser.add_argument("--model", required=True, help="stub | aitunnel:<модель> | neuraldeep:<модель> | ollama:<модель>")
        parser.add_argument("--retriever", choices=("e5", "legacy"), default="e5")
        parser.add_argument("--price", nargs=2, type=float, metavar=("ВХОД", "ВЫХОД"),
                            help="цена модели, ₽ за 1 млн токенов: стоимость прогона в отчёт")
        options = parser.parse_args(args)
        return main_model(gold, options.model, options.retriever, options.price)
    started = time.monotonic()
    rows, profiles = evaluate(gold)
    seconds = round(time.monotonic() - started, 1)
    summary = summarize(rows)
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "fields_eval_rules.json").write_text(
        json.dumps({"summary": summary, "profiles": profiles, "rows": rows}, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8")
    write_md(REPORTS / "fields_eval_rules.md", rows, profiles, summary, gold, seconds)
    s = summary["overall"]
    print(f"записей {s['n']}: статус верен {pct(s['status_ok'], s['n'])}, найдено из имеющихся "
          f"{pct(s['found_ok'], s['gold_found'])}, верно не найдено {pct(s['absent_ok'], s['gold_absent'])}, "
          f"пункт {pct(s['clause_ok'], s['both_found'])}; профиль верен у {sum(p['ok'] for p in profiles)}/{len(profiles)}")


if __name__ == "__main__":
    main()
