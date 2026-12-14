"""Оценка поиска фрагментов договора на наборе data/eval/retrieval_v2.json.

Запуск из корня репозитория:  python scripts/eval_retrieval.py
Пишет reports/retrieval_baseline.json и reports/retrieval_baseline.md (базовая линия;
в репозиторий не входят, её цифры есть в reports/retrieval_exp_v2.md).
С ключом --exp сравнивает варианты поиска v2 и пишет reports/retrieval_exp_v2.json
и .md (см. main_exp); --exp dev считает только dev и ничего не пишет: для подбора.

Поиск подключается функцией search(doc_path, question, k) -> [(текст фрагмента,
номер пункта, балл), ...] в порядке убывания балла. Базовая линия: поиск по
словам app/retrieval.py по фрагментам парсера app/parsing.py без нарезки по пунктам;
варианты поиска punkt_v2 подключает scripts/retrieval_exp.py.

Попадание фрагмента в ожидаемый пункт (основной способ): фрагмент содержит
ожидаемую цитату этого пункта после нормализации пробелов, либо цитата
разрезана границей фрагментов и фрагмент несёт её начало или конец не короче
PARTIAL_MIN знаков. Если поиск дал фрагменту номер пункта и это другой пункт
(не тот же и не родительский, как 2.4.6.5 для 2.4.6.5б), попадание не
засчитывается: в шаблонах есть пункты с дословно одинаковым текстом
(2.2.8 и 2.4.22 в договоре охраны). Номер пункта от парсера сам по себе
считается вторым способом, для сверки: парсер без нарезки ставит номер только
фрагменту, который начинается с номера, и не знает номеров вида «2.4.6.5б».
"""
from __future__ import annotations

import json
import os
import re
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATASET = ROOT / "data" / "eval" / "retrieval_v2.json"
REPORT_JSON = ROOT / "reports" / "retrieval_baseline.json"
REPORT_MD = ROOT / "reports" / "retrieval_baseline.md"
KS = (1, 3, 5, 10)
FETCH = 40          # столько фрагментов просим у поиска (search_spans больше 40 не отдаёт)
PARTIAL_MIN = 25    # минимум знаков цитаты у фрагмента, если цитата разрезана границей
OLD_ANSWER_LIMIT = 6  # answer_question: retrieve_spans(..., limit=6, max_chars=18000)

sys.path.insert(0, str(ROOT))


def norm(text: str) -> str:
    return " ".join(text.split())


# --- Базовая линия: поиск по словам без нарезки -------------------------------

_old_spans: dict[str, list[dict]] = {}


def old_spans(doc_path: str) -> list[dict]:
    """Фрагменты документа тем же путём, что в приложении: parse_file (отдельный
    процесс, разбиение TXT, копия для чтения) и тот же фильтр, что в answer_question."""
    if doc_path not in _old_spans:
        from app.parsing import parse_file
        from app.analysis import _INJECTION
        with tempfile.TemporaryDirectory(prefix="punkt-eval-") as pages:
            result = parse_file(ROOT / doc_path, "file", "doc", pages)
        _old_spans[doc_path] = [s for s in result["spans"] if not _INJECTION.search(s["text"])]
    return _old_spans[doc_path]


def old_search(doc_path: str, question: str, k: int) -> list[tuple[str, str, float]]:
    from app.retrieval import search_spans
    return [(r["span"]["text"], r["span"].get("clause", ""), r["score"])
            for r in search_spans(old_spans(doc_path), question, limit=k)]


def old_answer_context(doc_path: str, question: str) -> list[tuple[str, str]]:
    """Что на самом деле уходит в ответ: top-6 плюс до двух соседних фрагментов."""
    from app.retrieval import retrieve_spans
    return [(s["text"], s.get("clause", "")) for s in
            retrieve_spans(old_spans(doc_path), question, limit=OLD_ANSWER_LIMIT, max_chars=18000)]


SEARCHES = {"words_raw": old_search}

# Варианты поиска v2 (опыт, scripts/retrieval_exp.py). Тяжёлые пакеты грузятся при первом вызове.
from retrieval_exp import SEARCHES as EXP_SEARCHES, TUNING as EXP_TUNING  # noqa: E402
SEARCHES.update(EXP_SEARCHES)


# --- Сопоставление фрагмента с пунктом ----------------------------------------

def quote_hit(fragment: str, quote: str) -> str | None:
    """'full', 'partial' или None."""
    f, q = norm(fragment), norm(quote)
    if q in f:
        return "full"
    for i in range(len(q) - 1, PARTIAL_MIN - 1, -1):   # фрагмент кончается началом цитаты
        if f.endswith(q[:i]):
            return "partial"
    for j in range(1, len(q) - PARTIAL_MIN + 1):        # фрагмент начинается концом цитаты
        if f.startswith(q[j:]):
            return "partial"
    if len(f) >= PARTIAL_MIN and f in q:                 # фрагмент целиком внутри цитаты
        return "partial"
    return None


def clause_key(value: str) -> str:
    return str(value or "").strip().strip(".)").lower()


def same_or_parent(fragment_clause: str, expected: str) -> bool:
    f, e = clause_key(fragment_clause), clause_key(expected)
    return not f or e == f or e.startswith(f + ".") or (e.startswith(f) and e[len(f):].isalpha())


def hits_clause(text: str, fragment_clause: str, clause: str, quote: str) -> bool:
    """Основной способ: цитата в фрагменте и номер фрагмента не противоречит пункту."""
    return bool(quote_hit(text, quote)) and same_or_parent(fragment_clause, clause)


def ranks(results, item, method: str) -> list[int | None]:
    """Для каждого ожидаемого пункта: позиция (с 1) первого попавшего фрагмента или None."""
    out = []
    for clause, quote in zip(item["expected_clauses"], item["expected_quotes"]):
        rank = None
        for pos, (text, frag_clause, _score) in enumerate(results, 1):
            ok = (hits_clause(text, frag_clause, clause, quote) if method == "quote"
                  else clause_key(frag_clause) == clause_key(clause))
            if ok:
                rank = pos
                break
        out.append(rank)
    return out


def metrics(rows: list[dict], key: str) -> dict:
    rows = [r for r in rows if r["answerable"]]
    if not rows:
        return {}
    m = {"questions": len(rows)}
    for k in KS:
        m[f"recall@{k}"] = statistics.fmean(
            sum(1 for r in row[key] if r is not None and r <= k) / len(row[key]) for row in rows)
    for k in KS:
        m[f"hit@{k}"] = statistics.fmean(
            1.0 if any(r is not None and r <= k for r in row[key]) else 0.0 for row in rows)
    m["mrr"] = statistics.fmean(
        1 / min((r for r in row[key] if r is not None), default=float("inf")) for row in rows)
    return {name: round(value, 4) if isinstance(value, float) else value for name, value in m.items()}


# --- Прогон --------------------------------------------------------------------

def evaluate(search, items: list[dict], with_old_context: bool) -> list[dict]:
    rows = []
    for item in items:
        results = search(item["doc"], item["question"], FETCH)
        row = {"id": item["id"], "split": item["split"], "doc": item["doc"], "question": item["question"],
               "answerable": item["answerable"], "expected_clauses": item["expected_clauses"],
               "returned": len(results), "top_score": results[0][2] if results else None,
               "rank_quote": ranks(results, item, "quote"),
               "rank_clause": ranks(results, item, "clause"),
               "partial_hits": sum(1 for q in item["expected_quotes"]
                                   for t, _c, _s in results if quote_hit(t, q) == "partial"),
               "top5": [{"clause": c, "score": s, "text": norm(t)[:160]} for t, c, s in results[:5]]}
        if with_old_context:
            context = old_answer_context(item["doc"], item["question"])
            row["answer_context_size"] = len(context)
            row["answer_context_found"] = [any(hits_clause(t, c, clause, q) for t, c in context)
                                           for clause, q in zip(item["expected_clauses"], item["expected_quotes"])]
        rows.append(row)
    return rows


def coverage(items: list[dict]) -> dict:
    """Можно ли вообще найти цитату в фрагментах парсера без нарезки и какой номер он им дал."""
    total = full = partial = numbered = 0
    for item in items:
        spans = old_spans(item["doc"])
        for clause, quote in zip(item["expected_clauses"], item["expected_quotes"]):
            total += 1
            hits = [(quote_hit(s["text"], quote), s.get("clause", "")) for s in spans]
            kinds = {h for h, _ in hits if h}
            full += "full" in kinds
            partial += "full" not in kinds and "partial" in kinds
            numbered += any(h and clause_key(c) == clause_key(clause) for h, c in hits)
    return {"expected_clauses": total, "quote_in_one_fragment": full, "quote_split_between_fragments": partial,
            "quote_fragment_has_right_clause_number": numbered}


def fmt(value) -> str:
    return f"{value:.3f}" if isinstance(value, float) else str(value)


def write_md(report: dict) -> None:
    lines = ["# Базовая линия поиска: поиск по словам без нарезки по пунктам", "",
             f"Набор: `data/eval/retrieval_v2.json`, вопросов {report['questions']} "
             f"(с ответом {report['answerable']}). Поиск: `{report['search']}`, без модели. "
             f"Прогон {report['seconds']} с, {report['generated']}.", "",
             "Попадание: фрагмент содержит ожидаемую цитату пункта (пробелы нормализованы) "
             f"или её начало/конец от {PARTIAL_MIN} знаков, если цитата разрезана границей фрагментов; "
             "фрагмент с номером другого (не родительского) пункта не засчитывается, потому что в шаблонах "
             "встречаются пункты с одинаковым текстом. "
             "recall@k: доля ожидаемых пунктов в первых k фрагментах, среднее по вопросам с ответом. "
             "hit@k: хотя бы один пункт в первых k. MRR: по первому верному фрагменту среди "
             f"первых {FETCH}.", ""]
    names = ["questions"] + [f"recall@{k}" for k in KS] + [f"hit@{k}" for k in KS] + ["mrr"]
    for title, key in (("Основной способ: по цитате", "by_quote"),
                       ("Для сверки: по номеру пункта от парсера", "by_clause_number")):
        lines += [f"## {title}", "", "| split | " + " | ".join(names) + " |",
                  "|---|" + "---|" * len(names)]
        for split in ("dev", "test", "all"):
            m = report["metrics"][key][split]
            lines.append(f"| {split} | " + " | ".join(fmt(m.get(n, "")) for n in names) + " |")
        lines.append("")
    c = report["coverage"]
    ctx = report["old_answer_context"]
    lines += ["## Разбор документа парсером без нарезки", "",
              f"- Ожидаемых пунктов: {c['expected_clauses']}. Цитата целиком в одном фрагменте: "
              f"{c['quote_in_one_fragment']}; разрезана границей фрагментов: {c['quote_split_between_fragments']}.",
              f"- Фрагмент с цитатой имеет верный номер пункта от парсера: {c['quote_fragment_has_right_clause_number']} "
              f"из {c['expected_clauses']}.",
              f"- Фрагментов в документах: " + ", ".join(f"`{Path(d).name}` {n}" for d, n in report["fragments_per_doc"].items()) + ".",
              f"- В ответ (`answer_question` → `retrieve_spans(limit=6)`: 6 лучших и до 2 соседних) "
              f"попадает {ctx['found']} из {ctx['expected']} ожидаемых пунктов ({fmt(ctx['recall'])}), "
              f"хотя бы один пункт у {ctx['hit']} из {ctx['questions']} вопросов.", ""]
    un = report["unanswerable"]
    lines += ["## Вопросы без ответа", "", un["verdict"], "",
              "| id | split | фрагментов найдено | лучший балл |", "|---|---|---|---|"]
    for r in un["rows"]:
        lines.append(f"| {r['id']} | {r['split']} | {r['returned']} | {fmt(r['top_score'])} |")
    lines += ["", f"Лучший балл у вопросов с ответом: минимум {fmt(un['answerable_top_score_min'])}, "
              f"медиана {fmt(un['answerable_top_score_median'])}.", ""]
    if report["answerable_without_results"]:
        lines += [f"Вопросы с ответом, на которые поиск не вернул ни одного фрагмента (ответ по такой выдаче "
                  f"был бы «не найдено»): {', '.join(report['answerable_without_results'])}.", ""]
    lines += ["## Промахи (не все ожидаемые пункты в первых 5)", ""]
    for r in report["misses"]:
        missed = [c for c, rank in zip(r["expected_clauses"], r["rank_quote"]) if rank is None or rank > 5]
        rank_text = ", ".join(f"{c}: {rank or f'нет в {FETCH}'}" for c, rank in zip(r["expected_clauses"], r["rank_quote"]))
        lines += [f"### {r['id']} ({r['split']})", "", f"Вопрос: {r['question']}", "",
                  f"Ожидались пункты {', '.join(r['expected_clauses'])}; не в первых 5: {', '.join(missed)}. "
                  f"Позиции: {rank_text}.", "", "Нашлось вместо:", ""]
        for i, f in enumerate(r["top5"][:3], 1):
            lines.append(f"{i}. п. {f['clause'] or '(без номера)'}, балл {fmt(f['score'])}: «{f['text']}»")
        lines.append("")
    REPORT_MD.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def set_reading_font() -> None:
    os.environ.setdefault("PUNKT_READING_FONT", next(
        (p for p in ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/DejaVuSans.ttf") if Path(p).is_file()), ""))


def main() -> None:
    set_reading_font()
    items = json.loads(DATASET.read_text(encoding="utf-8"))
    name = "words_raw"
    started = time.monotonic()
    rows = evaluate(SEARCHES[name], items, with_old_context=True)
    seconds = round(time.monotonic() - started, 1)

    by_split = {s: [r for r in rows if s == "all" or r["split"] == s] for s in ("dev", "test", "all")}
    answerable = [r for r in rows if r["answerable"]]
    unanswerable = [r for r in rows if not r["answerable"]]
    top_scores = [r["top_score"] for r in answerable if r["top_score"] is not None]
    refused = sum(1 for r in unanswerable if r["returned"] == 0)
    ctx_flags = [f for r in answerable for f in r["answer_context_found"]]
    report = {
        "search": name, "generated": time.strftime("%Y-%m-%d %H:%M"), "seconds": seconds,
        "questions": len(rows), "answerable": len(answerable),
        "metrics": {"by_quote": {s: metrics(v, "rank_quote") for s, v in by_split.items()},
                    "by_clause_number": {s: metrics(v, "rank_clause") for s, v in by_split.items()}},
        "coverage": coverage([i for i in items if i["answerable"]]),
        "fragments_per_doc": {d: len(s) for d, s in sorted(_old_spans.items())},
        "old_answer_context": {"questions": len(answerable), "expected": len(ctx_flags), "found": sum(ctx_flags),
                               "recall": round(statistics.fmean(sum(r["answer_context_found"]) / len(r["answer_context_found"]) for r in answerable), 4),
                               "hit": sum(1 for r in answerable if any(r["answer_context_found"]))},
        "unanswerable": {
            "verdict": (f"Порога или признака «не найдено» у поиска по словам нет: `search_spans` возвращает любой "
                        f"фрагмент с баллом больше нуля, то есть с хотя бы одним общим словом после стемминга и "
                        f"синонимов. `answer_question` отвечает «не найдено достаточно релевантных фрагментов» "
                        f"только при пустом списке. Пустой список получили {refused} из {len(unanswerable)} вопросов без ответа; "
                        f"остальные уходят в модель (или в извлекающий ответ) с найденными фрагментами, и "
                        f"отказ зависит только от модели."),
            "refused": refused, "rows": unanswerable,
            "answerable_top_score_min": min(top_scores), "answerable_top_score_median": round(statistics.median(top_scores), 4)},
        "answerable_without_results": [r["id"] for r in answerable if r["returned"] == 0],
        "misses": [r for r in answerable if any(x is None or x > 5 for x in r["rank_quote"])],
        "rows": rows,
    }
    REPORT_JSON.parent.mkdir(exist_ok=True)
    REPORT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    write_md(report)
    q = report["metrics"]["by_quote"]
    print(f"{name}: {len(rows)} вопросов за {seconds} с")
    for split in ("dev", "test", "all"):
        m = q[split]
        print(f"  {split:4} R@1 {m['recall@1']:.3f}  R@3 {m['recall@3']:.3f}  R@5 {m['recall@5']:.3f}  "
              f"R@10 {m['recall@10']:.3f}  MRR {m['mrr']:.3f}  hit@5 {m['hit@5']:.3f}")
    print(f"Отчёты: {REPORT_JSON.relative_to(ROOT)}, {REPORT_MD.relative_to(ROOT)}")


def take_set_option(argv: list[str]) -> list[str]:
    """--set ПУТЬ: набор вопросов вместо data/eval/retrieval_v2.json (для любого режима)."""
    global DATASET
    if "--set" in argv:
        i = argv.index("--set")
        DATASET = (ROOT / argv[i + 1]).resolve()
        argv = argv[:i] + argv[i + 2:]
    return argv


if __name__ == "__main__":
    sys.argv[1:] = take_set_option(sys.argv[1:])
    if sys.argv[1:2] == ["--exp"]:
        from retrieval_exp import main_exp
        main_exp(sys.modules[__name__], sys.argv[2] if len(sys.argv) > 2 else "all")
    else:
        main()
