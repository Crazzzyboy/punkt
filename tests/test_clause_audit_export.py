"""Every report format carries the same complete clause assessment evidence."""
import io
import json
from docx import Document
import pytest
from app.exporting import export_report


def fixture():
    return {"id": "d", "title": "Synthetic", "version": 1, "files": [], "spans": [], "analysis": {}, "clause_audit": {
        "counts": {"total": 2, "substantive": 1, "processed": 1, "unreviewed": 0, "conflicts": 1, "needs_documents": 0},
        "snapshot": {"edition_date": "2026-09-01", "assessment_date": "2026-10-22", "content_hash": "corpus-hash", "effective_from": "2026-09-01", "effective_until_exclusive": "2027-03-01"},
        "limitations": ["Search scope limited"], "legal_review_limitations": [{"message": "Tail uncertain"}],
        "items": [{"id": "heading", "label": "Heading", "text": "Heading text", "status": "structural", "assessments": []},
                  {"id": "clause", "label": "Clause 7.3", "text": "Employer may withhold penalty", "source_ids": [], "status": "possible_conflict", "assessments": [
                      {"explanation": "Model assessment", "contract_quote": "withhold penalty", "evidence": [{"article": "137", "title": "Withholding", "quote": "Only in prescribed cases", "url": "https://example.test/137", "sha256": "article-hash"}]}]}], "_cache": {"private-cache": True}}}


@pytest.mark.parametrize("fmt", ["json", "html", "docx"])
def test_all_export_formats_include_all_clauses_quotes_edition_and_limits(fmt):
    data, mime = export_report(fixture(), fmt)
    if fmt == "docx": text = "\n".join(p.text for p in Document(io.BytesIO(data)).paragraphs)
    else: text = data.decode()
    for value in ["Heading text", "Clause 7.3", "Employer may withhold penalty", "Model assessment", "Only in prescribed cases", "2026-09-01", "2026-10-22", "Search scope limited", "Tail uncertain", "https://example.test/137", "corpus-hash", "article-hash"]:
        assert value in text
    assert "private-cache" not in text
    if fmt == "json": assert len(json.loads(text)["clause_audit"]["items"]) == 2


@pytest.mark.parametrize("fmt", ["json", "html", "docx"])
def test_scope_and_incomplete_passes_are_visible_without_provisional_verdict(fmt):
    doc = fixture(); item = doc["clause_audit"]["items"][1]
    item.update(status="unreviewed", assessments=[], evidence_scope=[{"chunk_id": "chunk", "selected_articles": ["80", "87"], "method": "full_article_passes_then_selected_paragraph_synthesis", "state": "planned", "passes_completed": 1, "passes_planned": 2}], errors=["invalid_evidence_pass"])
    data, _ = export_report(doc, fmt)
    text = "\n".join(p.text for p in Document(io.BytesIO(data)).paragraphs) if fmt == "docx" else data.decode()
    if fmt == "json":
        assert json.loads(text)["clause_audit"]["items"][1]["evidence_scope"][0]["selected_articles"] == ["80", "87"]
    else:
        assert "Выбранные статьи: 80, 87" in text
        assert "1 из 2" in text and "Совместная оценка не завершена" in text
        assert "Предварительный отбор" in text
    assert "no_issue_in_this_article" not in text


@pytest.mark.parametrize("fmt", ["html", "docx"])
def test_frozen_secondary_https_publisher_is_labelled_without_invented_article_anchor(fmt):
    doc = fixture(); url = "https://publisher.example/saved-edition"
    doc["clause_audit"]["snapshot"]["crosscheck"] = {"url": url}
    data, _ = export_report(doc, fmt)
    text = "\n".join(p.text for p in Document(io.BytesIO(data)).paragraphs) if fmt == "docx" else data.decode()
    assert url in text and "Другой издатель · источник сверки (HTTPS)" in text
    assert "В оглавлении выберите статью 137" in text
    assert "не удостоверяет актуальность" in text
    assert "https://example.test/137" in text
    assert url + "#" not in text


@pytest.mark.parametrize("url", [None, "http://publisher.example/code", "javascript:alert(1)", "https://user:pass@publisher.example/code"])
def test_legacy_or_unsafe_secondary_metadata_does_not_create_publisher_link(url):
    doc = fixture(); doc["clause_audit"]["snapshot"]["crosscheck"] = {"url": url}
    data, _ = export_report(doc, "html")
    assert "Другой издатель · источник сверки (HTTPS)" not in data.decode()


@pytest.mark.parametrize("fmt", ["json", "html", "docx"])
def test_condition_candidates_preserve_full_quotes_without_duplicate_human_quote(fmt):
    doc = fixture(); assessment = doc["clause_audit"]["items"][1]["assessments"][0]
    assessment["evidence"][0].update(paragraph_id="P1", quote="Rule and condition together")
    same = dict(assessment["evidence"][0], is_candidate=True, applicability="not_established", provenance="cited_article_conditional_text")
    other = dict(same, article="138", paragraph_id="P2", quote="Separate conditional limit in full", sha256="condition-hash", url="https://example.test/138")
    assessment.update(exception_evidence=[same,other], exception_search_complete=False)
    data, _ = export_report(doc, fmt)
    text = "\n".join(p.text for p in Document(io.BytesIO(data)).paragraphs) if fmt == "docx" else data.decode()
    if fmt == "json":
        result = json.loads(text)["clause_audit"]["items"][1]["assessments"][0]
        assert result["exception_search_complete"] is False and result["exception_evidence"] == [same,other]
    else:
        assert text.count("Rule and condition together") == 1
        assert "Условия и возможные исключения" in text and "не является исчерпывающим" in text
    assert "Separate conditional limit in full" in text and "condition-hash" in text and "https://example.test/138" in text


def test_archived_condition_candidates_keep_original_edition_and_source():
    doc = fixture(); old = fixture()["clause_audit"]
    old["snapshot"].update(edition_date="2025-09-01", content_hash="old-corpus")
    old["items"][1]["assessments"][0].update(exception_search_complete=False, exception_evidence=[{"article":"99","paragraph_id":"P12","title":"Old title","quote":"Historical conditional cap","url":"https://example.test/old99","sha256":"old-condition-hash","is_candidate":True,"applicability":"not_established","provenance":"validated_map_exception_ids"}])
    doc["review_history"] = [{"at":"2026-10-22","reason":"Old edition","party":"employee","source_revision":1,"clause_audit":old}]
    data, _ = export_report(doc, "html"); text = data.decode()
    for value in ["2025-09-01","Historical conditional cap","https://example.test/old99","old-condition-hash","old-corpus"]: assert value in text


def test_legacy_assessment_without_candidate_metadata_still_has_qualified_notice():
    data, _ = export_report(fixture(), "html")
    assert "не является исчерпывающим" in data.decode()


@pytest.mark.parametrize("fmt", ["html", "docx", "json"])
@pytest.mark.parametrize("primary_model,primary_provider,primary_marker", [
    ("PRIMARY_MODEL", "PRIMARY_PROVIDER", "PRIMARY_LOCAL_AUDIT_MARKER"),
    ("gpt-6.1-sol", "codex-independent", "PRIMARY_SOL_AUDIT_MARKER"),
])
def test_export_scope_matches_primary_human_report_and_public_technical_fields(fmt, primary_model, primary_provider, primary_marker):
    doc = fixture()
    doc.update(updated_at="2026-10-27T10:00:00Z", notes="PERSONAL_NOTE_MARKER",
               messages=[{"question": "Ordinary question", "answer": "QWEN_ANSWER_MARKER"}],
               _sol_report={"executive_summary": "SOL_REPORT_MARKER"},
               _sol_messages=[{"answer": "SOL_ANSWER_MARKER"}],
               clause_audit_variants={"qwen_quality": {"items": [{"text": "PUBLIC_VARIANT_MARKER"}], "_private": "PRIVATE_VARIANT_MARKER"}},
               _clause_audit_variants={"qwen": {"items": [{"text": "PRIVATE_VARIANT_MARKER"}]}})
    doc["clause_audit"]["context"] = {"model": primary_model, "provider": primary_provider, "source_revision": 4}
    doc["clause_audit"]["items"][1]["text"] = primary_marker
    old = fixture()["clause_audit"]
    old["items"][0]["text"] = "HISTORY_REPORT_MARKER"
    doc["review_history"] = [{"at": "2026-10-26", "reason": "Synthetic", "party": "employee", "source_revision": 3,
                              "clause_audit": old, "messages": [{"answer": "HISTORY_ANSWER_MARKER"}]}]
    data, _ = export_report(doc, fmt)
    text = "\n".join(p.text for p in Document(io.BytesIO(data)).paragraphs) if fmt == "docx" else data.decode()
    for included in ("PERSONAL_NOTE_MARKER", "QWEN_ANSWER_MARKER", "HISTORY_REPORT_MARKER", "HISTORY_ANSWER_MARKER", "Heading text"):
        assert included in text
    for excluded in ("SOL_REPORT_MARKER", "SOL_ANSWER_MARKER", "PRIVATE_VARIANT_MARKER"):
        assert excluded not in text
    assert primary_marker in text
    assert primary_model in text and primary_provider in text
    if fmt == "json":
        assert json.loads(text)["clause_audit_variants"]["qwen_quality"]["items"][0]["text"] == "PUBLIC_VARIANT_MARKER"
    else:
        assert "PUBLIC_VARIANT_MARKER" not in text
        assert "Основной сохранённый отчёт ТК РФ" in text
        assert "Другие варианты ТК РФ, отдельный отчёт Sol и его чат не входят" in text
        assert "ответы локального сервиса" in text
        assert "Включает личные заметки" in text
        assert "Редакция исходного текста: 4" in text
        assert "2026-10-27T10:00:00Z" in text
