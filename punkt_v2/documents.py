"""Документ в хранилище и его вид для интерфейса app/static.

Формат записи app/storage.py (schema_version=1), его читает JS обоих
интерфейсов. Поля с подчёркиванием (_path, _chat_draft…) наружу не уходят: их
отрезает public() из app/exporting.py.

Функции токенов правки повторяют app/main.py (edit_tokens, document_tokens,
review_tokens): сам app/main.py на Windows не импортируется (тянет fcntl).
"""
from __future__ import annotations

import hashlib
import json

from app.analysis import describe_edit_changes
from app.brief import build_brief
from app.exporting import public
from app.review_history import legal_snapshot_hash
from app.risk_help import risk_help
from app.source_coverage import ocr_text_reviewed, present_source_coverage
from app.storage import now

# Пока идёт разбор, вопрос и экспорт недоступны; интерфейс опрашивает документ.
ACTIVE_STATUSES = {"queued", "parsing", "analyzing", "cancelling"}


def new_document(identifier: str, *, profile: str, party: str, synthetic: bool = False,
                 parent: dict | None = None) -> dict:
    """Пустая запись документа до разбора (как в app/main.py:ingest)."""
    return {"schema_version": 1, "id": identifier, "title": "Новый договор", "created_at": now(), "updated_at": now(),
            "version": (parent["version"] + 1) if parent else 1, "parent_id": parent["id"] if parent else None,
            "profile": profile, "party": party, "status": "error", "error_code": "queue_not_started",
            "stage": "Файлы сохранены. Разбор ещё не поставлен в очередь.", "progress": {"done": 0, "total": 1},
            "files": [], "spans": [], "fields": [], "findings": [], "suggestions": [], "coverage": {}, "analysis": {},
            "notes": "", "questions": [], "messages": [], "source_revision": 1, "corrections": [],
            "synthetic": synthetic}


def edit_tokens(value: dict, defaults: dict, context: object) -> dict:
    """Непрозрачный токен на каждое поле: хеш (контекст, имя поля, значение).

    Интерфейс присылает токен поля, которое видел; не совпал → кто-то изменил
    поле раньше (другое окно), и сервер отвечает 409 вместо тихой перезаписи.
    """
    return {key: hashlib.sha256(json.dumps([context, key, value.get(key, default)], ensure_ascii=False,
                                           sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            for key, default in defaults.items()}


def document_tokens(doc: dict) -> dict:
    return edit_tokens({**doc, "chat_draft": doc.get("_chat_draft", {})},
                       {"title": "", "profile": "auto", "party": "neutral", "notes": "", "questions": [],
                        "chat_draft": {}}, doc["id"])


def analysis_context(doc: dict) -> list:
    return [doc["id"], doc.get("source_revision"), doc.get("profile"), doc.get("party"),
            doc.get("run_id"), legal_snapshot_hash(doc.get("legal_snapshot")),
            doc.get("clause_audit", {}).get("context")]


def review_tokens(value: dict, doc: dict, *, suggestion: bool = False) -> dict:
    context = [*analysis_context(doc), value["id"]]
    if suggestion:
        context += [value.get("original"), value.get("proposed")]
    defaults = {"status": "proposed", "custom_text": None} if suggestion else {"status": "open", "note": ""}
    return edit_tokens(value, defaults, context)


def doc_summary(doc: dict) -> dict:
    """Строка списка документов (GET /api/documents)."""
    doc = present_source_coverage(doc)
    keys = ("id", "title", "created_at", "updated_at", "version", "parent_id", "profile", "party", "status",
            "stage", "synthetic")
    return {**{k: doc.get(k) for k in keys}, "file_count": len(doc.get("files", [])),
            "finding_count": len(doc.get("findings", []))}


def _present_suggestion(suggestion: dict, doc: dict) -> dict:
    result = {**public(suggestion), "edit_tokens": review_tokens(suggestion, doc, suggestion=True)}
    custom = suggestion.get("status") == "custom"
    proposed = suggestion.get("custom_text") if custom else suggestion.get("proposed")
    if proposed:
        numeric = "not_checked" if custom else suggestion.get("change_review", {}).get("numeric_preservation",
                                                                                         "not_checked")
        result["change_review"] = describe_edit_changes(suggestion.get("original") or "", proposed,
                                                        numeric_preservation=numeric)
    else:
        result.pop("change_review", None)
    return result


def present_finding(finding: dict, doc: dict) -> dict:
    """Замечание для интерфейса: с токенами правки решения и заметки и подсказкой risk_help."""
    return {**public(finding), "edit_tokens": review_tokens(finding, doc), "help": risk_help(finding, doc)}


def present_document(doc: dict) -> dict:
    """Документ целиком для интерфейса (как app/main.py:present_document).

    Экраны, которых в v2 пока нет, получают пустые значения: отчёт Sol null,
    его чат пустой, аудита ТК РФ нет (поле clause_audit отсутствует).
    """
    result = public(present_source_coverage(doc))
    result["spans"] = [{**public(span), "text_reviewed": ocr_text_reviewed(span)} for span in doc.get("spans", [])]
    result["brief"] = build_brief(doc)
    result["chat_draft"] = public(doc.get("_chat_draft", {}))
    result["edit_tokens"] = document_tokens(doc)
    # Замечание «Нужно подтвердить распознанный текст» не показываем, когда человек подтвердил все его фрагменты.
    reviewed = {s["id"] for s in doc.get("spans", []) if ocr_text_reviewed(s)}
    result["findings"] = [present_finding(f, doc) for f in doc.get("findings", [])
                          if not (f.get("rule_id") == "ocr_review" and set(f.get("source_ids", [])) <= reviewed)]
    result["suggestions"] = [_present_suggestion(s, doc) for s in doc.get("suggestions", [])]
    result["sol_report"] = None
    result["sol_messages"] = []
    result.pop("clause_audit", None)
    return result


def etag_matches(condition: str, etag: str) -> bool:
    """Совпал ли ETag из If-None-Match (список через запятую, W/ допускается)."""
    if condition.strip() == "*":
        return True
    return any(item.strip().removeprefix("W/") == etag for item in condition.split(",") if item.strip())
