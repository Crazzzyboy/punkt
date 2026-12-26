"""Every report format carries the same complete clause assessment evidence."""
import io
import json
from datetime import datetime, timezone
from docx import Document
import pytest
from app.exporting import export_brief, export_report, local_time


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
    ("SECOND_MODEL", "SECOND_PROVIDER", "PRIMARY_SECOND_AUDIT_MARKER"),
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
        assert "отчёт Sol" not in text and "локального сервиса" not in text
        assert "ответы на вопросы по договору" in text
        assert "Включает личные заметки" in text
        assert "Редакция исходного текста: 4" in text
        assert "2026-10-27T10:00:00Z" not in text
        assert local_time("2026-10-27T10:00:00Z") in text


def test_local_time_prints_computer_time_and_keeps_what_is_not_a_date():
    moment = datetime(2026, 12, 24, 1, 41, 46, tzinfo=timezone.utc)
    assert local_time("2026-12-24T01:41:46+00:00") == moment.astimezone().strftime("%d.%m.%Y, %H:%M")
    for value in ("2026-10-26", "", None, "—", "не дата"):
        assert local_time(value) == value


@pytest.mark.parametrize("fmt", ["html", "docx"])
def test_full_report_says_nothing_about_functions_the_program_does_not_have(fmt):
    doc = {"id": "d", "title": "Договор", "version": 1, "updated_at": "2026-12-24T01:41:46+00:00"}
    data, _ = export_report(doc, fmt)
    text = "\n".join(p.text for p in Document(io.BytesIO(data)).paragraphs) if fmt == "docx" else data.decode()
    for absent in ("Sol", "ТК РФ", "Предложения изменений", "Правовые источники", "локальн", "2026-12-24T"):
        assert absent not in text
    assert local_time(doc["updated_at"]) in text
    assert json.loads(export_report(doc, "json")[0])["updated_at"] == doc["updated_at"]


def checked_by_model(risks="done", fields="done"):
    """Документ, где условия и риски проверила модель (как его пишет punkt_v2/jobs.py)."""
    rules_only = ("Выполнены детерминированные извлечение и правила. Локальная LLM не использовалась; "
                  "семантическая проверка не завершена.")
    basis = "Срок испытания не может превышать трёх месяцев (ч. 5 ст. 70 ТК РФ)."
    model = {"id": "model:probation", "title": "Испытание длиннее", "severity": "high", "status": "open", "found_by": "model",
             "explanation": "Дольше ждать защиты.", "action": "Можно ли сократить?", "legal_refs": ["ч. 5 ст. 70 ТК РФ"],
             "legal_basis": basis}
    rules = {"id": "r1", "title": "Замечание правил", "severity": "high", "status": "open", "found_by": "rules",
             "superseded_by": "model:probation"}
    limits = ["Актуальная применимая редакция правовых норм не подтверждена; ответ ограничен текстом договора."]
    return {"id": "d", "title": "Договор", "version": 1, "files": [], "spans": [], "profile": "employment",
            "analysis": {"mode": "rules", "warnings": [rules_only, "Риски по списку тем проверила модель."],
                         "fields_model": {"state": fields}, "risks_model": {"state": risks}},
            "findings": [model, rules],
            "messages": [{"question": "Что с премией?", "answer": "Премия возможна.", "mode": "llm", "citations": [],
                          "limitations": [*limits, "Модель отметила недостаточность данных для полного ответа."]}]}


def docx_of(doc, export=export_report):
    return "\n".join(p.text for p in Document(io.BytesIO(export(doc, "docx")[0])).paragraphs)


def test_reports_agree_that_the_model_checked_the_contract():
    doc = checked_by_model()
    full, brief = docx_of(doc), docx_of(doc, export_brief)
    for text in (full, brief):
        assert "правила и модель (условия и риски)" in text and "Риски по списку тем проверила модель." in text
        assert "без модели" not in text and "LLM" not in text and "Замечание правил" not in text
    assert "Что говорит закон: Срок испытания не может превышать трёх месяцев (ч. 5 ст. 70 ТК РФ)." in full
    assert "Правовая ссылка" not in full
    assert "Ответ неполный: проверьте цитаты ниже." in full and "Актуальная применимая редакция" not in full
    # Решение человека по замечанию правил не теряется, даже если модель нашла то же самое.
    doc["findings"][1]["note"] = "моя заметка"
    assert "Заметка пользователя: моя заметка" in docx_of(doc)


@pytest.mark.parametrize("risks, fields, words", [
    ("done", "failed", "правила и модель (риски)"), ("pending", "pending", "правила, модель ещё проверяет договор"),
    ("failed", "interrupted", "правила, без модели")])
def test_report_mode_follows_model_steps(risks, fields, words):
    text = docx_of(checked_by_model(risks, fields))
    assert f"Режим: {words}." in text
    assert ("Условия и замечания найдены правилами, без модели." in text) == (words == "правила, без модели")


@pytest.mark.parametrize("fmt", ["html", "docx"])
def test_full_report_prints_words_not_codes_and_each_edit_once(fmt):
    edit = {"status": "proposed", "original": "3.3. Премия.", "proposed": "3.3. Премия.\n\nПриложение прилагается.",
            "rationale": "Шаблон. Локальная модель не использовалась для этого варианта."}
    finding = {"title": "Испытание", "severity": "high", "status": "open", "legal_refs": ["ч. 5 ст. 70 ТК РФ"]}
    doc = {"id": "d", "title": "Договор", "version": 1,
           "fields": [{"label": "Оклад", "value": "1", "status": "found"},
                      {"label": "Цена", "value": "", "status": "not_applicable"},
                      {"label": "Срок", "value": "?", "status": "unclear", "fill": "blank"},
                      {"label": "Иное", "value": "x", "status": "new_code"}],
           "findings": [finding, {**finding, "severity": "odd", "status": "odd"}],
           "suggestions": [edit, {**edit, "id": "second"}]}
    data, _ = export_report(doc, fmt)
    text = "\n".join(p.text for p in Document(io.BytesIO(data)).paragraphs) if fmt == "docx" else data.decode()
    for word in ("Оклад: 1 — Найдено", "Не применимо", "В шаблоне не заполнено", "Иное: x — не указано",
                 "Важно · решение: Ещё не решил", "Статус: предложено, ещё не принято", "Это шаблон, а не ответ модели."):
        assert word in text
    for code in ("high", "[found]", "not_applicable", "new_code", "odd", "proposed", "Локальная модель",
                 "Правовые источники"):
        assert code not in text.split("</style>")[-1]
    assert text.count("Добавлено: Приложение прилагается.") == 1


def test_stored_service_phrases_are_reworded_only_in_readable_reports():
    warning = "Выполнены детерминированные извлечение и правила. Локальная LLM не использовалась; семантическая проверка не завершена."
    no_model = "Модель в v2 пока не подключена: условия и замечания найдены правилами, ответы строятся извлечением."
    doc = {"id": "d", "title": "Договор", "version": 1,
           "analysis": {"warnings": [warning, no_model]},
           "fields": [{"label": "Предмет", "value": "Не найдено в распознанном тексте", "status": "missing"}]}
    text = export_report(doc, "html")[0].decode()
    assert "LLM" not in text and "v2" not in text and text.count("найдены правилами, без модели") == 1
    assert "Предмет: не найдено в тексте<" in text
    assert warning in json.loads(export_report(doc, "json")[0])["analysis"]["warnings"]
