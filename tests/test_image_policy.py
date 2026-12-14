"""Only declared raster formats may reach image decoders."""
from pathlib import Path
import pytest
from PIL import Image
from docx import Document
from app.parsing import PARSER_LIMITS, ParseError, _preflight, parse_file

@pytest.mark.parametrize("actual", ["BMP", "GIF", "WEBP"])
def test_disguised_unsupported_raster_is_rejected_before_decoder(tmp_path, actual):
    source = tmp_path / "pretends-to-be.png"
    Image.new("RGB", (40, 40), "white").save(source, format=actual)
    with pytest.raises(ParseError) as exc:
        _preflight(source, PARSER_LIMITS, deep=False)
    assert exc.value.code == "invalid_image_format"

def test_declared_image_type_must_match_header(tmp_path):
    source = tmp_path / "pretends-to-be.jpg"
    Image.new("RGB", (40, 40), "white").save(source, format="PNG")
    with pytest.raises(ParseError) as exc:
        parse_file(source, "f1", "d1", tmp_path / "pages")
    assert exc.value.code == "invalid_image_format"
    assert not (tmp_path / "pages").exists()

def test_unsupported_docx_raster_warns_without_calling_ocr(tmp_path):
    bmp = tmp_path / "picture.bmp"
    Image.new("RGB", (40, 40), "white").save(bmp)
    source = tmp_path / "contract.docx"
    document = Document()
    document.add_paragraph("1.1. Договор услуг. Цена договора 42 000 рублей.")
    document.add_picture(str(bmp))
    document.save(source)
    result = parse_file(source, "f1", "d1", tmp_path / "pages")
    assert result["spans"]
    assert any("встроенное изображение DOCX не прочитано" in w for w in result["warnings"])
    assert all(s["method"] == "docx" for s in result["spans"])

