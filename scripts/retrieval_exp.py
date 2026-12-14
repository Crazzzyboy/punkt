"""Опыт поиска для v2: нарезка по пунктам, BM25 с морфологией, e5, RRF, реранкер.

Это опытный код, а не пакет v2: варианты подключаются в scripts/eval_retrieval.py
(словарь SEARCHES) и сравниваются на data/eval/retrieval_v2.json.

Запуск замера затрат одного варианта (отдельным процессом, чтобы пиковая память
относилась только к нему):  python scripts/retrieval_exp.py --cost rrf_rerank

Нужны пакеты: rank_bm25, pymorphy3, snowballstemmer, sentence-transformers
(PyTorch CPU), psutil. Веса моделей качаются с Hugging Face в кэш по умолчанию.
"""
from __future__ import annotations

import functools
import json
import re
import statistics
import sys
import time
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

E5_MODEL = "intfloat/multilingual-e5-small"
RERANK_MODEL = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"   # тот же, что в семинаре 6
CHUNK_MAX = 1000     # знаков; длиннее пункт делится по предложениям на части с тем же номером
PARENT_CONTEXT = 200  # столько знаков родительского пункта идёт в контекст подпункта
RRF_K = 60           # как в курсе
RERANK_DEPTH = 20    # реранкер пересчитывает top-20 из RRF


# --- 1. Нарезка по пунктам ------------------------------------------------------

@dataclass
class Chunk:
    clause: str    # номер пункта как в договоре: "2.4.6", "2.4.6.5б"; "" для текста без номера
    text: str      # текст фрагмента: его возвращает поиск и по нему сверяются цитаты
    context: str   # заголовок раздела и начало родительского пункта: только для индекса


# "3.1. Текст", "2.4.6.5 Текст", "2.7.* Текст" (маркер сноски после номера), "Вариант I: 3.1. Текст". Первая часть номера до 30,
# чтобы коды ОКПД вида "85.42.19" в приложениях не стали пунктами.
CLAUSE_RE = re.compile(r"^(?:Вариант\s+[IVX]+\s*:\s*)?((?:[1-9]|[12]\d|30)(?:\.\d{1,3}){1,5})\.?\*{0,2}(?:\s+|$)(.*)$")
TOP_RE = re.compile(r"^(?:Вариант\s+[IVX]+\s*:\s*)?([1-9]|[12]\d|30)\.\s+(\S.*)$")   # "3. ЦЕНА КОНТРАКТА"
LETTER_RE = re.compile(r"^([а-я])\)\s*(.*)$")                                      # "б) за не привлечение…"


def is_heading(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return len(letters) >= 3 and sum(c.isupper() for c in letters) / len(letters) > 0.7


def split_long(text: str, limit: int = CHUNK_MAX) -> list[str]:
    """Делит текст по концам предложений на части не длиннее limit; слишком длинное
    предложение режется по словам."""
    if len(text) <= limit:
        return [text]
    parts, current = [], ""
    for sentence in re.split(r"(?<=[.;:!?])\s+", text):
        while len(sentence) > limit:
            cut = sentence.rfind(" ", 0, limit)
            cut = cut if cut > 0 else limit
            if current:
                parts.append(current)
                current = ""
            parts.append(sentence[:cut])
            sentence = sentence[cut:].lstrip()
        if current and len(current) + 1 + len(sentence) > limit:
            parts.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        parts.append(current)
    return parts


def parent_of(clause: str) -> str:
    if clause[-1].isalpha():
        return clause[:-1]
    return clause.rsplit(".", 1)[0] if "." in clause else ""


def split_clauses(raw: str) -> list[Chunk]:
    """Фрагмент = пункт с номером. Строки без номера продолжают текущий пункт
    (подпункты "1)", списки, перенос строки). Буквенный подпункт "б)" становится
    отдельным фрагментом с номером родителя и буквой ("2.4.6.5б"). Заголовок
    раздела ("3. ЦЕНА КОНТРАКТА") фрагментом не становится, а идёт в контекст
    пунктов раздела вместе с началом родительского пункта. Текст до первого
    пункта делится по пустым строкам."""
    blocks: list[dict] = []
    last: dict[str, dict] = {}   # номер -> последний блок с этим номером (родитель для следующих)
    heading = ""
    base = ""                    # последний пункт с цифровым номером: к нему цепляются буквы

    def start(clause: str, first_line: str = "") -> None:
        block = {"clause": clause, "lines": [first_line] if first_line else [], "heading": heading,
                 "parent": last.get(parent_of(clause)) if clause else None}
        blocks.append(block)
        if clause:
            last[clause] = block

    for line in raw.replace("\ufeff", "").splitlines():
        line = line.strip()
        if not line:
            if blocks and not blocks[-1]["clause"] and blocks[-1]["lines"]:
                start("")                                  # абзац текста без номера закончился
            continue
        top = TOP_RE.match(line)
        if top and is_heading(top.group(2)):
            heading = re.sub(r"\d+$", "", top.group(2)).strip()   # сноска "КОНТРАКТА29"
            base = top.group(1)
            last.pop(base, None)       # у "2.1" родитель теперь заголовок раздела 2, а не "2." из преамбулы
            start("")
            continue
        m = CLAUSE_RE.match(line)
        if m or top:                   # "3.1. Текст" или "1. Утвердить…" (пункт первого уровня)
            base = (m or top).group(1)
            start(base, (m or top).group(2))
            continue
        letter = LETTER_RE.match(line)
        if letter and base:
            start(base + letter.group(1), letter.group(2))
            continue
        if not blocks:
            start("")
        blocks[-1]["lines"].append(line)

    chunks = []
    for b in blocks:
        text = " ".join(" ".join(b["lines"]).split())
        if not text:
            continue
        parent = b["parent"]
        lead = " ".join(" ".join(parent["lines"]).split())[:PARENT_CONTEXT] if parent else ""
        context = " ".join(x for x in (b["heading"], f'{parent["clause"]}. {lead}' if lead else "") if x)
        for part in split_long(text):
            chunks.append(Chunk(b["clause"], part, context))
    return chunks


@functools.lru_cache(maxsize=None)
def doc_chunks(doc_path: str) -> tuple[Chunk, ...]:
    return tuple(split_clauses((ROOT / doc_path).read_text(encoding="utf-8")))


def index_text(chunk: Chunk, with_context: bool) -> str:
    return f"{chunk.context}\n{chunk.text}" if with_context and chunk.context else chunk.text


# --- 2. BM25 с морфологией ------------------------------------------------------

# Стоп-слова: русский список NLTK (stopwords.words("russian"), 151 слово): предлоги, союзы, частицы,
# местоимения. Слова предметной области ("договор", "заказчик") не убираются: их вес
# снижает сам BM25 через idf, а свой список под набор был бы подгонкой.
STOP_WORDS = frozenset("""
и в во не что он на я с со как а то все она так его но да ты к у же вы за бы по только ее мне было
вот от меня еще нет о из ему теперь когда даже ну вдруг ли если уже или ни быть был него до вас
нибудь опять уж вам ведь там потом себя ничего ей может они тут где есть надо ней для мы тебя их чем
была сам чтоб без будто чего раз тоже себе под будет ж тогда кто этот того потому этого какой совсем
ним здесь этом один почти мой тем чтобы нее сейчас были куда зачем всех никогда можно при наконец
два об другой хоть после над больше тот через эти нас про всего них какая много разве три эту моя
впрочем хорошо свою этой перед иногда лучше чуть том нельзя такой им более всегда конечно всю между
""".split())

WORD_RE = re.compile(r"[а-яa-z0-9]+")


@functools.lru_cache(maxsize=1)
def _morph():
    import pymorphy3
    return pymorphy3.MorphAnalyzer()


@functools.lru_cache(maxsize=1)
def _stemmer():
    import snowballstemmer
    return snowballstemmer.stemmer("russian")


@functools.lru_cache(maxsize=200_000)
def lemma(word: str) -> str:
    return _morph().parse(word)[0].normal_form.replace("ё", "е")


@functools.lru_cache(maxsize=200_000)
def stem(word: str) -> str:
    return _stemmer().stemWord(word)


NORMALIZERS = {"lemma": lemma, "stem": stem}


def tokens(text: str, normalizer: str) -> list[str]:
    norm = NORMALIZERS[normalizer]
    words = WORD_RE.findall(text.lower().replace("ё", "е"))
    return [t for t in (norm(w) for w in words if w not in STOP_WORDS) if t not in STOP_WORDS]


@functools.lru_cache(maxsize=None)
def bm25_index(doc_path: str, normalizer: str, with_context: bool):
    from rank_bm25 import BM25Okapi
    return BM25Okapi([tokens(index_text(c, with_context), normalizer) or ["\x00"] for c in doc_chunks(doc_path)])


def bm25_ranked(doc_path: str, question: str, normalizer: str, with_context: bool) -> list[tuple[int, float]]:
    scores = bm25_index(doc_path, normalizer, with_context).get_scores(tokens(question, normalizer))
    order = sorted(range(len(scores)), key=lambda i: -scores[i])
    return [(i, float(scores[i])) for i in order if scores[i] > 0]


# --- 3. e5 -----------------------------------------------------------------------

@functools.lru_cache(maxsize=1)
def e5_model():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(E5_MODEL, device="cpu")


@functools.lru_cache(maxsize=None)
def e5_index(doc_path: str, with_context: bool):
    """Эмбеддинги фрагментов документа считаются один раз: префикс "passage: ",
    векторы нормированы, поэтому скалярное произведение = косинус."""
    texts = [index_text(c, with_context) for c in doc_chunks(doc_path)]
    return e5_model().encode(texts, prompt="passage: ", normalize_embeddings=True, batch_size=32)


def e5_ranked(doc_path: str, question: str, with_context: bool) -> list[tuple[int, float]]:
    q = e5_model().encode([question], prompt="query: ", normalize_embeddings=True)[0]
    scores = e5_index(doc_path, with_context) @ q
    order = sorted(range(len(scores)), key=lambda i: -scores[i])
    return [(i, float(scores[i])) for i in order]


# --- 4. RRF и 5. реранкер ---------------------------------------------------------

def rrf(rankings: list[list[int]], k: int = RRF_K) -> list[tuple[int, float]]:
    """score(d) = сумма 1 / (k + место) по спискам, места с 1."""
    total: dict[int, float] = {}
    for ranking in rankings:
        for place, i in enumerate(ranking, 1):
            total[i] = total.get(i, 0.0) + 1.0 / (k + place)
    return sorted(total.items(), key=lambda x: -x[1])


@functools.lru_cache(maxsize=1)
def reranker():
    from sentence_transformers import CrossEncoder
    return CrossEncoder(RERANK_MODEL, device="cpu")


# Настройки, выбранные на dev (см. reports/retrieval_exp_v2.md, раздел «Подбор на dev»).
BM25_NORMALIZER = "stem"    # на dev MRR 0.556 против 0.480 у лемм pymorphy3
BM25_CONTEXT = False        # контекст родителя добавляет общие слова многим подпунктам: MRR ниже
E5_CONTEXT = True           # e5 контекст помогает: MRR 0.846 против 0.815


def rrf_ranked(doc_path: str, question: str) -> list[tuple[int, float]]:
    return rrf([[i for i, _ in bm25_ranked(doc_path, question, BM25_NORMALIZER, BM25_CONTEXT)],
                [i for i, _ in e5_ranked(doc_path, question, E5_CONTEXT)]])


def rerank(doc_path: str, question: str, ranked: list[tuple[int, float]]) -> list[tuple[int, float | None]]:
    """Кросс-энкодер читает вопрос и фрагмент вместе и пересчитывает top-RERANK_DEPTH;
    остальные идут за ними в исходном порядке без балла."""
    chunks = doc_chunks(doc_path)
    head = [i for i, _ in ranked[:RERANK_DEPTH]]
    scores = reranker().predict([(question, index_text(chunks[i], E5_CONTEXT)) for i in head])
    top = sorted(zip(head, (float(s) for s in scores)), key=lambda x: -x[1])
    return top + [(i, None) for i, _ in ranked[RERANK_DEPTH:]]


def as_results(doc_path: str, ranked, k: int) -> list[tuple[str, str, float | None]]:
    chunks = doc_chunks(doc_path)
    return [(chunks[i].text, chunks[i].clause, score) for i, score in ranked[:k]]


def make_bm25(normalizer: str, with_context: bool):
    return lambda doc, q, k: as_results(doc, bm25_ranked(doc, q, normalizer, with_context), k)


def make_e5(with_context: bool):
    return lambda doc, q, k: as_results(doc, e5_ranked(doc, q, with_context), k)


def search_rrf(doc, q, k):
    return as_results(doc, rrf_ranked(doc, q), k)


def search_rrf_rerank(doc, q, k):
    return as_results(doc, rerank(doc, q, rrf_ranked(doc, q)), k)


def search_e5_rerank(doc, q, k):
    return as_results(doc, rerank(doc, q, e5_ranked(doc, q, E5_CONTEXT)), k)


# Варианты для таблицы; порядок = порядок шагов опыта.
SEARCHES = {
    "bm25_v2_lemma": make_bm25("lemma", BM25_CONTEXT),
    "bm25_v2_stem": make_bm25("stem", BM25_CONTEXT),
    "e5": make_e5(E5_CONTEXT),
    "rrf": search_rrf,
    "e5_rerank": search_e5_rerank,
    "rrf_rerank": search_rrf_rerank,
}

# Подбор на dev: что сравнивалось, прежде чем зафиксировать настройки выше.
TUNING = {
    "bm25 lemma, с контекстом": make_bm25("lemma", True),
    "bm25 lemma, без контекста": make_bm25("lemma", False),
    "bm25 stem, с контекстом": make_bm25("stem", True),
    "bm25 stem, без контекста": make_bm25("stem", False),
    "e5, с контекстом": make_e5(True),
    "e5, без контекста": make_e5(False),
}


# --- Затраты: время и память одного варианта в отдельном процессе ----------------

USES_E5 = {"e5", "rrf", "e5_rerank", "rrf_rerank"}
USES_BM25 = {"bm25_v2_lemma": "lemma", "bm25_v2_stem": "stem", "rrf": BM25_NORMALIZER, "rrf_rerank": BM25_NORMALIZER}


def load_models(name: str) -> None:
    if name in USES_E5:
        e5_model()
    if name.endswith("rerank"):
        reranker()
    if name in USES_BM25:
        lemma("договор") if USES_BM25[name] == "lemma" else stem("договор")


def build_index(name: str, doc: str) -> None:
    """Всё, что делается с документом один раз до вопросов."""
    doc_chunks(doc)
    if name in USES_BM25:
        bm25_index(doc, USES_BM25[name], BM25_CONTEXT)
    if name in USES_E5:
        e5_index(doc, E5_CONTEXT)


def measure_cost(name: str) -> dict:
    import statistics
    import psutil
    import eval_retrieval as ev
    ev.set_reading_font()
    search = ev.SEARCHES[name]
    items = json.loads(ev.DATASET.read_text(encoding="utf-8"))
    docs = sorted({i["doc"] for i in items})
    proc = psutil.Process()
    rss_start = proc.memory_info().rss

    started = time.perf_counter()
    load_models(name)
    load = time.perf_counter() - started

    index_times = {}
    for doc in docs:
        t = time.perf_counter()
        ev.old_spans(doc) if name == "words_raw" else build_index(name, doc)
        index_times[doc] = time.perf_counter() - t

    query_times = []
    for item in items:
        t = time.perf_counter()
        search(item["doc"], item["question"], ev.FETCH)
        query_times.append(time.perf_counter() - t)
    mem = proc.memory_info()
    peak = getattr(mem, "peak_wset", None) or mem.rss    # peak_wset есть только на Windows
    return {"variant": name, "model_load_s": round(load, 2),
            "index_s_per_doc_mean": round(statistics.fmean(index_times.values()), 3),
            "index_s_per_doc_max": round(max(index_times.values()), 3),
            "index_s_by_doc": {Path(d).name: round(s, 3) for d, s in index_times.items()},
            "query_ms_mean": round(1000 * statistics.fmean(query_times), 1),
            "query_ms_p95": round(1000 * sorted(query_times)[int(0.95 * (len(query_times) - 1))], 1),
            "peak_mem_mb": round(peak / 2**20), "mem_at_start_mb": round(rss_start / 2**20)}


def weights_size() -> dict:
    """Размер скачанных весов в кэше Hugging Face."""
    from huggingface_hub import scan_cache_dir
    out = {}
    for repo in scan_cache_dir().repos:
        if repo.repo_id in (E5_MODEL, RERANK_MODEL):
            out[repo.repo_id] = round(repo.size_on_disk / 2**20)
    return out


# --- Отчёт опыта: python scripts/eval_retrieval.py --exp [dev|all] -----------------

REPORT_JSON = ROOT / "reports" / "retrieval_exp_v2.json"
REPORT_MD = ROOT / "reports" / "retrieval_exp_v2.md"
THRESHOLD_VARIANTS = ("bm25_v2_stem", "e5", "e5_rerank", "rrf_rerank")
BASELINE_ALL = {"recall@5": 0.686, "mrr": 0.647}     # scripts/eval_retrieval.py без --exp


def choose_threshold(rows: list[dict]) -> dict:
    """Порог по лучшему баллу: отказ, если top_score < t. Подбирается только на dev:
    наибольшая сбалансированная точность (среднее долей пойманных отказов и
    сохранённых ответов), при равенстве теряем меньше ответов."""
    dev = [r for r in rows if r["split"] == "dev" and r["top_score"] is not None]
    values = sorted({r["top_score"] for r in dev})
    candidates = [values[0] - 1e-6] + [(a + b) / 2 for a, b in zip(values, values[1:])] + [values[-1] + 1e-6]

    def counts(t, split):
        part = [r for r in rows if r["split"] == split]
        un = [r for r in part if not r["answerable"]]
        an = [r for r in part if r["answerable"]]
        refused = lambda r: r["top_score"] is None or r["top_score"] < t
        return {"refusals_caught": sum(map(refused, un)), "unanswerable": len(un),
                "answers_lost": sum(map(refused, an)), "answerable": len(an)}

    def key(t):
        c = counts(t, "dev")
        return (c["refusals_caught"] / c["unanswerable"] + 1 - c["answers_lost"] / c["answerable"],
                -c["answers_lost"], -t)
    best = max(candidates, key=key)
    unans = sorted(r["top_score"] for r in rows if not r["answerable"] and r["top_score"] is not None)
    ans = sorted(r["top_score"] for r in rows if r["answerable"] and r["top_score"] is not None)
    return {"threshold": round(best, 4), "dev": counts(best, "dev"), "test": counts(best, "test"),
            "top_score_unanswerable": [round(x, 4) for x in unans],
            "top_score_answerable_min_median": [round(ans[0], 4), round(ans[len(ans) // 2], 4)]}


def run_costs(names) -> dict:
    import subprocess
    out = {}
    for name in names:
        proc = subprocess.run([sys.executable, str(Path(__file__)), "--cost", name], cwd=ROOT,
                              capture_output=True, text=True, encoding="utf-8")
        if proc.returncode:
            raise RuntimeError(f"--cost {name}: {proc.stderr[-2000:]}")
        out[name] = json.loads(proc.stdout.strip().splitlines()[-1])
        print(f"  затраты {name}: {out[name]['query_ms_mean']} мс на вопрос, {out[name]['peak_mem_mb']} МБ")
    return out


def main_exp(ev, scope: str) -> None:
    """ev: модуль eval_retrieval (метрики, сопоставление, базовая линия)."""
    if scope == "md":
        write_md(json.loads(REPORT_JSON.read_text(encoding="utf-8")))
        return
    if scope == "labor":
        main_labor(ev)
        return
    ev.set_reading_font()
    items = json.loads(ev.DATASET.read_text(encoding="utf-8"))
    dev_items = [i for i in items if i["split"] == "dev"]
    started = time.monotonic()
    # Затраты меряются до того, как этот процесс загрузит модели: иначе на 16 ГБ
    # не хватает памяти дочернему процессу (OpenBLAS: Memory allocation failed).
    costs = run_costs(list(ev.SEARCHES)) if scope == "all" else {}

    tuning = {}
    for name, search in TUNING.items():
        rows = ev.evaluate(search, dev_items, with_old_context=False)
        tuning[name] = ev.metrics(rows, "rank_quote")
    print("Подбор на dev:")
    for name, m in tuning.items():
        print(f"  {name:28} R@5 {m['recall@5']:.3f}  R@10 {m['recall@10']:.3f}  MRR {m['mrr']:.3f}")

    run_items = dev_items if scope == "dev" else items
    results = {}
    for name, search in ev.SEARCHES.items():
        rows = ev.evaluate(search, run_items, with_old_context=False)
        by_split = {s: [r for r in rows if s == "all" or r["split"] == s] for s in ("dev", "test", "all")}
        results[name] = {"metrics": {s: ev.metrics(v, "rank_quote") for s, v in by_split.items() if v and any(r["answerable"] for r in v)},
                         "rows": rows}
        m = results[name]["metrics"]
        line = "  ".join(f"{s} R@5 {m[s]['recall@5']:.3f} MRR {m[s]['mrr']:.3f}" for s in m)
        print(f"  {name:14} {line}")
    if scope == "dev":
        return

    old = results["words_raw"]["metrics"]["all"]
    old_ok = round(old["recall@5"], 3) == BASELINE_ALL["recall@5"] and round(old["mrr"], 3) == BASELINE_ALL["mrr"]
    print(f"words_raw совпадает с базовой линией: {old_ok}")
    thresholds = {n: choose_threshold(results[n]["rows"]) for n in THRESHOLD_VARIANTS}
    # Лучший вариант выбирается по dev: MRR, затем recall@10, затем время на вопрос.
    best = max((n for n in results if n != "words_raw"), key=lambda n: (
        results[n]["metrics"]["dev"]["mrr"], results[n]["metrics"]["dev"]["recall@10"], -costs[n]["query_ms_mean"]))
    report = {
        "generated": time.strftime("%Y-%m-%d %H:%M"), "seconds": round(time.monotonic() - started, 1),
        "settings": {"chunk_max": CHUNK_MAX, "parent_context": PARENT_CONTEXT, "rrf_k": RRF_K,
                     "rerank_depth": RERANK_DEPTH, "bm25": {"normalizer": BM25_NORMALIZER, "context": BM25_CONTEXT,
                                                            "k1": 1.5, "b": 0.75},
                     "e5_context": E5_CONTEXT, "e5_model": E5_MODEL, "rerank_model": RERANK_MODEL},
        "baseline_matches": old_ok, "best_by_dev": best,
        "chunks_per_doc": {Path(d).name: len(doc_chunks(d)) for d in sorted({i["doc"] for i in items})},
        "tuning_dev": tuning,
        "metrics": {n: r["metrics"] for n, r in results.items()},
        "thresholds": thresholds, "costs": costs, "weights_mb": weights_size(),
        "rows": {n: r["rows"] for n, r in results.items()},
    }
    REPORT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    write_md(report)
    print(f"Отчёт: {REPORT_JSON.relative_to(ROOT)}, {REPORT_MD.relative_to(ROOT)} ({report['seconds']} с)")


def main_labor(ev) -> None:
    """Проверка на новом наборе (--set data/eval/retrieval_labor.json): все варианты с
    настройками и порогами, выбранными на dev основного набора, без нового подбора.
    Результат дописывается в reports/retrieval_exp_v2.json ключом "labor"."""
    ev.set_reading_font()
    report = json.loads(REPORT_JSON.read_text(encoding="utf-8"))
    items = json.loads(ev.DATASET.read_text(encoding="utf-8"))
    results = {}
    for name, search in ev.SEARCHES.items():
        rows = ev.evaluate(search, items, with_old_context=False)
        results[name] = {"metrics": ev.metrics(rows, "rank_quote"), "rows": rows}
        m = results[name]["metrics"]
        print(f"  {name:14} R@5 {m['recall@5']:.3f} MRR {m['mrr']:.3f} hit@5 {m['hit@5']:.3f}")
    thresholds = {}
    for name in THRESHOLD_VARIANTS:
        t = report["thresholds"][name]["threshold"]
        rows = results[name]["rows"]
        un = [r for r in rows if not r["answerable"]]
        an = [r for r in rows if r["answerable"]]
        lost = lambda r: r["top_score"] is None or r["top_score"] < t
        thresholds[name] = {"threshold": t, "refusals_caught": sum(map(lost, un)), "unanswerable": len(un),
                            "answers_lost": sum(map(lost, an)), "answerable": len(an),
                            "top_score_unanswerable": [round(r["top_score"], 4) for r in un if r["top_score"] is not None],
                            "top_score_answerable_min_median": [round(min(r["top_score"] for r in an), 4),
                                                                round(statistics.median(r["top_score"] for r in an), 4)]}
    chunks = {Path(d).name: len(doc_chunks(d)) for d in sorted({i["doc"] for i in items})}
    report["labor"] = {"generated": time.strftime("%Y-%m-%d %H:%M"), "dataset": str(ev.DATASET.relative_to(ROOT)).replace("\\", "/"),
                       "questions": len(items), "answerable": sum(i["answerable"] for i in items),
                       "chunks_per_doc": chunks,
                       "metrics": {n: r["metrics"] for n, r in results.items()},
                       "thresholds": thresholds, "rows": {n: r["rows"] for n, r in results.items()}}
    REPORT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    write_md(report)
    print(f"Отчёт: {REPORT_JSON.relative_to(ROOT)}, {REPORT_MD.relative_to(ROOT)}")


NAMES = {"words_raw": "поиск по словам без нарезки (базовая линия)", "bm25_v2_lemma": "BM25 v2, леммы pymorphy3",
         "bm25_v2_stem": "BM25 v2, стеммер Snowball", "e5": "e5-small", "rrf": "RRF (BM25 v2 + e5)",
         "e5_rerank": "e5 + реранкер", "rrf_rerank": "RRF + реранкер"}
METRIC_COLS = ("recall@1", "recall@3", "recall@5", "recall@10", "hit@5", "mrr")


def f3(x) -> str:
    return "" if x is None else f"{x:.3f}"


NOTES = ("<!-- вывод: пишется вручную по прогону, при пересборке отчёта сохраняется -->", "<!-- /вывод -->")


def labor_md(report: dict) -> list[str]:
    lab = report["labor"]
    lines = ["## Проверка на трудовом наборе", "",
             f"Набор `{lab['dataset']}`: {lab['questions']} вопросов по трём трудовым шаблонам Роструда "
             f"(с ответом {lab['answerable']}, без ответа {lab['questions'] - lab['answerable']}). В подборе он не участвовал: "
             "настройки и пороги взяты с dev основного набора, ничего не перебиралось. "
             f"Прогон {lab['generated']}. Метрики те же (по цитате); один вопрос с ответом сдвигает recall примерно на 0.07, "
             "поэтому разницу в несколько сотых считать шумом. Затраты заново не мерились (см. выше).", "",
             "| вариант | " + " | ".join(METRIC_COLS) + " |", "|---|" + "---|" * len(METRIC_COLS)]
    for name, m in lab["metrics"].items():
        lines.append(f"| {NAMES[name]} | " + " | ".join(f3(m[c]) for c in METRIC_COLS) + " |")
    lines += ["", "Фрагментов после нарезки: " + ", ".join(f"`{d}` {n}" for d, n in lab["chunks_per_doc"].items()) + ".", "",
              "### Отказ по порогу с dev основного набора", "",
              "| вариант | порог | отказов поймано | ответов потеряно |", "|---|---|---|---|"]
    for name, t in lab["thresholds"].items():
        lines.append(f"| {NAMES[name]} | {t['threshold']:.3f} | {t['refusals_caught']}/{t['unanswerable']} | "
                     f"{t['answers_lost']}/{t['answerable']} |")
    lines += ["", "Лучший балл у вопросов без ответа и у вопросов с ответом (минимум, медиана):", ""]
    for name, t in lab["thresholds"].items():
        lines.append(f"- {NAMES[name]}: без ответа " + ", ".join(f"{x:.3f}" for x in t["top_score_unanswerable"]) +
                     f"; с ответом минимум {t['top_score_answerable_min_median'][0]:.3f}, медиана {t['top_score_answerable_min_median'][1]:.3f}.")
    for name in ("e5", "e5_rerank"):
        misses = [r for r in lab["rows"][name] if r["answerable"] and any(x is None or x > 5 for x in r["rank_quote"])]
        lines += ["", f"### Промахи: {NAMES[name]} (не все ожидаемые пункты в первых 5): {len(misses)}", ""]
        for r in misses:
            pos = ", ".join(f"{c}: {x or 'нет в 40'}" for c, x in zip(r["expected_clauses"], r["rank_quote"]))
            lines += [f"**{r['id']}.** {r['question']} Ожидались {', '.join(r['expected_clauses'])}; позиции: {pos}. Первые:", ""]
            for i, t in enumerate(r["top5"][:3], 1):
                lines.append(f"{i}. п. {t['clause'] or '(без номера)'}, балл {f3(t['score'])}: «{t['text']}»")
            lines.append("")
    return lines + [""]


def write_md(report: dict) -> None:
    """Таблицы из report. Вывод между метками NOTES пишется руками и переносится
    из уже записанного отчёта при пересборке."""
    old = REPORT_MD.read_text(encoding="utf-8") if REPORT_MD.is_file() else ""
    notes = (old.split(NOTES[0], 1)[1].split(NOTES[1], 1)[0] if NOTES[0] in old and NOTES[1] in old
             else "\n(вывод ещё не написан)\n")
    st = report["settings"]
    lines = ["# Опыт поиска для v2: BM25 по пунктам, e5, RRF, реранкер", "",
             f"Набор `data/eval/retrieval_v2.json`: 42 вопроса (dev 25, test 17; без ответа 7). "
             f"Прогон {report['generated']}, ноутбук i7-12700H, 16 ГБ, без GPU. Сопоставление с пунктами и "
             f"метрики те же, что у базовой линии `scripts/eval_retrieval.py` (по цитате). Настройки подбирались "
             f"только на dev; test прогнан один раз, в конце, для всех вариантов.", "",
             NOTES[0] + notes + NOTES[1], "",
             "## Метрики", ""]
    for split in ("dev", "test", "all"):
        lines += [f"### {split}", "", "| вариант | " + " | ".join(METRIC_COLS) + " |",
                  "|---|" + "---|" * len(METRIC_COLS)]
        for name, m in report["metrics"].items():
            lines.append(f"| {NAMES[name]} | " + " | ".join(f3(m[split][c]) for c in METRIC_COLS) + " |")
        lines.append("")
    lines += ["## Затраты", "",
              "Каждый вариант мерился отдельным процессом: загрузка моделей, индексация 8 документов "
              "(нарезка и BM25 и/или эмбеддинги всех фрагментов), затем 42 вопроса. Память: пиковый "
              "рабочий набор процесса (Windows peak_wset), вместе с Python и библиотеками.", "",
              "| вариант | загрузка моделей, с | индексация документа, с (среднее / макс) | вопрос, мс (среднее / p95) | пик памяти, МБ |",
              "|---|---|---|---|---|"]
    for name, c in report["costs"].items():
        lines.append(f"| {NAMES[name]} | {c['model_load_s']} | {c['index_s_per_doc_mean']} / {c['index_s_per_doc_max']} | "
                     f"{c['query_ms_mean']} / {c['query_ms_p95']} | {c['peak_mem_mb']} |")
    w = report["weights_mb"]
    lines += ["", "Скачанные веса (кэш Hugging Face): " + ", ".join(f"`{k}` {v} МБ" for k, v in w.items()) + ". "
              "У BM25 весов нет; словари pymorphy3 ставятся пакетом `pymorphy3-dicts-ru`.", "",
              "Фрагментов после нарезки v2: " + ", ".join(f"`{d}` {n}" for d, n in report["chunks_per_doc"].items()) + ".", "",
              "## Отказ по порогу (вопросы без ответа)", "",
              "Правило: «ответа нет», если лучший балл поиска ниже порога. Порог подобран на dev "
              "(наибольшее среднее долей пойманных отказов и сохранённых ответов), на test применён как есть. "
              "В dev 4 вопроса без ответа и 21 с ответом, в test 3 и 14.", "",
              "| вариант (балл) | порог | dev: отказов поймано | dev: ответов потеряно | test: отказов поймано | test: ответов потеряно |",
              "|---|---|---|---|---|---|"]
    score_kind = {"bm25_v2_stem": "BM25", "e5": "косинус", "e5_rerank": "реранкер", "rrf_rerank": "реранкер"}
    for name, t in report["thresholds"].items():
        d, te = t["dev"], t["test"]
        lines.append(f"| {NAMES[name]} ({score_kind[name]}) | {t['threshold']:.3f} | {d['refusals_caught']}/{d['unanswerable']} | "
                     f"{d['answers_lost']}/{d['answerable']} | {te['refusals_caught']}/{te['unanswerable']} | "
                     f"{te['answers_lost']}/{te['answerable']} |")
    lines += ["", "Лучший балл у вопросов без ответа и у вопросов с ответом (минимум, медиана), все 42:", ""]
    for name, t in report["thresholds"].items():
        lines.append(f"- {NAMES[name]}: без ответа " + ", ".join(f"{x:.3f}" for x in t["top_score_unanswerable"]) +
                     f"; с ответом минимум {t['top_score_answerable_min_median'][0]:.3f}, медиана {t['top_score_answerable_min_median'][1]:.3f}.")
    best = report["best_by_dev"]
    misses = [r for r in report["rows"][best] if r["answerable"] and any(x is None or x > 5 for x in r["rank_quote"])]
    lines += ["", f"## Промахи лучшего варианта ({NAMES[best]}): не все ожидаемые пункты в первых 5", "",
              f"Лучший выбран по dev (MRR, затем recall@10, затем время). Промахов на всех 42 вопросах: {len(misses)}.", ""]
    for r in misses:
        pos = ", ".join(f"{c}: {x or 'нет в 40'}" for c, x in zip(r["expected_clauses"], r["rank_quote"]))
        lines += [f"### {r['id']} ({r['split']})", "", f"Вопрос: {r['question']}", "",
                  f"Ожидались пункты {', '.join(r['expected_clauses'])}. Позиции: {pos}. Нашлось первым:", ""]
        for i, t in enumerate(r["top5"][:3], 1):
            lines.append(f"{i}. п. {t['clause'] or '(без номера)'}, балл {f3(t['score'])}: «{t['text']}»")
        lines.append("")
    lines += ["## Подбор на dev", "",
              "Что сравнивалось до того, как зафиксировать настройки (только dev, 21 вопрос с ответом). "
              "Контекст = заголовок раздела и первые "
              f"{st['parent_context']} знаков родительского пункта; он добавляется только в индекс, а поиск "
              "возвращает и сверяет с цитатой текст самого пункта.", "",
              "| вариант | recall@5 | recall@10 | mrr |", "|---|---|---|---|"]
    for name, m in report["tuning_dev"].items():
        lines.append(f"| {name} | {f3(m['recall@5'])} | {f3(m['recall@10'])} | {f3(m['mrr'])} |")
    lines += ["", f"Зафиксировано: BM25 `{st['bm25']['normalizer']}`, контекст в BM25 {'да' if st['bm25']['context'] else 'нет'}, "
              f"в e5 {'да' if st['e5_context'] else 'нет'}; BM25Okapi k1 {st['bm25']['k1']}, b {st['bm25']['b']} (по умолчанию); "
              f"RRF k {st['rrf_k']}; реранкер на top-{st['rerank_depth']}; часть длинного пункта до {st['chunk_max']} знаков.", "",
              f"Проверка обвязки: `words_raw` в этом прогоне {'совпал' if report['baseline_matches'] else 'НЕ совпал'} "
              f"с базовой линией (all recall@5 {BASELINE_ALL['recall@5']}, MRR {BASELINE_ALL['mrr']}).", ""]
    if "labor" in report:
        lines += labor_md(report)
    REPORT_MD.write_text("\n".join(lines), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--cost":
        import retrieval_exp   # тот же модуль, что видит eval_retrieval: общие кэши индексов
        print(json.dumps(retrieval_exp.measure_cost(sys.argv[2]), ensure_ascii=False))
    elif len(sys.argv) == 3 and sys.argv[1] == "--chunks":
        for c in doc_chunks(sys.argv[2]):
            print(f"[{c.clause}] {c.text[:100]}  || {c.context[:80]}")
    else:
        print(__doc__)
