"""Поиск фрагментов договора под вопрос: два варианта за переключателем.

PUNKT_V2_RETRIEVER=e5 (по умолчанию): поиск по смыслу моделью intfloat/multilingual-e5-small.
    Опыт и цифры: reports/retrieval_exp_v2.md.
PUNKT_V2_RETRIEVER=legacy: поиск по словам с синонимами
    (app/retrieval.py: retrieve_spans). Выбирается явно; он же запасной путь,
    если e5 недоступен.

Интерфейс один: retriever(вопрос, разрешённые фрагменты, лимит, документ) → Retrieved.
Документ нужен e5, чтобы найти сохранённый индекс; legacy его не читает.

Как устроен e5:
- модель грузится один раз на процесс, в фоне при старте сервера и только из
  локального кэша Hugging Face: ничего не качается, сетевых вызовов нет;
- векторы фрагментов считаются при разборе документа (jobs.py) и лежат файлом
  documents/<id>/e5_index.npz; при вопросе считается только вектор вопроса;
- если модели нет (не установлены пакеты, нет весов, ещё грузится) или индекс
  документа отсутствует или устарел, поиск честно откатывается на legacy:
  retriever="legacy_fallback", причина в оговорке ответа и в трассе.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

from app.retrieval import fold_lookalikes, retrieve_spans

from .segment import SEGMENT_VERSION

RetrieverName = Literal["legacy", "e5"]
RETRIEVERS: tuple[str, ...] = ("legacy", "e5")

E5_MODEL = "intfloat/multilingual-e5-small"
# Те же веса в других форматах (ещё около 1,8 ГБ): серверу они не нужны и не скачиваются.
E5_SKIP = ["onnx/*", "openvino/*", "pytorch_model.bin"]
# e5 обучали на парах «запрос — отрывок» с этими метками в начале текста. Модель
# кодирует вопрос и фрагмент по-разному, и без меток качество поиска падает.
QUERY_PREFIX = "query: "
PASSAGE_PREFIX = "passage: "
# Формат текста фрагмента для индекса (index_text). Сменился формат: старые индексы
# считаются устаревшими и пересчитываются при следующем разборе.
INDEX_FORMAT = 1
INDEX_FILE = "e5_index.npz"
MAX_CHARS = 18000      # тот же предел объёма выдачи, что у legacy (qa_graph звал с ним)
BATCH = 32             # фрагментов за один проход модели; между проходами проверяется отмена
LOAD_WAIT_SECONDS = 120  # сколько разбор ждёт фоновую загрузку модели

# Python окружения проекта в подсказках пользователю: на Windows .venv\Scripts, иначе .venv/bin.
VENV_PYTHON = r".venv\Scripts\python" if os.name == "nt" else ".venv/bin/python"
DOWNLOAD_COMMAND = (f'{VENV_PYTHON} -c "from huggingface_hub import snapshot_download; '
                    f"snapshot_download('{E5_MODEL}', ignore_patterns={E5_SKIP})\"")

# Причины отката на legacy: код → пояснение для пользователя (оговорка к ответу).
FALLBACK_REASONS = {
    "loading": "модель ещё загружается",
    "packages_missing": "не установлены пакеты из requirements-v2-e5.txt",
    "weights_missing": "весов модели нет в кэше Hugging Face",
    "load_failed": "модель не загрузилась",
    "index_missing": "документ разобран без индекса e5, повторите анализ",
    "index_stale": "индекс e5 устарел (сменились модель, нарезка или текст), повторите анализ",
    "query_failed": "не удалось обработать вопрос моделью",
}


def fallback_limitation(reason: str) -> str:
    return (f"Поиск по смыслу (e5) сейчас недоступен: {FALLBACK_REASONS.get(reason, reason)}. "
            "Фрагменты найдены поиском по словам.")


@dataclass(frozen=True)
class Retrieved:
    spans: list[dict]          # фрагменты по убыванию соответствия вопросу
    retriever: str             # legacy | e5 | legacy_fallback
    fallback: str | None = None  # код причины отката (FALLBACK_REASONS), если был откат


class Retriever(Protocol):
    def __call__(self, question: str, spans: list[dict], limit: int, document: dict) -> Retrieved: ...


def legacy_search(question: str, spans: list[dict], limit: int, document: dict | None = None) -> Retrieved:
    """Прежний поиск без изменений: BM25 по словам с синонимами и соседние абзацы."""
    return Retrieved(retrieve_spans(spans, question, limit=limit, max_chars=MAX_CHARS), "legacy")


def retriever_from_env(env=None) -> RetrieverName:
    env = os.environ if env is None else env
    value = env.get("PUNKT_V2_RETRIEVER", "e5") or "e5"
    if value not in RETRIEVERS:
        raise ValueError("PUNKT_V2_RETRIEVER должен быть legacy или e5.")
    return value  # type: ignore[return-value]


# --- Модель ------------------------------------------------------------------------


class Unavailable(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def load_from_cache(name: str = E5_MODEL):
    """Модель и её ревизия (хэш снимка в кэше) только из локального кэша Hugging Face.

    Пакеты импортируются здесь, а не в начале модуля: без них v2 работает на legacy.
    """
    # Запрет сети для библиотек Hugging Face в этом процессе, если пользователь
    # не задал своё значение; плюс local_files_only ниже. Задаётся до импорта.
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    try:
        from huggingface_hub import snapshot_download
        from huggingface_hub.errors import LocalEntryNotFoundError
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:
        raise Unavailable("packages_missing", "Для PUNKT_V2_RETRIEVER=e5 нужны пакеты: "
                          f"{VENV_PYTHON} -m pip install -r requirements-v2-e5.txt"
                          f" (не найден {exc.name}).") from exc
    try:
        path = snapshot_download(name, local_files_only=True, ignore_patterns=E5_SKIP)
    except LocalEntryNotFoundError as exc:
        raise Unavailable("weights_missing", f"Весов {name} нет в кэше Hugging Face. Скачайте их один раз "
                          f"(около 470 МБ): {DOWNLOAD_COMMAND}") from exc
    model = SentenceTransformer(path, device="cpu", local_files_only=True)
    return model, Path(path).name


class E5Encoder:
    """Модель e5 на процесс: одна загрузка, в фоне, без сети.

    state: not_started → loading → ready | unavailable. Пока не ready, поиск идёт
    по legacy. load подменяется в тестах (модель без весов).
    """

    def __init__(self, load: Callable[[], tuple[object, str]] = load_from_cache, name: str = E5_MODEL):
        self.name, self._load = name, load
        self.state = "not_started"
        self.reason: str | None = None   # код из FALLBACK_REASONS, если unavailable
        self.message: str | None = None  # что сделать, чтобы заработало
        self.revision: str | None = None
        self.load_seconds: float | None = None
        self._model = None
        self._done = threading.Event()
        self._start_lock = threading.Lock()
        # Модель зовут поток разбора и запросы API одновременно: проходы по очереди.
        self._encode_lock = threading.Lock()

    def start(self, notify: Callable[["E5Encoder"], None] | None = None) -> None:
        """Загрузка в фоновом потоке: сервер отвечает сразу, вопросы до готовности идут по legacy."""
        with self._start_lock:
            if self.state != "not_started":
                return
            self.state = "loading"
        threading.Thread(target=self._run, args=(notify,), daemon=True, name="punkt-v2-e5-load").start()

    def load_now(self) -> "E5Encoder":
        """Загрузка в этом потоке (оценка, тесты)."""
        with self._start_lock:
            if self.state == "not_started":
                self.state = "loading"
            else:
                self._done.wait()
                return self
        self._run(None)
        return self

    def _run(self, notify) -> None:
        started = time.monotonic()
        try:
            self._model, self.revision = self._load()
            self.state = "ready"
        except Unavailable as exc:
            self.state, self.reason, self.message = "unavailable", exc.code, exc.message
        except Exception as exc:  # noqa: BLE001. Любой сбой загрузки: работаем на legacy
            self.state, self.reason = "unavailable", "load_failed"
            self.message = f"Модель {self.name} не загрузилась: {type(exc).__name__}: {exc}"[:500]
        self.load_seconds = round(time.monotonic() - started, 2)
        self._done.set()
        if notify:
            try:
                notify(self)
            except Exception:  # noqa: BLE001. Сообщение о загрузке не должно ронять поток
                pass

    def wait(self, timeout: float, cancelled: Callable[[], bool] = lambda: False) -> bool:
        """Дождаться конца загрузки (с проверкой отмены). True, если модель готова."""
        deadline = time.monotonic() + timeout
        while not self._done.wait(0.25):
            if cancelled() or time.monotonic() > deadline or self.state == "not_started":
                break
        return self.state == "ready"

    def status(self) -> dict:
        return {"state": self.state, "reason": self.reason, "message": self.message,
                "model": self.name, "revision": self.revision, "load_seconds": self.load_seconds}

    def encode(self, texts: list[str], prompt: str):
        """Векторы текстов. normalize_embeddings: длина каждого вектора 1, тогда
        скалярное произведение векторов равно косинусу угла между ними, и сравнение
        вопроса со всеми фрагментами сводится к одному умножению матрицы на вектор."""
        with self._encode_lock:
            return self._model.encode(texts, prompt=prompt, normalize_embeddings=True, batch_size=BATCH,
                                      convert_to_numpy=True, show_progress_bar=False)


# --- Индекс документа и поиск ------------------------------------------------------


def index_text(span: dict) -> str:
    """Текст фрагмента для индекса: заголовок раздела и начало родительского пункта
    (поле context из segment.py) плюс сам текст. Контекст только помогает найти
    фрагмент; цитатой остаётся span["text"]. Как в опыте (E5_CONTEXT=True).
    Латинские двойники в русских словах заменены: e5 не знает слова «аpенда» с латинской p."""
    context = span.get("context") or ""
    return fold_lookalikes(f"{context}\n{span['text']}" if context else span["text"])


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


class E5Search:
    """Поиск e5 (вызывается как Retriever) и построение индекса документа.

    root: каталог documents/ сервера; индекс документа лежит в root/<id>/e5_index.npz
    и удаляется вместе с папкой документа.
    """

    def __init__(self, encoder: E5Encoder, root: Path):
        self.encoder, self.root = encoder, root

    def path(self, document_id: str) -> Path:
        return self.root / document_id / INDEX_FILE

    def key(self) -> dict:
        """Чем посчитан индекс. Не совпало с текущим: индекс устарел."""
        return {"model": self.encoder.name, "revision": self.encoder.revision, "segment_version": SEGMENT_VERSION,
                "index_format": INDEX_FORMAT}

    def _read(self, document_id: str):
        import numpy as np
        path = self.path(document_id)
        if not path.is_file():
            return None
        with np.load(path, allow_pickle=False) as data:
            return (json.loads(str(data["meta"])), [str(x) for x in data["ids"]], [str(x) for x in data["hashes"]],
                    data["vectors"].astype("float32"))

    def build_index(self, document: dict, cancelled: Callable[[], bool] = lambda: False) -> dict:
        """Посчитать и сохранить векторы фрагментов документа (зовёт jobs.py после нарезки).

        Векторы фрагментов, у которых не изменился текст, берутся из уже построенного индекса
        (повторный анализ почти бесплатен). Возвращает поля для трассы jobs.embed.
        """
        import numpy as np
        if not self.encoder.wait(LOAD_WAIT_SECONDS, cancelled):
            return {"retriever": "legacy_fallback", "fallback": self.encoder.reason or "loading"}
        spans = document["spans"]
        if not spans:
            return {"retriever": "e5", "embedded_count": 0, "reused_count": 0}
        texts = [index_text(s) for s in spans]
        hashes = [_digest(t) for t in texts]
        key = self.key()
        old: dict[tuple[str, str], object] = {}
        try:
            previous = self._read(document["id"])
        except Exception:  # noqa: BLE001. Битый файл индекса просто пересчитываем
            previous = None
        if previous and previous[0] == key:
            old = {(i, h): v for i, h, v in zip(previous[1], previous[2], previous[3])}
        # Пачки из текстов близкой длины: модель дополняет тексты пачки до самого длинного,
        # и смесь коротких с длинными считалась бы почти вдвое дольше.
        todo = sorted((n for n, s in enumerate(spans) if (s["id"], hashes[n]) not in old), key=lambda n: len(texts[n]))
        fresh: dict[int, object] = {}
        for start in range(0, len(todo), BATCH):
            if cancelled():
                return {"fallback": "cancelled"}
            chunk = todo[start:start + BATCH]
            for n, vector in zip(chunk, self.encoder.encode([texts[n] for n in chunk], PASSAGE_PREFIX)):
                fresh[n] = vector
        vectors = np.array([fresh[n] if n in fresh else old[(s["id"], hashes[n])] for n, s in enumerate(spans)],
                           dtype="float32").reshape(len(spans), -1)
        path = self.path(document["id"])
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp.npz")
        # Запись во временный файл и замена: вопрос никогда не прочитает индекс наполовину.
        np.savez(tmp, meta=np.array(json.dumps(key)), ids=np.array([s["id"] for s in spans]),
                 hashes=np.array(hashes), vectors=vectors)
        os.replace(tmp, path)
        return {"retriever": "e5", "embedded_count": len(todo), "reused_count": len(spans) - len(todo)}

    def __call__(self, question: str, spans: list[dict], limit: int, document: dict) -> Retrieved:
        def fallback(reason: str) -> Retrieved:
            found = legacy_search(question, spans, limit)
            return Retrieved(found.spans, "legacy_fallback", reason)

        if self.encoder.state != "ready":
            return fallback(self.encoder.reason or "loading")
        if not spans:
            return Retrieved([], "e5")
        try:
            stored = self._read(document["id"])
        except Exception:  # noqa: BLE001
            stored = None
        if stored is None:
            return fallback("index_missing")
        meta, ids, hashes, vectors = stored
        if meta != self.key():
            return fallback("index_stale")
        row = {(i, h): n for n, (i, h) in enumerate(zip(ids, hashes))}
        rows = [row.get((s["id"], _digest(index_text(s)))) for s in spans]
        if any(r is None for r in rows):
            # Фрагмента нет в индексе или его текст изменился после разбора.
            return fallback("index_stale")
        try:
            query = self.encoder.encode([question], QUERY_PREFIX)[0]
        except Exception:  # noqa: BLE001
            return fallback("query_failed")
        scores = vectors[rows] @ query  # косинус: векторы нормированы
        # По убыванию балла, при равенстве по порядку в договоре.
        order = sorted(range(len(spans)), key=lambda n: (-float(scores[n]), n))
        chosen, length = [], 0
        for n in order:
            if len(chosen) >= limit:
                break
            text = spans[n]["text"]
            # Тот же предел объёма, что у legacy; длинный фрагмент не режется, а пропускается.
            if len(text) > MAX_CHARS or (chosen and length + len(text) > MAX_CHARS):
                continue
            chosen.append(spans[n])
            length += len(text)
        return Retrieved(chosen, "e5")


def report_status(encoder: E5Encoder, logger=None) -> None:
    """Итог фоновой загрузки: в консоль сервера и в журнал."""
    if encoder.state == "ready":
        print(f"Пункт v2: поиск e5 готов ({encoder.name}, загрузка {encoder.load_seconds} с).", file=sys.stderr)
    else:
        print(f"Пункт v2: поиск e5 недоступен, работает поиск по словам. {encoder.message}", file=sys.stderr)
    if logger is not None:
        from app.observability import event
        # Журнал пропускает только поля из белого списка app/observability.py.
        event(logger, "retriever_e5_loaded", status=encoder.state, error_code=encoder.reason, model=encoder.name,
              revision=encoder.revision, duration_ms=round((encoder.load_seconds or 0) * 1000))
