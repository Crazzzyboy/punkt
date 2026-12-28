"""Документ в хранилище и его вид для интерфейса.

Формат записи app/storage.py (schema_version=1). Поля с подчёркиванием (_path,
_chat_draft…) наружу не уходят: их отрезает public() из app/exporting.py.
"""
from __future__ import annotations

import hashlib
import json

from app.analysis import OCR_WARNING, _INJECTION, describe_edit_changes, missing_key_fields, missing_key_text
from app.brief import build_brief, visible_findings
from app.exporting import public
from app.review_history import legal_snapshot_hash
from app.risk_help import risk_help
from app.source_coverage import ocr_text_reviewed, ocr_unconfirmed, present_source_coverage
from app.storage import now

from . import more_risks
from .risks import counterparty_question, rule_for_other_side, shown_title
from .source_marks import clean_saved

# Пока идёт разбор, вопрос и экспорт недоступны; интерфейс опрашивает документ.
ACTIVE_STATUSES = {"queued", "parsing", "analyzing", "cancelling"}


def new_document(identifier: str, *, profile: str, party: str, synthetic: bool = False,
                 parent: dict | None = None) -> dict:
    """Пустая запись документа до разбора."""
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


def shown_document(doc: dict) -> dict:
    """Документ, каким его видят страница и выгрузки. Хранилище не меняется.

    У каждого замечания есть вопрос контрагенту (question). Замечание правил об одностороннем изменении условий не
    видит сторона, у которой это право (risks.rule_for_other_side). «Не все ключевые условия найдены» правила
    пишут до модели: после неё список берётся из тех же полей, что «Главное в договоре», а если всё
    нашлось, замечания нет. Запись, её id, решение и заметка остаются прежними.
    more_risks: блок «Ещё стоит прочитать» для выбранной стороны, если поиск запускали (more_risks.view).
    """
    doc = clean_saved(doc)
    reviewed = {s["id"] for s in doc.get("spans", []) if ocr_text_reviewed(s)}
    unsure = {s["id"] for s in doc.get("spans", []) if ocr_unconfirmed(s)}
    analysis = doc.get("analysis", {})
    warnings = analysis.get("warnings", [])
    if unsure or (reviewed and OCR_WARNING in warnings):
        note = ("Модель не проверила неподтверждённые фрагменты скана. Сверьте текст с оригиналом и повторите разбор."
                if unsure else "Текст скана подтверждён. Повторите разбор, чтобы учесть его в условиях и рисках.")
        doc["analysis"] = {**analysis, "warnings": [w for w in warnings if w != OCR_WARNING] + [note]}
    if unsure:
        # В старых разборах неподтверждённую сумму могли сохранить как расхождение.
        doc["fields"] = [{**f, "other_sums": [i for i in f["other_sums"] if i not in unsure]} if f.get("other_sums") else f
                         for f in doc["fields"]]
    profile = doc.get("profile", "")
    missing = missing_key_fields(doc.get("fields", []), profile)
    findings = []
    for finding in doc.get("findings", []):
        if (finding.get("rule_id") == "ocr_review" and set(finding.get("source_ids", [])) <= reviewed
                and not finding.get("note") and finding.get("status", "open") == "open"):
            continue
        if finding.get("rule_id") == "missing_key_term":
            if not missing:
                continue
            finding = {**finding, "explanation": missing_key_text(missing)}
        if rule_for_other_side(finding, doc.get("spans", []), profile, doc.get("party", "")):
            continue
        findings.append({**finding, "title": shown_title(finding, profile), "question": counterparty_question(finding, profile, missing)})
    history = [{**review, "findings": [{**f, "title": shown_title(f, review.get("profile", ""))} for f in review.get("findings", [])]}
               for review in doc.get("review_history", [])]
    more = more_risks.view(doc, visible_findings(findings))
    return {**doc, "findings": findings, **({"review_history": history} if history else {}), **({"more_risks": more} if more else {})}


def present_document(doc: dict) -> dict:
    """Документ целиком для интерфейса.

    Поля удалённого подробного интерфейса отдаются пустыми: sol_report, sol_messages.
    """
    doc = shown_document(doc)
    result = public(present_source_coverage(doc))
    result["spans"] = [{**public(span), "text_reviewed": ocr_text_reviewed(span),
                        # Пункт с обращением к ИИ в условия, риски и ответы не входит: страница просит прочитать его самому.
                        **({"addressed_to_ai": True} if _INJECTION.search(span.get("text") or "") else {})}
                       for span in doc.get("spans", [])]
    result["brief"] = build_brief(doc)
    result["chat_draft"] = public(doc.get("_chat_draft", {}))
    result["edit_tokens"] = document_tokens(doc)
    result["findings"] = [present_finding(f, doc) for f in doc.get("findings", [])]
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
