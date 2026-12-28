"""Состояние запущенного сервера v2: замок каталога, база, журнал, очередь разбора.

Создаётся при старте приложения (lifespan в api.py) и закрывается при остановке.
Каталог данных: settings.default_data_dir.
"""
from __future__ import annotations

import shutil
import sqlite3
import threading
from contextlib import suppress
from pathlib import Path

from app.observability import make_logger
from app.storage import DATABASE_NAME, Store

from .demo import check_data_dir
from .jobs import Jobs
from .locking import DataDirectoryLock
from .retrieval import E5Search


def damaged_database(data_dir: Path) -> str | None:
    """Что сказать человеку, если файл базы повреждён; None: базы ещё нет или она читается.

    Файл открывается только на чтение и остаётся как есть: в нём договоры и заметки."""
    path = data_dir / DATABASE_NAME
    if not path.is_file():
        return None
    try:
        db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)
        try:
            sound = db.execute("PRAGMA quick_check(1)").fetchone()[0] == "ok"
        finally:
            db.close()
    except sqlite3.OperationalError:  # занята или не открылась на чтение: это не повреждение
        return None
    except sqlite3.DatabaseError:
        sound = False
    return None if sound else (
        f"База договоров повреждена, Пункт не запущен: {path}\n"
        "Пункт этот файл не менял. Если есть резервная копия, верните её на это место. Чтобы начать с пустого списка, "
        "переименуйте файл и запустите Пункт снова: загруженные договоры останутся в папке documents рядом.")


DELETED_PREFIX = ".deleted-"  # каталог удалённого договора, пока его файлы стирают (api.py: delete_document)


class Runtime:
    def __init__(self, data_dir: Path, *, queue_size: int = 24, semantic: E5Search | None = None,
                 has_model: bool = False, demo: bool = False):
        self.data_dir = data_dir
        # Замок первым: второй сервер на тот же каталог не должен тронуть базу.
        self.directory_lock = DataDirectoryLock(data_dir)
        self.logger = None
        try:
            check_data_dir(data_dir, demo)
            for name in ("documents", "logs", "tmp"):
                (data_dir / name).mkdir(exist_ok=True)
            # Хранилище app/storage.py (SQLite, документ целиком в JSON, короткие
            # транзакции BEGIN IMMEDIATE). На Windows работает без изменений.
            self.store = Store(data_dir)
            for folder in list((data_dir / "documents").glob(DELETED_PREFIX + "*")):
                identifier = folder.name.removeprefix(DELETED_PREFIX)
                if self.store.get(identifier) is None:  # договор удалён, а файлы стереть не дали
                    shutil.rmtree(folder, ignore_errors=True)
                else:  # остановились между переименованием и удалением записи: договор ещё в списке
                    with suppress(OSError):
                        folder.replace(folder.with_name(identifier))
            self.logger = make_logger(data_dir / "logs")
            # Разборы, прерванные прошлой остановкой, получают статус «прервано».
            self.store.recover()
            # semantic: поиск e5, если включён; разбор тогда считает векторы фрагментов.
            # Шаг модели приходит с каждым документом (Jobs.submit): модель можно переключить (modes.py).
            self.jobs = Jobs(self.store, self.logger, queue_size=queue_size, semantic=semantic,
                             has_model=has_model)
            # Замок изменений документа из API (загрузка, правка, вопрос).
            self.mutations = threading.RLock()
            # Идущие загрузки и вопросы по их идентификаторам: повтор того же
            # запроса, пока первый не закончен, получает 409, а не дубль.
            self.request_lock = threading.Lock()
            self.uploads: set[str] = set()
            self.questions: set[tuple[str, str]] = set()
            self.jobs.start()
        except BaseException:
            self._close_logger()
            self.directory_lock.close()
            raise

    def _close_logger(self) -> None:
        if self.logger is not None:
            for handler in self.logger.handlers[:]:
                handler.close()
                self.logger.removeHandler(handler)

    def close(self) -> None:
        self.jobs.stop()
        self._close_logger()
        self.directory_lock.close()
