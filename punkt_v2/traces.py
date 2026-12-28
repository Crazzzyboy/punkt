"""Свои трассы v2: дерево спанов на каждый запрос, строки JSONL в logs/events.jsonl.

Наружу ничего не уходит (LangSmith и Langfuse не используются). Одна строка на
завершённый спан, формат описан в docs/V2_DESIGN.md, раздел 8. Правила:

- текст договора, вопроса, промпта и ответа в трассу не пишется никогда, только
  длины и ID фрагментов: журнал не должен стать копией договора;
- допустимые поля заданы белым списком FIELDS, остальное отбрасывается;
- сбой записи журнала не роняет ответ и не останавливает разбор.

Два источника спанов:
- TraceHandler: колбэк LangChain для графа вопроса. LangGraph сам вызывает его на
  каждый узел и передаёт run_id и parent_run_id, граф при этом не меняется;
- Trace.span(): контекстный менеджер для очереди разбора (jobs.py).

Просмотр: `python -m punkt_v2.traces <trace_id|last>` и `--list`.
"""
from __future__ import annotations

import argparse
import json
import secrets
import sys
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler

# Белый список полей строки. Значения проходят _clean: только числа, короткие
# строки-коды и списки ID (никаких длинных текстов).
FIELDS = {
    "time", "event", "trace_id", "span_id", "parent_span_id", "name", "start", "status", "duration_ms",
    "document_id", "run_id", "prompt_version", "provider", "model", "attempt", "error_code", "http_status",
    "candidate_count", "candidate_ids", "cited_ids", "mode", "blocked", "verified",
    "question_chars", "answer_chars", "file_count", "span_count", "permitted_count",
    "retriever", "fallback", "embedded_count", "reused_count", "input_tokens", "output_tokens",
    # условия моделью (punkt_v2/fields.py): группа условий и счётчики, без текста
    "group", "condition_count", "llm_count", "rules_count",
    # «Поискать ещё» (punkt_v2/more_risks.py): сколько раз спросили модель
    "calls",
    # подготовка скана (punkt_v2/scan_prep.py): коды и числа, без текста
    "scan_prep", "scan_reason", "scan_dpi", "page_count", "sheet_found", "scan_seconds", "tessdata",
}
MAX_STR = 80  # длиннее: это уже не код и не ID, в журнал не идёт
MAX_IDS = 20


def _clean(value: Any) -> Any:
    if isinstance(value, (bool, int, float)) or value is None:
        return value
    if isinstance(value, str):
        return value[:MAX_STR]
    if isinstance(value, (list, tuple)):
        return [str(v)[:MAX_STR] for v in value[:MAX_IDS]]
    return None


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="milliseconds")


class SpanWriter:
    """Пишет строки спанов в журнал. Любой сбой записи глотается."""

    def __init__(self, logger):
        self.logger = logger

    def write(self, trace_id: str, span_id: str, parent: str | None, name: str, started: float,
              status: str, **fields: Any) -> None:
        try:
            row = {"time": _iso(time.time()), "event": "span", "trace_id": trace_id, "span_id": span_id,
                   "parent_span_id": parent, "name": name, "start": _iso(started), "status": status,
                   "duration_ms": round((time.time() - started) * 1000), **fields}
            row = {k: _clean(v) for k, v in row.items() if k in FIELDS}
            self.logger.info(json.dumps(row, ensure_ascii=False))
        except Exception:  # noqa: BLE001. Журнал вторичен: ответ важнее трассы
            pass


def _ids(items: Any, key: str = "id") -> list[str]:
    """ID из списка словарей (фрагменты, цитаты). Текст фрагментов не берётся."""
    return [str(i[key]) for i in (items or []) if isinstance(i, dict) and key in i]


class TraceHandler(BaseCallbackHandler):
    """Колбэк LangChain: спан на корень графа и на каждый узел по фактическому пути.

    Передаётся в `graph.invoke(..., config={"callbacks": [handler]})`. Узел
    распознаётся по metadata["langgraph_node"] == имени вызова: так отсеиваются
    функции условных рёбер, которые LangGraph тоже оборачивает в вызовы.
    """

    def __init__(self, logger, *, document_id: str = "", provider: str | None = None,
                 model: str | None = None, prompt_version: str | None = None):
        self.writer = SpanWriter(logger)
        self.trace_id = secrets.token_hex(16)  # 32 hex, как в OpenTelemetry
        self.document_id, self.provider, self.model, self.prompt_version = document_id, provider, model, prompt_version
        self._open: dict[UUID, dict] = {}  # run_id LangChain → {span_id, parent, name, start}
        self._lock = threading.Lock()

    # --- Колбэки LangChain -------------------------------------------------------

    def on_chain_start(self, serialized, inputs, *, run_id, parent_run_id=None, metadata=None, **kwargs):
        try:
            node = (metadata or {}).get("langgraph_node")
            name = kwargs.get("name") or (serialized or {}).get("name")
            if parent_run_id is None:  # корень: весь вызов графа
                label, extra = "qa.request", {"question_chars": len((inputs or {}).get("question", "") or "")}
            elif node and node == name:
                label, extra = f"qa.{node}", {}
            else:
                return
            with self._lock:
                # Родитель: ближайший открытый спан выше по цепочке вызовов.
                parent = self._open.get(parent_run_id, {}).get("span_id") if parent_run_id else None
                self._open[run_id] = {"span_id": secrets.token_hex(8), "parent": parent, "name": label,
                                      "start": time.time(), "extra": extra}
        except Exception:  # noqa: BLE001
            pass

    def on_llm_end(self, response, *, run_id, **kwargs):
        """Токены вызова модели: прибавляются к открытому спану узла, который её зовёт.

        Вызов модели идёт внутри узлов ask_model, calculate и review (адаптер models.py), LangGraph
        передаёт ему тот же колбэк. Граф последовательный: открыт один такой узел.
        Берём только счётчики usage_metadata, текст ответа не трогаем.
        """
        try:
            usage: dict = {}
            for generations in response.generations or []:
                for generation in generations:
                    meta = getattr(getattr(generation, "message", None), "usage_metadata", None) or {}
                    for key in ("input_tokens", "output_tokens"):
                        usage[key] = usage.get(key, 0) + int(meta.get(key) or 0)
            if not usage:
                return
            with self._lock:
                span = next((s for s in self._open.values() if s["name"] in ("qa.ask_model", "qa.calculate", "qa.review")), None)
                if span is not None:
                    for key, value in usage.items():
                        span["extra"][key] = span["extra"].get(key, 0) + value
        except Exception:  # noqa: BLE001
            pass

    def on_chain_end(self, outputs, *, run_id, **kwargs):
        self._close(run_id, "ok", outputs if isinstance(outputs, dict) else {})

    def on_chain_error(self, error, *, run_id, **kwargs):
        self._close(run_id, "error", {}, error_code=type(error).__name__)

    # --- Закрытие спана ------------------------------------------------------------

    def _close(self, run_id: UUID, status: str, out: dict, error_code: str | None = None) -> None:
        try:
            with self._lock:
                span = self._open.pop(run_id, None)
            if span is None:
                return
            fields = {"document_id": self.document_id, **span["extra"], **self._fields(span["name"], out)}
            if error_code:
                fields["error_code"] = error_code
            if fields.get("error_code") and status == "ok":
                status = "error"
            self.writer.write(self.trace_id, span["span_id"], span["parent"], span["name"], span["start"],
                              status, **fields)
        except Exception:  # noqa: BLE001
            pass

    def _fields(self, name: str, out: dict) -> dict:
        """Поля спана из того, что вернул узел. Только счётчики, коды и ID."""
        answer = out.get("answer") or {}
        if name == "qa.scope":
            if out.get("error"):
                return {"error_code": "scope_rejected", "http_status": out["error"].get("status")}
            return {"permitted_count": len(out.get("permitted") or [])}
        if name == "qa.retrieve":
            return {"candidate_count": len(out.get("candidates") or []), "candidate_ids": _ids(out.get("candidates")),
                    "blocked": out.get("model_blocked"), "retriever": out.get("retriever"),
                    "fallback": out.get("retriever_fallback")}
        if name == "qa.ask_model":
            return {"provider": self.provider, "model": self.model, "prompt_version": self.prompt_version,
                    "attempt": out.get("model_attempts"), "error_code": out.get("model_error")}
        if name == "qa.verify":
            return {"verified": out.get("verified"), "cited_ids": _ids(out.get("cited"))}
        if name in ("qa.compose", "qa.extract", "qa.finalize", "qa.request"):
            fields = {}
            if answer:
                fields.update(mode=answer.get("mode"), answer_chars=len(answer.get("answer") or ""),
                              cited_ids=_ids(answer.get("citations"), "source_id"))
            if out.get("error"):  # итог с ошибкой для API (устаревшие источники и т. п.)
                fields.update(error_code="answer_rejected", http_status=out["error"].get("status"))
            if name == "qa.request":
                fields["prompt_version"] = self.prompt_version
            return fields
        return {}


class Trace:
    """Трасса вручную: для разбора документа в jobs.py. Корень закрывается в end()."""

    def __init__(self, logger, name: str, **fields: Any):
        self.writer = SpanWriter(logger)
        self.trace_id = secrets.token_hex(16)
        self.root_id = secrets.token_hex(8)
        self.name, self.fields, self.start = name, fields, time.time()

    @contextmanager
    def span(self, name: str, **fields: Any):
        """Дочерний спан корня. Исключение отмечает спан ошибкой и идёт дальше."""
        span_id, start, status, extra = secrets.token_hex(8), time.time(), "ok", dict(fields)
        try:
            yield extra  # тело может дописать поля: with trace.span("read") as f: f["file_count"] = 2
        except BaseException as exc:
            status = "error"
            extra["error_code"] = getattr(exc, "code", None) or type(exc).__name__
            raise
        finally:
            self.writer.write(self.trace_id, span_id, self.root_id, name, start, status, **{**self.fields, **extra})

    def end(self, status: str = "ok", **fields: Any) -> None:
        self.writer.write(self.trace_id, self.root_id, None, self.name, self.start, status, **{**self.fields, **fields})


# --- Просмотрщик -----------------------------------------------------------------


def read_spans(log_dir: Path) -> list[dict]:
    """Все строки-спаны из events.jsonl и его ротаций (старые первыми)."""
    rows: list[dict] = []
    # events.jsonl.3 старше events.jsonl.1, сам events.jsonl новее всех.
    age = {path: int(path.suffix[1:]) if path.suffix[1:].isdigit() else 0 for path in log_dir.glob("events.jsonl*")}
    for path in sorted(age, key=age.get, reverse=True):
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if row.get("event") == "span":
                    rows.append(row)
        except OSError:
            continue
    return rows


def group_traces(rows: list[dict]) -> dict[str, list[dict]]:
    traces: dict[str, list[dict]] = {}
    for row in rows:
        traces.setdefault(row["trace_id"], []).append(row)
    return traces


def _root_start(spans: list[dict]) -> str:
    return min(s.get("start", "") for s in spans)


def render_tree(spans: list[dict]) -> str:
    """Дерево с отступами: имя, длительность, статус и главные поля спана."""
    children: dict[str | None, list[dict]] = {}
    ids = {s["span_id"] for s in spans}
    for s in sorted(spans, key=lambda s: s.get("start", "")):
        parent = s.get("parent_span_id")
        children.setdefault(parent if parent in ids else None, []).append(s)
    lines = [f"trace {spans[0]['trace_id']}"]

    def line(s: dict, depth: int) -> None:
        details = []
        for key in ("attempt", "calls", "provider", "model", "input_tokens", "output_tokens", "retriever", "fallback", "mode", "error_code", "http_status",
                    "blocked", "verified", "embedded_count", "reused_count",
                    "candidate_count", "permitted_count", "question_chars", "answer_chars", "file_count", "span_count"):
            if s.get(key) not in (None, ""):
                details.append(f"{key}={s[key]}")
        for key in ("candidate_ids", "cited_ids"):
            if s.get(key):
                details.append(f"{key}=[{', '.join(s[key])}]")
        mark = "" if s.get("status") == "ok" else f" [{s.get('status')}]"
        lines.append(f"{'  ' * depth}{s['name']}  {s.get('duration_ms', 0)} мс{mark}"
                     + (f"  {' '.join(details)}" if details else ""))
        for child in children.get(s["span_id"], []):
            line(child, depth + 1)

    for root in children.get(None, []):
        line(root, 0)
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m punkt_v2.traces", description="Просмотр трасс v2")
    parser.add_argument("trace_id", nargs="?", help="trace_id (или его начало) либо last")
    parser.add_argument("--list", action="store_true", help="последние 10 трасс")
    parser.add_argument("--data-dir", help="каталог данных v2 (по умолчанию как у сервера)")
    args = parser.parse_args(argv)
    from .settings import Settings

    data_dir = Path(args.data_dir) if args.data_dir else Settings.from_env().resolved_data_dir()
    traces = group_traces(read_spans(data_dir / "logs"))
    ordered = sorted(traces.items(), key=lambda kv: _root_start(kv[1]))
    if args.list:
        for trace_id, spans in ordered[-10:][::-1]:
            root = next((s for s in spans if not s.get("parent_span_id")), spans[0])
            print(f"{trace_id}  {root.get('start', '')[:19]}  {root['name']}  {root.get('duration_ms', 0)} мс  "
                  f"{root.get('status')}  spans={len(spans)}")
        return 0
    if not args.trace_id:
        parser.error("нужен trace_id, last или --list")
    if args.trace_id == "last":
        if not ordered:
            print("Трасс пока нет.", file=sys.stderr)
            return 1
        spans = ordered[-1][1]
    else:
        found = [v for k, v in traces.items() if k.startswith(args.trace_id)]
        if len(found) != 1:
            print("Трасса не найдена." if not found else "Начало trace_id неоднозначно.", file=sys.stderr)
            return 1
        spans = found[0]
    print(render_tree(spans))
    return 0


if __name__ == "__main__":
    sys.exit(main())
