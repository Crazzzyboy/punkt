"""Трассы v2: дерево спанов вопроса и разбора, отсутствие текста в журнале, устойчивость к сбою записи."""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from punkt_v2 import traces
from punkt_v2.api import create_app
from punkt_v2.model_boundary import ModelBoundaryError, StubModel
from punkt_v2.qa_graph import PROMPT_VERSION, build_qa_graph
from punkt_v2.settings import Settings

QUESTION = "За сколько нужно предупредить о расторжении договора?"
SAMPLE = Path(__file__).resolve().parents[1] / "data" / "samples" / "employment.txt"


class ListLogger:
    """Вместо logging.Logger: складывает строки журнала в список."""

    def __init__(self):
        self.lines: list[str] = []

    def info(self, message: str) -> None:
        self.lines.append(message)

    @property
    def rows(self) -> list[dict]:
        return [json.loads(line) for line in self.lines]


def traced(document, model, question=QUESTION, logger=None, **extra):
    logger = logger or ListLogger()
    handler = traces.TraceHandler(logger, document_id=document["id"], prompt_version=PROMPT_VERSION,
                                  provider=model and model.provider, model=model and model.name)
    state = build_qa_graph(model).invoke({"question": question, "document": document, **extra},
                                         config={"callbacks": [handler]})
    return state, handler, logger


def names(rows):
    return [r["name"] for r in rows]


def test_trace_without_model(document):
    state, handler, logger = traced(document, None)
    rows = logger.rows
    assert names(rows).count("qa.request") == 1
    assert [n for n in names(rows) if n != "qa.request"] == ["qa.scope", "qa.retrieve", "qa.extract", "qa.finalize"]
    root = next(r for r in rows if r["name"] == "qa.request")
    assert root["parent_span_id"] is None and root["status"] == "ok" and root["mode"] == "extractive"
    # Все спаны одной трассы, дети корня.
    assert {r["trace_id"] for r in rows} == {handler.trace_id}
    assert all(r["parent_span_id"] == root["span_id"] for r in rows if r is not root)
    retrieve = next(r for r in rows if r["name"] == "qa.retrieve")
    assert retrieve["candidate_count"] == len(retrieve["candidate_ids"]) > 0
    assert root["cited_ids"] and set(root["cited_ids"]) <= {s["id"] for s in document["spans"]}


def test_trace_with_model_and_schema_retry(document):
    model = StubModel([ModelBoundaryError("model_schema_invalid", retryable=True), {}])
    state, _, logger = traced(document, model)
    asks = [r for r in logger.rows if r["name"] == "qa.ask_model"]
    assert [(r["attempt"], r["status"], r["error_code"]) for r in asks] == [
        (1, "error", "model_schema_invalid"), (2, "ok", None)]
    assert all(r["provider"] == "stub" and r["model"] == "stub" and r["prompt_version"] == PROMPT_VERSION
               for r in asks)
    order = names(logger.rows)
    assert order.index("qa.verify") > order.index("qa.ask_model") and "qa.compose" in order
    root = next(r for r in logger.rows if r["name"] == "qa.request")
    assert root["mode"] == "llm" and root["cited_ids"] == next(r for r in logger.rows if r["name"] == "qa.verify")["cited_ids"]


def test_stale_source_revision_marks_error(document):
    state, _, logger = traced(document, None, source_revision=99)
    scope = next(r for r in logger.rows if r["name"] == "qa.scope")
    assert scope["status"] == "error" and scope["http_status"] == 409
    assert "qa.retrieve" not in names(logger.rows)


def test_log_has_no_contract_question_or_answer_text(document):
    state, _, logger = traced(document, StubModel())
    raw = "\n".join(logger.lines)
    forbidden = [s["text"] for s in document["spans"]] + [QUESTION, state["answer"]["answer"],
                                                           "Ответ дан по найденному фрагменту"]
    assert not [text for text in forbidden if text in raw]
    # Длина вопроса есть, самого вопроса нет.
    assert next(r for r in logger.rows if r["name"] == "qa.request")["question_chars"] == len(QUESTION)


def test_write_failure_does_not_break_answer(document):
    class Broken:
        def info(self, message):
            raise OSError("диск недоступен")

    state, _, _ = traced(document, StubModel(), logger=Broken())
    assert state["answer"]["mode"] == "llm"


def test_unknown_and_long_fields_are_dropped():
    logger = ListLogger()
    traces.SpanWriter(logger).write("t", "s", None, "x", time.time(), "ok", question="секрет", error_code="я" * 500)
    row = logger.rows[0]
    assert "question" not in row and len(row["error_code"]) == traces.MAX_STR


# --- Через настоящий сервер -----------------------------------------------------


@pytest.fixture
def server(tmp_path):
    with TestClient(create_app(Settings(data_dir=tmp_path, retriever="legacy")), base_url="http://127.0.0.1") as client:
        client.headers["X-CSRF-Token"] = client.get("/api/health").json()["csrf_token"]
        yield client, tmp_path


def upload_and_wait(client):
    response = client.post("/api/documents", files=[("files", (SAMPLE.name, SAMPLE.read_bytes(), "text/plain"))],
                           data={"profile": "employment", "party": "employee"})
    assert response.status_code == 202, response.text
    identifier = response.json()["id"]
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        doc = client.get(f"/api/documents/{identifier}").json()
        if doc["status"] not in {"queued", "parsing", "analyzing", "cancelling"}:
            assert client.app.state.runtime.jobs.wait_idle(30)  # корневой спан разбора уже записан
            return identifier
        time.sleep(0.1)
    raise AssertionError("разбор не закончился")


def test_api_returns_trace_id_and_viewer_prints_tree(server, capsys):
    client, data_dir = server
    identifier = upload_and_wait(client)
    answer = client.post(f"/api/documents/{identifier}/ask", json={"question": "Какой испытательный срок?"}).json()
    trace_id = answer["trace_id"]
    assert len(trace_id) == 32

    rows = traces.read_spans(data_dir / "logs")
    by_trace = traces.group_traces(rows)
    assert {r["name"] for r in by_trace[trace_id]} >= {"qa.request", "qa.scope", "qa.retrieve", "qa.extract"}
    # Разбор документа: одна трасса со спанами чтение, анализ, запись; без модели условия
    # только правилами, причина в спане jobs.model_gate.
    job = next(spans for spans in by_trace.values() if any(r["name"] == "jobs.run" for r in spans))
    assert {r["name"] for r in job} == {"jobs.run", "jobs.read", "jobs.model_gate", "jobs.analyze", "jobs.write"}
    assert next(r for r in job if r["name"] == "jobs.model_gate")["fallback"] == "no_model"
    assert next(r for r in job if r["parent_span_id"] is None)["status"] == "ok"
    # Текст договора в журнал не попал.
    raw = (data_dir / "logs" / "events.jsonl").read_text(encoding="utf-8")
    assert "Испытательный срок составляет" not in raw and "Какой испытательный срок" not in raw

    assert traces.main(["--data-dir", str(data_dir), trace_id[:8]]) == 0
    tree = capsys.readouterr().out
    assert "qa.request" in tree and "  qa.retrieve" in tree
    assert traces.main(["--data-dir", str(data_dir), "last"]) == 0
    assert traces.main(["--data-dir", str(data_dir), "--list"]) == 0
    assert trace_id in capsys.readouterr().out


def test_job_error_trace(server):
    client, data_dir = server
    response = client.post("/api/documents", files=[("files", ("empty.txt", b"   ", "text/plain"))],
                           data={"profile": "employment", "party": "employee"})
    identifier = response.json()["id"]
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline and client.get(f"/api/documents/{identifier}").json()["status"] != "error":
        time.sleep(0.1)
    # Статус error пишется раньше корневого спана jobs.run (он закрывается в finally разбора):
    # ждём, пока рабочий поток закончит документ, иначе под нагрузкой спана ещё нет.
    assert client.app.state.runtime.jobs.wait_idle(30)
    rows = traces.read_spans(data_dir / "logs")
    root = next(r for r in rows if r["name"] == "jobs.run")
    assert root["status"] == "error" and root["error_code"]


def test_rotated_logs_are_read_from_the_oldest(tmp_path):
    for name in ("events.jsonl", "events.jsonl.1", "events.jsonl.2"):
        (tmp_path / name).write_text(json.dumps({"event": "span", "trace_id": name}) + "\n", encoding="utf-8")
    assert [r["trace_id"] for r in traces.read_spans(tmp_path)] == ["events.jsonl.2", "events.jsonl.1", "events.jsonl"]
