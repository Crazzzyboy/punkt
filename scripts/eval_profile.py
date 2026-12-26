"""Определение типа договора: app.analysis._profile (профиль auto) против верного типа.

Запуск из корня репозитория (модель и сеть не нужны):
    python scripts/eval_profile.py                 # без договоров из test
    python scripts/eval_profile.py --split test    # только test, один раз на готовой версии

Документы: открытые договоры в текстовом виде (data/goszakupki/interim/txt, data/labor/txt,
data/lease/txt, data/samples). Разбор и нарезка те же, что в приложении (eval_answers.parse_spans). Один
файл (fed_postavka_tsr.txt) приложение как текст не принимает: в нём служебный символ,
поэтому берётся исходный DOCX.
Верный тип: госзакупки из поля contract_type в data/goszakupki/processed/<имя>.json,
data/labor трудовые, data/lease аренда и наём, у синтетики тип записан здесь. Подряд до 23.12.2026
относился к профилю services, теперь это свой тип works.
Договоры, отложенные в test (split в data/eval/fields_types.json), по умолчанию не разбираются.
Приказы не договоры: верный ответ для них other («другой документ»), в общий счёт не входят.
Редакции одного договора (имя с _v1, _v2…) похожи друг на друга, поэтому счёта два:
по файлам и по договорам (договор верен, если верны все его редакции).

Пишет reports/profile_eval.json и .md.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
REPORTS = ROOT / "reports"

EXPECTED = {"услуги": "services", "подряд": "works", "поставка": "supply", "аренда или наём": "lease", "трудовой": "employment",
            "приказ (не договор)": "other"}
SAMPLES = {"employment": "трудовой", "employment_risky_a": "трудовой", "employment_risky_b": "трудовой",
           "services": "услуги", "lease_risky_a": "аренда или наём", "lease_risky_b": "аренда или наём",
           "supply_risky_a": "поставка", "supply_risky_b": "поставка", "works_risky_a": "подряд", "works_risky_b": "подряд"}
NOT_CONTRACT = "приказ (не договор)"
INSTEAD = {"fed_postavka_tsr": ROOT / "data/goszakupki/raw/egov66/fed_postavka_tsr.docx"}
PROFILES = ("employment", "services", "supply", "lease", "works", "other")
PROFILE_TITLES = {"employment": "трудовой", "services": "услуги", "supply": "поставка",
                  "lease": "аренда или наём", "works": "подряд", "other": "другой документ"}


def collect(split: str = "dev") -> list[dict]:
    """Документы с верным типом: путь, имя, тип словами, имя договора без номера редакции."""
    items = []
    for path in sorted((ROOT / "data/goszakupki/interim/txt").glob("*.txt")):
        meta = ROOT / "data/goszakupki/processed" / f"{path.stem}.json"
        kind = (json.loads(meta.read_text(encoding="utf-8"))["contract_type"] if meta.is_file() else NOT_CONTRACT)
        items.append({"path": INSTEAD.get(path.stem, path), "kind": kind})
    items += [{"path": p, "kind": "трудовой"} for p in sorted((ROOT / "data/labor/txt").glob("*.txt"))]
    items += [{"path": p, "kind": "аренда или наём"} for p in sorted((ROOT / "data/lease/txt").glob("*.txt"))]
    items += [{"path": ROOT / "data/samples" / f"{name}.txt", "kind": kind} for name, kind in SAMPLES.items()]
    return [{"doc": i["path"].relative_to(ROOT).as_posix(), "name": i["path"].stem, "kind": i["kind"],
             "contract": re.sub(r"_v\d+$", "", i["path"].stem)} for i in items if (i["path"].stem in held_out()) == (split == "test")]


def held_out() -> set[str]:
    """Имена договоров, отложенных в test: их не разбираем без --split test."""
    docs = json.loads((ROOT / "data/eval/fields_types.json").read_text(encoding="utf-8"))["docs"]
    return {Path(d["doc"]).stem for d in docs if d["split"] == "test"}


def word_counts(spans: list[dict]) -> dict:
    """Сколько слов-признаков каждого типа в тексте и какие встретились чаще всего."""
    from app.analysis import _INJECTION, PROFILE_WORDS, normalise
    text = normalise("\n".join(s["text"] for s in spans if not _INJECTION.search(s["text"])))
    found = {profile: Counter(re.findall(pattern, text)) for profile, pattern in PROFILE_WORDS.items()}
    return {profile: {"count": sum(words.values()), "top": words.most_common(3)} for profile, words in found.items()}


def detect(item: dict) -> dict:
    from app.analysis import _profile
    from eval_answers import parse_spans
    spans = parse_spans(ROOT / item["doc"], "profile_eval")
    got = _profile(spans, "auto")
    return item | {"expected": EXPECTED[item["kind"]], "got": got, "ok": got == EXPECTED[item["kind"]],
                   "words": word_counts(spans)}


def summarize(rows: list[dict]) -> dict:
    """Счёт по файлам и по договорам отдельно для договоров и приказов."""
    contracts = [r for r in rows if r["kind"] != NOT_CONTRACT]
    orders = [r for r in rows if r["kind"] == NOT_CONTRACT]

    def both(group: list[dict]) -> dict:
        by_contract: dict[str, list[bool]] = {}
        for r in group:
            by_contract.setdefault(r["contract"], []).append(r["ok"])
        return {"files": len(group), "files_ok": sum(r["ok"] for r in group),
                "contracts": len(by_contract), "contracts_ok": sum(all(v) for v in by_contract.values())}

    kinds = [k for k in EXPECTED if any(r["kind"] == k for r in rows)]
    return {"all": both(contracts), "not_contracts": both(orders),
            "by_kind": {k: both([r for r in rows if r["kind"] == k]) for k in kinds},
            "matrix": {k: {p: sum(r["got"] == p for r in rows if r["kind"] == k) for p in PROFILES} for k in kinds}}


def share(ok: int, total: int) -> str:
    return f"{ok}/{total} ({ok / total:.0%})" if total else "нет документов"


def write_md(report: dict, path: Path) -> None:
    s, rows = report["summary"], report["rows"]
    total, orders = s["all"], s["not_contracts"]
    lines = ["# Определение типа договора", "",
             f"Скрипт `scripts/eval_profile.py`, {report['generated']}. Тип определяет `app.analysis._profile` "
             "(профиль auto): сначала смотрит название договора, если его нет, считает слова-признаки. Модель не участвует. "
             "Верный тип госзакупок взят из `contract_type` в `data/goszakupki/processed`, договоры `data/labor` трудовые, `data/lease` аренда и наём. "
             + ("Только договоры, отложенные в test." if report.get("split") == "test" else "Семь договоров, отложенных в test, не разбирались."),
             "", f"**Верно по файлам: {share(total['files_ok'], total['files'])}. "
             f"Верно по договорам: {share(total['contracts_ok'], total['contracts'])}** "
             "(редакции одного контракта считаются одним договором, он верен, если верны все редакции). "
             + (f"Приказы, которые не являются договором, отдельно: {share(orders['files_ok'], orders['files'])}."
                if orders["files"] else ""), "",
             "## Верный тип и определённый", "",
             "Числа в столбцах: файлов.", "",
             "| верный тип | " + " | ".join(PROFILE_TITLES[p] for p in PROFILES)
             + " | верно, файлов | верно, договоров |", "|---" * (len(PROFILES) + 3) + "|"]
    for kind, got in s["matrix"].items():
        k = s["by_kind"][kind]
        lines.append(f"| {kind} | " + " | ".join(str(got[p]) for p in PROFILES)
                     + f" | {k['files_ok']}/{k['files']} | {k['contracts_ok']}/{k['contracts']} |")
    wrong = [r for r in rows if not r["ok"]]
    lines += ["", f"## Ошибки: {len(wrong)} файлов", ""]
    if wrong:
        lines += ["| документ | верный тип | определён | слов верного типа | слов выбранного типа | что перевесило |",
                  "|---|---|---|---|---|---|"]
    for r in wrong:
        right, chosen = r["words"].get(r["expected"]), r["words"].get(r["got"])
        top = ", ".join(f"«{w}» {n}" for w, n in chosen["top"]) if chosen else "слов-признаков меньше двух"
        lines.append(f"| {r['name']} | {r['kind']} | {PROFILE_TITLES[r['got']]} | {right['count'] if right else '–'} | "
                     f"{chosen['count'] if chosen else '–'} | {top} |")
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def main() -> None:
    from punkt_v2.settings import ensure_reading_font
    ensure_reading_font()
    started = time.monotonic()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--split", choices=("dev", "test"), default="dev", help="test: только отложенные договоры")
    split = parser.parse_args().split
    items = collect(split)
    with ThreadPoolExecutor(8) as pool:  # каждый файл parse_file разбирает в своём процессе; больше не держим из-за памяти
        rows = list(pool.map(detect, items))
    report = {"generated": time.strftime("%Y-%m-%d %H:%M"), "split": split, "seconds": round(time.monotonic() - started, 1),
              "summary": summarize(rows), "rows": rows}
    name = "profile_eval" + ("_test" if split == "test" else "")
    (REPORTS / f"{name}.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8",
                                               newline="\n")
    write_md(report, REPORTS / f"{name}.md")
    print(json.dumps(report["summary"], ensure_ascii=False, indent=1), report["seconds"], "с")


if __name__ == "__main__":
    main()
