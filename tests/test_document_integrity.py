"""Regression evidence for complete DOCX reading and export provenance."""
import copy
import io
import json
import zipfile

import pytest
from docx import Document
from docx.oxml import OxmlElement

from app.exporting import export_brief, export_report
from app.parsing import parse_file
from test_parsing import assert_geometry


def _control(element):
    control = OxmlElement("w:sdt")
    content = OxmlElement("w:sdtContent")
    element.addprevious(control)
    control.append(content)
    content.append(element)
    return control


def test_docx_content_controls_and_nested_tables_preserve_substantive_text(tmp_path):
    path, output = tmp_path / "controlled.docx", tmp_path / "pages"
    doc = Document()
    doc.add_paragraph("1.1. Начало договора.")
    price = doc.add_paragraph("2.1. Цена договора 987 654 рублей.")
    _control(price._p)
    inline = doc.add_paragraph("3.1. Обязанность: ")
    _control(inline.add_run("передать акт заказчику.")._r)
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "4.1. Условия исполнения"
    outer = table.cell(0, 1)
    outer.text = "Начало ячейки."
    nested = outer.add_table(rows=1, cols=2)
    nested.cell(0, 0).text = "Срок оплаты"
    nested.cell(0, 1).text = "10 календарных дней после акта."
    outer.add_paragraph("Конец ячейки.")
    _control(table._tbl)
    doc.add_paragraph("5.1. Конец договора.")
    doc.save(path)
    result = parse_file(path, "f", "d", output)
    assert_geometry(result, output)
    text = "\n".join(span["text"] for span in result["spans"])
    expected = ["Начало договора.", "Цена договора 987 654 рублей.", "Обязанность: передать акт заказчику.",
                "Условия исполнения", "Начало ячейки.", "Срок оплаты", "10 календарных дней после акта.",
                "Конец ячейки.", "Конец договора."]
    assert all(text.count(value) == 1 for value in expected), text
    assert [text.index(value) for value in expected] == sorted(text.index(value) for value in expected)
    assert any("Вложенные таблицы" in warning for warning in result["warnings"])
    from app.analysis import analyse_document
    analysis = analyse_document(result["spans"], profile="services")
    assert next(f for f in analysis["fields"] if f["key"] == "price")["normalised"]["amount"] == 987654


def test_docx_inserted_paragraph_is_read_as_accepted(tmp_path):
    path = tmp_path / "tracked.docx"
    doc = Document()
    doc.add_paragraph("1.1. Согласованный читаемый основной текст договора.")
    paragraph = doc.add_paragraph("Непринятая новая обязанность.")
    inserted = OxmlElement("w:ins")
    paragraph._p.addprevious(inserted)
    inserted.append(paragraph._p)
    doc.save(path)
    result = parse_file(path, "f", "d", tmp_path / "pages")
    assert "Непринятая новая обязанность." in [s["text"] for s in result["spans"]]
    assert result["source_complete"] and result["source_notes"] == ["docx_changes_accepted"]
    assert any("Разобран текст с принятыми правками" in warning for warning in result["warnings"])


def _document():
    return {"id": "synthetic-export", "title": "Учебный договор", "version": 1, "profile": "services", "party": "client",
            "status": "partial", "files": [], "spans": [], "fields": [], "findings": [], "suggestions": [],
            "messages": [], "questions": [], "notes": "", "analysis": {}, "synthetic": True}


def _read_docx(payload):
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        return archive.read("word/document.xml").decode("utf-8")


@pytest.mark.parametrize("fmt", ["html", "docx"])
def test_full_export_includes_answer_only_law_and_each_historical_snapshot(fmt):
    doc = _document()
    old_norm = {"id": "old-only", "article": "Учебная статья А", "text": "ПРЕЖНИЙ ТЕКСТ НОРМЫ", "source_url": "https://example.invalid/old", "status": "unverified"}
    new_norm = {"id": "new-only", "article": "Учебная статья Б", "text": "ТЕКУЩИЙ ТЕКСТ НОРМЫ", "source_url": "https://example.invalid/new", "status": "unverified"}
    doc["legal_snapshot"] = {"version": "B", "title": "Пакет Б", "norms": [new_norm]}
    doc["messages"] = [{"question": "Текущий вопрос", "answer": "Текущий ответ", "legal_refs": [{"id": "new-only"}]}]
    doc["review_history"] = [{"at": "2026-10-22", "reason": "Правовой пакет изменён", "party": "client", "source_revision": 1,
                              "legal_snapshot": {"version": "A", "title": "Пакет А", "norms": [old_norm]},
                              "messages": [{"question": "Старый вопрос", "answer": "Старый ответ", "legal_refs": ["old-only"]}]}]
    output, _ = export_report(doc, fmt)
    text = _read_docx(output) if fmt == "docx" else output.decode()
    for expected in ("ТЕКУЩИЙ ТЕКСТ НОРМЫ", "ПРЕЖНИЙ ТЕКСТ НОРМЫ", "example.invalid/new", "example.invalid/old", "Старый вопрос", "Старый ответ"):
        assert expected in text
    assert text.index("ТЕКУЩИЙ ТЕКСТ НОРМЫ") < text.index("История решений") < text.index("ПРЕЖНИЙ ТЕКСТ НОРМЫ")


@pytest.mark.parametrize("exporter,formats", [(export_report, ("html", "docx")), (export_brief, ("txt", "html", "docx"))])
def test_legacy_invalid_text_exports_visibly_without_changing_storage(exporter, formats):
    doc = _document()
    doc["notes"] = "До\x00после\ud800конец"
    original = copy.deepcopy(doc)
    for fmt in formats:
        payload, _ = exporter(doc, fmt)
        text = _read_docx(payload) if fmt == "docx" else payload.decode("utf-8")
        assert "До�после�конец" in text and "Исходные сохранённые данные не изменены" in text
    encoded, _ = exporter(doc, "json")
    assert json.loads(encoded)["notes"] == original["notes"]
    assert doc == original
