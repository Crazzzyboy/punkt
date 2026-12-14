"""FastAPI-приложение v2 для интерфейса app/static.

Адреса и поля ответов совместимы со старым app/main.py (контракт:
docs/V2_DESIGN.md, раздел 3). Реализован путь «загрузить → дождаться разбора →
спросить → выгрузить DOCX». Экраны, которых в v2 пока нет (аудит ТК РФ, Sol,
правки, исправление текста OCR, настройки модели), отвечают
501 с понятным текстом: интерфейс показывает его и не ломается.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import secrets
import shutil
import time
import uuid
from contextlib import asynccontextmanager
from copy import deepcopy
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, model_validator
from starlette.concurrency import run_in_threadpool

from app.config import PACKAGE_DIR, PARTIES, PROFILES, RESOURCE_DIR, Config
from app.exporting import export_brief, export_report, public
from app.observability import event
from app.parsing import ocr_status
from app.review_history import archive_review
from app.source_coverage import ocr_text_reviewed
from app.storage import UploadOperationError, now
from app.text_safety import valid_text

from . import __version__
from .convert import CONVERTIBLE, PAGES_NOTE, ConversionError, check_signature, convert_to_docx
from .documents import (ACTIVE_STATUSES, doc_summary, document_tokens, etag_matches, new_document,
                        present_document, present_finding, review_tokens)
from .jobs import DEFAULT_FIELDS_DEADLINE, FIELDS_DEADLINE_SECONDS, JobBusy, ModelStep
from .model_boundary import OpenDataRegistry, StructuredModel
from .qa_graph import PROMPT_VERSION, build_qa_graph
from .retrieval import E5Encoder, E5Search, report_status
from .runtime import Runtime
from .settings import Settings, ensure_reading_font, ensure_tessdata_best
from .traces import TraceHandler

# Заголовки безопасности на всех ответах сервера.
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cache-Control": "no-store",
    "Content-Security-Policy": ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                                "img-src 'self' data: blob:; connect-src 'self'; font-src 'self'; object-src 'none'; "
                                "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"),
}

# Лимиты загрузки: значения по умолчанию из app/config.py:Config.
# Конструктор Config каталог не создаёт, путь-заглушка ничего не трогает на диске.
LIMITS = Config(data_dir=Path("unused"))
STATIC_DIR = PACKAGE_DIR / "static"
SIMPLE_DIR = Path(__file__).resolve().parent / "static"
SUFFIXES = {".pdf", ".docx", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".txt"} | CONVERTIBLE
CONVERSION_NOTE = "Текст получен конвертацией из {} через LibreOffice: нумерация и вёрстка могут отличаться от исходного файла."
OCR_CHECK_SECONDS = 60  # как часто /api/health заново спрашивает Tesseract (запуск процесса)
MODEL_CHECK_SECONDS = 60  # как часто /api/health заново проверяет модель (запрос к серверу модели)
MAX_MESSAGES = 200
NOT_IN_V2 = "В версии 2 этот раздел пока недоступен. Он вернётся в следующих этапах."


# --- Входные данные (как в app/main.py) ------------------------------------------

class Input(BaseModel):
    """Лишние поля запрещены, управляющие символы в тексте тоже."""

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def safe_text_values(self):
        def check(value):
            if isinstance(value, str) and not valid_text(value):
                raise ValueError("Текст содержит недопустимые управляющие символы.")
            for item in value.values() if isinstance(value, dict) else value if isinstance(value, list) else ():
                check(item)
        check(self.model_dump())
        return self


class Selection(Input):
    source_ids: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(min_length=1, max_length=8)
    text: str = Field(min_length=1, max_length=6000)


class ChatDraft(Input):
    question: str = Field(default="", max_length=2400)
    selection: Selection | None = None
    source_revision: int | None = Field(default=None, ge=1)
    client_request_id: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_-]{8,100}$")


EditToken = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class DocumentPatch(Input):
    title: str | None = Field(default=None, min_length=1, max_length=180)
    profile: str | None = None
    party: str | None = None
    notes: str | None = Field(default=None, max_length=12000)
    questions: list[Annotated[str, Field(max_length=2400)]] | None = Field(default=None, max_length=100)
    chat_draft: ChatDraft | None = None
    expected: dict[Literal["title", "profile", "party", "notes", "questions", "chat_draft"], EditToken] | None = None


class FindingPatch(Input):
    """Решение и заметка по замечанию (как app/main.py:FindingPatch). Попадают в «Мой итог»."""
    status: Literal["open", "discuss", "accepted", "resolved"] | None = None
    note: str | None = Field(default=None, max_length=6000)
    expected: dict[Literal["status", "note"], EditToken] | None = None


class SpanConfirmation(Input):
    """Подтверждение одного фрагмента скана (как app/main.py:SpanConfirmation)."""
    expected_revision: int = Field(ge=1, strict=True)
    source_revision: int = Field(ge=1, strict=True)


class OcrReview(Input):
    """«Я проверил распознанный текст»: весь документ или один файл комплекта."""
    source_revision: int = Field(ge=1, strict=True)
    file_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")


class Question(Input):
    question: str = Field(min_length=2, max_length=2400)
    file_ids: list[Annotated[str, Field(min_length=1, max_length=200)]] | None = Field(default=None, min_length=1,
                                                                                        max_length=64)
    selection: Selection | None = None
    source_revision: int | None = Field(default=None, ge=1)
    client_request_id: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_-]{8,100}$")
    # Поля старого интерфейса. Правовые нормы в v2 не подключены (include_legal не влияет).
    include_legal: bool = Field(default=True, strict=True)
    require_model: bool = Field(default=False, strict=True)
    expected_model: str | None = Field(default=None, min_length=1, max_length=500)
    expected_provider: str | None = Field(default=None, min_length=1, max_length=40)


def check_expected(expected: dict | None, actual: dict, fields: set[str]) -> None:
    """Сверка токенов правки (как app/main.py:check_expected). Без токенов: запись без условий."""
    if expected is None:
        return
    if set(expected) != fields:
        raise HTTPException(422, {"code": "invalid_edit_tokens", "message": "Передайте токен каждого изменяемого поля."})
    changed = sorted(key for key in fields if not secrets.compare_digest(expected[key], actual[key]))
    if changed:
        raise HTTPException(409, {"code": "edit_conflict", "fields": changed,
                                  "message": "Данные изменены в другом окне. Сравните версии перед сохранением."})


def create_app(settings: Settings, model: StructuredModel | None = None,
               encoder: E5Encoder | None = None) -> FastAPI:
    """Собрать приложение. model=None: режим без модели (ответы извлечением).

    Хранилище и очередь разбора открываются при старте (lifespan), поэтому
    TestClient без `with` видит только /api/health и статику.
    """

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        ensure_reading_font()
        best = ensure_tessdata_best()  # точные модели Tesseract для сканов, если установлены
        app.state.runtime = Runtime(settings.resolved_data_dir(), semantic=semantic, model_step=model_step,
                                    has_model=model is not None)
        event(app.state.runtime.logger, "ocr_models", model="tessdata_best" if best else "tessdata")
        if semantic is not None:
            # Модель e5 грузится в фоне (около 17 с): сервер отвечает сразу, до готовности поиск legacy.
            semantic.encoder.start(notify=lambda enc: report_status(enc, app.state.runtime.logger))
        try:
            yield
        finally:
            app.state.runtime.close()

    app = FastAPI(title="Пункт v2", version=__version__, docs_url=None, redoc_url=None, openapi_url=None,
                  lifespan=lifespan)
    app.state.settings = settings
    # Токен против подделки запросов с чужих сайтов: интерфейс берёт его из /api/health.
    app.state.csrf = secrets.token_urlsafe(32)
    # Поиск фрагментов (punkt_v2/retrieval.py): e5 по умолчанию, legacy по PUNKT_V2_RETRIEVER=legacy.
    # encoder подменяют тесты; по умолчанию модель из локального кэша Hugging Face.
    semantic = (E5Search(encoder or E5Encoder(), settings.resolved_data_dir() / "documents")
                if settings.retriever == "e5" else None)
    app.state.semantic = semantic
    # Граф собирается при старте: ошибка в графе видна сразу, а не на первом вопросе.
    # Облачной модели нужен реестр (open_data_gate): без него граф откажет облаку для любого
    # документа. По умолчанию реестр пропускает любой документ, строгий режим сверяет хэши.
    registry = (OpenDataRegistry.from_dirs(allowlist=settings.cloud_allowlist,
                                           any_document=not settings.cloud_open_data_only)
                if model is not None and model.provider == "dev_cloud" else None)
    app.state.qa_graph = build_qa_graph(model, registry=registry, retriever=semantic)
    app.state.model = model
    # Условия и риски моделью после разбора (jobs.ModelStep): тот же реестр и поиск, что у вопросов.
    model_step = (ModelStep(model, registry, semantic,
                            FIELDS_DEADLINE_SECONDS.get(model.provider, DEFAULT_FIELDS_DEADLINE),
                            fields=settings.fields_model, risks=settings.risks_model)
                  if model is not None and (settings.fields_model or settings.risks_model) else None)
    app.state.ocr = (0.0, None)  # (когда проверяли, ответ ocr_status)

    def ocr_now() -> dict:
        """Состояние локального Tesseract (app.parsing.ocr_status), не чаще раза в минуту."""
        checked, status = app.state.ocr
        if status is None or time.monotonic() - checked > OCR_CHECK_SECONDS:
            status = ocr_status()
            app.state.ocr = (time.monotonic(), status)
        return status

    app.state.model_health = (0.0, None)  # (когда проверяли, ответ model.check())

    def model_now() -> dict:
        """Проверка модели без генерации (models.ChatStructuredModel.check), не чаще раза в минуту.
        Ollama: установлена и не облачная; облако: ключ принят и модель есть в каталоге."""
        current = app.state.model
        if current is None or not hasattr(current, "check"):
            return {"available": False, "error": None, "check": "not_checked"}
        checked, status = app.state.model_health
        if status is None or time.monotonic() - checked > MODEL_CHECK_SECONDS:
            status = {**current.check()}
            status["check"] = "ok" if status.get("available") else "failed"
            app.state.model_health = (time.monotonic(), status)
        return status

    def rt() -> Runtime:
        return app.state.runtime

    def get_doc(identifier: str) -> dict:
        if not re.fullmatch(r"[a-f0-9]{32}", identifier):
            raise HTTPException(404, "Документ не найден.")
        doc = rt().store.get(identifier)
        if doc is None:
            raise HTTPException(404, "Документ не найден.")
        return doc

    def idle(identifier: str) -> None:
        if rt().jobs.busy(identifier):
            raise HTTPException(409, "Дождитесь завершения обработки или отмените её.")

    def submit(identifier: str) -> dict:
        """Поставить в очередь и вернуть документ в состоянии «в очереди» (см. Jobs.submit)."""
        try:
            return rt().jobs.submit(identifier)
        except JobBusy as exc:
            raise HTTPException(409, str(exc)) from exc

    # --- Защиты ------------------------------------------------------------------

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request, exc):
        # Значения полей и текст договора в ошибку не попадают, только имена полей.
        fields = sorted({str(e["loc"][-1]) for e in exc.errors() if e.get("loc")})
        return JSONResponse({"detail": "Проверьте поля запроса: " + ", ".join(fields), "code": "invalid_input"},
                            status_code=422)

    @app.middleware("http")
    async def security(request: Request, call_next):
        """Только локальный адрес, CSRF-токен и тот же сайт на изменяющих запросах, лимит размера."""
        if request.url.hostname not in {"127.0.0.1", "localhost", "::1"}:
            return JSONResponse({"detail": "Доступ по этому адресу не разрешён.", "code": "invalid_host"},
                                status_code=403)
        if request.method in {"POST", "PATCH", "PUT", "DELETE"}:
            if not secrets.compare_digest(request.headers.get("x-csrf-token", ""), app.state.csrf):
                return JSONResponse({"detail": "Сессия устарела. Обновите страницу.", "code": "csrf"}, status_code=403)
            origin = request.headers.get("origin")
            if origin and (urlsplit(origin).scheme not in {"http", "https"}
                           or urlsplit(origin).netloc != request.headers.get("host")):
                return JSONResponse({"detail": "Запрос с другого сайта запрещён.", "code": "origin"}, status_code=403)
            if request.headers.get("sec-fetch-site") == "cross-site":
                return JSONResponse({"detail": "Межсайтовый запрос запрещён.", "code": "origin"}, status_code=403)
        length = request.headers.get("content-length")
        if length and (not length.isdigit() or int(length) > LIMITS.max_request_bytes):
            return JSONResponse({"detail": "Превышен допустимый размер запроса.", "code": "request_too_large"},
                                status_code=413)
        if request.headers.get("transfer-encoding"):
            return JSONResponse({"detail": "Передача без известного размера не поддерживается.",
                                 "code": "length_required"}, status_code=411)
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        return response

    # --- Состояние, настройки, правовая база -------------------------------------

    @app.get("/api/health")
    def health():
        """Состояние сервиса. Поля совпадают с теми, что читает app/static/app.js."""
        current = app.state.model
        checked = model_now()
        return {
            "status": "ok",
            "version": __version__,
            "engine": "v2",
            # rules: интерфейс показывает «Базовый разбор» и не ждёт модель.
            "mode": "llm" if current else "rules",
            "provider": settings.provider,
            "model": current.name if current else settings.model,
            # Живая проверка модели без генерации; ответы всё равно идут через проверки графа.
            "model_available": bool(checked.get("available")),
            "model_error": checked.get("error"),
            "model_check": checked["check"],  # ok | failed | not_checked (нет модели или заглушка)
            "model_method": getattr(current, "method", None),
            "qa_graph": app.state.qa_graph.name,
            # Уточняет ли модель условия и риски после разбора (PUNKT_V2_FIELDS_MODEL, PUNKT_V2_RISKS_MODEL).
            "fields_model": bool(model_step and model_step.fields),
            "risks_model": bool(model_step and model_step.risks),
            # Поиск фрагментов: выбранный и состояние модели e5 (ready, loading, unavailable + что сделать).
            "retriever": {"requested": settings.retriever,
                          **(semantic.encoder.status() if semantic else {"state": "ready"})},
            "limits": {"max_file_mb": LIMITS.max_file_bytes // 1024 // 1024, "max_files": LIMITS.max_files,
                       "max_request_mb": LIMITS.max_request_bytes // 1024 // 1024,
                       "max_documents": LIMITS.max_documents},
            # Реальная проверка: tesseract в PATH и языки rus+eng (TESSDATA_PREFIX).
            "ocr": ocr_now(),
            "preview": False,
            "local_only": settings.provider == "ollama",
            # Сколько документов владелец разрешил облаку локальным списком (только число).
            "cloud_allowlisted": registry.allowlisted if registry else 0,
            # Облачная модель получает любой документ (по умолчанию) или только открытые и разрешённые.
            "cloud_any_document": bool(registry and registry.any_document),
            "csrf_token": app.state.csrf,
        }

    @app.get("/api/settings")
    def read_settings():
        """Только чтение: в v2 настройки задаются переменными PUNKT_V2_* при запуске."""
        return {"provider": settings.provider,
                "base_url": settings.ollama_url if settings.provider == "ollama" else settings.cloud,
                "model": settings.model, "timeout": 120,
                "mode": "llm" if app.state.model else "rules", "ocr_engine": "tesseract"}

    @app.get("/api/legal")
    def legal():
        """Правовые нормы в v2 не подключены: интерфейс показывает «не установлена»."""
        return {"id": "not-installed", "title": "Правовая база в v2 не подключена", "version": "0",
                "review_status": "unavailable", "coverage": [], "norms": []}

    # --- Документы ----------------------------------------------------------------

    def present(doc: dict) -> dict:
        """present_document плюс пометка о конвертации в предупреждениях файла (их показывает интерфейс)."""
        result = present_document(doc)
        for file in result.get("files", []):
            if file.get("converted_from"):
                notes = [CONVERSION_NOTE.format(file["converted_from"].upper())]
                if file["converted_from"] == "pages":
                    notes.append(PAGES_NOTE)  # нумерация Pages теряется чаще прочих: советуем PDF-экспорт
                file["warnings"] = [*notes, *[w for w in file.get("warnings", []) if w not in notes]]
        return result

    @app.get("/api/documents")
    def documents():
        return {"documents": [doc_summary(d) for d in rt().store.all()]}

    async def ingest(files: list[UploadFile], *, profile: str, party: str, parent_id: str | None = None,
                     synthetic: bool = False, operation_id: str | None = None) -> dict:
        """Сохранить файлы, создать документ и поставить разбор в очередь.

        operation_id делает загрузку повторяемой: повтор с тем же id и теми же
        файлами возвращает уже созданный документ (квитанция в базе,
        Store.commit_upload), с другими файлами получает 409. Каждый файл
        пишется в свой новый каталог, поэтому повтор не перезаписывает старые.
        """
        runtime = rt()
        claimed, committed, created_dirs = False, False, []
        try:
            if operation_id is not None:
                if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", operation_id, flags=re.ASCII):
                    raise HTTPException(422, {"code": "invalid_upload_operation",
                                              "message": "Некорректный идентификатор загрузки."})
                with runtime.request_lock:
                    if operation_id in runtime.uploads:
                        raise HTTPException(409, {"code": "upload_in_progress", "message": "Эта загрузка ещё выполняется."})
                    runtime.uploads.add(operation_id)
                    claimed = True
            if profile not in PROFILES or party not in PARTIES:
                raise HTTPException(422, "Проверьте тип договора и выбранную сторону.")
            if not files or len(files) > LIMITS.max_files:
                raise HTTPException(422, f"Выберите от 1 до {LIMITS.max_files} файлов.")
            receipt = runtime.store.upload_operation(operation_id) if operation_id is not None else None
            parent = get_doc(parent_id) if parent_id else None
            identifier = receipt["document_id"] if receipt else uuid.uuid4().hex
            new_files, total = [], 0
            for upload in files:
                name = (upload.filename or "документ").replace("\\", "/").split("/")[-1]
                name = "".join(c for c in name if ord(c) >= 32)[:180]
                suffix = Path(name).suffix.lower()
                if suffix not in SUFFIXES:
                    raise HTTPException(415, "Поддерживаются PDF, DOCX, ODT, RTF, DOC, Pages, PNG, JPEG, TIFF и TXT.")
                file_id = uuid.uuid4().hex
                directory = runtime.data_dir / "documents" / identifier / file_id
                destination = None
                if not receipt:  # при повторе файлы уже лежат на диске: только считаем хеш
                    directory.mkdir(parents=True)
                    created_dirs.append(directory)
                    destination = (directory / ("original" + suffix)).open("wb")
                hasher, size = hashlib.sha256(), 0
                try:
                    while chunk := await upload.read(1024 * 1024):
                        size += len(chunk)
                        total += len(chunk)
                        if size > LIMITS.max_file_bytes or total > LIMITS.max_request_bytes:
                            raise HTTPException(413, "Файл или комплект превышает допустимый размер.")
                        hasher.update(chunk)
                        if destination is not None:
                            destination.write(chunk)
                finally:
                    if destination is not None:
                        destination.close()
                if size == 0:
                    raise HTTPException(422, "Пустой файл нельзя обработать.")
                original = directory / ("original" + suffix)
                converted = None
                if suffix in CONVERTIBLE and not receipt:
                    # ODT, RTF, DOC, Pages: проверяем сигнатуру и делаем DOCX-копию, её и разбирает v2.
                    try:
                        check_signature(original, suffix)
                        await run_in_threadpool(convert_to_docx, original, suffix, directory / "converted.docx")
                    except ConversionError as exc:
                        raise HTTPException(exc.status, {"code": exc.code, "message": exc.message}) from exc
                    converted = directory / "converted.docx"
                new_files.append({"id": file_id, "name": name, "mime": upload.content_type or "application/octet-stream",
                                  "sha256": hasher.hexdigest(), "size_bytes": size, "pages": 0, "page_sizes": [],
                                  "warnings": [], "parsed": False,
                                  **({"converted_from": suffix[1:]} if suffix in CONVERTIBLE else {}),
                                  "_path": str(converted or original), "_original_path": str(original),
                                  "_pages_path": str(directory / "pages")})
            # Отпечаток намерения: тот же operation_id с другими файлами или настройками → 409.
            intent = {"version": 1, "mode": "version" if parent_id else "new", "target": parent_id, "profile": profile,
                      "party": party, "synthetic": synthetic,
                      "files": [{key: item[key] for key in ("name", "mime", "size_bytes", "sha256")} for item in new_files]}
            fingerprint = hashlib.sha256(json.dumps(intent, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

            def commit() -> dict:
                nonlocal committed
                with runtime.mutations:
                    doc = new_document(identifier, profile=profile, party=party, synthetic=synthetic, parent=parent)
                    doc.update(files=new_files, title=Path(new_files[0]["name"]).stem)
                    if not receipt and len(runtime.store.all()) >= LIMITS.max_documents:
                        raise HTTPException(409, "Достигнут лимит документов. Удалите ненужные комплекты.")
                    try:
                        result, creator = runtime.store.commit_upload(operation_id, fingerprint, doc)
                    except UploadOperationError as exc:
                        status = 410 if exc.code == "upload_result_deleted" else 409
                        raise HTTPException(status, {"code": exc.code, "message": "Загрузка уже завершена с другим содержимым."
                                                     if status == 409 else "Результат этой загрузки удалён."}) from exc
                    committed = creator
                    if creator:
                        try:
                            # Ответ берём из submit: отдельное чтение после него ловило бы
                            # уже «parsing» от рабочего потока (гонка, задача 1.12).
                            return present(runtime.jobs.submit(result["id"]))
                        except JobBusy:
                            # Файлы уже сохранены: документ остаётся с понятной ошибкой,
                            # разбор можно повторить кнопкой «Повторить анализ».
                            runtime.store.update(result["id"], lambda d: d.update(
                                stage="Очередь заполнена. Файлы сохранены; повторите анализ позже.",
                                error_code="queue_full"))
                    return present(get_doc(result["id"]))
            return await run_in_threadpool(commit)
        finally:
            # Удаляем только каталоги этого запроса и только если документ не записан.
            if not committed:
                for directory in created_dirs:
                    shutil.rmtree(directory, ignore_errors=True)
                if created_dirs:
                    try:
                        created_dirs[0].parent.rmdir()
                    except OSError:
                        pass
            if claimed:
                with runtime.request_lock:
                    runtime.uploads.discard(operation_id)
            for upload in files:
                await upload.close()

    @app.post("/api/documents", status_code=202)
    async def upload_documents(files: Annotated[list[UploadFile], File()], profile: Annotated[str, Form()] = "auto",
                               party: Annotated[str, Form()] = "neutral",
                               parent_id: Annotated[str | None, Form()] = None,
                               document_id: Annotated[str | None, Form()] = None,
                               operation_id: Annotated[str | None, Form()] = None):
        if document_id:
            raise HTTPException(501, {"code": "not_in_v2", "message": "Добавление файлов к комплекту в v2 пока недоступно. "
                                                                      "Загрузите комплект заново одним разом."})
        return await ingest(files, profile=profile, party=party, parent_id=parent_id, operation_id=operation_id)

    @app.post("/api/samples/{kind}", status_code=202)
    async def sample(kind: str):
        """Учебный пример из data/samples (синтетический договор)."""
        if kind not in {"employment", "services"}:
            raise HTTPException(404, "Учебный пример не найден.")
        path = next((RESOURCE_DIR / "samples" / (kind + suffix) for suffix in (".docx", ".pdf", ".txt")
                     if (RESOURCE_DIR / "samples" / (kind + suffix)).exists()), None)
        if path is None:
            raise HTTPException(503, "Учебные примеры не установлены.")
        title = "Учебный трудовой договор" if kind == "employment" else "Учебный договор услуг"
        upload = UploadFile(file=io.BytesIO(path.read_bytes()), filename=title + path.suffix)
        return await ingest([upload], profile=kind, party="employee" if kind == "employment" else "client",
                            synthetic=True)

    @app.get("/api/documents/{identifier}")
    def document(identifier: str, request: Request):
        """Документ целиком. Интерфейс опрашивает его с If-None-Match: без изменений → 304."""
        response = JSONResponse(present(get_doc(identifier)))
        etag = '"' + hashlib.sha256(response.body).hexdigest() + '"'
        if etag_matches(",".join(request.headers.getlist("if-none-match")), etag):
            return Response(status_code=304, headers={"ETag": etag})
        response.headers["ETag"] = etag
        return response

    @app.patch("/api/documents/{identifier}")
    def patch_document(identifier: str, body: DocumentPatch):
        """Правка полей документа с токенами. Перед каждым вопросом сюда приходит chat_draft."""
        runtime = rt()
        get_doc(identifier)
        values = body.model_dump(exclude_none=True)
        expected = values.pop("expected", None)
        edited = set(values)
        if "title" in values:
            values["title"] = values["title"].strip()
            if not values["title"]:
                raise HTTPException(422, "Название не может быть пустым.")
        if values.get("profile", "auto") not in PROFILES or values.get("party", "neutral") not in PARTIES:
            raise HTTPException(422, "Неизвестный тип договора или сторона.")
        if "chat_draft" in values:
            # Черновик вопроса хранится в служебном поле и наружу отдаётся через present_document.
            values["_chat_draft"] = values.pop("chat_draft")
        with runtime.mutations:
            current = get_doc(identifier)
            changed_context = any(key in values and values[key] != current[key] for key in ("profile", "party"))
            if changed_context:
                idle(identifier)

            def update(d):
                # Токены сверяются внутри транзакции: между чтением и записью никто не вклинится.
                check_expected(expected, document_tokens(d), edited)
                if changed_context:
                    archive_review(d, "Изменены сторона или тип договора", archive_messages=True)
                    d["analysis"]["stale"] = True
                    d["messages"] = []
                d.update(values)
            result = runtime.store.update(identifier, update)
            if result is None:
                raise HTTPException(404, "Документ не найден.")
            if changed_context:
                result = submit(identifier)  # новая сторона или тип → разбор заново по сохранённому тексту
        return present(result)

    @app.patch("/api/documents/{identifier}/findings/{finding_id}")
    def patch_finding(identifier: str, finding_id: str, body: FindingPatch):
        """Решение по замечанию («Спрошу контрагента», «Согласен», «Не важно») и заметка к нему.

        Токены как у PATCH документа: review_tokens зависят от стороны, типа и запуска разбора,
        поэтому после переразбора старый токен даёт 409, а не запись в чужое замечание.
        Пока идёт шаг рисков моделью, решения по замечаниям правил можно ставить: шаг берёт
        их из документа в момент записи (jobs._risks_work), решения по замечаниям модели
        переносятся через _model_decisions.
        """
        runtime = rt()
        values = body.model_dump(exclude_none=True)
        expected = values.pop("expected", None)
        if not values:
            raise HTTPException(422, "Укажите решение или заметку.")

        def update(d):
            target = next((f for f in d["findings"] if f["id"] == finding_id), None)
            if target is None:
                raise HTTPException(404, "Замечание не найдено. Обновите страницу.")
            check_expected(expected, review_tokens(target, d), set(values))
            target.update(values)
        with runtime.mutations:
            get_doc(identifier)
            idle(identifier)
            result = runtime.store.update(identifier, update)
        if result is None:
            raise HTTPException(404, "Документ не найден.")
        event(runtime.logger, "finding_decided", document_id=identifier, status=values.get("status"))  # заметку не пишем
        return present_finding(next(f for f in result["findings"] if f["id"] == finding_id), result)

    # --- Подтверждение распознанного текста (скан) ---------------------------------
    # Человек сверил текст с картинкой страницы. Отметка _ocr_review привязана к ревизии
    # и хэшу текста фрагмента (app/source_coverage.py:ocr_text_reviewed): новый разбор файла
    # или другой текст её снимает. После неё граф зовёт модель и по этим фрагментам.

    def mark_reviewed(span: dict) -> bool:
        if ocr_text_reviewed(span):
            return False
        span["_ocr_review"] = {"revision": span["revision"],
                               "text_sha256": hashlib.sha256(span["text"].encode()).hexdigest(), "at": now()}
        return True

    def stale_sources() -> HTTPException:
        return HTTPException(409, {"code": "edit_conflict", "fields": ["text"],
                                   "message": "Источник изменился. Откройте договор заново и проверьте текст."})

    @app.post("/api/documents/{identifier}/spans/{span_id}/confirm")
    def confirm_span(identifier: str, span_id: str, body: SpanConfirmation):
        """Один фрагмент: кнопка «Текст верен» в окне сверки с оригиналом."""
        runtime = rt()

        def update(d):
            span = next((s for s in d["spans"] if s["id"] == span_id), None)
            if span is None:
                raise HTTPException(404, "Источник не найден.")
            if body.source_revision != d["source_revision"] or body.expected_revision != span["revision"]:
                raise stale_sources()
            mark_reviewed(span)
        with runtime.mutations:
            get_doc(identifier)
            idle(identifier)
            result = runtime.store.update(identifier, update)
        if result is None:
            raise HTTPException(404, "Документ не найден.")
        event(runtime.logger, "ocr_reviewed", document_id=identifier, span_count=1)
        return present(result)

    @app.post("/api/documents/{identifier}/ocr-review")
    def review_ocr(identifier: str, body: OcrReview):
        """Все фрагменты с пометкой «проверьте текст» в документе или одном его файле."""
        runtime = rt()
        marked = 0

        def update(d):
            nonlocal marked
            if body.source_revision != d["source_revision"]:
                raise stale_sources()
            if body.file_id is not None and not any(f["id"] == body.file_id for f in d["files"]):
                raise HTTPException(404, "Файл не найден.")
            for span in d["spans"]:
                if span.get("quality") == "needs_review" and body.file_id in (None, span.get("file_id")):
                    marked += mark_reviewed(span)
        with runtime.mutations:
            doc = get_doc(identifier)
            idle(identifier)
            if not doc["spans"]:
                raise HTTPException(409, "Сначала загрузите и обработайте документ.")
            result = runtime.store.update(identifier, update)
        if result is None:
            raise HTTPException(404, "Документ не найден.")
        event(runtime.logger, "ocr_reviewed", document_id=identifier, span_count=marked)
        return present(result)

    @app.delete("/api/documents/{identifier}")
    def delete_document(identifier: str):
        runtime = rt()
        with runtime.mutations:
            get_doc(identifier)
            idle(identifier)
            runtime.store.delete(identifier)
            shutil.rmtree(runtime.data_dir / "documents" / identifier, ignore_errors=True)
        event(runtime.logger, "document_deleted", document_id=identifier)
        return {"deleted": True}

    @app.post("/api/documents/{identifier}/analyse", status_code=202)
    def analyse(identifier: str):
        """Повторить разбор («Повторить анализ» в интерфейсе)."""
        with rt().mutations:
            get_doc(identifier)
            return present(submit(identifier))

    @app.post("/api/documents/{identifier}/cancel")
    def cancel(identifier: str):
        with rt().mutations:
            get_doc(identifier)
            return present(rt().jobs.cancel(identifier))

    # --- Вопрос ------------------------------------------------------------------

    @app.post("/api/documents/{identifier}/ask")
    def ask(identifier: str, body: Question):
        """Вопрос по договору через граф punkt_v2/qa_graph.py.

        Без модели граф уходит в извлечение: ответ = найденные пункты дословно,
        цитата, номер пункта и страница взяты из хранилища. Ответ сохраняется
        в messages документа. Повтор с тем же client_request_id возвращает
        сохранённый ответ; тот же id с другим вопросом → 409.
        """
        runtime = rt()
        question = body.question.strip()
        if len(question) < 2:
            raise HTTPException(422, "Введите вопрос длиной не менее двух символов.")
        if body.selection is not None:
            raise HTTPException(501, {"code": "not_in_v2", "message": "Вопрос по выделенной фразе в v2 пока недоступен. "
                                                                      "Снимите выделение и задайте вопрос по всему договору."})
        if body.require_model and app.state.model is None:
            raise HTTPException(503, {"code": "model_required", "message": "Модель в v2 пока не подключена."})
        fingerprint = hashlib.sha256(json.dumps([question, body.file_ids, body.source_revision],
                                                ensure_ascii=False).encode()).hexdigest()

        def existing(doc: dict) -> dict | None:
            if body.client_request_id is None:
                return None
            for message in doc.get("messages", []):
                if message.get("client_request_id") == body.client_request_id:
                    if message.get("_request_fingerprint") != fingerprint:
                        raise HTTPException(409, {"code": "question_request_conflict",
                                                  "message": "Идентификатор вопроса уже использован с другим текстом."})
                    return message
            return None

        key = (identifier, body.client_request_id or "")
        reserved = False
        try:
            doc = get_doc(identifier)
            prior = existing(doc)
            if prior:
                return public(prior)
            if body.client_request_id:
                with runtime.request_lock:
                    if key in runtime.questions:
                        raise HTTPException(409, {"code": "question_request_in_flight", "retryable": True,
                                                  "message": "Ответ на этот вопрос ещё готовится."})
                    runtime.questions.add(key)
                    reserved = True
            idle(identifier)
            if doc.get("status") in ACTIVE_STATUSES or not doc["spans"]:
                raise HTTPException(409, "Сначала загрузите и обработайте документ.")
            if len(doc.get("messages", [])) >= MAX_MESSAGES:
                raise HTTPException(409, "Достигнут лимит вопросов этого документа.")
            # Трасса вопроса (punkt_v2/traces.py): спан на каждый узел графа. Сбой журнала ответ не роняет.
            handler = None
            try:
                model = app.state.model
                handler = TraceHandler(runtime.logger, document_id=identifier, prompt_version=PROMPT_VERSION,
                                       provider=model and model.provider, model=model and model.name)
            except Exception:  # noqa: BLE001
                pass
            state = app.state.qa_graph.invoke(
                {"question": question, "document": doc, "file_ids": body.file_ids,
                 "source_revision": body.source_revision},
                config={"callbacks": [handler]} if handler else None)
            if state.get("error"):
                # Устаревший выбор источников (409), чужой файл (422), цитата вне области (502).
                raise HTTPException(state["error"]["status"], state["error"]["message"])
            answer = deepcopy(state["answer"])
            answer.update(question=question, source_revision=doc["source_revision"],
                          analysis_run_id=doc.get("analysis", {}).get("run_id"))
            if handler:
                answer["trace_id"] = handler.trace_id  # просмотр: python -m punkt_v2.traces <trace_id>
            if body.client_request_id:
                answer.update(client_request_id=body.client_request_id, _request_fingerprint=fingerprint)
            committed = answer

            def append(d):
                nonlocal committed
                prior = existing(d)
                if prior:
                    committed = prior
                    return
                # Текст изменился, пока шёл ответ: цитаты могут не совпасть, ответ не сохраняем.
                if d["source_revision"] != doc["source_revision"]:
                    raise HTTPException(409, "Текст документа изменился во время ответа. Повторите вопрос.")
                if len(d.get("messages", [])) >= MAX_MESSAGES:
                    raise HTTPException(409, "Достигнут лимит вопросов этого документа.")
                d["messages"].append(answer)
            with runtime.mutations:
                if runtime.store.update(identifier, append) is None:
                    raise HTTPException(404, "Документ удалён во время ответа.")
            event(runtime.logger, "question_answered", document_id=identifier, method=answer.get("mode"),
                  source_count=len(answer.get("citations", [])))
            return public(committed)
        finally:
            if reserved:
                with runtime.request_lock:
                    runtime.questions.discard(key)

    # --- Файлы и выгрузка --------------------------------------------------------

    def get_file(identifier: str, file_id: str) -> dict:
        file = next((f for f in get_doc(identifier)["files"] if f["id"] == file_id), None)
        if file is None:
            raise HTTPException(404, "Файл не найден.")
        return file

    @app.get("/api/documents/{identifier}/files/{file_id}/pages/{page}.png")
    def page_image(identifier: str, file_id: str, page: int):
        """Картинка страницы: на ней интерфейс подсвечивает цитату."""
        file = get_file(identifier, file_id)
        if page < 1 or page > file.get("pages", 0):
            raise HTTPException(404, "Страница не найдена.")
        path = Path(file["_pages_path"]) / f"page-{page}.png"
        if not path.is_file():
            raise HTTPException(404, "Изображение страницы ещё не готово.")
        return FileResponse(path, media_type="image/png")

    @app.get("/api/documents/{identifier}/files/{file_id}/original")
    def original(identifier: str, file_id: str):
        file = get_file(identifier, file_id)
        return FileResponse(file.get("_original_path") or file["_path"], filename=file["name"],
                            media_type="application/octet-stream")

    @app.get("/api/documents/{identifier}/export")
    def export(identifier: str, format: Literal["docx", "json", "html", "txt"] = "docx",
               view: Literal["full", "brief"] = "full"):
        """«Мой итог» (view=brief) и полный отчёт: генераторы app/exporting.py.

        «Мой итог» по замыслу без чата: условия, замечания, решения, заметки со
        ссылками «файл, п. N, стр. M». Ответы на вопросы с цитатами входят в полный отчёт.
        """
        doc = get_doc(identifier)
        idle(identifier)
        if format == "txt" and view != "brief":
            raise HTTPException(422, "Текстовый формат доступен для личного итога.")
        data, mime = export_brief(doc, format) if view == "brief" else export_report(doc, format)
        name = "personal-summary" if view == "brief" else "report"
        return Response(data, media_type=mime, headers={
            "Content-Disposition": f'attachment; filename="punkt-{name}-v{doc["version"]}.{format}"'})

    # --- Всё остальное под /api: экраны, которых в v2 пока нет ----------------------

    @app.api_route("/api/{rest:path}", methods=["GET", "POST", "PATCH", "PUT", "DELETE"], include_in_schema=False)
    def not_in_v2(rest: str):
        return JSONResponse({"detail": {"code": "not_in_v2", "message": NOT_IN_V2}}, status_code=501)

    # --- Интерфейс ---------------------------------------------------------------

    # Главная: простой интерфейс punkt_v2/static. Из /static (app/static) берётся значок favicon.svg.
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    app.mount("/ui", StaticFiles(directory=SIMPLE_DIR), name="ui")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(SIMPLE_DIR / "index.html", media_type="text/html")

    # ОТКЛЮЧЕНО 14.12.2026: подробный интерфейс app/static («Расширенный режим») сбивал пользователей.
    # Ссылки на него в простом интерфейсе нет, старый адрес ведёт на главную. Код app/static и его тесты
    # оставлены (README, «Оставлено на всякий случай»). Вернуть: отдавать здесь
    # FileResponse(STATIC_DIR / "index.html") и вернуть ссылку в подвал punkt_v2/static/index.html.
    @app.get("/classic", include_in_schema=False)
    def classic():
        return RedirectResponse("/", status_code=307)

    return app
