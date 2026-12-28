from __future__ import annotations

import json
import hashlib
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterator


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


DATABASE_NAME = "punkt.sqlite3"


class RunConflict(ValueError):
    pass


class RunCancelled(ValueError):
    pass


class UploadOperationError(ValueError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class Store:
    """Short atomic SQLite transactions. Document payloads have schema_version=1."""

    def __init__(self, root: Path):
        self.path = root / DATABASE_NAME
        self.lock = threading.RLock()
        with self.connect() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1):
                raise RuntimeError("Версия базы новее приложения. Используйте соответствующую версию Пункта; автоматическое понижение запрещено.")
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("CREATE TABLE IF NOT EXISTS documents (id TEXT PRIMARY KEY, updated_at TEXT NOT NULL, payload TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, document_id TEXT NOT NULL, created_at TEXT NOT NULL, status TEXT NOT NULL, details TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS upload_operations (operation_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, document_id TEXT NOT NULL, created_at TEXT NOT NULL)")
            db.execute("PRAGMA user_version=1")
        self.path.chmod(0o600)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        # Иначе текст удалённого договора остаётся в свободных страницах файла. Действует на одно соединение.
        db.execute("PRAGMA secure_delete=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def queue_run(self, identifier: str, run_id: str, update: Callable[[dict], None] | None = None) -> None:
        """Commit the document and its run together, or leave both unchanged."""
        with self.lock, self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload FROM documents WHERE id=?", (identifier,)).fetchone()
            if row is None:
                raise ValueError("Документ не найден.")
            value = json.loads(row["payload"])
            if update is not None:
                update(value)
            value.update(status="queued", stage="В очереди", progress={"done": 0, "total": 1},
                         run_id=run_id, error_code=None, updated_at=now())
            db.execute("UPDATE documents SET updated_at=?,payload=? WHERE id=?",
                       (value["updated_at"], json.dumps(value, ensure_ascii=False), identifier))
            db.execute("INSERT INTO runs VALUES (?,?,?,?,?)",
                       (run_id, identifier, now(), "queued", "{}"))

    def get(self, identifier: str) -> dict | None:
        with self.connect() as db:
            row = db.execute("SELECT payload FROM documents WHERE id=?", (identifier,)).fetchone()
        return json.loads(row["payload"]) if row else None

    def put(self, value: dict) -> dict:
        with self.lock, self.connect() as db:
            db.execute("INSERT INTO documents VALUES (?,?,?) ON CONFLICT(id) DO UPDATE SET updated_at=excluded.updated_at,payload=excluded.payload",
                       (value["id"], value["updated_at"], json.dumps(value, ensure_ascii=False)))
        return value

    def upload_operation(self, operation_id: str) -> dict | None:
        with self.connect() as db:
            row = db.execute("SELECT * FROM upload_operations WHERE operation_id=?", (operation_id,)).fetchone()
        return dict(row) if row else None

    def commit_upload(self, operation_id: str | None, fingerprint: str, value: dict,
                      *, append: Callable[[dict], None] | None = None) -> tuple[dict, bool]:
        """Publish files and their durable replay receipt in one transaction.

        Receipts deliberately survive document deletion and have no expiry.
        An append must update an existing target; it can never upsert it.
        """
        with self.lock, self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if operation_id is not None:
                receipt = db.execute("SELECT fingerprint,document_id FROM upload_operations WHERE operation_id=?", (operation_id,)).fetchone()
                if receipt:
                    if receipt["fingerprint"] != fingerprint:
                        raise UploadOperationError("upload_operation_conflict")
                    row = db.execute("SELECT payload FROM documents WHERE id=?", (receipt["document_id"],)).fetchone()
                    if row is None:
                        raise UploadOperationError("upload_result_deleted")
                    return json.loads(row["payload"]), False
            if append is not None:
                row = db.execute("SELECT payload FROM documents WHERE id=?", (value["id"],)).fetchone()
                if row is None:
                    raise UploadOperationError("upload_target_deleted")
                value = json.loads(row["payload"])
                append(value)
                value["updated_at"] = now()
                db.execute("UPDATE documents SET updated_at=?,payload=? WHERE id=?",
                           (value["updated_at"], json.dumps(value, ensure_ascii=False), value["id"]))
            else:
                db.execute("INSERT INTO documents VALUES (?,?,?)",
                           (value["id"], value["updated_at"], json.dumps(value, ensure_ascii=False)))
            if operation_id is not None:
                db.execute("INSERT INTO upload_operations VALUES (?,?,?,?)",
                           (operation_id, fingerprint, value["id"], now()))
        return value, True

    def update(self, identifier: str, fn: Callable[[dict], None]) -> dict | None:
        with self.lock, self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload FROM documents WHERE id=?", (identifier,)).fetchone()
            if not row:
                return None
            value = json.loads(row["payload"])
            fn(value)
            value["updated_at"] = now()
            db.execute("UPDATE documents SET updated_at=?,payload=? WHERE id=?",
                       (value["updated_at"], json.dumps(value, ensure_ascii=False), identifier))
        return value

    def all(self) -> list[dict]:
        with self.connect() as db:
            return [json.loads(r[0]) for r in db.execute("SELECT payload FROM documents ORDER BY updated_at DESC")]

    def delete(self, identifier: str) -> None:
        with self.lock, self.connect() as db:
            db.execute("DELETE FROM documents WHERE id=?", (identifier,))
            db.execute("DELETE FROM runs WHERE document_id=?", (identifier,))

    def run(self, identifier: str, document_id: str, status: str, details: dict) -> None:
        with self.lock, self.connect() as db:
            db.execute("INSERT INTO runs VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET status=excluded.status,details=excluded.details",
                       (identifier, document_id, now(), status, json.dumps(details, ensure_ascii=False)))

    def finish_run(self, identifier: str, run_id: str, fn: Callable[[dict], None], *, status: str, details: dict) -> dict:
        """Commit an owned report and its terminal run in one transaction."""
        if status not in {"ready", "partial"}:
            raise ValueError("invalid_publication_status")
        with self.lock, self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload FROM documents WHERE id=?", (identifier,)).fetchone()
            run = db.execute("SELECT document_id,status FROM runs WHERE id=?", (run_id,)).fetchone()
            value = json.loads(row["payload"]) if row else None
            if not value or value.get("id") != identifier or value.get("run_id") != run_id:
                raise RunConflict("run_context_changed")
            if value.get("status") == "cancelling":
                raise RunCancelled("run_cancelled")
            if (value.get("status") not in {"queued", "parsing", "analyzing"} or not run
                    or run["document_id"] != identifier or run["status"] not in {"queued", "running"}):
                raise RunConflict("run_context_changed")
            fn(value)
            if value.get("id") != identifier or value.get("run_id") != run_id or value.get("status") != status:
                raise RunConflict("run_context_changed")
            value["updated_at"] = now()
            payload = json.dumps(value, ensure_ascii=False)
            receipt = {"version": 1, "document_id": identifier, "run_id": run_id, "status": status,
                       "payload_sha256": hashlib.sha256(payload.encode()).hexdigest()}
            db.execute("UPDATE documents SET updated_at=?,payload=? WHERE id=?", (value["updated_at"], payload, identifier))
            db.execute("UPDATE runs SET status=?,details=? WHERE id=? AND document_id=?",
                       (status, json.dumps({**details, "_terminal_publication": receipt}, ensure_ascii=False), run_id, identifier))
        return value

    def committed_run(self, identifier: str, run_id: str) -> dict | None:
        """Read the historical commit receipt, even after later document edits."""
        with self.connect() as db:
            row = db.execute("SELECT status,details FROM runs WHERE id=? AND document_id=?", (run_id, identifier)).fetchone()
        if not row or row["status"] not in {"ready", "partial"}:
            return None
        details = json.loads(row["details"])
        receipt = details.get("_terminal_publication") if isinstance(details, dict) else None
        if (not isinstance(receipt, dict) or receipt.get("version") != 1 or receipt.get("document_id") != identifier
                or receipt.get("run_id") != run_id or receipt.get("status") != row["status"]):
            return None
        return {"status": row["status"], "details": {key: value for key, value in details.items() if key != "_terminal_publication"}}

    def interrupt_run(self, identifier: str, run_id: str, details: dict) -> None:
        with self.lock, self.connect() as db:
            db.execute("UPDATE runs SET status='interrupted',details=? WHERE id=? AND document_id=? AND status IN ('queued','running')",
                       (json.dumps(details, ensure_ascii=False), run_id, identifier))

    def invalidate_run(self, identifier: str, run_id: str) -> str:
        """Atomically stop an owned stale analysis without replacing its payload."""
        with self.lock, self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload FROM documents WHERE id=?", (identifier,)).fetchone()
            run = db.execute("SELECT document_id,status FROM runs WHERE id=?", (run_id,)).fetchone()
            value = json.loads(row["payload"]) if row else None
            same_run = value and value.get("run_id") == run_id
            if same_run and value.get("status") == "cancelling":
                return "cancelled"
            if not run or run["document_id"] != identifier or run["status"] not in {"queued", "running"}:
                return "obsolete"
            owned = same_run and value.get("status") in {"queued", "parsing", "analyzing"}
            if owned:
                value.update(status="error", error_code="analysis_context_changed", updated_at=now(),
                             stage="Контекст проверки изменился. Сохранён частичный результат; повторите анализ текущей версии.")
                db.execute("UPDATE documents SET updated_at=?,payload=? WHERE id=?",
                           (value["updated_at"], json.dumps(value, ensure_ascii=False), identifier))
            db.execute("UPDATE runs SET status='interrupted',details=? WHERE id=? AND document_id=?",
                       (json.dumps({"error_code": "analysis_context_changed"}), run_id, identifier))
        return "error" if owned else "obsolete"

    def recover(self) -> int:
        interrupted = 0
        cancelled_runs = []
        for doc in self.all():
            if doc["status"] in {"cancelling", "cancelled"} and doc.get("run_id"):
                cancelled_runs.append((doc["run_id"], doc["id"]))
            if doc["status"] == "cancelling":
                self.update(doc["id"], lambda d: d.update(status="cancelled", stage="Обработка остановлена при перезапуске.", error_code=None))
                interrupted += 1
            elif doc["status"] in {"queued", "parsing", "analyzing"}:
                self.update(doc["id"], lambda d: d.update(status="error", stage="Обработка прервана перезапуском. Повторите анализ.", error_code="interrupted"))
                interrupted += 1
        with self.connect() as db:
            db.executemany("UPDATE runs SET status='cancelled' WHERE id=? AND document_id=?", cancelled_runs)
            db.execute("UPDATE runs SET status='interrupted' WHERE status IN ('queued','running')")
        return interrupted

