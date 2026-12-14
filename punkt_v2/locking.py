"""Блокировка каталога данных: один запущенный «Пункт» v2 на каталог.

Замена app/process_lock.py, который берёт fcntl и на Windows не импортируется.
На Windows замок ставит msvcrt.locking на первый байт файла .runtime.lock,
на Linux и macOS fcntl.flock. Обе блокировки снимает сама ОС, если процесс
упал, поэтому «вечного» замка после сбоя не бывает.
"""
from __future__ import annotations

import os
from pathlib import Path

if os.name == "nt":
    import msvcrt
else:
    import fcntl

BUSY_MESSAGE = "Каталог данных занят: уже запущен другой экземпляр Пункта v2. Остановите его или задайте другой PUNKT_V2_DATA_DIR."


class DataDirectoryLock:
    """Исключительный замок на каталог; второй процесс получает RuntimeError сразу, без ожидания."""

    def __init__(self, directory: Path):
        # Новый каталог на Linux и macOS только для владельца, как каталоги документов
        # в app/storage.py; на Windows права только у пользователя даёт %LOCALAPPDATA%.
        directory.mkdir(parents=True, exist_ok=True, mode=0o777 if os.name == "nt" else 0o700)
        self.file = (directory / ".runtime.lock").open("a+b")
        try:
            if os.name == "nt":
                # Замок на 1 байт с позиции 0. LK_NBLCK не ждёт: занят → OSError.
                # Файл открыт на дозапись, поэтому позицию ставим явно.
                self.file.seek(0)
                msvcrt.locking(self.file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(self.file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.file.close()
            raise RuntimeError(BUSY_MESSAGE) from None

    def close(self) -> None:
        if self.file.closed:
            return
        try:
            if os.name == "nt":
                self.file.seek(0)
                msvcrt.locking(self.file.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(self.file.fileno(), fcntl.LOCK_UN)
        finally:
            self.file.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
