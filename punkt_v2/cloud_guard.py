"""Единственные ворота в облако: через них проходит каждый HTTP-запрос к облачной модели.

Стоят на уровне транспорта httpx, под LangChain и SDK, поэтому обойти их нельзя ни повтором
при 429, ни повтором при ошибке схемы. Две защиты:

1. CloudPermit: разрешение на отправку договора. Его выдаёт переключатель (modes.py) и отзывает,
   когда человек выбрал «На этом компьютере». Тело запроса уходит кусками, перед каждым куском
   разрешение проверяется, а отзыв ждёт, пока допишется текущий кусок. Поэтому после ответа
   сервера «переключено» ни один байт договора в облако уже не уйдёт. Отозванное разрешение
   не возвращается: новое включение облака выдаёт новое.
2. Spending: учёт расходов и потолок. До вызова в SQLite записывается резерв с запасом, после
   ответа он заменяется списанной суммой (AITunnel возвращает её в usage.cost_rub) или оценкой по
   токенам. Нет ни того, ни другого (тайм-аут, обрыв, ошибка 5xx, падение программы): остаётся
   резерв, потому что деньги могли списать.
"""
from __future__ import annotations

import json
import math
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import httpx

from .model_boundary import CLOUD_LIMIT, LEDGER_ERROR, MODE_CHANGED, ModelBoundaryError
from .settings import CloudPrice

LEDGER_NAME = "cloud_spending.sqlite3"
# Запас к цене там, где точной суммы нет: по балансу списывалось больше, чем считали скрипты оценки.
ESTIMATE_MARGIN = 1.5
CHUNK_BYTES = 16 * 1024
REVOKE_WAIT_SECONDS = 15.0  # больше тайм-аута записи одного куска (models.CLOUD_WRITE_SECONDS)
_MICRO = 1_000_000  # суммы в базе целые, в миллионных долях рубля: без ошибок сложения


class CloudStopped(ModelBoundaryError):
    """Запрос в облако не отправлен: code = mode_changed, cloud_limit или cloud_ledger_error."""


class CloudPermit:
    """Разрешение отправлять данные в облако. Отзывается один раз и навсегда."""

    def __init__(self) -> None:
        self._changed = threading.Condition()
        self._revoked = False
        self._sending = 0

    @property
    def revoked(self) -> bool:
        return self._revoked

    def enter(self) -> None:
        with self._changed:
            if self._revoked:
                raise CloudStopped(MODE_CHANGED)
            self._sending += 1

    def leave(self) -> None:
        with self._changed:
            self._sending -= 1
            self._changed.notify_all()

    def revoke(self, timeout: float = REVOKE_WAIT_SECONDS) -> bool:
        """Запретить отправку и дождаться конца начатой. False: за timeout она не закончилась."""
        with self._changed:
            self._revoked = True
            return self._changed.wait_for(lambda: self._sending == 0, timeout)


class _GuardedBody(httpx.SyncByteStream):
    """Тело запроса кусками. Кусок отдан сокету, когда транспорт просит следующий."""

    def __init__(self, body: bytes, permit: CloudPermit) -> None:
        self.body, self.permit, self.sending = body, permit, False

    def __iter__(self) -> Iterator[bytes]:
        for start in range(0, len(self.body), CHUNK_BYTES):
            self.permit.enter()
            self.sending = True
            yield self.body[start:start + CHUNK_BYTES]
            self.finish()

    def finish(self) -> None:
        if self.sending:
            self.sending = False
            self.permit.leave()


class Spending:
    """Расходы на облако в SQLite каталога данных и потолок в рублях.

    Проверка потолка и запись резерва идут одной транзакцией BEGIN IMMEDIATE, поэтому
    параллельные вызовы не превысят потолок вместе. Файл создаётся при первом вызове облака.
    Номера вызовов только растут. Пропал последний, который видели: файл удалили или подменили,
    и до перезапуска облако не вызывается, иначе потолок обнулился бы на ходу.
    """

    def __init__(self, path: Path, limit_rub: float) -> None:
        self.path, self.limit_rub = path, limit_rub
        self._refused: int | None = None  # сколько не хватило последнему отказанному вызову
        self._lock = threading.Lock()
        self._seen = 0  # номер последнего вызова, который этот процесс видел в файле

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        try:
            db.execute("CREATE TABLE IF NOT EXISTS calls (id INTEGER PRIMARY KEY, at TEXT NOT NULL, "
                       "model TEXT NOT NULL, micro_rub INTEGER NOT NULL, kind TEXT NOT NULL)")
            yield db
        finally:
            db.close()

    def _total(self, db: sqlite3.Connection, seen: int) -> int:
        """Сумма расходов. seen: self._seen до начала чтения, иначе свежий чужой вызов сошёл бы за пропажу."""
        total, last = db.execute("SELECT COALESCE(SUM(micro_rub), 0), COALESCE(MAX(id), 0) FROM calls").fetchone()
        if last < seen:
            raise CloudStopped(LEDGER_ERROR)
        self._saw(last)
        return total

    def _saw(self, call: int) -> None:
        with self._lock:
            self._seen = max(self._seen, call)

    def reserve(self, model: str, rub: float) -> int:
        """Занять сумму под вызов. Не помещается в потолок или учёт не записался: CloudStopped."""
        need, seen = math.ceil(rub * _MICRO), self._seen
        try:
            with self._db() as db:
                db.execute("BEGIN IMMEDIATE")
                try:
                    fits = self._total(db, seen) + need <= self.limit_rub * _MICRO
                    row = db.execute("INSERT INTO calls (at, model, micro_rub, kind) VALUES (?,?,?,'reserved')",
                                     (datetime.now(timezone.utc).isoformat(timespec="seconds"), model, need)
                                     ).lastrowid if fits else None
                    db.execute("COMMIT")
                except BaseException:
                    db.execute("ROLLBACK")
                    raise
        except (sqlite3.Error, OSError, OverflowError):
            raise CloudStopped(LEDGER_ERROR) from None  # без учёта денег не тратим
        self._refused = None if fits else need
        if row is None:
            raise CloudStopped(CLOUD_LIMIT)
        self._saw(row)
        return row

    def settle(self, call: int, rub: float | None, kind: str) -> None:
        """Заменить резерв суммой; rub=None: оставить резерв. Сбой записи тоже оставляет резерв."""
        try:
            with self._db() as db:
                if rub is None:
                    db.execute("UPDATE calls SET kind=? WHERE id=?", (kind, call))
                else:
                    db.execute("UPDATE calls SET micro_rub=?, kind=? WHERE id=?", (math.ceil(rub * _MICRO), kind, call))
        except (sqlite3.Error, OSError, OverflowError):  # OverflowError: сумма больше, чем помещается в SQLite
            pass

    def state(self) -> dict:
        """Для страницы: сколько потрачено, потолок, остановлено ли облако. Файл не создаёт.
        spent_rub=None: учёт не читается, удалён или подменён."""
        spent, seen = 0, self._seen
        try:
            if self.path.is_file():
                with self._db() as db:
                    spent = self._total(db, seen)
            elif seen:
                raise CloudStopped(LEDGER_ERROR)
        except (sqlite3.Error, OSError, CloudStopped):
            return {"spent_rub": None, "limit_rub": self.limit_rub, "exhausted": True}
        left = self.limit_rub * _MICRO - spent
        return {"spent_rub": round(spent / _MICRO, 2), "limit_rub": self.limit_rub,
                "exhausted": left <= 0 or (self._refused is not None and left < self._refused)}


def _amount(value: object) -> float | None:
    ok = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0
    return float(value) if ok else None


def call_cost(payload: bytes, price: CloudPrice) -> tuple[float | None, str]:
    """(₽, откуда): списанная сумма из ответа, иначе оценка по токенам с запасом, иначе None."""
    try:
        usage = json.loads(payload)["usage"]
        billed = _amount(usage.get("cost_rub"))
        tokens = [_amount(usage.get(key)) for key in ("prompt_tokens", "completion_tokens")]
    except (ValueError, KeyError, TypeError, AttributeError):
        return None, "unknown"
    # Ноль при потраченных или неизвестных токенах: сумма ещё не посчитана, а не подарок.
    if billed or (billed == 0 and tokens == [0, 0]):
        return billed, "billed"
    if None in tokens or not any(tokens):
        return None, "unknown"
    return (tokens[0] * price.input_rub + tokens[1] * price.output_rub) / 1e6 * ESTIMATE_MARGIN, "estimated"


class GuardedTransport(httpx.BaseTransport):
    """Транспорт облачной модели: разрешение, резерв, отправка кусками, расчёт."""

    def __init__(self, inner: httpx.BaseTransport, *, permit: CloudPermit, spending: Spending,
                 price: CloudPrice, model: str, max_output_tokens: int) -> None:
        self.inner, self.permit, self.spending = inner, permit, spending
        self.price, self.model, self.max_output_tokens = price, model, max_output_tokens

    def worst_case_rub(self, body: bytes) -> float:
        """Больше вызов стоить не должен: токен на каждый байт (короче токена не бывает, а цифры модель
        и читает по одной) и ответ на весь лимит. Обычный русский текст выходит в несколько раз дешевле."""
        return (len(body) * self.price.input_rub + self._output_limit(body) * self.price.output_rub) \
            / 1e6 * ESTIMATE_MARGIN

    def _output_limit(self, body: bytes) -> int:
        """Предел ответа из самого запроса: у поиска «Ещё стоит прочитать» он больше обычного (models.with_limit)."""
        try:
            asked = json.loads(body)
            limits = [asked.get(key) for key in ("max_completion_tokens", "max_tokens")]
        except (ValueError, AttributeError):
            return self.max_output_tokens
        return max([self.max_output_tokens, *(n for n in limits if isinstance(n, int))])

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if self.permit.revoked:
            raise CloudStopped(MODE_CHANGED)
        body = request.read()
        call = self.spending.reserve(self.model, self.worst_case_rub(body))
        stream = _GuardedBody(body, self.permit)
        try:
            response = self.inner.handle_request(httpx.Request(
                request.method, request.url, headers=request.headers, stream=stream, extensions=request.extensions))
            response.read()
        except (CloudStopped, httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout):
            self.spending.settle(call, 0, "not_sent")  # тело не ушло целиком: списывать не за что
            raise
        except BaseException:
            self.spending.settle(call, None, "unknown")
            raise
        finally:
            stream.finish()
        if response.status_code < 300:
            self.spending.settle(call, *call_cost(response.content, self.price))
        elif response.status_code < 500:
            self.spending.settle(call, 0, "refused")  # 3xx и 4xx, в том числе 429: до модели не дошло
        else:
            self.spending.settle(call, None, "unknown")
        return response

    def close(self) -> None:
        self.inner.close()
