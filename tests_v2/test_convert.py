"""Приём ODT, RTF и DOC через LibreOffice: конвертация, сигнатуры, ошибки.

Тесты с настоящей конвертацией пропускаются, если LibreOffice не найден.
Первый запуск LibreOffice и RTF от Роструда занимают около минуты.
"""
from __future__ import annotations

import io
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import punkt_v2.convert as convert
from punkt_v2.api import create_app
from punkt_v2.settings import Settings

ROOT = Path(__file__).resolve().parents[1]
ACTIVE = {"queued", "parsing", "analyzing", "cancelling"}
LABOR = ROOT / "data" / "labor"
RAW = ROOT / "data" / "goszakupki" / "raw" / "egov66"
RTF = LABOR / "rostrud_td_bessrochnyj.rtf"
ODT = RAW / "44_gotovye_blyuda_v1.odt"
DOC = RAW / "223_ddd.doc"

needs_office = pytest.mark.skipif(convert.find_soffice() is None, reason="LibreOffice не найден (задайте PUNKT_SOFFICE)")


@pytest.fixture
def server(tmp_path):
    with TestClient(create_app(Settings(data_dir=tmp_path, retriever="legacy")), base_url="http://127.0.0.1") as client:
        client.headers["X-CSRF-Token"] = client.get("/api/health").json()["csrf_token"]
        yield client


def upload(client, path, **form):
    response = client.post("/api/documents", files=[("files", (path.name, path.read_bytes(), "application/octet-stream"))],
                           data=form)
    assert response.status_code == 202, response.text
    return response.json()


def wait(client, identifier, timeout=60):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        doc = client.get(f"/api/documents/{identifier}").json()
        if doc["status"] not in ACTIVE:
            return doc
        time.sleep(0.2)
    raise AssertionError("разбор не закончился")


def ask(client, identifier, question):
    return client.post(f"/api/documents/{identifier}/ask", json={"question": question})


def assert_cited(client, doc, question):
    """Ответ с цитатами из хранилища: текст, пункт и страница совпадают с фрагментом."""
    response = ask(client, doc["id"], question)
    assert response.status_code == 200, response.text
    citations = response.json()["citations"]
    assert citations
    by_id = {s["id"]: s for s in doc["spans"]}
    for citation in citations:
        span = by_id[citation["source_id"]]
        assert (citation["text"], citation["clause"], citation["page"]) == (span["text"], span["clause"], span["page"])
        assert span["file_name"] == doc["files"][0]["name"]
    assert any(c["clause"] for c in citations), "ни у одной цитаты нет номера пункта"


def post(client, name, content):
    return client.post("/api/documents", files=[("files", (name, content, "application/octet-stream"))],
                       data={"profile": "auto", "party": "neutral"})


@needs_office
@pytest.mark.parametrize("source", [ODT, DOC], ids=lambda p: p.suffix)
def test_convert_and_parse_odt_doc(server, source):
    created = upload(server, source, profile="auto", party="neutral")
    assert created["files"][0]["converted_from"] == source.suffix[1:]
    doc = wait(server, created["id"], timeout=240)
    assert doc["status"] == "partial" and doc["spans"]
    assert all(span["file_name"] == source.name for span in doc["spans"])
    note = doc["files"][0]["warnings"][0]
    assert "конвертацией" in note and source.suffix[1:].upper() in note
    original = server.get(f"/api/documents/{doc['id']}/files/{doc['files'][0]['id']}/original")
    assert original.content == source.read_bytes()  # скачивается исходный файл, не копия
    assert_cited(server, doc, "Какой срок оказания услуг или поставки?")


@needs_office
def test_convert_rtf_labor_template(server):
    doc = wait(server, upload(server, RTF, profile="employment", party="employee")["id"], timeout=300)
    assert doc["status"] == "partial" and len(doc["spans"]) > 20
    assert_cited(server, doc, "Какой испытательный срок?")


@pytest.mark.parametrize("name, content", [
    ("a.rtf", b"PK\x03\x04docx inside"),                       # DOCX под видом RTF
    ("a.rtf", b"plain text, not rtf"),
    ("a.doc", b"{\rtf1 rtf under doc name}"),
    ("a.odt", b"{\rtf1 not a zip}"),
    ("a.odt", None),                                          # ZIP без ODF mimetype (настоящий DOCX)
    ("a.pages", b"plain text, not a zip"),
    ("a.pages", None),                                        # ZIP без Index/Document.iwa
])
def test_wrong_signature_gives_415(server, name, content):
    if content is None:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("word/document.xml", "<x/>")
        content = buffer.getvalue()
    response = post(server, name, content)
    assert response.status_code == 415, response.text
    assert response.json()["detail"]["code"] == "invalid_signature"
    assert server.get("/api/documents").json()["documents"] == []  # ничего не сохранилось


def test_odt_mimetype_must_match(tmp_path):
    path = tmp_path / "x.odt"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet")
    with pytest.raises(convert.ConversionError) as caught:
        convert.check_signature(path, ".odt")
    assert caught.value.status == 415


def test_missing_libreoffice_gives_clear_error(server, monkeypatch):
    monkeypatch.setattr(convert, "find_soffice", lambda: None)
    response = post(server, "a.rtf", RTF.read_bytes()[:2000])
    assert response.status_code == 503
    detail = response.json()["detail"]
    assert detail["code"] == "libreoffice_missing" and "установите" in detail["message"].lower()
    assert server.get("/api/documents").json()["documents"] == []


def test_explicit_soffice_path_is_not_replaced(monkeypatch, tmp_path):
    monkeypatch.setenv("PUNKT_SOFFICE", str(tmp_path / "нет-такого" / "soffice.exe"))
    assert convert.find_soffice() is None


@needs_office
def test_timeout_kills_converter(tmp_path):
    with pytest.raises(convert.ConversionError) as caught:
        convert.convert_to_docx(ODT, ".odt", tmp_path / "out.docx", timeout=0.05)
    assert caught.value.status == 504 and caught.value.code == "conversion_timeout"
    assert not (tmp_path / "out.docx").exists()


@needs_office
def test_convert_does_not_leave_temp_dirs(tmp_path, monkeypatch):
    # Профиль LibreOffice добавляет к пути около 140 знаков, и от временной папки длиннее примерно 110 он не запускается.
    # Папка pytest бывает длиннее, системная (её берёт программа) около 50, поэтому здесь тоже системная.
    with tempfile.TemporaryDirectory(prefix="ptc-") as short:
        monkeypatch.setattr(convert.tempfile, "tempdir", short)
        convert.convert_to_docx(ODT, ".odt", tmp_path / "out.docx")
        assert (tmp_path / "out.docx").stat().st_size > 1000
        assert list(Path(short).iterdir()) == []


# --- Pages (задача 1.10) ------------------------------------------------------------------

def fake_pages(path: Path) -> Path:
    """ZIP с маркером Pages 2013+; настоящего документа Pages в открытых данных нет."""
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("Index/Document.iwa", b"\x00")
        archive.writestr("preview.jpg", b"\xff\xd8")
    return path


def test_pages_signature(tmp_path):
    convert.check_signature(fake_pages(tmp_path / "td.pages"), ".pages")   # не бросает
    assert ".pages" in convert.CONVERTIBLE


def test_pages_upload_warns_about_numbering(server, monkeypatch, tmp_path):
    """Конвертация подменена копией DOCX: проверяем приём .pages и оговорку о нумерации."""
    import punkt_v2.api as api
    source = LABOR / "rostrud_td_distancionnyj.docx"
    monkeypatch.setattr(api, "convert_to_docx", lambda original, suffix, destination: destination.write_bytes(source.read_bytes()))
    path = fake_pages(tmp_path / "td.pages")
    created = upload(server, path, profile="auto", party="neutral")
    assert created["files"][0]["converted_from"] == "pages"
    doc = wait(server, created["id"])
    warnings = doc["files"][0]["warnings"]
    assert "PAGES" in warnings[0] and warnings[1] == convert.PAGES_NOTE and "PDF-экспорт" in warnings[1]
    original = server.get(f"/api/documents/{doc['id']}/files/{doc['files'][0]['id']}/original")
    assert original.content == path.read_bytes()


@needs_office
def test_broken_pages_gives_clear_error(server, tmp_path):
    response = post(server, "td.pages", fake_pages(tmp_path / "td.pages").read_bytes())
    assert response.status_code == 422 and response.json()["detail"]["code"] == "conversion_failed"
    assert server.get("/api/documents").json()["documents"] == []


def test_external_programs_get_no_credentials(tmp_path, monkeypatch):
    """Ни LibreOffice, ни процесс разбора не видят ключей облака; остальное окружение на месте."""
    names = ("AITUNNEL_KEY", "NEURAL_DEEP_API_KEY", "PUNKT_LLM_API_KEY", "HF_TOKEN")
    for name in names:
        monkeypatch.setenv(name, "secret-value")
    seen = {}

    class FakeOffice:
        returncode = 1

        def __init__(self, command, **options):
            seen.update(options.get("env") or convert.os.environ)

        def communicate(self, timeout=None):
            return b"", b""
    source = tmp_path / "a.rtf"
    source.write_bytes(b"{\\rtf1 a}")
    with monkeypatch.context() as patch:
        patch.setattr(convert, "find_soffice", lambda: tmp_path / "soffice.exe")
        patch.setattr(convert.subprocess, "Popen", FakeOffice)
        with pytest.raises(convert.ConversionError):
            convert.convert_to_docx(source, ".rtf", tmp_path / "a.docx")
    assert not set(names) & set(seen) and "PATH" in {name.upper() for name in seen}

    from app import parsing
    left = {}

    class Pipe:
        def send(self, message):
            left.setdefault("env", dict(parsing.os.environ))

        def close(self):
            pass
    # Чтение идёт прямо в процессе тестов: предел памяти 2 ГБ остался бы на все следующие тесты, и сканам её не хватает.
    monkeypatch.setitem(sys.modules, "resource", None)
    monkeypatch.setattr(parsing.os, "setsid", lambda: None, raising=False)
    monkeypatch.setattr(parsing.os, "environ", dict(parsing.os.environ))
    parsing._parse_worker(str(tmp_path / "нет.txt"), ".txt", "f", "d", str(tmp_path), dict(parsing.PARSER_LIMITS), Pipe())
    assert left["env"] and not set(names) & set(left["env"])
