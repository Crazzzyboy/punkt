from app.storage import Store, now
import json
import sqlite3

import pytest


def test_interrupted_work_is_recoverable_not_falsely_complete(tmp_path):
    store = Store(tmp_path)
    store.put({"id": "a", "updated_at": "2026-10-22", "status": "analyzing", "stage": "testing"})
    store.run("r", "a", "running", {})
    assert store.recover() == 1
    result = store.get("a")
    assert result["status"] == "error" and result["error_code"] == "interrupted"


def test_updates_preserve_unrelated_user_data(tmp_path):
    store = Store(tmp_path)
    store.put({"id": "a", "updated_at": "2026-10-22", "notes": "проверить", "status": "queued"})
    store.update("a", lambda d: d.update(status="ready"))
    assert store.get("a")["notes"] == "проверить"


def terminal_fixture(tmp_path):
    store = Store(tmp_path)
    store.put({"id": "a", "updated_at": "BEFORE", "run_id": "r", "status": "analyzing", "notes": "USER_NOTE",
               "clause_audit": {"old": True}, "review_history": [{"old": True}]})
    store.put({"id": "b", "updated_at": "OTHER", "status": "partial", "notes": "OTHER_NOTE"})
    store.run("r", "a", "running", {"old": True})
    return store


@pytest.mark.parametrize("sidecar", [False, True])
def test_terminal_publication_commits_document_and_own_run_together(tmp_path, sidecar):
    store = terminal_fixture(tmp_path)
    before = store.get("a"); other = store.get("b")
    def publish(d):
        if sidecar:
            d["_clause_audit_variants"] = {"qwen": {"new": True}}
            d["review_history"].append({"clause_audit": {"new": True}})
        else:
            d["clause_audit"] = {"new": True}
        d["status"] = "partial"
    result = store.finish_run("a", "r", publish, status="partial", details={"intent": "clause_audit"})
    assert result == store.get("a") and result["notes"] == before["notes"] and store.get("b") == other
    assert result["clause_audit"] == (before["clause_audit"] if sidecar else {"new": True})
    with store.connect() as db:
        row = db.execute("SELECT status,details FROM runs WHERE id='r'").fetchone()
        assert row["status"] == "partial" and json.loads(row["details"])["intent"] == "clause_audit"
    committed = store.committed_run("a", "r")
    assert committed["status"] == "partial" and committed["details"]["intent"] == "clause_audit"


@pytest.mark.parametrize("failure", ["document", "run"])
def test_terminal_sql_failure_rolls_back_both_document_and_run(tmp_path, failure):
    store = terminal_fixture(tmp_path)
    before = store.get("a"); other = store.get("b")
    with store.connect() as db:
        old_run = tuple(db.execute("SELECT * FROM runs WHERE id='r'").fetchone())
        table = "documents" if failure == "document" else "runs"
        key = "a" if failure == "document" else "r"
        db.execute(f"CREATE TRIGGER fail_terminal BEFORE UPDATE ON {table} WHEN NEW.id='{key}' BEGIN SELECT RAISE(FAIL, 'terminal fault'); END")
    def publish(d): d.update(status="partial", clause_audit={"new": True})
    with pytest.raises(sqlite3.IntegrityError, match="terminal fault"):
        store.finish_run("a", "r", publish, status="partial", details={"intent": "clause_audit"})
    assert store.get("a") == before and store.get("b") == other and store.committed_run("a", "r") is None
    with store.connect() as db: assert tuple(db.execute("SELECT * FROM runs WHERE id='r'").fetchone()) == old_run


@pytest.mark.parametrize("outsider", ["new_owner", "foreign_run", "terminal_run", "callback"])
def test_terminal_nonmember_or_rejected_callback_leaves_all_rows_unchanged(tmp_path, outsider):
    store = terminal_fixture(tmp_path)
    if outsider == "new_owner": store.update("a", lambda d: d.update(run_id="new"))
    elif outsider == "foreign_run":
        with store.connect() as db: db.execute("UPDATE runs SET document_id='b' WHERE id='r'")
    elif outsider == "terminal_run": store.run("r", "a", "ready", {})
    before = store.all()
    with store.connect() as db: old_runs = [tuple(row) for row in db.execute("SELECT * FROM runs ORDER BY id")]
    def publish(d):
        d.update(status="partial", clause_audit={"new": True})
        if outsider == "callback": raise ValueError("context changed")
    with pytest.raises(ValueError):
        store.finish_run("a", "r", publish, status="partial", details={})
    assert store.all() == before
    with store.connect() as db: assert [tuple(row) for row in db.execute("SELECT * FROM runs ORDER BY id")] == old_runs


# Загрузка с квитанцией (Store.commit_upload) и восстановление после перезапуска
# (Store.recover): их вызывает punkt_v2/api.py и punkt_v2/runtime.py.

def test_receipt_insertion_failure_rolls_back_document_and_append(tmp_path):
    store = Store(tmp_path)
    document = {"id": "doc", "updated_at": "now", "files": []}
    store.put(document)
    with store.connect() as db:
        db.execute("CREATE TRIGGER refuse_receipt BEFORE INSERT ON upload_operations BEGIN SELECT RAISE(ABORT,'synthetic failure'); END")
    for append in (None, lambda d: d["files"].append("uncommitted")):
        value = {**document, "id": "new" if append is None else "doc"}
        with pytest.raises(sqlite3.IntegrityError):
            store.commit_upload("atomic", "fingerprint", value, append=append)
        assert store.get("new") is None
        assert store.get("doc") == document
        assert store.upload_operation("atomic") is None


def test_store_append_never_upserts_missing_target(tmp_path):
    from app.storage import UploadOperationError
    store = Store(tmp_path)
    with pytest.raises(UploadOperationError, match="upload_target_deleted"):
        store.commit_upload("append", "fingerprint", {"id": "missing"}, append=lambda d: d.update(unexpected=True))
    assert store.get("missing") is None and store.upload_operation("append") is None


def test_store_concurrent_commits_have_one_receipt_creator(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    stores = [Store(tmp_path), Store(tmp_path)]
    gate = Barrier(2)
    def commit(index):
        gate.wait(timeout=3)
        return stores[index].commit_upload("same", "same-fingerprint", {"id": str(index), "updated_at": "now", "files": []})
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(commit, range(2)))
    assert sum(creator for value, creator in results) == 1
    assert results[0][0] == results[1][0]
    assert len(stores[0].all()) == 1


def test_store_connection_is_closed_after_scope(tmp_path):
    store = Store(tmp_path)
    with store.connect() as db:
        db.execute("SELECT 1").fetchone()
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        db.execute("SELECT 1")


def test_restart_recovers_pending_cancel_to_terminal_without_mutating_source(tmp_path):
    store=Store(tmp_path);store.put({"id":"a","status":"cancelling","run_id":"r","updated_at":now(),"notes":"KEEP_NOTE","spans":[{"id":"s","text":"Keep source"}],"clause_audit":{"old":True}});store.run("r","a","running",{})
    assert store.recover()==1
    doc=store.get("a");assert doc["status"]=="cancelled" and doc["notes"]=="KEEP_NOTE" and doc["clause_audit"]=={"old":True}
    with store.connect() as db:assert db.execute("SELECT status FROM runs WHERE id='r'").fetchone()[0]=="cancelled"


def test_restart_cancel_recovery_retries_after_run_write_failure_and_keeps_other_runs_separate(tmp_path,monkeypatch):
    from contextlib import contextmanager
    store=Store(tmp_path)
    prior={"id":"a","status":"cancelling","run_id":"cancel-run","updated_at":now(),"notes":"KEEP_NOTE","clause_audit":{"old":True},"spans":[{"id":"s","text":"Keep source"}]}
    store.put(prior);store.run("cancel-run","a","running",{})
    store.put({"id":"b","status":"analyzing","run_id":"interrupted-run","updated_at":now(),"notes":"OTHER_NOTE"});store.run("interrupted-run","b","running",{})
    store.put({"id":"c","status":"ready","run_id":"ready-run","updated_at":now()});store.run("ready-run","c","ready",{})
    real_connect=store.connect;recovered=False
    class Fault:
        def __init__(self,db):self.db=db
        def __getattr__(self,key):return getattr(self.db,key)
        def executemany(self,sql,args):
            if not recovered and "UPDATE runs" in sql:raise sqlite3.OperationalError("synthetic run recovery failure")
            return self.db.executemany(sql,args)
    @contextmanager
    def connect():
        with real_connect() as db:yield Fault(db)
    monkeypatch.setattr(store,"connect",connect)
    with pytest.raises(sqlite3.OperationalError):store.recover()
    assert store.get("a")["status"]=="cancelled"
    recovered=True;assert store.recover()==0
    after=store.get("a")
    for key in ("notes","clause_audit","spans"):assert after[key]==prior[key]
    with store.connect() as db:
        assert dict(db.execute("SELECT id,status FROM runs").fetchall())=={"cancel-run":"cancelled","interrupted-run":"interrupted","ready-run":"ready"}
    assert store.recover()==0


def test_terminal_cancel_reconciliation_cannot_cancel_a_different_documents_run(tmp_path):
    store=Store(tmp_path);store.put({"id":"a","status":"cancelled","run_id":"foreign-run","updated_at":now()});store.put({"id":"b","status":"ready","run_id":"foreign-run","updated_at":now()});store.run("foreign-run","b","ready",{})
    assert store.recover()==0
    with store.connect() as db:assert db.execute("SELECT status FROM runs WHERE id='foreign-run'").fetchone()[0]=="ready"
