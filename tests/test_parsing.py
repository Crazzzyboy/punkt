"""Real-format parser and Tesseract output-protocol regressions."""
from pathlib import Path
import sys
import threading
import time
import zipfile

import pytest
from PIL import Image, ImageDraw, ImageFont
from docx import Document
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.pdfencrypt import StandardEncryption

from app.parsing import PARSER_LIMITS, ParseCancelled, ParseError, _find_font, ocr_status, parse_file


def make_pdf(path, pages=1, encrypted=False):
    pdfmetrics.registerFont(TTFont("FixtureFont", _find_font()))
    pdf = canvas.Canvas(str(path), pagesize=(600, 800), encrypt=StandardEncryption("secret") if encrypted else None)
    for number in range(pages):
        pdf.setFont("FixtureFont", 14)
        pdf.drawString(60, 700, "3.1. Размер оклада составляет 120 000 рублей в месяц.")
        pdf.drawString(60, 660, "3.2. Премия зависит от достижения показателей.")
        pdf.showPage()
    pdf.save()


def assert_geometry(result, output):
    assert result["pages"] == len(result["page_sizes"])
    for page, dimensions in enumerate(result["page_sizes"], 1):
        with Image.open(output / f"page-{page}.png") as image:
            assert list(image.size) == dimensions
    for span in result["spans"]:
        x0, y0, x1, y1 = span["bbox"]
        assert 0 <= x0 < x1 <= 1
        assert 0 <= y0 < y1 <= 1
        assert span["original_text"] == span["text"]
        assert span["revision"] == 1
        assert span["parse_revision"] == 1
        assert span["page_index"] == span["page"] - 1
        assert span["printed_page_label"] is None


def test_native_pdf_cyrillic_geometry(tmp_path):
    path, output = tmp_path / "contract.pdf", tmp_path / "pages"
    make_pdf(path)
    events = []
    result = parse_file(path, "f1", "d1", output, progress=lambda *event: events.append((threading.get_ident(), event)))
    assert_geometry(result, output)
    assert all(span["method"] == "pdf_text" for span in result["spans"])
    salary = next(span for span in result["spans"] if span["clause"] == "3.1")
    assert "120 000" in salary["text"]
    assert abs(salary["bbox"][0] - .1) < .002
    assert .10 < salary["bbox"][1] < .14
    assert events and all(item[0] == threading.get_ident() for item in events)
    with Image.open(output / "page-1.png") as image:
        box = tuple(round(value * image.size[index % 2]) for index, value in enumerate(salary["bbox"]))
        crop = image.crop(box).convert("L")
        assert crop.getextrema()[0] < 40, "Citation must cover visible ink"


def test_docx_table_and_reading_copy(tmp_path):
    path, output = tmp_path / "contract.docx", tmp_path / "pages"
    document = Document()
    document.add_paragraph("1.1. Договор возмездного оказания услуг.")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Условие"
    table.cell(0, 1).text = "Значение"
    table.cell(1, 0).text = "3.1. Цена договора"
    table.cell(1, 1).text = "180 000 рублей"
    document.add_paragraph("5.1. Срок выполнения работ: 30.11.2026.")
    document.save(path)
    result = parse_file(path, "f", "d", output)
    assert_geometry(result, output)
    price_source = next(span for span in result["spans"] if "180 000 рублей" in span["text"])
    assert price_source["text"] == "3.1. Цена договора\n180 000 рублей"
    assert price_source["clause"] == "3.1"
    from app.analysis import analyse_document
    analysis = analyse_document(result["spans"], profile="services")
    assert next(field for field in analysis["fields"] if field["key"] == "price")["normalised"]["amount"] == 180000
    assert result["warnings"] and (output / "reading-copy.pdf").is_file()


def test_pdf_cropbox_uses_visible_page_geometry(tmp_path):
    from pypdf import PdfReader, PdfWriter
    original, cropped, output = tmp_path / "original.pdf", tmp_path / "crop.pdf", tmp_path / "pages"
    make_pdf(original)
    page = PdfReader(original).pages[0]
    page.cropbox.lower_left = (40, 40)
    page.cropbox.upper_right = (560, 760)
    writer = PdfWriter()
    writer.add_page(page)
    with cropped.open("wb") as stream:
        writer.write(stream)
    result = parse_file(cropped, "f", "d", output)
    assert_geometry(result, output)
    assert result["page_sizes"] == [[1040, 1440]]
    salary = next(span for span in result["spans"] if span["clause"] == "3.1")
    assert abs(salary["bbox"][0] - 20 / 520) < .002
    assert .05 < salary["bbox"][1] < .09


def test_text_preserves_source_and_ids_across_runs(tmp_path):
    path = tmp_path / "contract.txt"
    text = "1.1. Исполнитель   оказывает услуги.\n\n2.1. Цена 60 000 рублей."
    path.write_text(text, encoding="utf-8")
    first = parse_file(path, "f", "d", tmp_path / "a")
    second = parse_file(path, "f", "d", tmp_path / "b")
    assert first["spans"] == second["spans"]
    assert first["spans"][0]["text"] == "1.1. Исполнитель   оказывает услуги."


def test_immutable_file_offsets_and_repeated_clause_addresses(tmp_path):
    path = tmp_path / "repeated-clauses.pdf"
    make_pdf(path, pages=2)
    result = parse_file(path, "f", "d", tmp_path / "pages")
    spans = result["spans"]
    immutable_text = "\n".join(span["original_text"] for span in spans)
    assert len(immutable_text.encode("utf-8")) > len(immutable_text), "Offsets must count Unicode characters, not encoded bytes"
    assert len({span["id"] for span in spans}) == len(spans)
    repeated = [span for span in spans if span["clause"] == "3.1"]
    assert len(repeated) == 2 and repeated[0]["original_text"] == repeated[1]["original_text"]
    assert {span["page_index"] for span in repeated} == {0, 1}
    assert all(span["clause_path"] == "3.1" for span in repeated)
    cursor = 0
    for span in spans:
        assert span["offset_basis"] == "extracted_file_text_v1"
        assert span["parse_revision"] == 1
        assert span["printed_page_label"] is None
        assert span["char_start"] == cursor
        assert immutable_text[span["char_start"]:span["char_end"]] == span["original_text"]
        cursor = span["char_end"] + 1
    assert spans[-1]["char_end"] == len(immutable_text)


def _fake_tesseract_cp1251(monkeypatch, stdout):
    """Run a real child process that prints `stdout` and a cp1251 (not UTF-8) message to stderr."""
    import subprocess
    import sys
    import app.parsing as parsing

    script = ("import sys; sys.stdout.buffer.write(%r); "
              "sys.stderr.buffer.write('Ошибка чтения файла'.encode('cp1251'))" % stdout)
    real_run = subprocess.run
    monkeypatch.setattr(parsing.shutil, "which", lambda name: sys.executable)
    monkeypatch.setattr(parsing.subprocess, "run", lambda command, **kwargs: real_run([sys.executable, "-c", script], **kwargs))
    return parsing


@pytest.mark.filterwarnings("error::pytest.PytestUnhandledThreadExceptionWarning")
def test_ocr_status_survives_non_utf8_tesseract_stderr(monkeypatch):
    parsing = _fake_tesseract_cp1251(monkeypatch, b"List of available languages (3):\neng\nosd\nrus\n")
    status = parsing.ocr_status()
    assert status["available"] is True and {"rus", "eng", "osd"} <= set(status["languages"])


@pytest.mark.filterwarnings("error::pytest.PytestUnhandledThreadExceptionWarning")
def test_orientation_check_survives_non_utf8_tesseract_stderr(monkeypatch, tmp_path):
    parsing = _fake_tesseract_cp1251(monkeypatch, b"Rotate: 0\nOrientation confidence: 9.00\n")
    monkeypatch.setattr(parsing, "ocr_status", lambda: {"available": True, "languages": ["osd"]})
    parser = parsing._Parser(tmp_path / "x.png", "file", "document", tmp_path, dict(PARSER_LIMITS), None)
    assert parser._orient(Image.new("RGB", (50, 50), "white")).size == (50, 50)


def test_actual_russian_ocr_and_boxes(tmp_path):
    if not ocr_status()["available"]:
        pytest.skip("Install local Tesseract rus+eng to run the real OCR acceptance test")
    path, output = tmp_path / "scan.png", tmp_path / "pages"
    image = Image.new("RGB", (1600, 900), "white")
    draw, font = ImageDraw.Draw(image), ImageFont.truetype(_find_font(), 42)
    draw.text((100, 120), "3.1. Размер оклада 120 000 рублей в месяц.", font=font, fill="black")
    draw.text((100, 220), "3.2. Премия 60 000 рублей не гарантирована.", font=font, fill="black")
    image.save(path)
    result = parse_file(path, "f", "d", output)
    assert_geometry(result, output)
    assert all(s["method"] == "ocr" for s in result["spans"])
    text = " ".join(s["text"] for s in result["spans"])
    assert "120 000" in text and "60 000" in text and "оклада" in text.lower()
    assert result["spans"][0]["bbox"][0] < .1


def test_cancel_before_start_and_after_progress(tmp_path):
    path = tmp_path / "long.txt"
    path.write_text("\n\n".join(f"{n}.1. Договор: условия оказания услуг." for n in range(1, 200)), encoding="utf-8")
    with pytest.raises(ParseCancelled):
        parse_file(path, "f", "d", tmp_path / "pre", cancelled=lambda: True)
    requested = threading.Event()
    with pytest.raises(ParseCancelled):
        parse_file(path, "f", "d", tmp_path / "mid", progress=lambda *args: requested.set(), cancelled=requested.is_set)
    assert not list((tmp_path / "mid").glob("page-*.png")), "Cancelled outputs must not be committed"


def test_timeout_is_enforced_and_staging_removed(tmp_path, monkeypatch):
    path = tmp_path / "long.txt"
    path.write_text("1.1. Договор. " * 50000, encoding="utf-8")
    monkeypatch.setitem(PARSER_LIMITS, "timeout_seconds", .05)
    start = time.monotonic()
    with pytest.raises(ParseError) as error:
        parse_file(path, "f", "d", tmp_path / "pages")
    assert error.value.code == "parse_timeout"
    assert time.monotonic() - start < 4
    assert not list((tmp_path / "pages").iterdir())


def test_reject_archive_bomb_and_entities(tmp_path):
    for name, body in (("bomb", "a" * 2_000_000), ("entity", '<!DOCTYPE x [<!ENTITY x "unsafe">]><document/>')):
        path = tmp_path / f"{name}.docx"
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("[Content_Types].xml", "<Types/>")
            archive.writestr("word/document.xml", body)
        with pytest.raises(ParseError) as error:
            parse_file(path, "f", "d", tmp_path / name)
        assert error.value.code == "unsafe_archive"


def test_reject_encrypted_and_page_limit(tmp_path, monkeypatch):
    encrypted = tmp_path / "secret.pdf"
    make_pdf(encrypted, encrypted=True)
    with pytest.raises(ParseError) as error:
        parse_file(encrypted, "f", "d", tmp_path / "encrypted")
    assert error.value.code in {"invalid_or_encrypted_pdf", "encrypted_pdf"}
    path = tmp_path / "long.pdf"
    make_pdf(path, pages=3)
    monkeypatch.setitem(PARSER_LIMITS, "max_pages", 2)
    with pytest.raises(ParseError) as error:
        parse_file(path, "f", "d", tmp_path / "many")
    assert error.value.code == "too_many_pages"


def test_reject_pixel_limit_before_ocr(tmp_path, monkeypatch):
    path = tmp_path / "large.png"
    Image.new("RGB", (200, 200), "white").save(path)
    monkeypatch.setitem(PARSER_LIMITS, "max_image_pixels", 30000)
    with pytest.raises(ParseError) as error:
        parse_file(path, "f", "d", tmp_path / "pages")
    assert error.value.code == "pixel_limit"


@pytest.mark.parametrize("word_lines,expected_text,expected_boxes", [
    (
        [['"ООО', '«Вектор»', '120', '000'], ['рублей"', '01.02.2026']],
        ['"ООО «Вектор» 120 000', 'рублей" 01.02.2026'],
        [(10, 20, 390, 40), (10, 60, 190, 80)],
    ),
    (
        [['"АО', 'Север', 'Сервис"'], ['№42', '15.03.2026', '125000.50']],
        ['"АО Север Сервис"', '№42 15.03.2026 125000.50'],
        [(10, 20, 290, 40), (10, 60, 290, 80)],
    ),
])
def test_tesseract_tsv_quotes_are_literal_and_never_consume_following_word_records(
    tmp_path, monkeypatch, word_lines, expected_text, expected_boxes,
):
    from types import SimpleNamespace
    import app.parsing as parsing

    header = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
    records = [header]
    for line_number, words in enumerate(word_lines, 1):
        for word_number, text in enumerate(words, 1):
            records.append("\t".join(map(str, [
                5, 1, 1, 1, line_number, word_number,
                10 + (word_number - 1) * 100, 20 + (line_number - 1) * 40,
                80, 20, 97, text,
            ])))
    tsv = "\n".join(records) + "\n"
    monkeypatch.setattr(parsing, "ocr_status", lambda: {"available": True})
    monkeypatch.setattr(parsing.shutil, "which", lambda name: "/synthetic/tesseract")
    monkeypatch.setattr(parsing.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(
        returncode=0, stdout=tsv, stderr="",
    ))
    parser = parsing._Parser(tmp_path / "synthetic.png", "file", "document", tmp_path, dict(PARSER_LIMITS), None)
    lines = parser._ocr(Image.new("RGB", (600, 200), "white"))

    assert [line["text"] for line in lines] == expected_text
    assert all("\t" not in line["text"] and "\n" not in line["text"] for line in lines)
    assert [(line["x0"], line["top"], line["x1"], line["bottom"]) for line in lines] == expected_boxes
    assert all(line["review"] is False for line in lines)


def test_optional_vision_handoff_preserves_blank_raster_without_claiming_extracted_text(tmp_path):
    path, output = tmp_path / "blank.png", tmp_path / "pages"
    Image.new("RGB", (300, 400), "white").save(path)
    with pytest.raises(ParseError, match="Читаемый текст"):
        parse_file(path, "f", "d", tmp_path / "default")
    result = parse_file(path, "f", "d", output, allow_empty_ocr=True)
    assert result["spans"] == [] and result["pages"] == 1
    assert (output / "page-1.png").is_file()
    assert result["ocr_pages"] == [{"page": 1, "status": "unresolved", "reason": "no_text"}]
    assert result["source_complete"] is False


@pytest.mark.parametrize("code", ["ocr_unavailable", "ocr_timeout", "ocr_failed"])
def test_vision_handoff_keeps_render_after_expected_tesseract_failure(tmp_path, monkeypatch, code):
    import app.parsing as parsing
    parser = parsing._Parser(tmp_path / "scan.png", "f", "d", tmp_path, {**PARSER_LIMITS, "allow_empty_ocr": True}, None)
    monkeypatch.setattr(parser, "_orient", lambda image: image)
    def fail(image): raise ParseError("synthetic OCR failure", code)
    monkeypatch.setattr(parser, "_ocr", fail)
    parser._image_spans(Image.new("RGB", (30, 40), "white"))
    assert parser.spans == [] and parser.page_sizes == [[30, 40]]
    assert parser.ocr_pages == [{"page": 1, "status": "unresolved", "reason": code}]
    assert (tmp_path / "page-1.png").is_file()


@pytest.mark.parametrize("code", ["text_limit", "pixel_limit", "invalid_image_format"])
def test_handoff_never_swallows_non_ocr_safety_failures(tmp_path, monkeypatch, code):
    import app.parsing as parsing
    parser = parsing._Parser(tmp_path / "scan.png", "f", "d", tmp_path, {**PARSER_LIMITS, "allow_empty_ocr": True}, None)
    monkeypatch.setattr(parser, "_orient", lambda image: image)
    def fail(image): raise ParseError("synthetic safety failure", code)
    monkeypatch.setattr(parser, "_ocr", fail)
    with pytest.raises(ParseError) as error: parser._image_spans(Image.new("RGB", (30, 40), "white"))
    assert error.value.code == code


@pytest.mark.skipif(sys.platform == "win32", reason="вместо tesseract подставляется скрипт с #!, на Windows он не запускается")
def test_spawned_parser_and_tesseract_never_inherit_model_credentials(tmp_path, monkeypatch):
    import json
    import os
    import sys
    tools = tmp_path / "bin";tools.mkdir()
    report = tmp_path / "child-credentials.json"
    executable = tools / "tesseract"
    executable.write_text(
        "#!" + sys.executable + "\nimport os,sys,json\n"
        "if '--list-langs' in sys.argv: print('rus\\neng')\n"
        "else:\n"
        + " open(" + repr(str(report)) + ",'w').write(json.dumps({key:key in os.environ for key in ['PUNKT_LLM_API_KEY','MLX_VLM_SERVER_API_KEY']}))\n"
        + " print('level\\tpage_num\\tblock_num\\tpar_num\\tline_num\\tword_num\\tleft\\ttop\\twidth\\theight\\tconf\\ttext\\n5\\t1\\t1\\t1\\t1\\t1\\t1\\t1\\t20\\t20\\t99\\tTEXT')\n"
    )
    executable.chmod(0o755)
    monkeypatch.setenv("PATH", str(tools) + os.pathsep + os.environ.get("PATH", ""))
    monkeypatch.setenv("PUNKT_LLM_API_KEY", "synthetic-parent-key")
    monkeypatch.setenv("MLX_VLM_SERVER_API_KEY", "synthetic-parent-server-key")
    path = tmp_path / "scan.png";Image.new("RGB", (50, 60), "white").save(path)
    result = parse_file(path, "f", "d", tmp_path / "pages")
    assert result["spans"][0]["text"] == "TEXT"
    assert json.loads(report.read_text()) == {"PUNKT_LLM_API_KEY": False, "MLX_VLM_SERVER_API_KEY": False}
    assert os.environ["PUNKT_LLM_API_KEY"] == "synthetic-parent-key"


def test_vision_handoff_does_not_replace_digital_pdf_extraction(tmp_path):
    path = tmp_path / "digital.pdf";make_pdf(path)
    result = parse_file(path, "f", "d", tmp_path / "pages", allow_empty_ocr=True)
    assert result["ocr_pages"] == []
    assert result["spans"] and all(span["method"] == "pdf_text" for span in result["spans"])


# --- Страница PDF с большой картинкой: текст файла или распознавание ---------------------------

LAYER = ["1.1. Исполнитель оказывает услуги по перевозке груза.", "1.2. Заказчик принимает услуги по акту каждый месяц.",
         "2.1. Цена услуг составляет 120 000 рублей в месяц.", "2.2. Оплата в течение 15 рабочих дней после акта.",
         "3.1. Неустойка составляет 25 процентов от цены услуг.", "3.2. Договор действует до 31 декабря 2027 года."]
needs_tesseract = pytest.mark.skipif(not ocr_status()["available"], reason="нужен локальный Tesseract rus+eng")


def picture(text_lines=()):
    """Фон страницы: бледный рисунок без букв или скан с текстом."""
    image = Image.new("RGB", (1200, 1600), "white")
    draw = ImageDraw.Draw(image)
    if not text_lines:
        draw.ellipse((200, 500, 1000, 1300), fill=(225, 228, 232))
        draw.polygon([(150, 1400), (600, 700), (1050, 1400)], fill=(212, 216, 222))
    for i, line in enumerate(text_lines):
        draw.text((100, 180 + i * 80), line, font=ImageFont.truetype(_find_font(), 32), fill="black")
    return image


def pdf_with_picture(path, image, lines=(), pages=1, hidden=False, covered=False, last_image=None):
    from reportlab.lib.utils import ImageReader
    pdfmetrics.registerFont(TTFont("LayerFont", _find_font()))
    pdf = canvas.Canvas(str(path), pagesize=(600, 800))
    for number in range(pages):
        if last_image and number == pages - 1:
            image = last_image
        if not covered:
            pdf.drawImage(ImageReader(image), 0, 0, 600, 800)
        for i, line in enumerate(lines):
            text = pdf.beginText(50, 700 - i * 40)
            text.setFont("LayerFont", 16)
            text.setTextRenderMode(3 if hidden else 0)
            text.textLine(line)
            pdf.drawText(text)
        if covered:
            pdf.drawImage(ImageReader(image), 0, 0, 600, 800)
        pdf.showPage()
    pdf.save()


@needs_tesseract
def test_background_picture_without_text_keeps_the_pdf_text(tmp_path):
    path, output = tmp_path / "blank.pdf", tmp_path / "pages"
    pdf_with_picture(path, picture(), LAYER, pages=2)
    result = parse_file(path, "f", "d", output)
    assert_geometry(result, output)
    assert {(s["method"], s["quality"]) for s in result["spans"]} == {("pdf_text", "normal")}
    assert [s["text"] for s in result["spans"]] == LAYER * 2
    assert result["ocr_pages"] == [] and result["warnings"] == [] and result["source_complete"]
    price = next(s for s in result["spans"] if s["clause"] == "2.1")
    with Image.open(output / "page-1.png") as image:
        crop = image.crop(tuple(round(value * image.size[i % 2]) for i, value in enumerate(price["bbox"]))).convert("L")
        assert crop.getextrema()[0] < 40, "рамка фрагмента лежит на его строке"


@needs_tesseract
@pytest.mark.parametrize("place", [(100, 1100), (850, 440), (700, 40)], ids=["on_drawing", "beside_a_line", "in_margin"])
def test_text_inside_the_picture_is_never_lost(tmp_path, place):
    """Текст PDF на второй странице верный, но на картинке есть ещё одна надпись."""
    path = tmp_path / "insert.pdf"
    image = picture()
    ImageDraw.Draw(image).text(place, "Штраф 70 000", font=ImageFont.truetype(_find_font(), 32), fill="black")
    pdf_with_picture(path, picture(), LAYER[:3] + [LAYER[4], LAYER[5], LAYER[0]], pages=2, last_image=image)
    result = parse_file(path, "f", "d", tmp_path / "pages")
    assert [{s["method"] for s in result["spans"] if s["page"] == page} for page in (1, 2)] == [{"pdf_text"}, {"ocr"}]
    assert "70 000" in " ".join(s["text"] for s in result["spans"] if s["page"] == 2)
    assert result["warnings"] == ["Страница 2: смешанное содержимое, выполнено полностраничное OCR."]


@needs_tesseract
def test_text_under_the_picture_is_not_taken(tmp_path):
    """Старая строка закрыта картинкой, новая напечатана поверх: в файле есть обе, человек видит одну."""
    from reportlab.lib.utils import ImageReader
    path = tmp_path / "covered.pdf"
    pdfmetrics.registerFont(TTFont("LayerFont", _find_font()))
    pdf = canvas.Canvas(str(path), pagesize=(600, 800))
    pdf.setFont("LayerFont", 16)
    pdf.drawString(50, 400, "2.3. Предоплата составляет 90 000 рублей.")
    pdf.drawImage(ImageReader(picture()), 0, 0, 600, 800)
    pdf.setFont("LayerFont", 16)
    for i, line in enumerate(LAYER):
        pdf.drawString(50, 700 - i * 40, line)
    pdf.showPage()
    pdf.save()
    text = " ".join(s["text"] for s in parse_file(path, "f", "d", tmp_path / "pages")["spans"])
    assert "120 000" in text and "90 000" not in text


@needs_tesseract
@pytest.mark.parametrize("broken", ["letters", "digits"])
def test_broken_pdf_text_is_not_taken(tmp_path, monkeypatch, broken):
    """Символы на странице верные, а коды в файле нет: копирование даёт другие буквы или другие цифры."""
    from reportlab.pdfbase import ttfonts
    original = ttfonts.makeToUnicodeCMap

    def shifted(name, subset):
        hit = (lambda code: 0x410 <= code <= 0x44F) if broken == "letters" else (lambda code: 0x30 <= code <= 0x39)
        return original(name, [0x30 + (code - 0x30 + 3) % 10 if broken == "digits" and hit(code) else code + 0x60 if hit(code) else code
                               for code in subset])
    monkeypatch.setattr(ttfonts, "makeToUnicodeCMap", shifted)
    path = tmp_path / "broken.pdf"
    words = ["Исполнитель обязуется оказывать услуги лично и в срок,", "а Заказчик обязуется принимать и оплачивать эти услуги."] * 4
    pdf_with_picture(path, picture(), ["Цена услуг составляет 120 000 рублей в месяц."] + words)  # чисел меньше 5 % слов
    import pdfplumber
    with pdfplumber.open(path) as document:
        assert "120 000 рублей" not in document.pages[0].extract_text()
    result = parse_file(path, "f", "d", tmp_path / "pages")
    assert {s["method"] for s in result["spans"]} == {"ocr"}
    assert "120 000 рублей" in " ".join(s["text"] for s in result["spans"])


@needs_tesseract
@pytest.mark.parametrize("options", [{"hidden": True}, {"covered": True}, {"lines": ()}], ids=["hidden", "covered", "no_layer"])
def test_scan_is_still_recognised_even_with_a_text_layer_under_it(tmp_path, options):
    """Чужое распознавание, вшитое в скан, не берётся на веру: в нём могут быть неверные цифры."""
    path = tmp_path / "scan.pdf"
    wrong = [line.replace("120 000", "720 000") for line in LAYER]
    pdf_with_picture(path, picture(LAYER), **{"lines": wrong, **options})
    result = parse_file(path, "f", "d", tmp_path / "pages")
    text = " ".join(s["text"] for s in result["spans"])
    assert {s["method"] for s in result["spans"]} == {"ocr"}
    assert "120 000" in text and "720 000" not in text


def read_in_process(tmp_path, monkeypatch, path, recognised):
    """Чтение PDF в этом же процессе с подставным Tesseract: сколько раз он запускался и как прочитана каждая страница."""
    import app.parsing as parsing

    class Connection:
        def send(self, message):
            pass
    calls = []
    parser = parsing._Parser(path, "f", "d", tmp_path, dict(PARSER_LIMITS), Connection())
    monkeypatch.setattr(parser, "_orient", lambda image: image)
    monkeypatch.setattr(parser, "_ocr", lambda image: calls.append(1) or recognised())
    parser.pdf()
    return len(calls), [{s["method"] for s in parser.spans if s["page"] == page} for page in range(1, len(parser.page_sizes) + 1)]


def recognised_layer(lines=LAYER):
    """Что вернул бы Tesseract для строк pdf_with_picture: снимок страницы вдвое крупнее её размера в пунктах."""
    result = []
    for i, line in enumerate(lines):
        bottom, x, words = 200 + i * 80, 100, []
        for word in line.split():
            width = round(pdfmetrics.stringWidth(word, "LayerFont", 32))
            words.append({"text": word, "x0": x, "top": bottom - 24, "x1": x + width, "bottom": bottom, "confidence": 95})
            x += width + round(pdfmetrics.stringWidth(" ", "LayerFont", 32))
        result.append({"text": line, "words": words, "x0": 100, "top": bottom - 24, "x1": x, "bottom": bottom, "review": False})
    return result


def test_every_page_is_recognised_once_whatever_is_chosen(tmp_path, monkeypatch):
    path = tmp_path / "long.pdf"
    pdf_with_picture(path, picture(), LAYER, pages=2)
    assert read_in_process(tmp_path, monkeypatch, path, recognised_layer) == (2, [{"pdf_text"}] * 2)
    assert read_in_process(tmp_path, monkeypatch, path, lambda: recognised_layer(LAYER + ["Ещё строка"])) == (2, [{"ocr"}] * 2)


def test_too_few_recognised_words_prove_nothing(tmp_path, monkeypatch):
    path = tmp_path / "short.pdf"
    pdf_with_picture(path, picture(), LAYER[:2])
    assert read_in_process(tmp_path, monkeypatch, path, lambda: recognised_layer(LAYER[:2])) == (1, [{"ocr"}])


def test_a_long_scan_with_a_hidden_layer_is_checked_on_one_page_only(tmp_path, monkeypatch):
    import app.parsing as parsing
    path, checked = tmp_path / "scan.pdf", []
    pdf_with_picture(path, picture(LAYER), LAYER, pages=3, hidden=True)
    original = parsing._visible_words
    monkeypatch.setattr(parsing, "_visible_words", lambda *args: checked.append(1) or original(*args))
    assert read_in_process(tmp_path, monkeypatch, path, recognised_layer) == (3, [{"ocr"}] * 3)
    assert len(checked) == 1


def test_missing_tesseract_is_reported_as_before(tmp_path, monkeypatch):
    path = tmp_path / "background.pdf"
    pdf_with_picture(path, picture(), LAYER)

    def unavailable():
        raise ParseError("нет Tesseract", "ocr_unavailable")
    with pytest.raises(ParseError) as error:
        read_in_process(tmp_path, monkeypatch, path, unavailable)
    assert error.value.code == "ocr_unavailable"
