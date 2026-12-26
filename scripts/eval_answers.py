"""Оценка ответов графа v2 (punkt_v2/qa_graph.py) проверками кодом, без судьи.

Запуск из корня репозитория:
    python scripts/eval_answers.py --model none              # извлечение без модели, поиск e5
    python scripts/eval_answers.py --model stub --repeats 3  # проверка обвязки на заглушке
    python scripts/eval_answers.py --model none --retriever legacy  # поиск по словам
    python scripts/eval_answers.py --model qwen3.5-9b                # облако AITunnel (dev_cloud)
    python scripts/eval_answers.py --model qwen3.5-9b --repeats 3 --cloud aitunnel --method function_calling
    python scripts/eval_answers.py --model qwen3.5-9b --ids ads_price,lab_d_salary  # пробный прогон
    python scripts/eval_answers.py --set types --model qwen3.5-9b    # аренда, поставка, подряд, часть dev
    python scripts/eval_answers.py --file data/eval/holdout_questions.json --split test ...  # закрытый набор, один раз
Все части замера одной командой, с общим потолком расходов: scripts/final_eval.py.

Облачная модель (любое имя, кроме none и stub) вызывается адаптером punkt_v2/models.py
только для документов из открытых наборов: граф проверяет это тем же open_data_gate,
что в приложении. Ключ AITUNNEL_KEY или NEURAL_DEEP_API_KEY: окружение или .env проекта.

Пишет reports/answers_eval_<модель>.json (по вопросу и сводка) и .md. По умолчанию поиск e5
(как в приложении); отчёты поиска по словам (--retriever legacy) без суффикса, e5 с _e5.
Для e5 векторы фрагментов считаются при разборе
документа тем же E5Search.build_index, что в jobs.py, и кладутся во временный каталог.

Вопросы: data/eval/retrieval_v2.json (42, «услуги и синтетика») и
data/eval/retrieval_labor.json (18, «трудовые»); эталоны data/eval/answers_v2.json.
Документ разбирается тем же путём, что в приложении (app.parsing.parse_file,
как в punkt_v2/jobs.py), и подаётся в граф полем document.

Проверки кодом, каждая отдельным столбцом (лекции 3 и 7: код отдельно от судьи,
поиск отдельно от генерации):
- цитаты: текст каждой цитаты дословно есть в тексте договора; если цитата несёт
  ожидаемую цитату пункта, её номер пункта не противоречит ожидаемому;
- опора: recall (доля ожидаемых пунктов среди процитированных) и precision
  (доля процитированных фрагментов, которые попали в ожидаемый пункт);
- отказ: на вопрос без ответа нужен отказ, на вопрос с ответом отказа быть не должно;
- факты: числа из must_include есть в тексте ответа или цитат;
- режим ответа, число вызовов модели, ошибки границы модели.
Итог «ответ прошёл» считает passed(): цитаты верны И (вопрос с ответом: процитирован
хотя бы один ожидаемый пункт; без ответа: отказ). Смысл ответа кодом не оценивается.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import sys
import tempfile
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

# Сопоставление цитаты с пунктом и разбор чисел берём из готовых скриптов, чтобы
# оценка ответов считала попадание так же, как оценка поиска и проверка эталонов.
from check_answers_set import numbers  # noqa: E402
from eval_retrieval import norm, quote_hit, same_or_parent  # noqa: E402
import types_sets  # noqa: E402

from punkt_v2.model_boundary import ModelBoundaryError, OpenDataRegistry, StubModel, StructuredModel  # noqa: E402
from punkt_v2.models import CLOUDS  # noqa: E402
from punkt_v2.number_check import full_dates  # noqa: E402
from punkt_v2.qa_graph import build_qa_graph  # noqa: E402
from punkt_v2.retrieval import RETRIEVERS, E5Encoder, E5Search, Retriever  # noqa: E402
from punkt_v2.settings import CLOUD_PRICES, ensure_reading_font  # noqa: E402

SETS = {"services": ROOT / "data" / "eval" / "retrieval_v2.json",
        "labor": ROOT / "data" / "eval" / "retrieval_labor.json"}
SET_TITLES = {"services": "услуги и синтетика", "labor": "трудовые", "employment": "трудовые",
              "lease": "аренда и наём", "supply": "поставка", "works": "подряд"}
# Вид вопроса: поле kind есть только в закрытом наборе holdout_questions.json.
KIND_TITLES = {"ordinary": "обычные вопросы", "date": "ответ дата", "conflict": "пункты противоречат",
               "false_premise": "ложная посылка", "no_answer": "ответа в договоре нет"}
ANSWERS = ROOT / "data" / "eval" / "answers_v2.json"
REPORTS = ROOT / "reports"
MODELS = ("none", "stub")  # особые имена; любое другое имя: модель провайдера --provider
# Цены AITunnel, ₽ за 1 млн токенов (ввод, вывод): та же таблица, по которой ворота облака считают резерв.
PRICES_RUB = {model: (p.input_rub, p.output_rub) for (cloud, model), p in CLOUD_PRICES.items() if cloud == "aitunnel"}
FAILURES_SHOWN = 5

# Явный отказ в тексте ответа модели (режим llm). Режим unavailable и отказ модели
# по схеме (status=not_found) ловятся отдельно, по состоянию графа.
REFUSAL = re.compile(
    r"(?:в|из)\s+(?:\w+\s+){0,2}?(?:договор\w*|контракт\w*|документ\w*|источник\w*|фрагмент\w*)[^.]{0,60}?"
    r"(?:не\s+(?:сказано|указан\w*|найден\w*|упомина\w*|говорится|содерж\w*|предусмотрен\w*|определ\w*)"
    r"|нет\s+(?:сведений|информации|данных|условия|такого|пункта))"
    r"|не\s+найдено\s+достаточно\s+релевантных", re.I)


# --- Модель --------------------------------------------------------------------

def make_model(name: str, provider: str = "dev_cloud", cloud: str = "aitunnel",
               method: str | None = None, **run) -> StructuredModel | None:
    """Фабрика модели по имени из командной строки.

    none: графу передаётся None, он отвечает извлечением фрагментов (базовая линия v2).
    stub: заглушка без сети, отвечает по первому найденному фрагменту: проверка обвязки.
    Другое имя: настоящая модель через адаптер punkt_v2/models.py (облако или Ollama);
    run: параметры types_sets.connect (учёт, потолок, кэш, предел ожидания).
    """
    match name:
        case "none":
            return None
        case "stub":
            return StubModel()
    return types_sets.connect(cloud if provider == "dev_cloud" else provider, name, method=method, **run)


class RecordingModel:
    """Обёртка модели: считает вызовы и запоминает коды ошибок границы.

    В состоянии графа остаётся только последняя ошибка (после удачного повтора
    её там уже нет), а для оценки нужны все.
    """

    def __init__(self, inner: StructuredModel):
        self.inner = inner
        self.provider = inner.provider
        self.name = inner.name
        self.method = getattr(inner, "method", None)
        self.calls = 0
        self.errors: list[str] = []
        self.tokens = {"input_tokens": 0, "output_tokens": 0}

    def reset(self) -> None:
        self.calls = 0
        self.errors = []
        self.tokens = {"input_tokens": 0, "output_tokens": 0}

    def answer(self, schema, system, prompt):
        self.calls += 1
        try:
            return self.inner.answer(schema, system, prompt)
        except ModelBoundaryError as exc:
            self.errors.append(exc.code)
            raise
        except Exception as exc:
            self.errors.append("model_failed:" + type(exc).__name__)
            raise
        finally:
            # Токены удачного вызова (адаптер models.py); у ответа, отклонённого границей, их нет.
            for key, value in (getattr(self.inner, "last_usage", None) or {}).items():
                self.tokens[key] = self.tokens.get(key, 0) + value


# --- Документ ------------------------------------------------------------------

def parse_spans(path: Path, file_id: str) -> list[dict]:
    """Фрагменты файла тем же путём, что в приложении: parse_file, затем нарезка по пунктам."""
    from app.parsing import parse_file
    from punkt_v2.segment import segment_parsed
    with tempfile.TemporaryDirectory(prefix="punkt-eval-") as pages:
        result = parse_file(path, file_id, "eval", pages)
        try:  # как в jobs.py: сбой нарезки оставляет фрагменты парсера
            result = segment_parsed(result, path, "eval", file_id)
        except Exception as exc:  # noqa: BLE001. Как в jobs.py: остаются фрагменты парсера, но сбой виден
            print(f"ВНИМАНИЕ: нарезка не удалась для {path.name}: {exc!r}", file=sys.stderr)
    return result["spans"]


def load_document(doc_path: str) -> tuple[dict, str]:
    """Документ в формате хранилища и исходный текст договора (для проверки дословности).

    Разбор как в punkt_v2/jobs.py: parse_file, segment_parsed, затем file_name, original_text, revision.
    Профиль auto и сторона neutral: значения по умолчанию при загрузке в API.
    """
    path = ROOT / doc_path
    file_id = hashlib.sha256(doc_path.encode()).hexdigest()[:32]
    spans = parse_spans(path, file_id)
    for span in spans:
        span["file_name"] = path.name
        span.setdefault("original_text", span["text"])
        span.setdefault("revision", 1)
    # ID документа свой у каждого файла: по нему поиск e5 находит индекс документа.
    document = {"id": file_id, "profile": "auto", "party": "neutral", "source_revision": 1,
                "files": [{"id": file_id, "name": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}],
                "spans": spans}
    # У DOCX текста без разбора нет: сверяем с тем, что прочитала программа.
    text = path.read_text(encoding="utf-8-sig") if path.suffix.lower() == ".txt" else "\n".join(s["original_text"] for s in spans)
    return document, text


# --- Проверки одного ответа ----------------------------------------------------

def check_citations(citations: list[dict], item: dict, doc_text: str) -> dict:
    """Цитаты и опора.

    Цитата попала в ожидаемый пункт, если несёт его ожидаемую цитату (целиком или
    разрезанную границей фрагмента, quote_hit) и её номер пункта не противоречит
    ожидаемому (тот же, родительский или пустой, same_or_parent): как в eval_retrieval.py.
    clause_conflict: цитата несёт ожидаемый текст, но подписана пунктом, которого нет
    среди ожидаемых. Номер другого ожидаемого пункта конфликтом не считается: в шаблонах
    бывают дословно одинаковые пункты (2.2.8 и 2.4.22 в договоре охраны), а парсер
    склеивает соседние пункты в один фрагмент (2.6 и 2.7 в форме Роструда).
    """
    text = norm(doc_text)
    expected = item["expected_clauses"]
    rows = []
    for c in citations:
        label = c.get("clause", "")
        label_expected = any(same_or_parent(label, e) for e in expected)
        hits, conflicts = [], []
        for clause, quote in zip(expected, item["expected_quotes"]):
            if quote_hit(c["text"], quote):
                if same_or_parent(label, clause):
                    hits.append(clause)
                elif not label_expected:
                    conflicts.append(clause)
        rows.append({"clause": c.get("clause", ""), "verbatim": norm(c["text"]) in text,
                     "hits": hits, "clause_conflicts": conflicts})
    hit_clauses = {h for r in rows for h in r["hits"]}
    return {
        "citations": rows,
        "citations_verbatim": all(r["verbatim"] for r in rows),
        "clause_conflicts": sum(len(r["clause_conflicts"]) for r in rows),
        "citations_ok": all(r["verbatim"] and not r["clause_conflicts"] for r in rows),
        "expected_cited": [c for c in expected if c in hit_clauses],
        # Опору у вопроса без ответа не считаем: ожидаемых пунктов нет.
        "recall": len(hit_clauses) / len(expected) if expected else None,
        "precision": (sum(1 for r in rows if r["hits"]) / len(rows) if rows else 0.0) if expected else None,
    }


def is_refusal(answer: dict, state: dict) -> bool:
    """Отказ: режим unavailable, отказ модели по схеме или явная фраза в ответе модели."""
    draft = state.get("draft") or {}
    return (answer["mode"] == "unavailable" or draft.get("status") == "not_found"
            or (answer["mode"] == "llm" and bool(REFUSAL.search(answer["answer"]))))


def check_facts(must_include: list[str], answer: dict) -> list[dict]:
    """Числа из must_include в тексте ответа или цитат. Факт без чисел не проверяется.

    Факт, где кроме даты чисел нет, найден и в другой записи даты: «30.06.2027» и «30 июня 2027 г.».
    basis: answer (нашлось в тексте модели) или citations (только в цитатах).
    В режиме извлечения текст ответа и есть цитаты, поэтому там всегда citations.
    """
    own_text = answer["answer"] if answer["mode"] == "llm" else ""
    quoted_text = "\n".join([c["text"] for c in answer["citations"]] + ([] if own_text else [answer["answer"]]))
    own, quoted = numbers(own_text), numbers(" ".join(c["text"] for c in answer["citations"]))
    if answer["mode"] != "llm":
        quoted |= numbers(answer["answer"])
    rows = []
    for fact in must_include:
        need = numbers(fact)
        if not need:
            continue
        dates = full_dates(fact)
        only_dates = need <= {n for d in dates for n in (d[:4], str(int(d[8:])), f"{int(d[8:])}.{d[5:7]}", f"{d[8:]}.{d[5:7]}")}
        said = [only_dates and set(dates) <= set(full_dates(text)) for text in (own_text, quoted_text)]
        basis = "answer" if need <= own or said[0] else "citations" if need <= own | quoted or said[1] else None
        rows.append({"fact": fact, "numbers": sorted(need), "found": basis is not None, "basis": basis})
    return rows


def passed(check: dict, answerable: bool, refused: bool) -> bool:
    """Итог «ответ прошёл»: цитаты верны И (есть ожидаемый пункт | отказ на вопрос без ответа)."""
    return check["citations_ok"] and (bool(check["expected_cited"]) if answerable else refused)


def draft_view(draft: dict, state: dict) -> dict | None:
    """Ответ модели до verify: статус, текст и пункты фрагментов, на которые она сослалась."""
    if not draft:
        return None
    aliases = state.get("aliases") or {}
    by_id = {s["id"]: s for s in state.get("candidates", [])}
    chosen = [by_id[aliases[a]] for a in dict.fromkeys(draft.get("source_ids", []))
              if a in aliases and aliases[a] in by_id]
    return {"status": draft.get("status"), "answer": draft.get("answer", ""),
            "quotes": [{"clause": s.get("clause", ""), "text": s["text"]} for s in chosen]}


def run_one(graph, recorder: RecordingModel | None, item: dict, reference: dict,
            document: dict, doc_text: str) -> dict:
    """Один вопрос, один прогон графа: ответ и все проверки."""
    if recorder:
        recorder.reset()
    started = time.monotonic()
    state = graph.invoke({"question": item["question"], "document": document})
    seconds = time.monotonic() - started
    if "answer" not in state:  # граф остановился с ошибкой для API (область документа)
        answer = {"mode": "error", "answer": json.dumps(state.get("error"), ensure_ascii=False),
                  "citations": [], "limitations": []}
    else:
        answer = state["answer"]
    check = check_citations(answer["citations"], item, doc_text)
    refused = is_refusal(answer, state)
    facts = check_facts(reference["must_include"], answer)
    draft = state.get("draft") or {}
    return {
        "mode": answer["mode"], "seconds": round(seconds, 3),
        "model_calls": recorder.calls if recorder else 0,
        "boundary_errors": list(recorder.errors) if recorder else [],
        "final_model_error": state.get("model_error"),
        # Что вернула модель по схеме (answered | partial | not_found) и прошёл ли ответ verify.
        "draft_status": draft.get("status"),
        "verified": state.get("verified"),
        **(dict(recorder.tokens) if recorder else {"input_tokens": 0, "output_tokens": 0}),
        "retriever": state.get("retriever"),
        "model_blocked": state.get("model_blocked"),
        **check,
        "refused": refused,
        "refusal_ok": refused != item["answerable"],
        "facts": facts,
        "passed": passed(check, item["answerable"], refused),
        "answer": answer["answer"],
        "cited_clauses": [c.get("clause", "") for c in answer["citations"]],
        # Полный текст показанных цитат: по нему судья (eval_meaning.py) проверяет опору ответа.
        "quotes": [{"clause": c.get("clause", ""), "text": c["text"]} for c in answer["citations"]],
        # Что нашёл поиск и что ответила модель до проверки кодом: без этого не понять,
        # почему ответ отклонён (в answer тогда лежат фрагменты, а не слова модели).
        "found_clauses": [s.get("clause", "") for s in state.get("candidates", [])],
        "draft": draft_view(draft, state),
        "limitations": answer.get("limitations", []),
    }


# --- Прогон и сводка -----------------------------------------------------------

def load_items() -> list[dict]:
    items = []
    for set_name, path in SETS.items():
        for item in json.loads(path.read_text(encoding="utf-8")):
            items.append({**item, "set": set_name})
    return items


def evaluate(items: list[dict], references: dict[str, dict], model: StructuredModel | None, repeats: int,
             load: Callable[[str], tuple[dict, str]] = load_document,
             retriever: Retriever | None = None, registry: OpenDataRegistry | None = None,
             workers: int = 1) -> list[dict]:
    """Все вопросы по repeats раз. Документ разбирается один раз на файл.
    retriever: поиск графа (None = legacy). registry: открытые наборы для облачной модели.
    workers: сколько вопросов задавать облаку одновременно; у каждого вопроса свой счётчик
    вызовов (RecordingModel), порядок строк в отчёте прежний."""
    names = list(dict.fromkeys(item["doc"] for item in items))
    progress = types_sets.Progress("вопросы", len(items))

    def ask(item: dict) -> dict:
        recorder = RecordingModel(model) if model is not None else None
        graph = build_qa_graph(recorder, registry, retriever=retriever)
        document, doc_text = docs[item["doc"]]
        runs = [run_one(graph, recorder, item, references[item["id"]], document, doc_text) for _ in range(repeats)]
        progress.step()
        # Последний вызов сорвался из-за сети или облака: показаны фрагменты, но о модели это ничего не говорит.
        fault = next((r["final_model_error"] for r in runs if types_sets.cloud_fault(r["final_model_error"])), None)
        return ({k: item[k] for k in ("id", "set", "split", "doc", "question", "answerable", "expected_clauses")}
                | ({"kind": item["kind"]} if "kind" in item else {}) | {"fault": fault}
                | {"pass@k": any(r["passed"] for r in runs),   # хотя бы один из k прогонов прошёл
                   "pass^k": all(r["passed"] for r in runs),   # прошли все k прогонов
                   "runs": runs})

    if workers == 1:
        docs = {name: load(name) for name in names}
        return [ask(item) for item in items]
    with ThreadPoolExecutor(workers) as pool:  # разбор каждого файла и так идёт отдельным процессом
        docs = dict(zip(names, pool.map(load, names)))
        return list(pool.map(ask, items))


def count(values) -> dict[str, int]:
    found: dict[str, int] = {}
    for value in values:
        found[str(value)] = found.get(str(value), 0) + 1
    return dict(sorted(found.items()))


def cost_rub(model: str, tokens: dict) -> float | None:
    """Стоимость по ценам PRICES_RUB; None, если цены модели нет."""
    if model not in PRICES_RUB:
        return None
    price_in, price_out = PRICES_RUB[model]
    return round((tokens["input_tokens"] * price_in + tokens["output_tokens"] * price_out) / 1e6, 2)


def unanswerable_table(rows: list[dict]) -> list[dict]:
    """Вопросы без ответа: что сделала модель в каждом прогоне.

    not_found: честный отказ по схеме; shown: ответ answered/partial прошёл verify
    и показан пользователю («натянула»); rejected: answered/partial, но verify отклонил
    (пользователь видит фрагменты); failed: ошибка модели, ответ извлечением.
    """
    table = []
    for row in rows:
        if row["answerable"]:
            continue
        runs = row["runs"]
        table.append({"id": row["id"], "set": row["set"], "question": row["question"],
                      "not_found": sum(r.get("draft_status") == "not_found" for r in runs),
                      "shown": sum(r["mode"] == "llm" for r in runs),
                      "rejected": sum(r.get("draft_status") in ("answered", "partial") and not r.get("verified")
                                      for r in runs),
                      "failed": sum(bool(r["model_calls"]) and not r.get("draft_status") for r in runs),
                      "refused": sum(r["refused"] for r in runs), "runs": len(runs)})
    return table


def mean(values) -> float | None:
    values = [v for v in values if v is not None]
    return round(statistics.fmean(values), 4) if values else None


def summarize(rows: list[dict]) -> dict:
    """Сводка по группе вопросов. Доли по прогонам, pass@k и pass^k по вопросам."""
    runs = [r for row in rows for r in row["runs"]]
    if not runs:
        return {}
    ans = [r for row in rows if row["answerable"] for r in row["runs"]]
    unans = [r for row in rows if not row["answerable"] for r in row["runs"]]
    facts = [f for r in runs for f in r["facts"]]
    modes: dict[str, int] = {}
    retrievers: dict[str, int] = {}
    for r in runs:
        modes[r["mode"]] = modes.get(r["mode"], 0) + 1
        retrievers[str(r.get("retriever"))] = retrievers.get(str(r.get("retriever")), 0) + 1
    return {
        "questions": len(rows), "runs": len(runs),
        "passed": mean(float(r["passed"]) for r in runs),   # доля прошедших прогонов, это pass@1
        "pass@k": mean(float(row["pass@k"]) for row in rows),
        "pass^k": mean(float(row["pass^k"]) for row in rows),
        "citations_ok": mean(float(r["citations_ok"]) for r in runs),
        "citations_verbatim": mean(float(r["citations_verbatim"]) for r in runs),
        "clause_conflicts": sum(r["clause_conflicts"] for r in runs),
        "citations_per_answer": mean(len(r["citations"]) for r in runs),
        "recall": mean(r["recall"] for r in ans),
        "precision": mean(r["precision"] for r in ans),
        "hit": mean(float(bool(r["expected_cited"])) for r in ans),
        "no_refusal_on_answerable": mean(float(r["refusal_ok"]) for r in ans),
        "refusal_on_unanswerable": mean(float(r["refusal_ok"]) for r in unans),
        "unanswerable_runs": len(unans), "unanswerable_refused": sum(r["refused"] for r in unans),
        "numeric_facts": len(facts),
        "numeric_facts_found": sum(f["found"] for f in facts),
        "numeric_facts_in_answer": sum(f["basis"] == "answer" for f in facts),
        "modes": dict(sorted(modes.items())),
        "retrievers": dict(sorted(retrievers.items())),
        "model_calls": sum(r["model_calls"] for r in runs),
        "boundary_errors": sum(len(r["boundary_errors"]) for r in runs),
        # Граница модели: прогоны, где модель звали; из них ответ прошёл схему; из ответов
        # answered/partial прошли verify (цитаты есть, нет чужих чисел, ссылок, сумм).
        "model_runs": sum(1 for r in runs if r["model_calls"]),
        "schema_ok_runs": sum(1 for r in runs if r.get("draft_status")),
        "draft_statuses": count(r.get("draft_status") for r in runs if r.get("draft_status")),
        "verify_runs": sum(1 for r in runs if r.get("draft_status") in ("answered", "partial")),
        "verified_runs": sum(1 for r in runs if r.get("verified")),
        "input_tokens": sum(r.get("input_tokens", 0) for r in runs),
        "output_tokens": sum(r.get("output_tokens", 0) for r in runs),
        "seconds_per_answer": mean(r["seconds"] for r in runs),
    }


def failure_reason(row: dict, run: dict) -> str:
    """Короткая причина провала для раздела «характерные провалы»."""
    if not run["citations_verbatim"]:
        return "цитата не совпадает с текстом договора"
    if run["clause_conflicts"]:
        return "у цитаты номер другого пункта"
    if not row["answerable"]:
        return "нет отказа на вопрос без ответа"
    if not run["citations"]:
        return f"нет цитат (режим {run['mode']})"
    return "процитированы не те пункты"


def pick_failures(rows: list[dict], limit: int = FAILURES_SHOWN) -> list[dict]:
    """Характерные провалы: по очереди из каждой причины, чтобы показать разные виды."""
    by_reason: dict[str, list[dict]] = {}
    for row in rows:
        run = next((r for r in row["runs"] if not r["passed"]), None)
        if run:
            by_reason.setdefault(failure_reason(row, run), []).append({"row": row, "run": run})
    picked = []
    while len(picked) < limit and any(by_reason.values()):
        for reason, cases in by_reason.items():
            if cases and len(picked) < limit:
                case = cases.pop(0)
                picked.append({"reason": reason, "id": case["row"]["id"], "split": case["row"]["split"],
                               "question": case["row"]["question"],
                               "expected_clauses": case["row"]["expected_clauses"],
                               "mode": case["run"]["mode"], "cited_clauses": case["run"]["cited_clauses"],
                               "answer": norm(case["run"]["answer"])[:300]})
    return picked


def build_report(rows: list[dict], model_name: str, repeats: int, seconds: float,
                 retriever: str = "legacy", method: str | None = None, workers: int = 1) -> dict:
    """Сводка только по измеренным вопросам; сорванные облаком лежат в not_measured и в счёт не идут."""
    every, rows = rows, [r for r in rows if not r.get("fault")]
    groups = {"dev": [r for r in rows if r["split"] == "dev"], "test": [r for r in rows if r["split"] == "test"],
              "all": rows}
    groups |= {f"set:{name}": [r for r in rows if r["set"] == name] for name in dict.fromkeys(r["set"] for r in rows)}
    groups |= {f"kind:{kind}": found for kind in KIND_TITLES if (found := [r for r in rows if r.get("kind") == kind])}
    reasons: dict[str, int] = {}
    for row in rows:
        run = next((r for r in row["runs"] if not r["passed"]), None)
        if run:
            reason = failure_reason(row, run)
            reasons[reason] = reasons.get(reason, 0) + 1
    total = summarize(rows)
    tokens = {k: total.get(k, 0) for k in ("input_tokens", "output_tokens")}
    return {"model": model_name, "retriever": retriever, "repeats": repeats, "generated": time.strftime("%Y-%m-%d %H:%M"),
            "seconds": round(seconds, 1), "questions": len(every), "method": method,
            "workers": workers,
            "not_measured": {r["id"]: r["fault"] for r in every if r.get("fault")},
            "tokens": tokens, "cost_rub": cost_rub(model_name, tokens),
            "unanswerable": unanswerable_table(rows),
            "summary": {name: summarize(group) for name, group in groups.items()},
            "failure_reasons": dict(sorted(reasons.items(), key=lambda kv: -kv[1])),
            "failures": pick_failures(rows), "rows": every}


def fmt(value) -> str:
    if value is None:
        return "н/д"
    return f"{value:.3f}" if isinstance(value, float) else str(value)


def write_md(report: dict, path: Path) -> None:
    k = report["repeats"]
    retriever = report.get("retriever", "legacy")
    lines = [f"# Оценка ответов графа v2: модель `{report['model']}`, поиск `{retriever}`", "",
             f"Вопросов {report['questions']} (наборы {report.get('sets', '`retrieval_v2.json` и `retrieval_labor.json`')}), "
             f"прогонов на вопрос k = {k}. Прогон {report['seconds']} с (с разбором документов), "
             f"{report['generated']}. Одновременно вопросов: {report.get('workers', 1)}. "
             "Скрипт `scripts/eval_answers.py`, только проверки кодом: "
             "смысл ответа здесь не оценивается (см. `scripts/eval_meaning.py`).", ""]
    if report["not_measured"]:
        lines += [f"**Не измерено {len(report['not_measured'])} из {report['questions']} вопросов: ответ не получен из-за сети "
                  "или облака.** В таблицах ниже их нет, это не ошибки модели. "
                  + ", ".join(f"`{i}` ({code})" for i, code in report["not_measured"].items()) + ".", ""]
    lines += ["Столбцы:", "",
             "- «прошёл»: доля прогонов, где цитаты верны и процитирован хотя бы один ожидаемый пункт "
             "(для вопроса без ответа: есть отказ); это pass@1;",
             f"- pass@{k}: доля вопросов, где прошёл хотя бы один из {k} прогонов; "
             f"pass^{k}: где прошли все {k};",
             "- «цитаты верны»: каждая цитата дословно есть в тексте договора и, если несёт ожидаемую "
             "цитату пункта, не подписана номером другого пункта;",
             "- recall и precision: опора на ожидаемые пункты, только по вопросам с ответом;",
             "- «нет отказа» по вопросам с ответом, «отказ» по вопросам без ответа: доля верного поведения;",
             "- «числа»: найдено чисел из must_include в ответе или цитатах / всего фактов с числами "
             "(в режиме извлечения засчитано по цитатам).", ""]
    head = ["группа", "вопр.", "прошёл", f"pass@{k}", f"pass^{k}", "цитаты верны", "recall", "precision",
            "нет отказа", "отказ", "числа", "режимы", "вызовов модели", "ошибок границы"]
    lines += ["| " + " | ".join(head) + " |", "|---" * len(head) + "|"]
    titles = {"dev": "dev", "test": "test", "all": "всего"} | {f"set:{n}": t for n, t in SET_TITLES.items()} | {
        f"kind:{n}": t for n, t in KIND_TITLES.items()}
    for key, title in titles.items():
        m = report["summary"].get(key)
        if not m:  # группа пуста (пробный прогон по --ids)
            continue
        modes = ", ".join(f"{name} {count}" for name, count in m["modes"].items())
        lines.append("| " + " | ".join([
            title, str(m["questions"]), fmt(m["passed"]), fmt(m["pass@k"]), fmt(m["pass^k"]),
            fmt(m["citations_ok"]), fmt(m["recall"]), fmt(m["precision"]), fmt(m["no_refusal_on_answerable"]),
            fmt(m["refusal_on_unanswerable"]), f"{m['numeric_facts_found']}/{m['numeric_facts']}",
            modes, str(m["model_calls"]), str(m["boundary_errors"])]) + " |")
    total = report["summary"]["all"]
    lines += ["", f"Цитат на ответ в среднем {fmt(total['citations_per_answer'])}; цитат с номером другого пункта "
              f"{total['clause_conflicts']}; доля ответов, где все цитаты дословно в тексте договора, "
              f"{fmt(total['citations_verbatim'])}. Чисел из эталона в тексте самой модели: "
              f"{total['numeric_facts_in_answer']}. Каким поиском найдены фрагменты (прогонов): "
              + ", ".join(f"{k} {v}" for k, v in total["retrievers"].items()) + ".", "",
              f"Вопросы без ответа: отказов {total['unanswerable_refused']} из {total['unanswerable_runs']} прогонов. "
              "Порога «ничего подходящего» у поиска графа нет (`retrieve_spans` отдаёт любой фрагмент с ненулевым "
              "баллом, e5 всегда отдаёт ближайшие по смыслу), поэтому без модели граф отказывает только при пустой "
              "выдаче, а с моделью ещё и когда она сама ответила not_found.", "",
              ]
    if total["model_runs"]:
        cost = report.get("cost_rub")
        lines += ["## Граница модели", "",
                  f"Метод структурированного ответа `{report.get('method')}`. Модель вызывалась в "
                  f"{total['model_runs']} прогонах из {total['runs']}, всего вызовов {total['model_calls']} "
                  f"(с повторами после ошибки схемы), ошибок границы {total['boundary_errors']}.", "",
                  "| ответ прошёл схему | статусы по схеме | answered/partial прошли verify | токены ввод / вывод "
                  "| стоимость | секунд на ответ |", "|---|---|---|---|---|---|",
                  f"| {total['schema_ok_runs']} из {total['model_runs']} | "
                  + ", ".join(f"{k} {v}" for k, v in total["draft_statuses"].items())
                  + f" | {total['verified_runs']} из {total['verify_runs']} | "
                  f"{total['input_tokens']} / {total['output_tokens']} | "
                  + (f"{cost} ₽" if cost is not None else "цена неизвестна")
                  + f" | {fmt(total['seconds_per_answer'])} |", "",
                  "### Вопросы без ответа", "",
                  "not_found: модель честно отказала по схеме; «натянула»: ответ answered/partial прошёл "
                  "verify и показан пользователю; «отклонён verify»: модель ответила, но проверка кодом "
                  "не пропустила, показаны фрагменты; «ошибка»: ответа по схеме не было.", "",
                  "| вопрос | набор | not_found | натянула | отклонён verify | ошибка | отказ засчитан |",
                  "|---|---|---|---|---|---|---|"]
        for u in report["unanswerable"]:
            lines.append(f"| {u['id']} | {SET_TITLES[u['set']]} | {u['not_found']}/{u['runs']} | {u['shown']} | "
                         f"{u['rejected']} | {u['failed']} | {u['refused']}/{u['runs']} |")
        refusals = sum(u["not_found"] for u in report["unanswerable"])
        runs_u = sum(u["runs"] for u in report["unanswerable"])
        lines += ["", f"Итого not_found {refusals} из {runs_u} прогонов по {len(report['unanswerable'])} вопросам "
                  "без ответа.", ""]
    lines += ["## Причины провалов", "", "| причина | вопросов |", "|---|---|"]
    lines += [f"| {reason} | {count} |" for reason, count in report["failure_reasons"].items()]
    lines += ["", f"## Характерные провалы ({len(report['failures'])})", ""]
    for f in report["failures"]:
        expected = ", ".join(f["expected_clauses"]) or "нет (вопрос без ответа)"
        cited = ", ".join(c or "(без номера)" for c in f["cited_clauses"]) or "нет"
        lines += [f"### {f['id']} ({f['split']}): {f['reason']}", "", f"Вопрос: {f['question']}", "",
                  f"Ожидались пункты: {expected}. Режим ответа: {f['mode']}. Процитированы: {cited}.", "",
                  f"Ответ (начало): «{f['answer']}»", ""]
    path.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def main() -> None:
    types_sets.start_script()  # до разбора аргументов: в --help тоже есть знак ₽
    parser = argparse.ArgumentParser(description="Оценка ответов графа v2 проверками кодом.")
    parser.add_argument("--model", default="none",
                        help="none (без модели), stub (заглушка) или имя модели провайдера, например qwen3.5-9b")
    parser.add_argument("--provider", choices=("dev_cloud", "ollama", types_sets.SERVER), default="dev_cloud",
                        help="для настоящей модели: облако для разработки (по умолчанию), Ollama или свой сервер (eval_server.py)")
    parser.add_argument("--cloud", choices=tuple(CLOUDS), default="aitunnel")
    parser.add_argument("--method", choices=("function_calling", "json_schema"), default=None,
                        help="метод структурированного ответа; по умолчанию из models.CLOUD_METHODS")
    parser.add_argument("--ids", default="", help="только эти вопросы (через запятую): пробный прогон")
    parser.add_argument("--tag", default="", help="суффикс имени отчёта, например probe")
    parser.add_argument("--repeats", type=int, default=1, help="сколько раз задавать каждый вопрос (k)")
    parser.add_argument("--retriever", choices=RETRIEVERS, default="e5",
                        help="поиск фрагментов: e5 (по умолчанию) или legacy (punkt_v2/retrieval.py)")
    parser.add_argument("--workers", type=int, default=1,
                        help="сколько вопросов задавать облаку одновременно (секунды на ответ тогда завышены)")
    types_sets.add_arguments(parser)
    types_sets.add_file_argument(parser)
    args = parser.parse_args()
    if args.repeats < 1 or args.workers < 1:
        parser.error("--repeats и --workers должны быть не меньше 1")
    if args.repeats > 1 and args.cache:
        parser.error("--repeats с --cache не имеет смысла: повтор вернёт тот же сохранённый ответ")
    ensure_reading_font()
    retriever, load, index_dir = None, load_document, None
    if args.retriever == "e5":
        encoder = E5Encoder().load_now()
        if encoder.state != "ready":
            # В оценке без тихого отката: иначе в отчёте «e5» был бы legacy.
            sys.exit(f"e5 недоступен: {encoder.message}")
        if args.index_dir is None:
            index_dir = tempfile.TemporaryDirectory(prefix="punkt-eval-e5-")
        retriever = E5Search(encoder, args.index_dir or Path(index_dir.name))

        def load(doc_path: str) -> tuple[dict, str]:
            document, text = load_document(doc_path)
            retriever.build_index(document)  # как jobs.py после нарезки
            return document, text
    items = load_items()
    references = {a["id"]: a for a in json.loads(ANSWERS.read_text(encoding="utf-8"))}
    chosen = args.file or ("questions_types" if args.set_name == "types" else None)
    if chosen:  # эталонный ответ лежит в той же записи, набор строки: тип договора
        items = [{**i, "set": i["type"]} for i in types_sets.load(chosen, args.split, args.docs)]
        references = {i["id"]: i for i in items}
    if args.split in ("dev", "test") and not chosen:
        items = [i for i in items if i["split"] == args.split]
    if args.ids:
        wanted = args.ids.split(",")
        items = [i for i in items if i["id"] in wanted]
        if len(items) != len(wanted):
            sys.exit("Не все вопросы из --ids найдены в наборах.")
    missing = [i["id"] for i in items if i["id"] not in references]
    if missing:
        sys.exit(f"Нет эталона для вопросов: {', '.join(missing)}")
    started = time.monotonic()
    model = make_model(args.model, args.provider, args.cloud, args.method, **types_sets.run_options(args))
    registry = OpenDataRegistry.from_dirs() if model is not None and model.provider == "dev_cloud" else None
    rows = evaluate(items, references, model, args.repeats, load=load, retriever=retriever, registry=registry,
                    workers=args.workers)
    report = build_report(rows, args.model, args.repeats, time.monotonic() - started, args.retriever,
                          getattr(model, "method", None), args.workers)
    if args.provider == types_sets.SERVER:
        report["cost_rub"] = None  # имя модели может совпасть с облачной, а денег чужой сервер не берёт
    if chosen:
        report["sets"] = f"`{args.file.name if args.file else 'questions_types.json'}`, часть {args.split or 'dev'}"
    if index_dir is not None:
        index_dir.cleanup()
    faults = report["not_measured"].values()
    if len(faults) == len(rows):
        types_sets.finish(faults, len(rows), "вопросы, отчёт не записан")
    REPORTS.mkdir(exist_ok=True)
    # «qwen3.5:9b» в Ollama и «qwen3.5-9b» в облаке дали бы одно имя файла: у локальной приставка.
    name = f"{args.provider}_{args.model}" if args.provider != "dev_cloud" and args.model not in MODELS else args.model
    name += "" if args.retriever == "legacy" else f"_{args.retriever}"
    name += f"_k{args.repeats}" if args.repeats > 1 and args.model not in MODELS else ""
    name += f"_{args.file.stem if args.file else 'types'}_{args.split or 'dev'}" if chosen else ""
    name += f"_{args.tag}" if args.tag else ""
    name = re.sub(r"[^\w.-]+", "-", name)  # qwen3.5:9b, Qwen/Qwen3.5-35B: «:» и «/» в имени файла не годятся
    out_json = REPORTS / f"answers_eval_{name}.json"
    out_md = REPORTS / f"answers_eval_{name}.md"
    out_json.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    write_md(report, out_md)
    for key in ("dev", "test", "all"):
        m = report["summary"][key]
        if not m:
            continue
        print(f"  {key:4} прошёл {m['passed']:.3f}  pass@{args.repeats} {m['pass@k']:.3f}  "
              f"pass^{args.repeats} {m['pass^k']:.3f}  recall {fmt(m['recall'])}  режимы {m['modes']}")
    total = report["summary"]["all"]
    print(f"вызовов модели {total['model_calls']}, токены {report['tokens']}, стоимость {report['cost_rub']} ₽")
    print(f"{len(rows)} вопросов x {args.repeats} за {report['seconds']} с. "
          f"Отчёты: {out_json.relative_to(ROOT)}, {out_md.relative_to(ROOT)}")
    types_sets.finish(faults, len(rows), "вопросы")


if __name__ == "__main__":
    main()
