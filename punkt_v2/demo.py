"""Учебное демо на сервере (docs/DEPLOY.md): вход через прокси, учебные договоры и очистка.

Один пароль и один список договоров на всех, кто его знает. Что здесь:

- refuse(): запрос пришёл через прокси с паролем и по адресу демо, иначе отказ;
- DemoSamples: учебные договоры загружены и разобраны заранее. Разбор считается один раз и хранится
  в папке данных, поэтому перезапуск не тратит деньги на модель снова. Каждую ночь и при каждом
  запуске список возвращается к исходному: загруженное посетителями стирается, а вопросы, заметки и
  решения в учебных договорах пропадают.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import shutil
import sqlite3
import threading
from collections.abc import Awaitable, Callable
from contextlib import closing
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

from fastapi import Request

from app.observability import event
from app.storage import DATABASE_NAME

from .documents import ACTIVE_STATUSES
from .fields import CHECK_VERSION as FIELDS_CHECK_VERSION
from .fields import PROMPT_VERSION as FIELDS_PROMPT_VERSION
from .jobs import JobBusy, ModelStep
from .more_risks import KEY as MORE_KEY
from .risks import CHECK_VERSION as RISKS_CHECK_VERSION
from .risks import PROMPT_VERSION as RISKS_PROMPT_VERSION
from .segment import SEGMENT_VERSION
from .settings import Demo

if TYPE_CHECKING:
    from .runtime import Runtime

PROXY_HEADER = "x-punkt-demo-key"  # его ставит только прокси (deploy/Caddyfile), после проверки пароля
SAVED_NAME = "demo_samples.json"
MOSCOW = timezone(timedelta(hours=3))
CLEAN_HOUR = 4  # по Москве
SAMPLE_REFUSAL = "Это учебный договор, в демо его не удаляют. Ночью он вернётся к исходному виду."

# Не app.config.RESOURCE_DIR: без data/legal (в образе её нет) он указывает на другую папку.
SAMPLES_DIR = Path(__file__).resolve().parents[1] / "data" / "samples"


class Sample(NamedTuple):
    file: str
    title: str
    profile: str
    party: str


# Синтетические договоры. Наборы test новых типов (*_risky_b) сюда не входят.
SAMPLES = (
    Sample("employment_risky_a.txt", "Учебный трудовой договор", "employment", "employee"),
    Sample("lease_risky_a.txt", "Учебный договор аренды", "lease", "tenant"),
    Sample("supply_risky_a.txt", "Учебный договор поставки", "supply", "buyer"),
    Sample("works_risky_a.txt", "Учебный договор подряда", "works", "client"),
    Sample("services.docx", "Учебный договор услуг", "services", "client"),
)

Add = Callable[[Sample, bytes], Awaitable[dict]]  # загрузить файл и поставить разбор в очередь


DEMO_ID = 0x50444D4F  # Метка в заголовке SQLite, не зависит от кэша разбора.


def check_data_dir(folder: Path, demo: bool) -> None:
    """Под замком каталога, до восстановления документов и очистки."""
    path = folder / DATABASE_NAME
    documents = folder / "documents"
    if not path.exists():
        if not demo:
            return
        if documents.exists() and any(documents.iterdir()):
            raise RuntimeError("В папке уже есть документы. Задайте отдельный PUNKT_V2_DATA_DIR для демо.")
    else:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            tag = db.execute("PRAGMA application_id").fetchone()[0]
            is_demo = tag == DEMO_ID
            if not tag and db.execute("PRAGMA user_version").fetchone()[0] == 1:
                # Только демо загружало весь набор с признаком synthetic.
                names = {file["name"] for row in db.execute("SELECT payload FROM documents")
                         if (doc := json.loads(row[0])).get("synthetic") is True for file in doc["files"]}
                is_demo = bool(SAMPLES) and all(s.title + Path(s.file).suffix in names for s in SAMPLES)
            if demo and not is_demo:
                raise RuntimeError("Это не база демо. Задайте отдельный PUNKT_V2_DATA_DIR для демо.")
            if not demo and is_demo:
                raise RuntimeError("Это база демо. Задайте другой PUNKT_V2_DATA_DIR для личных договоров.")
            if not demo or tag:
                return
    with closing(sqlite3.connect(path)) as db:
        db.execute(f"PRAGMA application_id = {DEMO_ID}")


def refuse(demo: Demo, request: Request) -> tuple[str, str] | None:
    """Почему запрос не принят: (код, текст) или None. Проверка до всего остального."""
    if not secrets.compare_digest(request.headers.get(PROXY_HEADER, "").encode(), demo.password_hash.encode()):
        return "demo_password", "Вход только по паролю, через адрес демо."
    if request.headers.get("host", "").lower() != demo.host:
        return "invalid_host", "Доступ по этому адресу не разрешён."
    if request.method not in {"GET", "HEAD"} and request.headers.get("origin", demo.origin) != demo.origin:
        return "origin", "Запрос с другого сайта запрещён."
    return None


def next_clean(now: datetime) -> datetime:
    """Ближайшие 04:00 по Москве после now."""
    today = now.astimezone(MOSCOW).replace(hour=CLEAN_HOUR, minute=0, second=0, microsecond=0)
    return today if today > now else today + timedelta(days=1)


def _analysed(doc: dict | None) -> bool:
    """Разбор закончен вместе с шагами модели."""
    steps = (doc or {}).get("analysis") or {}
    return bool(doc) and doc["status"] not in ACTIVE_STATUSES and not any(
        (steps.get(key) or {}).get("state") == "pending" for key in ("fields_model", "risks_model"))


def _complete(doc: dict, model: str | None) -> bool:
    """Разобран без сбоев той моделью, что задана: такой результат можно хранить и не считать снова."""
    steps = doc.get("analysis") or {}
    return doc["status"] in {"ready", "partial"} and (model is None or all(
        (steps.get(key) or {}).get("state") == "done" and steps[key].get("model") == model
        and not steps[key].get("message") for key in ("fields_model", "risks_model")))


def _changed(doc: dict, sample: Sample) -> bool:
    """Разбор не тот, что нужен: посетитель сменил сторону или тип либо остановил его."""
    return ((doc["party"], doc["profile"]) != (sample.party, sample.profile) or doc["status"] == "cancelled"
            or bool(doc["analysis"].get("stale")))


def _original(doc: dict, sample: Sample) -> dict:
    """Учебный договор без следов посетителя: остаются файл, текст и результат разбора."""
    doc = {key: deepcopy(value) for key, value in doc.items()
           if key not in ("_chat_draft", "_model_decisions", "review_history", MORE_KEY)}
    doc.update(title=sample.title, profile=sample.profile, party=sample.party, notes="", questions=[], messages=[])
    for finding in doc["findings"]:
        finding.update(status="open", note="")
    for span in doc["spans"]:
        span.pop("_ocr_review", None)
    return doc


class DemoSamples:
    def __init__(self, runtime: Runtime, model: str | None, step: ModelStep | None, folder: Path = SAMPLES_DIR):
        self.runtime, self.model, self.step, self.folder = runtime, model, step, folder
        self.path = runtime.data_dir / SAVED_NAME
        self.ids: set[str] = set()  # учебные договоры: удалить их нельзя
        self.added: dict[str, Sample] = {}  # какой договор из какого образца, пока идёт первый разбор
        self.docs: list[dict] = []  # они же сразу после разбора; пусто, пока он идёт
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._watch, daemon=True, name="punkt-v2-demo")

    def _stamp(self) -> str:
        """Сменились файлы, промпты, проверка условий и рисков или нарезка: сохранённый разбор устарел."""
        parts = [[*sample, hashlib.sha256((self.folder / sample.file).read_bytes()).hexdigest()] for sample in SAMPLES]
        return hashlib.sha256(json.dumps([parts, FIELDS_PROMPT_VERSION, FIELDS_CHECK_VERSION, RISKS_PROMPT_VERSION, RISKS_CHECK_VERSION,
                                          SEGMENT_VERSION]).encode()).hexdigest()

    def _load(self) -> list[dict]:
        """Сохранённый разбор или пусто. Модель выключили: разбор прежней моделью остаётся."""
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            docs = saved["docs"]
            fits = (saved["stamp"] == self._stamp() and all(_complete(doc, self.model) for doc in docs)
                    and all(Path(file["_path"]).is_file() for doc in docs for file in doc["files"]))
        except (OSError, ValueError, KeyError, TypeError):
            return []
        return docs if fits else []

    async def start(self, add: Add) -> None:
        self.docs = self._load()
        self.ids = {doc["id"] for doc in self.docs}
        self.clean()
        if not self.docs:
            for sample in SAMPLES:
                identifier = (await add(sample, (self.folder / sample.file).read_bytes()))["id"]
                self.added[identifier] = sample
                self.ids.add(identifier)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=5)

    def clean(self) -> None:
        """Стереть загруженное посетителями и вернуть учебные договоры к исходному виду."""
        runtime = self.runtime
        with runtime.mutations:
            known = [doc["id"] for doc in runtime.store.all()]
            for identifier in known:
                if identifier not in self.ids:
                    runtime.store.delete(identifier)  # идущий разбор заметит это и остановится
            for doc in self.docs:
                runtime.store.put(deepcopy(doc))
            for folder in (runtime.data_dir / "documents").iterdir():
                if folder.name not in self.ids:
                    shutil.rmtree(folder, ignore_errors=True)
            with runtime.store.connect() as db:
                db.execute("DELETE FROM upload_operations")
            with runtime.store.connect() as db:
                # Удалённое стирает secure_delete (app/storage.py). VACUUM пишет базу заново: файл не растёт,
                # и в нём не остаётся того, что удалили до появления secure_delete.
                db.execute("VACUUM")
                db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        event(runtime.logger, "demo_cleaned", file_count=len(set(known) - self.ids))

    def _capture(self) -> bool:
        """Вернуть учебным договорам исходный вид и запомнить их, когда все разобраны. False: разбор ещё идёт.

        Пока он шёл, посетитель мог переименовать договор, спросить, принять решение, сменить сторону."""
        runtime = self.runtime
        with runtime.mutations:
            docs = [runtime.store.get(identifier) for identifier in self.ids]
            if not all(_analysed(doc) for doc in docs) or any(runtime.jobs.busy(doc["id"]) for doc in docs):
                return False
            again = [doc["id"] for doc in docs if _changed(doc, self.added[doc["id"]])]
            docs = [_original(doc, self.added[doc["id"]]) for doc in docs]
            for doc in docs:
                # cancelled: если очередь полна, в следующий раз этот договор снова попадёт в again.
                runtime.store.put({**doc, "status": "cancelled"} if doc["id"] in again else doc)
            for identifier in again:
                try:
                    runtime.jobs.submit(identifier, self.step)
                except JobBusy:
                    pass
            if again:
                return False
        self.docs = docs
        # Модель ответила не на всё: договоры показываем, а на диск не пишем, следующий запуск разберёт заново.
        if all(_complete(doc, self.model) for doc in docs):
            draft = self.path.with_suffix(".tmp")
            draft.write_text(json.dumps({"stamp": self._stamp(), "docs": docs}, ensure_ascii=False), encoding="utf-8")
            draft.replace(self.path)
        return True

    def _watch(self) -> None:
        clean_at = next_clean(datetime.now(timezone.utc))
        while not self._stop.wait(2):
            try:
                if not self.docs and not self._capture():
                    continue
                if datetime.now(timezone.utc) >= clean_at:
                    clean_at = next_clean(datetime.now(timezone.utc))
                    self.clean()
            except Exception as exc:  # noqa: BLE001. Поток один: сбой записи не должен его убить
                event(self.runtime.logger, "demo_clean_failed", error_code=type(exc).__name__)
