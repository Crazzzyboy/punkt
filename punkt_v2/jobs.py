"""Очередь разбора v2: прочитать файлы → нарезать по пунктам → извлечь условия и замечания правилами →
сохранить, затем отдельными шагами уточнить моделью ключевые условия и риски.

Один рабочий поток на весь сервер: запросы API его не ждут, поэтому разбор
не вешает сервер. Чтение файла идёт в отдельном процессе (app/parsing.py:
parse_file, spawn), его можно остановить. Условия и замечания сначала строят
правила app/analysis.py (analyse_document, llm=None), и документ сразу готов.

Если тип не назван ни в договоре, ни человеком, до правил его одним коротким вызовом определяет модель (kind.py):
условия и замечания сразу строятся для верного типа. Не ответила за KIND_DEADLINE_SECONDS: тип по словам, как без модели.

Шаги модели идут после этого в своём потоке (punkt-v2-fields), если модель настроена:
условия (punkt_v2/fields.py, PUNKT_V2_FIELDS_MODEL), затем риски по темам
(punkt_v2/risks.py, PUNKT_V2_RISKS_MODEL). Почему не внутри разбора: на ноутбуке с
Ollama вызовы занимают минуты, а результат правил, вопросы и выгрузка нужны сразу.
Пока шаг идёт, analysis.fields_model или analysis.risks_model имеет state="pending"
(интерфейс показывает «уточняем» и опрашивает документ). Результат записывается,
только если документ остался тем же запуском (run_id, текст, тип, сторона); новый
разбор или удаление его отбрасывают. Срок шага: FIELDS_DEADLINE_SECONDS, проверяется
перед каждой группой; до чего не дошло, остаётся от правил. Решения пользователя по
замечаниям модели хранятся до шага рисков в _model_decisions вместе с источниками.

Смена стороны модель не вызывает: в запросах стороны нет. Проверенные ответы по темам рисков лежат в документе
(risks.ANSWERS_KEY), условия от стороны не зависят. Разбор с side_only=True заново прогоняет правила и применяет
сторону кодом. Нет подходящих ответов (старый договор, другой тип, шаг модели не дошёл до конца): полный разбор.

«Поискать ещё» (more_risks.py) идёт отдельно: своя очередь и свой поток (punkt-v2-more), запуск и остановка со страницы.
Состояние и итог лежат в документе под more_risks.KEY, разбор и темы рисков его не ждут. Новый полный разбор
останавливает поиск и стирает прежний итог, смена стороны не трогает: ответ уже есть за обе.

Отмена: threading.Event на документ. Его проверяют parse_file (каждые 0,1 с,
процесс чтения при отмене завершается), шаги анализа и каждая запись в базу.
"""
from __future__ import annotations

import os
import queue
import threading
import time
import uuid
from collections.abc import Callable
from contextlib import suppress
from copy import deepcopy
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Literal

from app.analysis import analyse_document
from app.observability import event
from app.parsing import _MIMES, ParseCancelled, ParseError, parse_file
from app.review_history import archive_review
from app.source_coverage import confirmed_view, ocr_unconfirmed, source_reading_state
from app.storage import RunCancelled, RunConflict, Store, now

from .documents import ACTIVE_STATUSES
from .fields import PROMPT_VERSION as FIELDS_PROMPT_VERSION
from .fields import extract_conditions, to_document_fields
from .model_boundary import STOP_REASONS, CloudNotAllowed, OpenDataRegistry, StructuredModel, open_data_gate
from . import kind, more_risks
from .risks import PROFILES as RISK_PROFILES
from .risks import PROMPT_VERSION as RISKS_PROMPT_VERSION
from .risks import ANSWERS_KEY, RisksResult, answers_to_save, extract_risks, saved_result, to_document_findings
from .retrieval import E5Search
from .scan_prep import NOTE as SCAN_NOTE
from .scan_prep import SCAN_SUFFIXES, parse_in_parts, prepare_scan
from .segment import segment_parsed
from .traces import Trace

# Тексты ошибок для пользователя по кодам app/parsing.py.
ERROR_MESSAGES = {
    "empty_text": "В файле не найден читаемый текст. Выберите заполненный документ или более чёткий скан.",
    "no_text": "В файле не найден читаемый текст. Выберите заполненный документ или более чёткий скан.",
    "ocr_unavailable": "Это скан или фотография: нужно распознавание (Tesseract), на этом компьютере его нет.",
    "encrypted_pdf": "PDF защищён паролем. Загрузите копию без защиты.",
    "invalid_or_encrypted_pdf": "PDF защищён паролем или повреждён. Откройте его, сохраните копию без пароля и загрузите её.",
    "too_many_pages": "Слишком много страниц. Разделите документ на меньшие файлы.",
    "invalid_pdf": "Не удалось прочитать PDF. Откройте исходник и сохраните исправную копию.",
    "invalid_docx": "Не удалось прочитать DOCX. Откройте исходник и сохраните исправную копию.",
    "font_missing": "Нет шрифта с кириллицей для копии чтения. Укажите PUNKT_READING_FONT.",
    "invalid_text": "Текстовый файл не читается. Сохраните его в кодировке UTF-8 (в Блокноте: «Сохранить как», поле "
                    "«Кодировка») и загрузите снова.",
    "text_limit": "Текстовый файл слишком большой. Разделите его на части.",
    "file_missing": "Загруженный файл не найден на диске. Удалите договор из списка и загрузите его снова.",
    "file_too_large": "Файл слишком большой. Разделите документ на части.",
    "unsupported_format": "Файлы такого вида «Пункт» не читает. Сохраните договор в PDF или DOCX и загрузите снова.",
    "invalid_image_format": "Это не та картинка, что указана в имени файла: например, PNG с именем .jpg. Откройте её, "
                            "сохраните заново как PNG или JPEG и загрузите снова.",
    "pixel_limit": "Страница или картинка слишком большая. Сохраните её в меньшем размере и загрузите снова.",
    "unsafe_archive": "Этот DOCX открывать небезопасно: внутри пароль, программа или подозрительно много данных. "
                      "Сохраните договор в PDF и загрузите его.",
    "ocr_failed": "Не удалось распознать текст на странице. Загрузите более чёткий скан.",
    "ocr_timeout": "Страница распознавалась слишком долго. Загрузите более чёткий скан или разделите документ на части.",
    "memory_limit": "Документ слишком тяжёлый для чтения. Разделите его на части.",
    "parse_error": "Не удалось прочитать файл: он повреждён или необычно устроен. Откройте его, сохраните копию в PDF "
                   "и загрузите её.",
    "parser_failed": "Чтение файла прервалось. Повторите разбор.",
    "parse_timeout": "Чтение файла превысило лимит времени. Попробуйте файл поменьше.",
    "analysis_context_changed": "Документ изменился во время разбора. Повторите анализ.",
}
NO_MODEL_WARNING = "Модель в v2 пока не подключена: условия и замечания найдены правилами, ответы строятся извлечением."
RULES_WARNING = "Условия и замечания найдены правилами, без модели."
_FIELDS_SENTENCE = {"pending": "Ключевые условия уточняет модель; то, что не прошло проверку, показано по правилам.",
                    "done": "Ключевые условия уточнила модель; то, что не прошло проверку, показано по правилам."}
_RISKS_SENTENCE = {"pending": "Риски по списку тем проверяет модель; замечания правил остаются.",
                   "done": "Риски по списку тем проверила модель; замечания правил остаются."}


def model_warning(fields_state: str | None, risks_state: str | None) -> str:
    """Предупреждение о том, что сделала модель: оно попадает в сводку и выгрузки."""
    fields, risks = _FIELDS_SENTENCE.get(fields_state), _RISKS_SENTENCE.get(risks_state)
    if not fields and not risks:
        return RULES_WARNING
    return " ".join([risks or "Замечания найдены правилами, без модели.", fields or "Условия найдены правилами, без модели."])


FIELDS_MODEL_WARNING = model_warning("pending", None)
FIELDS_DONE_WARNING = model_warning("done", None)
MODEL_WARNINGS = {model_warning(f, r) for f in (None, "pending", "done") for r in (None, "pending", "done")}
UNCHECKED_WARNING = "Модель не проверила темы рисков: "
READY_STATUSES = {"ready", "partial"}
# Срок каждого шага модели (условия, риски) по провайдеру, секунды. Облако: 4 вызова около 8 с, тайм-аут
# вызова 60 с. Ollama на ноутбуке без GPU: по оценке 1–2 минуты на вызов (docs/V2_DESIGN.md, раздел 18).
FIELDS_DEADLINE_SECONDS = {"dev_cloud": 180.0, "ollama": 900.0}
DEFAULT_FIELDS_DEADLINE = 300.0
STEP_KEYS = ("fields_model", "risks_model")
# Сколько разбор ждёт, пока модель назовёт тип договора. Дольше держать очередь незачем: тип можно выбрать самому.
KIND_DEADLINE_SECONDS = {"dev_cloud": 45.0, "ollama": 180.0}
DEFAULT_KIND_DEADLINE = 60.0
# Предел для «Поискать ещё»: человек запускает поиск сам и может остановить, предел нужен на случай зависшей модели.
MORE_DEADLINE_SECONDS = {"dev_cloud": 600.0, "ollama": 5400.0}
DEFAULT_MORE_DEADLINE = 1800.0
MORE_FAILED = "Модель не ответила. Попробуйте ещё раз."
MORE_TIMEOUT = "Поиск шёл слишком долго и остановлен."
MORE_RESTARTED = "Пункт перезапустили, поиск прервался."


def _archive_removed(doc: dict, removed: list[dict]) -> None:
    # Сброс в archive_review касается только копий исчезнувших замечаний.
    if not removed:
        return
    review = {key: doc.get(key) for key in ("profile", "party", "source_revision")}
    review["run_id"] = removed[0].get("run_id", doc["analysis"].get("run_id"))
    review["findings"] = [dict(f) for f in removed]
    archive_review(review, "Замечание или его опора изменились при повторном разборе")
    if history := review.get("review_history"):
        doc.setdefault("review_history", []).extend(history)


def archive_missing_decisions(doc: dict, findings: list[dict]) -> None:
    # До завершения шага рисков отсутствие замечания временное.
    current = {f["id"]: f for f in findings if f.get("found_by") == "model"}
    removed = []
    decisions = doc.get("_model_decisions", {})
    for fid, old in list(decisions.items()):
        if fid in current and set(old.get("source_ids", [])).intersection(current[fid]["source_ids"]):
            continue
        if not old.get("archived"):
            removed.append({"id": fid, "rule_id": fid, "title": fid, "source_ids": [], "legal_refs": [], **old})
            old["archived"] = True  # скрытая для другой стороны заметка может вернуться
        if fid in current:
            del decisions[fid]
    _archive_removed(doc, removed)


def context_changed(doc: dict) -> None:
    """Тип или сторона стали другими: ответы и решения уходят в историю, замечания ждут нового разбора."""
    if doc["analysis"].get("risks_model", {}).get("state") == "pending":
        archive_missing_decisions(doc, doc["findings"])
    archive_review(doc, "Изменены сторона или тип договора", archive_messages=True)
    doc["analysis"]["stale"] = True
    doc["messages"] = []
    # Решения по замечаниям модели, которых сейчас нет в документе (идёт повторный разбор),
    # приняты за прежнюю сторону: сбрасываем, как остальные; заметки остаются.
    for kept in doc.get("_model_decisions", {}).values():
        kept["status"] = "open"


def finish_model_step(doc: dict, key: str, summary: dict) -> None:
    """Итог шага модели (key: fields_model или risks_model) в analysis документа;
    предупреждение о модели пересчитывается по состояниям обоих шагов."""
    analysis = doc["analysis"]
    if key == "risks_model":
        archive_missing_decisions(doc, doc["findings"])
    analysis[key] = summary
    warning = model_warning(*((analysis.get(k) or {}).get("state") for k in STEP_KEYS))
    # Непроверенные темы рисков видны и в выгрузках (простой интерфейс берёт их из risks_model.unchecked).
    missed = [t["label"] for t in summary.get("unchecked") or []] if summary.get("state") == "done" else []
    extra = [UNCHECKED_WARNING + ", ".join(missed) + "."] if missed else []
    kept = [w for w in analysis.get("warnings", [])
            if w not in MODEL_WARNINGS and not (key == "risks_model" and w.startswith(UNCHECKED_WARNING))]
    analysis["warnings"] = [*kept, warning, *extra]


def side_summary(result: RisksResult) -> dict:
    """Что сказать странице о темах рисков за выбранную сторону: сколько показано, сколько условий невыгодно только
    другой стороне, какие темы модель назвала рисковыми, а проверка не подтвердила."""
    rejected = result.rejected_topics
    return {"risk_count": len(result.shown), "other_side": result.other_side_count, "rejected": rejected, "rejected_count": len(rejected)}


def side_ready(doc: dict) -> bool:
    """Можно ли показать договор за другую сторону без модели: оба шага закончены и ответы о рисках сохранены."""
    steps = [step for key in STEP_KEYS if (step := (doc.get("analysis") or {}).get(key))]
    return (all(step.get("state") == "done" and not step.get("message") for step in steps)
            and saved_result(doc, doc.get("party", "neutral")) is not None)


def stop_note(code: str) -> dict:
    """Почему шаг модели остановлен: код и фраза для страницы."""
    return {"reason": code, "message": STOP_REASONS[code] + ", модель проверила не всё. Остальное нашли правила."}


def stopped_by(result) -> str | None:
    """Чем остановлен шаг: проверкой между группами или отказом ворот облака внутри вызова (cloud_guard.py)."""
    return result.stopped or next((code for code in result.errors if code in STOP_REASONS), None)


@dataclass(frozen=True)
class ModelStep:
    """Что нужно шагам модели после разбора: модель, реестр открытых данных для облака, поиск
    кандидатов (None = legacy), срок каждого шага и какие шаги включены
    (PUNKT_V2_FIELDS_MODEL, PUNKT_V2_RISKS_MODEL). Собирается в api.create_app.

    Разбор до конца идёт с тем шагом, с которым начат (Jobs.submit): загрузили в режиме «На этом
    компьютере», и включённое потом облако этот договор не получит. stop_reason: код из STOP_REASONS,
    если облако остановлено (человек переключил модель, кончился потолок расходов)."""

    model: StructuredModel
    registry: OpenDataRegistry | None = None
    retriever: E5Search | None = None
    deadline_seconds: float = DEFAULT_FIELDS_DEADLINE
    fields: bool = True
    risks: bool = True
    stop_reason: Callable[[], str | None] = lambda: None
    finder: StructuredModel | None = None  # та же модель с длинным ответом, для «Поискать ещё»


def cloud_allows(step: ModelStep, doc: dict) -> bool:
    """Можно ли отдать договор этой модели: своей любой, облаку по реестру открытых данных."""
    if step.model.provider != "dev_cloud":
        return True
    try:
        if step.registry is None:
            raise CloudNotAllowed("open_data_registry_missing")
        open_data_gate("dev_cloud", [f.get("sha256", "") for f in doc["files"]], step.registry)
    except CloudNotAllowed:
        return False
    return True


class JobBusy(Exception):
    """Документ уже в очереди или очередь заполнена."""


class Jobs:
    def __init__(self, store: Store, logger, queue_size: int = 24, semantic: E5Search | None = None,
                 model_step: ModelStep | None = None, has_model: bool = False):
        self.store, self.logger = store, logger
        self.semantic = semantic  # поиск e5 (PUNKT_V2_RETRIEVER=e5): векторы фрагментов считаются при разборе
        # Шаг для submit без своего step. None: только правила (нет модели или оба шага выключены).
        self.step = model_step
        self.has_model = has_model or model_step is not None  # для текста предупреждения
        self.queue: queue.Queue = queue.Queue(maxsize=queue_size)
        self.events: dict[str, threading.Event] = {}  # документ → флаг отмены его разбора
        self.lock = threading.RLock()
        self.stopping = threading.Event()
        self.worker = threading.Thread(target=self._loop, daemon=True, name="punkt-v2-parse")
        # Условия и риски моделью: своя очередь (документ, run_id) и свой поток, разбор их не ждёт.
        self.fields_queue: queue.Queue = queue.Queue()  # (документ, run_id, шаг модели)
        self.fields_worker = threading.Thread(target=self._fields_loop, daemon=True, name="punkt-v2-fields")
        # «Поискать ещё»: (документ, метка поиска, шаг модели, флаг отмены); флаг идущего поиска по документу.
        self.more_queue: queue.Queue = queue.Queue()
        self.more_flags: dict[str, threading.Event] = {}
        self.more_worker = threading.Thread(target=self._more_loop, daemon=True, name="punkt-v2-more")

    def start(self) -> None:
        self._recover_model_steps()
        self.worker.start()
        self.fields_worker.start()
        self.more_worker.start()

    def stop(self) -> None:
        self.stopping.set()
        with self.lock:
            for flag in (*self.events.values(), *self.more_flags.values()):
                flag.set()
        self.worker.join(timeout=5)
        # Идущий вызов модели не прервать: ждём недолго, запись после остановки не случится (stopping).
        self.fields_worker.join(timeout=5)
        self.more_worker.join(timeout=5)

    def busy(self, identifier: str) -> bool:
        with self.lock:
            return identifier in self.events

    def submit(self, identifier: str, step: ModelStep | None | Literal["default"] = "default", side_only: bool = False,
               update: Callable[[dict], None] | None = None) -> dict:
        """Поставить документ в очередь. Запись в базу и место в очереди: под одним замком.
        step: модель, выбранная в момент запроса; с ней разбор дойдёт до конца.
        side_only: сменилась только сторона, ответы модели берутся сохранённые (проверьте side_ready).

        Возвращает документ в состоянии «в очереди», прочитанный под тем же замком:
        рабочий поток пишет статус только под ним и не успеет сменить его на «чтение»
        до ответа API (иначе ответ на загрузку зависел бы от гонки потоков).
        """
        with self.lock:
            if identifier in self.events:
                raise JobBusy("Обработка уже идёт.")
            if self.queue.full():
                raise JobBusy("Очередь заполнена. Дождитесь завершения текущих документов.")

            def prepare(d):
                if not side_only and more_risks.running(d):
                    d[more_risks.KEY]["job"].update(state="cancelled")
                if update is not None:
                    update(d)

            run_id = uuid.uuid4().hex
            self.store.queue_run(identifier, run_id, prepare)
            if not side_only and (flag := self.more_flags.get(identifier)):
                flag.set()
            cancel = threading.Event()
            self.events[identifier] = cancel
            self.queue.put_nowait((identifier, run_id, cancel, self.step if step == "default" else step, side_only))
            return self.store.get(identifier)

    def cancel(self, identifier: str) -> dict | None:
        with self.lock:
            doc = self.store.get(identifier)
            if identifier not in self.events or doc is None or doc.get("status") not in ACTIVE_STATUSES:
                return doc
            if doc["status"] == "cancelling":
                return doc
            self.events[identifier].set()
            return self.store.update(identifier, lambda d: d.update(
                status="cancelling", stage="Останавливаем обработку.", error_code=None))

    def wait_idle(self, timeout: float = 60) -> bool:
        """Для тестов: дождаться, пока опустеют очередь разбора, шагов модели и «Поискать ещё»."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with self.lock:
                if not self.events and not self.fields_queue.unfinished_tasks and not self.more_queue.unfinished_tasks:
                    return True
            time.sleep(0.05)
        return False

    def _loop(self) -> None:
        while not self.stopping.is_set():
            try:
                identifier, run_id, cancel, step, side_only = self.queue.get(timeout=0.25)
            except queue.Empty:
                continue
            try:
                self._process(identifier, run_id, cancel, step, side_only)
            except Exception:  # noqa: BLE001. Рабочий поток один: сбой записи не должен его убить
                event(self.logger, "worker_storage_error", run_id=run_id, document_id=identifier)
            finally:
                with self.lock:
                    if self.events.get(identifier) is cancel:
                        self.events.pop(identifier)
                self.queue.task_done()

    def _read_file(self, file: dict, identifier: str, trace: Trace, progress, cancelled) -> dict:
        """parse_file по подготовленной копии скана или фото (punkt_v2/scan_prep.py), иначе по файлу.
        Копию от 6 страниц читают части параллельно (scan_prep.parse_in_parts): иначе длинный
        скан не успевает за лимит парсера.

        Подготовка необязательна: её сбой или сбой чтения подготовленной копии ведёт к
        обычному пути (исходный файл как есть), причина пишется в трассу. Отмена не
        перехватывается. Временный TIFF удаляется, страницы для просмотра остаются.
        """
        source, pages = Path(file["_path"]), Path(file["_pages_path"])
        if source.suffix.lower() not in SCAN_SUFFIXES:  # DOCX, TXT: сканом быть не могут
            return parse_file(source, file["id"], identifier, pages, progress=progress, cancelled=cancelled)
        prepared_path = pages.parent / "prepared.tiff"
        try:
            with trace.span("jobs.prepare_scan", tessdata=Path(os.environ.get("TESSDATA_PREFIX", "")).name) as fields:
                prepared = prepare_scan(source, prepared_path, cancelled=cancelled, progress=progress)
                fields.update(prepared.info)
                if prepared.path is not None:
                    try:
                        result = parse_in_parts(prepared.path, prepared.info.get("page_count", 1), parse_file,
                                                file["id"], identifier, pages, progress=progress, cancelled=cancelled)
                    except ParseCancelled:
                        raise
                    except ParseError as exc:  # копия не прочиталась: читаем исходный файл
                        fields.update(scan_prep="fallback", scan_reason=exc.code)
                    else:
                        # Для пользователя это тот же PDF или снимок: тип исходного файла.
                        result["mime"] = _MIMES.get(source.suffix.lower(), result.get("mime"))
                        result["warnings"] = [*result.get("warnings", []), SCAN_NOTE]
                        return result
        finally:
            prepared_path.unlink(missing_ok=True)
        return parse_file(source, file["id"], identifier, pages, progress=progress, cancelled=cancelled)

    def _process(self, identifier: str, run_id: str, cancel: threading.Event, step: ModelStep | None,
                 side_only: bool = False) -> None:
        start = time.monotonic()

        def cancelled() -> bool:
            return cancel.is_set() or self.stopping.is_set() or self.store.get(identifier) is None

        def owned_update(change) -> None:
            """Запись только пока документ принадлежит этому запуску и не отменён."""
            with self.lock:
                if cancelled():
                    raise RunCancelled("run_cancelled")
                def apply(d):
                    if d.get("run_id") != run_id:
                        raise RunConflict("run_context_changed")
                    change(d)
                self.store.update(identifier, apply)

        def progress(stage, done=0, total=1) -> None:
            owned_update(lambda d: d.update(stage=str(stage), progress={"done": int(done), "total": max(1, int(total))}))

        status = "error"
        # Трасса прогона: корень и спаны чтение, анализ, запись (punkt_v2/traces.py).
        trace, trace_code = Trace(self.logger, "jobs.run", document_id=identifier, run_id=run_id), None
        try:
            self.store.run(run_id, identifier, "running", {})
            owned_update(lambda d: d.update(status="parsing", stage="Читаем документы", processing_started_at=now()))
            doc = self.store.get(identifier)
            with trace.span("jobs.read", file_count=len(doc["files"])):
                for file in doc["files"]:
                    # Уже прочитанные файлы не читаем заново: повторный анализ (смена
                    # стороны, кнопка «Повторить») идёт по сохранённым фрагментам.
                    if file.get("parsed"):
                        continue
                    result = self._read_file(file, identifier, trace, progress, cancelled)
                    try:
                        # Нарезка по пунктам поверх фрагментов парсера: номер у продолжений,
                        # подпунктов и сносок (punkt_v2/segment.py).
                        result = segment_parsed(result, Path(file["_path"]), identifier, file["id"])
                    except Exception:  # noqa: BLE001. Сбой нарезки не роняет разбор: остаются фрагменты парсера
                        event(self.logger, "segment_failed", run_id=run_id, document_id=identifier)
                    spans = result["spans"]
                    for span in spans:
                        span["file_name"] = file["name"]
                        span.setdefault("original_text", span["text"])
                        span.setdefault("revision", 1)
                    details = {k: result[k] for k in ("pages", "page_sizes", "warnings", "mime", "source_complete",
                                                      "source_limitations", "source_notes", "edits", "ocr_pages", "segment") if k in result}

                    def save_parsed(d, file_id=file["id"], spans=spans, details=details):
                        merged = [s for s in d["spans"] if s.get("file_id") != file_id] + spans
                        # Порядок фрагментов: по файлам комплекта, внутри файла по страницам.
                        d["spans"] = [s for f in d["files"] for s in
                                      sorted((s for s in merged if s.get("file_id") == f["id"]), key=lambda s: s.get("page", 1))]
                        target = next(f for f in d["files"] if f["id"] == file_id)
                        target.update(details, parsed=True)
                    owned_update(save_parsed)

            doc = self.store.get(identifier)
            if not doc["spans"]:
                raise ValueError("empty_text")
            if self.semantic is not None and not side_only:
                # Векторы фрагментов для поиска e5 (punkt_v2/retrieval.py): один раз при разборе,
                # при вопросе не пересчитываются. Сбой не роняет разбор: вопросы пойдут по legacy.
                owned_update(lambda d: d.update(stage="Готовим поиск по смыслу"))
                with trace.span("jobs.embed", span_count=len(doc["spans"])) as fields:
                    try:
                        fields.update(self.semantic.build_index(doc, cancelled))
                    except Exception as exc:  # noqa: BLE001
                        fields.update(retriever="legacy_fallback", fallback="embed_failed")
                        event(self.logger, "embed_failed", run_id=run_id, document_id=identifier,
                              error_code=type(exc).__name__)
                if cancelled():
                    raise RunCancelled("run_cancelled")
            guess, profile = None, doc["profile"]
            if not side_only and kind.unknown(doc):
                owned_update(lambda d: d.update(status="analyzing", stage="Определяем тип договора"))
                guess = self._ask_kind(step, doc, trace, cancelled)
                if cancelled():
                    raise RunCancelled("run_cancelled")
                profile = guess["profile"] if guess["by"] == "model" else profile
            party = kind.side_for(profile, doc["party"]) if guess and guess["by"] == "model" else doc["party"]
            owned_update(lambda d: d.update(status="analyzing", stage="Извлекаем условия"))
            with trace.span("jobs.analyze", span_count=len(doc["spans"])):
                result = analyse_document(confirmed_view(doc["spans"]), profile=profile, party=party, legal_pack=None,
                                          llm=None, progress=progress, cancelled=cancelled)
            if cancelled():
                raise RunCancelled("run_cancelled")
            analysis = result.setdefault("analysis", {})
            reading = source_reading_state(doc)
            saved = None
            if side_only:
                if not side_ready(doc):
                    raise ValueError("analysis_context_changed")
                with trace.span("jobs.side", fallback="saved_answers"):
                    saved = saved_result(doc, doc["party"])
                plans = {k: doc["analysis"][k] for k in STEP_KEYS if k in doc["analysis"]}
                plans["risks_model"] = {**plans["risks_model"], **side_summary(saved), "calls": 0, "input_tokens": 0, "output_tokens": 0}
            else:
                plans = self._model_plan(step, doc, result.get("profile", doc["profile"]), trace)
            analysis.update(plans)
            warning = model_warning(*((plans.get(k) or {}).get("state") for k in STEP_KEYS)) if plans or self.has_model or step \
                else NO_MODEL_WARNING
            analysis.update(model=None, provider=None, model_available=False, requested_mode="rules", run_id=run_id,
                            duration_ms=round((time.monotonic() - start) * 1000), party=party,
                            profile=result.get("profile", doc["profile"]), source_revision=doc["source_revision"],
                            source_reading_complete=reading["complete"],
                            warnings=list(dict.fromkeys([*analysis.get("warnings", []), *reading["warnings"],
                                                         warning])))
            if guess:
                guess["profile"] = result["profile"]
            if (guess or doc.get(kind.KEY) or {}).get("by") == "model":
                analysis["profile_by"] = "model"  # страница говорит об этом в окне «О разборе»
            # Без модели разбор всегда «с ограничениями»: смысл правилами не проверить.
            status = "partial"

            def finish(d):
                if any(d.get(key) != doc.get(key) for key in ("source_revision", "profile", "party")):
                    raise ValueError("analysis_context_changed")
                if guess:
                    if d["profile"] not in ("auto", result["profile"]):  # прежний разбор был для другого типа
                        context_changed(d)
                    d[kind.KEY], d["party"] = guess, party
                # Решения и заметки пользователя по тем же замечаниям сохраняются при повторном разборе.
                previous = {f["id"]: f for f in d.get("findings", [])}
                decisions = d.setdefault("_model_decisions", {})
                for old in decisions.values():
                    old.setdefault("source_ids", [])  # старый кэш без опоры не переносим
                stale = d["analysis"].get("stale")
                remaining = {f["id"] for f in result.get("findings", [])}
                removed = []
                for fid, f in previous.items():
                    if f.get("found_by") != "model":
                        if fid not in remaining and not stale:
                            removed.append(f)
                        continue
                    if not f.get("note") and f.get("status", "open") == "open":
                        decisions.pop(fid, None)
                        continue
                    old = decisions.get(fid, {})
                    # При цепочке А, А+Б, Б сверяем с пунктами, которые видел человек.
                    if not old.get("source_ids") or any(f.get(k) != old.get(k) for k in ("status", "note")):
                        decisions[fid] = {k: f[k] for k in ("title", "status", "note", "source_ids", "legal_refs") if k in f}
                        decisions[fid]["run_id"] = d["analysis"].get("run_id")
                    if stale:
                        decisions[fid]["archived"] = True
                _archive_removed(d, removed)
                for finding in result.get("findings", []):
                    old = previous.get(finding["id"], {})
                    finding.update(status=old.get("status", "open"), note=old.get("note", ""))
                if saved is None:
                    d.pop(ANSWERS_KEY, None)  # ответы прежнего разбора; новые запишет шаг рисков
                    d.pop(more_risks.KEY, None)  # и найденное кнопкой «Поискать ещё»: человек запустит заново
                else:
                    result["fields"] = d["fields"]  # условия от стороны не зависят
                    result["findings"] = to_document_findings(result["findings"], saved, d["_model_decisions"])
                if plans.get("risks_model", {}).get("state") != "pending":
                    archive_missing_decisions(d, result["findings"])
                for key in ("profile", "fields", "findings", "suggestions", "coverage", "analysis"):
                    d[key] = deepcopy(result[key])
                d.update(status=status, stage="Готово с ограничениями", progress={"done": 1, "total": 1},
                         error_code=None)
            with self.lock:
                if cancelled():
                    raise RunCancelled("run_cancelled")
                with trace.span("jobs.write"):
                    self.store.finish_run(identifier, run_id, finish, status=status,
                                          details={"duration_ms": analysis["duration_ms"],
                                                   "span_count": len(doc["spans"])})
            event(self.logger, "analysis_finished", run_id=run_id, document_id=identifier, status=status,
                  duration_ms=analysis["duration_ms"], span_count=len(doc["spans"]))
            if any(plan["state"] == "pending" for plan in plans.values()):
                # Документ уже готов с результатом правил; модель уточнит условия и риски в своём потоке.
                self.fields_queue.put((identifier, run_id, step))
        except RunConflict:
            # Документ уже принадлежит другому запуску: ничего не трогаем.
            status = "obsolete"
            self.store.interrupt_run(identifier, run_id, {"error_code": "run_context_changed"})
        except Exception as exc:  # noqa: BLE001. Любая ошибка разбора → понятное состояние документа
            if isinstance(exc, RunCancelled) or cancelled() or type(exc).__name__ == "ParseCancelled":
                status = "cancelled"
            else:
                code = getattr(exc, "code", None) or (str(exc) if isinstance(exc, ValueError) else "analysis_failed")
                code = code if code in ERROR_MESSAGES else "analysis_failed"
                message = ERROR_MESSAGES.get(code, "Не удалось обработать документ. Проверьте формат и повторите анализ.")

                def mark(d):
                    if d.get("run_id") == run_id:
                        d.update(status="error", stage=message, error_code=code)
                self.store.update(identifier, mark)
                self.store.run(run_id, identifier, "error", {"error_code": code})
                trace_code = code
                event(self.logger, "analysis_failed", run_id=run_id, document_id=identifier, error_code=code)
        finally:
            trace.end("ok" if status == "partial" else "error", error_code=trace_code or (
                "run_" + status if status != "partial" else None))
            if status == "cancelled":
                self._complete_cancellation(identifier, run_id)

    def _ask_kind(self, step: ModelStep | None, doc: dict, trace: Trace, cancelled: Callable[[], bool]) -> dict:
        """Спросить модель о типе договора. Нельзя или не вышло: {"by": "words"}, тип остаётся за кодом."""
        text = kind.contract_text(more_risks.readable(doc))
        refused = ("model_steps_disabled" if step is None else "ocr_needs_review" if not text
                   else "cloud_not_allowed" if not cloud_allows(step, doc) else step.stop_reason())
        if refused:
            with trace.span("jobs.kind", fallback=refused):
                return {"by": "words"}
        asker = more_risks.Asker(more_risks.MoreResult(), partial(trace.span, provider=step.model.provider, model=step.model.name,
                                                                  prompt_version=kind.PROMPT_VERSION), attempts=1)
        replies: queue.Queue = queue.Queue()
        # Начатый вызов не прервать. Он идёт в своём потоке, чтобы кнопка «Остановить» и срок действовали сразу.
        threading.Thread(target=lambda: replies.put(asker.ask(step.model, *kind.kind_request(text), "jobs.kind")[0]),
                         daemon=True, name="punkt-v2-kind").start()
        deadline = time.monotonic() + KIND_DEADLINE_SECONDS.get(step.model.provider, DEFAULT_KIND_DEADLINE)
        while time.monotonic() < deadline and not cancelled():
            with suppress(queue.Empty):
                reply = replies.get(timeout=0.1)
                if reply is None:
                    break
                return {"by": "model", "profile": kind.profile_of(reply)}
        return {"by": "words"}

    # --- Условия и риски моделью ------------------------------------------------------

    def _model_plan(self, step: ModelStep | None, doc: dict, profile: str, trace: Trace) -> dict:
        """Какие шаги модели будут у этого разбора: {fields_model: …, risks_model: …}.

        Пусто: модели нет или оба шага выключены, документ выглядит как раньше. Иначе
        pending (поставим в очередь) или skipped с причиной (облако не пустило, у профиля
        нет тем рисков) или interrupted (облако остановлено, пока договор читался).
        Причина любого отказа пишется в трассу разбора (спан jobs.model_gate).
        """
        if step is None:
            with trace.span("jobs.model_gate", fallback="model_steps_disabled" if self.has_model else "no_model"):
                return {}
        keys = [k for k, on in (("fields_model", step.fields), ("risks_model", step.risks)) if on]
        if doc["spans"] and all(map(ocr_unconfirmed, doc["spans"])):
            return {k: {"state": "skipped", "reason": "ocr_needs_review"} for k in keys}
        if not cloud_allows(step, doc):
            with trace.span("jobs.model_gate", provider=step.model.provider, fallback="cloud_not_allowed"):
                return {k: {"state": "skipped", "reason": "cloud_not_allowed"} for k in keys}
        versions = {"fields_model": FIELDS_PROMPT_VERSION, "risks_model": RISKS_PROMPT_VERSION}
        stopped = step.stop_reason()
        if stopped:
            with trace.span("jobs.model_gate", provider=step.model.provider, fallback=stopped):
                return {k: {"state": "interrupted", "provider": step.model.provider, "model": step.model.name,
                            **stop_note(stopped)} for k in keys}
        plans = {k: {"state": "pending", "provider": step.model.provider, "model": step.model.name,
                     "prompt_version": versions[k]} for k in keys}
        if "risks_model" in plans and profile not in RISK_PROFILES:
            plans["risks_model"] = {"state": "skipped", "reason": "profile_not_supported"}
            with trace.span("jobs.model_gate", fallback="risks_profile_not_supported"):
                pass
        return plans

    def _recover_model_steps(self) -> None:
        """Шаг, прерванный остановкой сервера, не продолжится сам: снимаем «уточняем»,
        иначе интерфейс ждал бы вечно. Результат правил остаётся; «Повторить анализ» запустит заново."""
        for doc in self.store.all():
            for key in STEP_KEYS:
                if ((doc.get("analysis") or {}).get(key) or {}).get("state") == "pending":
                    self.store.update(doc["id"], lambda d, key=key: finish_model_step(
                        d, key, {**d["analysis"][key], "state": "interrupted", "reason": "server_restarted"}))
            if more_risks.job_of(doc).get("state") == "pending":
                self.store.update(doc["id"], lambda d: d[more_risks.KEY]["job"].update(state="interrupted", message=MORE_RESTARTED))

    def _fields_loop(self) -> None:
        while not self.stopping.is_set():
            try:
                identifier, run_id, step = self.fields_queue.get(timeout=0.25)
            except queue.Empty:
                continue
            try:
                # Сначала условия (их ждут в сводке), затем риски.
                self._run_step(step, identifier, run_id, "fields_model", self._fields_work)
                self._run_step(step, identifier, run_id, "risks_model", self._risks_work)
            except Exception:  # noqa: BLE001. Поток один: сбой записи не должен его убить
                event(self.logger, "fields_storage_error", run_id=run_id, document_id=identifier)
                # После сбоя первого шага второй уже не запустится. Пробуем отдельную транзакцию.
                with suppress(Exception):
                    self._interrupt_steps(identifier, run_id, STEP_KEYS, "storage_error")
            finally:
                self.fields_queue.task_done()

    def _interrupt_steps(self, identifier: str, run_id: str, keys: tuple[str, ...], reason: str) -> None:
        def mark(d: dict) -> None:
            if d.get("run_id") != run_id:
                raise RunConflict("run_context_changed")
            for key in keys:
                step = (d.get("analysis") or {}).get(key) or {}
                if step.get("state") == "pending":
                    finish_model_step(d, key, {**step, "state": "interrupted", "reason": reason})

        with self.lock, suppress(RunConflict):
            self.store.update(identifier, mark)

    def _run_step(self, step: ModelStep, identifier: str, run_id: str, key: str, work) -> None:
        """Один шаг модели для документа, уже готового с правилами. Пишет только в свой запуск.

        work(step, doc, span, stop) возвращает (result, summary, change): result.stopped, итог
        для analysis[key] и функцию, меняющую документ (None: менять нечего).
        """
        doc = self.store.get(identifier)
        if doc is None:
            return

        def spans_signature(d: dict) -> tuple:
            # Подтверждение скана не меняет source_revision.
            return tuple((s.get("id"), s.get("revision"), s.get("quality"), s.get("_ocr_review")) for s in d.get("spans", []))

        initial_spans = spans_signature(doc)

        def same_run(d: dict | None) -> bool:
            return (d is not None and d.get("run_id") == run_id and d.get("status") in READY_STATUSES
                    and all(d.get(k) == doc.get(k) for k in ("source_revision", "profile", "party"))
                    and spans_signature(d) == initial_spans)

        if not same_run(doc) or ((doc.get("analysis") or {}).get(key) or {}).get("state") != "pending":
            return
        started, deadline = time.monotonic(), time.monotonic() + step.deadline_seconds

        def stop() -> str | None:
            if self.stopping.is_set():
                return "server_stopping"
            if not same_run(self.store.get(identifier)):
                return "document_changed"
            return step.stop_reason() or ("timeout" if time.monotonic() >= deadline else None)

        name = {"fields_model": "jobs.fields", "risks_model": "jobs.risks"}[key]
        version = doc["analysis"][key].get("prompt_version")
        trace = Trace(self.logger, name, document_id=identifier, run_id=run_id,
                      provider=step.model.provider, model=step.model.name, prompt_version=version)
        summary = {"state": "failed", "provider": step.model.provider, "model": step.model.name, "prompt_version": version}
        change = None
        try:
            stopped, done, change, trace_fields = work(step, doc, trace.span, stop)
        except Exception as exc:  # noqa: BLE001. Сбой шага (поиск, схема): остаётся результат правил
            summary["reason"] = getattr(exc, "code", None) or type(exc).__name__
            trace.end("error", error_code=summary["reason"])
            event(self.logger, key + "_failed", run_id=run_id, document_id=identifier, error_code=summary["reason"])
        else:
            if stopped in ("server_stopping", "document_changed"):
                trace.end("ok", fallback=stopped)  # результат уже никому не нужен: не пишем
                if stopped == "document_changed":
                    self._interrupt_steps(identifier, run_id, (key,), stopped)
                return
            summary.update(done)
            if stopped in STOP_REASONS:
                # Что модель успела проверить до остановки, остаётся; ничего не успела: шаг прерван.
                summary.update(stop_note(stopped), **({"state": "interrupted"} if summary["state"] == "failed" else {}))
            failed = summary["state"] == "failed"
            trace.end("error" if failed else "ok", fallback=stopped, error_code="model_error" if failed else None,
                      **trace_fields)
        summary["duration_ms"] = round((time.monotonic() - started) * 1000)

        def apply(d: dict) -> None:
            if not same_run(d):
                raise RunConflict("run_context_changed")
            if change is not None:
                change(d)
            finish_model_step(d, key, summary)
        with self.lock:
            if self.stopping.is_set():
                return
            try:
                self.store.update(identifier, apply)
            except RunConflict:
                self._interrupt_steps(identifier, run_id, (key,), "document_changed")

    def _fields_work(self, step: ModelStep, doc: dict, span, stop):
        """Условия моделью (fields.py): поля документа из правил и ответа модели."""
        result = extract_conditions(doc, step.model, retriever=step.retriever, registry=step.registry,
                                    rules_fields=doc["fields"], profile=doc["profile"], span=span, stop=stop)
        merged = to_document_fields(doc["fields"], result.fields, doc["spans"])
        confirmed = sum(f["mode"] == "llm" for f in result.fields)
        # Модель ни разу не ответила, а вызовы были с ошибкой (сеть, тайм-аут, схема): шаг не удался.
        answered = confirmed or any(f.get("model_status") for f in result.fields)
        stopped = stopped_by(result)
        failed = not answered and (stopped in STOP_REASONS
                                   or any((f["reason"] or "").startswith("model_error") for f in result.fields))
        done = {"state": "failed" if failed else "done", "reason": "model_error" if failed else result.stopped,
                "calls": result.calls, "llm_count": confirmed, "rules_count": len(result.fields) - confirmed,
                "input_tokens": result.input_tokens, "output_tokens": result.output_tokens}

        def change(d: dict) -> None:
            d["fields"] = merged
        trace = {"llm_count": confirmed, "rules_count": len(result.fields) - confirmed,
                 "input_tokens": result.input_tokens, "output_tokens": result.output_tokens}
        return stopped, done, change, trace

    def _risks_work(self, step: ModelStep, doc: dict, span, stop):
        """Риски моделью (risks.py): замечания правил + показанные риски модели."""
        rules = [f for f in doc["findings"] if f.get("found_by") != "model"]
        result = extract_risks(doc, step.model, retriever=step.retriever, registry=step.registry,
                               rules_findings=rules, profile=doc["profile"], party=doc["party"], span=span, stop=stop)
        answered = [t for t in result.topics if t["verdict"]]
        shown = len(result.shown)
        stopped = stopped_by(result)
        failed = not answered and (stopped in STOP_REASONS
                                   or any((t["reason"] or "").startswith("model_error") for t in result.topics))
        done = {"state": "failed" if failed else "done", "reason": "model_error" if failed else result.stopped,
                "calls": result.calls, "topics": len(result.topics),
                "unchecked": result.unchecked_topics,
                **side_summary(result),
                "input_tokens": result.input_tokens, "output_tokens": result.output_tokens}

        def change(d: dict) -> None:
            base = [f for f in d["findings"] if f.get("found_by") != "model"]
            d["findings"] = to_document_findings(base, result, d.get("_model_decisions", {}))
            if not result.stopped and not result.unchecked_topics:  # по части тем ответа нет: другой стороне нужен полный разбор
                d[ANSWERS_KEY] = answers_to_save(result, d)
        trace = {"llm_count": shown, "rules_count": len(rules), "input_tokens": result.input_tokens,
                 "output_tokens": result.output_tokens}
        return stopped, done, change, trace

    # --- «Поискать ещё» (more_risks.py) ------------------------------------------------

    def start_more(self, identifier: str, step: ModelStep) -> dict | None:
        """Начать поиск. Уже идёт: договор возвращается как есть. Прежний итог остаётся, пока нет нового."""
        with self.lock:
            if identifier in self.events:
                raise JobBusy("Дождитесь окончания разбора.")
            doc = self.store.get(identifier)
            if doc is None or more_risks.running(doc):
                return doc
            token, cancel = uuid.uuid4().hex, threading.Event()

            def begin(d: dict) -> None:
                d[more_risks.KEY] = {**more_risks.cache_of(d), "job": more_risks.new_job(d, token, step.model)}
            doc = self.store.update(identifier, begin)
            self.more_flags[identifier] = cancel
            self.more_queue.put((identifier, token, step, cancel))
            return doc

    def cancel_more(self, identifier: str) -> dict | None:
        """Остановить поиск. На странице он остановлен сразу; начатый вызов модели закончится, следующих не будет."""
        with self.lock:
            if flag := self.more_flags.get(identifier):
                flag.set()
            doc = self.store.get(identifier)
            if not more_risks.running(doc):
                return doc
            return self.store.update(identifier, lambda d: d[more_risks.KEY]["job"].update(state="cancelled"))

    def _more_loop(self) -> None:
        while not self.stopping.is_set():
            try:
                identifier, token, step, cancel = self.more_queue.get(timeout=0.25)
            except queue.Empty:
                continue
            try:
                self._run_more(identifier, token, step, cancel)
            except Exception:  # noqa: BLE001. Поток один: сбой записи не должен его убить
                event(self.logger, "more_storage_error", document_id=identifier)
            finally:
                with self.lock:
                    if self.more_flags.get(identifier) is cancel:
                        self.more_flags.pop(identifier)
                self.more_queue.task_done()

    def _run_more(self, identifier: str, token: str, step: ModelStep, cancel: threading.Event) -> None:
        """Один поиск. Пишет только в свой запуск: отменённый, прежнего разбора или удалённого договора не записывается."""
        doc = self.store.get(identifier)
        if not more_risks.running(doc, token):
            return
        job, started = more_risks.job_of(doc), time.monotonic()
        deadline = started + MORE_DEADLINE_SECONDS.get(step.model.provider, DEFAULT_MORE_DEADLINE)

        def write(result: dict | None = None, **changes) -> None:
            def apply(d: dict) -> None:
                if not more_risks.running(d, token):
                    raise RunConflict("run_context_changed")
                d[more_risks.KEY]["job"].update(changes)
                if result is not None:
                    d[more_risks.KEY]["result"] = result
            with self.lock:
                if not self.stopping.is_set():
                    self.store.update(identifier, apply)

        def stop() -> str | None:
            if self.stopping.is_set():
                return "server_stopping"
            if cancel.is_set() or not more_risks.running(self.store.get(identifier), token):
                return "cancelled"
            return step.stop_reason() or ("timeout" if time.monotonic() >= deadline else None)

        trace = Trace(self.logger, "jobs.more_risks", document_id=identifier, provider=step.model.provider, model=step.model.name,
                      prompt_version=job["prompt_version"])
        try:
            result = more_risks.search(doc, step.model, finder=step.finder, registry=step.registry, span=trace.span, stop=stop,
                                       progress=lambda stage, done, total: write(stage=stage, done=done, total=total))
            reason = result.stopped or next(iter(result.errors), None)
            counts = {"calls": result.calls, "input_tokens": result.input_tokens, "output_tokens": result.output_tokens}
            previous = more_risks.saved_result(doc)
            keep = previous and not previous["unread"] and not previous["unverified"] and (result.unread or result.unverified)
            if (result.nothing_read or keep) and result.stopped not in ("server_stopping", "cancelled"):
                stopped = result.stopped in STOP_REASONS
                trace.end("error", error_code=reason, **counts)
                write(state="interrupted" if stopped else "failed", message=STOP_REASONS[result.stopped] + ", поиск остановлен." if stopped
                      else MORE_TIMEOUT if result.stopped == "timeout" else MORE_FAILED)
                return
            trace.end("ok", fallback=result.stopped, candidate_count=result.found, llm_count=len(result.items), **counts)
            if result.stopped in ("server_stopping", "cancelled"):
                return
            message = (STOP_REASONS[result.stopped] + ", поиск остановлен." if result.stopped in STOP_REASONS
                       else MORE_TIMEOUT if result.stopped == "timeout" else "")
            write({**more_risks.to_save(result, job), **counts, "duration_ms": round((time.monotonic() - started) * 1000)},
                  state="done", message=message)
        except RunConflict:
            trace.end("ok", fallback="cancelled")  # остановили, разобрали заново или удалили: результат не нужен
        except Exception as exc:  # noqa: BLE001. Сбой поиска: договор и замечания остаются как были
            code = getattr(exc, "code", None) or type(exc).__name__
            trace.end("error", error_code=code)
            event(self.logger, "more_risks_failed", document_id=identifier, error_code=code)
            with suppress(RunConflict):
                write(state="failed", message=MORE_FAILED)

    def _complete_cancellation(self, identifier: str, run_id: str) -> None:
        with self.lock:
            doc = self.store.get(identifier)
            if doc is not None and doc.get("run_id") == run_id and doc.get("status") in ACTIVE_STATUSES:
                self.store.run(run_id, identifier, "cancelled", {})
                self.store.update(identifier, lambda d: d.update(status="cancelled", stage="Обработка отменена",
                                                                 error_code=None))
