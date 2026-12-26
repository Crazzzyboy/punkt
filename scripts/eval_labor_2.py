"""Замер поиска на втором трудовом наборе data/eval/retrieval_labor_2.json (без модели).

Запуск из корня репозитория:  python scripts/eval_labor_2.py
Пишет reports/labor_2_eval.json; выводы в reports/labor_2_eval.md пишутся вручную по прогону.

Те же функции и метрики, что в eval_retrieval.py и retrieval_exp.py (по цитате),
те же пороги отказа с dev основного набора (reports/retrieval_exp_v2.json, только чтение).
Ничего не подбирается; существующие отчёты не меняются.
"""
from __future__ import annotations

import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import eval_retrieval as ev  # noqa: E402
from retrieval_exp import THRESHOLD_VARIANTS, doc_chunks  # noqa: E402

from punkt_v2.settings import ensure_reading_font  # noqa: E402

DATASET = ROOT / "data" / "eval" / "retrieval_labor_2.json"
OUT_JSON = ROOT / "reports" / "labor_2_eval.json"
VARIANTS = ("words_raw", "e5", "e5_rerank")  # BM25 и RRF требуют rank_bm25


def main() -> None:
    ensure_reading_font()
    items = json.loads(DATASET.read_text(encoding="utf-8"))
    thresholds_src = json.loads((ROOT / "reports" / "retrieval_exp_v2.json").read_text(encoding="utf-8"))["thresholds"]
    results, thresholds = {}, {}
    for name in VARIANTS:
        start = time.perf_counter()
        rows = ev.evaluate(ev.SEARCHES[name], items, with_old_context=False)
        m = ev.metrics(rows, "rank_quote")
        results[name] = {"metrics": m, "seconds": round(time.perf_counter() - start, 1), "rows": rows}
        print(f"  {name:14} R@5 {m['recall@5']:.3f} MRR {m['mrr']:.3f} hit@5 {m['hit@5']:.3f}")
        if name in THRESHOLD_VARIANTS:
            t = thresholds_src[name]["threshold"]
            un = [r for r in rows if not r["answerable"]]
            an = [r for r in rows if r["answerable"]]
            lost = lambda r: r["top_score"] is None or r["top_score"] < t  # noqa: E731
            thresholds[name] = {"threshold": t, "refusals_caught": sum(map(lost, un)), "unanswerable": len(un),
                                "answers_lost": sum(map(lost, an)), "answerable": len(an),
                                "median_top_score_answerable": round(statistics.median(r["top_score"] for r in an), 4)}
    by_doc = {}
    for d in sorted({i["doc"] for i in items}):
        rows = [r for r in results["e5"]["rows"] if r["doc"] == d]
        by_doc[Path(d).name] = {"chunks": len(doc_chunks(d)), "metrics_e5": ev.metrics(rows, "rank_quote")}
    report = {"generated": time.strftime("%Y-%m-%d %H:%M"), "dataset": "data/eval/retrieval_labor_2.json",
              "questions": len(items), "answerable": sum(i["answerable"] for i in items),
              "metrics": {n: r["metrics"] for n, r in results.items()},
              "seconds": {n: r["seconds"] for n, r in results.items()},
              "thresholds": thresholds, "by_doc": by_doc,
              "rows": {n: r["rows"] for n, r in results.items()}}
    OUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    print(f"Отчёт: {OUT_JSON.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
