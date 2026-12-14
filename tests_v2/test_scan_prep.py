"""Подготовка скана и фото к OCR (punkt_v2/scan_prep.py), её место в очереди разбора и tessdata_best.

Картинки рисуются в тесте: страница с полосами-«строками», снятая «под углом» на тёмном
столе. Tesseract нужен только тесту полного пути через API (иначе он пропускается).
"""
from __future__ import annotations

import shutil
import time
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

import punkt_v2.jobs as jobs_module
from app.parsing import PARSER_LIMITS, ParseError
from punkt_v2.api import create_app
from punkt_v2.scan_prep import NOTE, Prepared, estimate_skew, prepare_page, prepare_scan
from punkt_v2.settings import Settings, ensure_reading_font, ensure_tessdata_best

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "data" / "samples"
LINES = ["1. ПРЕДМЕТ ДОГОВОРА", "1.1. Работник принимается на работу в отдел продаж.",
         "1.2. Работа по договору является основной.", "2. СРОК ДОГОВОРА",
         "2.1. Договор заключён на неопределённый срок."]


def page(width=1240, height=1754, text=False) -> Image.Image:
    """Белая страница A4 (150 dpi): строки текста или чёрные полосы вместо них."""
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(ensure_reading_font() or "arial.ttf", 30) if text else None
    for i in range(30 if not text else len(LINES)):
        y = 150 + i * (50 if not text else 70)
        if text:
            draw.text((120, y), LINES[i], fill="black", font=font)
        else:
            draw.rectangle((120, y, 120 + (900 if i % 4 else 600), y + 18), fill="black")
    return image


def photo(sheet: Image.Image, angle=6.0) -> np.ndarray:
    """Лист на тёмном столе: поворот и перспектива, как снимок телефоном."""
    import cv2
    a = np.array(sheet)
    h, w = a.shape[:2]
    canvas = np.full((int(h * 1.35), int(w * 1.5), 3), 60, np.uint8)
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    dx, dy = canvas.shape[1] * 0.15, canvas.shape[0] * 0.1
    dst = np.float32([[dx + 40, dy], [dx + w + 10, dy + 60], [dx + w - 30, dy + h + 20], [dx, dy + h - 30]])
    warped = cv2.warpPerspective(a, cv2.getPerspectiveTransform(src, dst), (canvas.shape[1], canvas.shape[0]),
                                 borderValue=(60, 60, 60))
    mask = cv2.warpPerspective(np.full((h, w), 255, np.uint8), cv2.getPerspectiveTransform(src, dst),
                               (canvas.shape[1], canvas.shape[0]))
    canvas[mask > 0] = warped[mask > 0]
    m = cv2.getRotationMatrix2D((canvas.shape[1] / 2, canvas.shape[0] / 2), angle, 1.0)
    return cv2.warpAffine(canvas, m, (canvas.shape[1], canvas.shape[0]), borderValue=(60, 60, 60))


def test_photo_sheet_is_found_flattened_and_straightened():
    gray, found = prepare_page(photo(page()), None)
    assert found
    assert abs(gray.shape[0] - 3508) <= 2 and gray.shape[1] == 2480   # A4 при 300 dpi
    assert abs(estimate_skew(gray)) < 0.5                    # строки горизонтальны


def test_full_frame_scan_is_not_cropped():
    """Скан во весь кадр: листа-четырёхугольника нет, размер не меняется, наклон снимается."""
    import cv2
    a = np.array(page())
    m = cv2.getRotationMatrix2D((620, 877), 3.0, 1.0)
    tilted = cv2.warpAffine(a, m, (1240, 1754), borderValue=(255, 255, 255))
    gray, found = prepare_page(tilted, 150)
    assert not found and gray.shape == (1754, 1240)
    assert abs(estimate_skew(gray)) < 0.5


def test_scan_pdf_becomes_multipage_tiff(tmp_path):
    pdf = tmp_path / "scan.pdf"
    page().save(pdf, save_all=True, append_images=[page()], resolution=150)
    result = prepare_scan(pdf, tmp_path / "prepared.tiff")
    assert result.path == tmp_path / "prepared.tiff"
    assert result.info["scan_prep"] == "applied" and result.info["scan_dpi"] == 300 and result.info["page_count"] == 2
    with Image.open(result.path) as tiff:
        assert tiff.n_frames == 2 and tiff.mode == "L"
        assert abs(tiff.size[0] - 2480) <= 2 and abs(tiff.size[1] - 3508) <= 2   # A4 при 300 dpi


@pytest.mark.parametrize("name, reason", [("employment.pdf", "text_layer"), ("employment.txt", "not_scan"),
                                          ("employment.docx", "not_scan")])
def test_text_files_are_not_touched(tmp_path, name, reason):
    result = prepare_scan(SAMPLES / name, tmp_path / "prepared.tiff")
    assert result.path is None and result.info == {"scan_prep": "skipped", "scan_reason": reason}
    assert not (tmp_path / "prepared.tiff").exists()


def test_broken_file_falls_back_without_error(tmp_path):
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"%PDF-1.4\nnot a pdf")
    result = prepare_scan(bad, tmp_path / "prepared.tiff")
    assert result.path is None and result.info["scan_prep"] == "failed"
    assert not (tmp_path / "prepared.tiff").exists()


def test_image_over_parser_limit_is_left_to_parser(tmp_path):
    """Подготовка не обходит лимит парсера: слишком большое изображение он отклонит сам."""
    png = tmp_path / "big.png"
    page().save(png)
    limits = {**PARSER_LIMITS, "max_image_pixels": 1000 * 1000}
    assert prepare_scan(png, tmp_path / "p.tiff", limits=limits).info["scan_reason"] == "pixel_limit"


def test_long_scan_lowers_dpi_or_keeps_original(tmp_path):
    pdf = tmp_path / "long.pdf"
    small = page(124, 175)  # A4 при 15 dpi: страниц много, рисовать быстро
    small.save(pdf, save_all=True, append_images=[small] * 24, resolution=15)
    result = prepare_scan(pdf, tmp_path / "p.tiff")
    assert result.info["scan_dpi"] < 300 and result.info["scan_dpi"] >= 200          # 25 стр.: около 280 dpi
    limits = {**PARSER_LIMITS, "max_total_pixels": 20_000_000}
    assert prepare_scan(pdf, tmp_path / "q.tiff", limits=limits).info["scan_reason"] == "too_many_pixels"


def test_cancel_stops_preparation(tmp_path):
    pdf = tmp_path / "scan.pdf"
    page().save(pdf, resolution=150)
    result = prepare_scan(pdf, tmp_path / "p.tiff", cancelled=lambda: True)
    assert result.path is None and result.info["scan_reason"] == "cancelled"


# --- tessdata_best ---------------------------------------------------------------------

def test_tessdata_best_is_used_only_when_complete(tmp_path):
    folder = tmp_path / "best"
    folder.mkdir()
    env = {"PUNKT_TESSDATA_BEST": str(folder), "TESSDATA_PREFIX": "обычная"}
    for name in ("rus.traineddata", "eng.traineddata"):
        (folder / name).write_bytes(b"x")
    assert ensure_tessdata_best(env) is None and env["TESSDATA_PREFIX"] == "обычная"   # без osd поворот пропал бы
    (folder / "osd.traineddata").write_bytes(b"x")
    assert ensure_tessdata_best(env) == str(folder) == env["TESSDATA_PREFIX"]


def test_tessdata_best_default_folder_is_next_to_data(tmp_path):
    env = {"LOCALAPPDATA": str(tmp_path), "XDG_DATA_HOME": str(tmp_path), "HOME": str(tmp_path)}
    assert ensure_tessdata_best(env) is None and "TESSDATA_PREFIX" not in env


# --- Очередь разбора: подготовленная копия и откат -----------------------------------------

@pytest.fixture
def server(tmp_path):
    with TestClient(create_app(Settings(data_dir=tmp_path, retriever="legacy")), base_url="http://127.0.0.1") as client:
        client.headers["X-CSRF-Token"] = client.get("/api/health").json()["csrf_token"]
        yield client


def finished(client, identifier, timeout=120):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        doc = client.get(f"/api/documents/{identifier}").json()
        if doc["status"] not in {"queued", "parsing", "analyzing", "cancelling"}:
            return doc
        time.sleep(0.2)
    raise AssertionError("разбор не закончился")


def post(client, name: str, content: bytes, mime: str) -> str:
    response = client.post("/api/documents", files=[("files", (name, content, mime))],
                           data={"profile": "employment", "party": "employee"})
    assert response.status_code == 202, response.text
    return response.json()["id"]


def test_unreadable_prepared_copy_falls_back_to_original(server, monkeypatch):
    """Копия не прочиталась (ParseError): разбирается исходный файл, копия удалена."""
    calls, real = [], jobs_module.parse_file

    def fake_prepare(source, destination, **_):
        destination.write_bytes(b"II*\x00")
        return Prepared(destination, {"scan_prep": "applied"})

    def parse(path, *args, **kwargs):
        calls.append(Path(path))
        if Path(path).suffix == ".tiff":
            raise ParseError("копия", "ocr_timeout")
        return real(path, *args, **kwargs)
    monkeypatch.setattr(jobs_module, "prepare_scan", fake_prepare)
    monkeypatch.setattr(jobs_module, "parse_file", parse)
    doc = finished(server, post(server, "employment.pdf", (SAMPLES / "employment.pdf").read_bytes(), "application/pdf"))
    assert doc["status"] in {"ready", "partial"} and doc["spans"]
    assert [p.name for p in calls] == ["prepared.tiff", "original.pdf"]
    assert not calls[0].exists()                                     # временная копия удалена
    assert NOTE not in doc["files"][0]["warnings"]


@pytest.mark.skipif(not shutil.which("tesseract"), reason="нужен Tesseract")
def test_photo_is_prepared_and_read_through_api(server):
    """Фото листа под углом: разбирается подготовленная копия, тип файла и оригинал прежние."""
    import io
    buffer = io.BytesIO()
    Image.fromarray(photo(page(text=True), angle=5)).save(buffer, "JPEG", quality=85)
    doc = finished(server, post(server, "photo.jpg", buffer.getvalue(), "image/jpeg"))
    assert doc["status"] in {"ready", "partial"}, doc.get("error")
    file = doc["files"][0]
    assert NOTE in file["warnings"] and file["mime"] == "image/jpeg"
    text = "\n".join(s["text"] for s in doc["spans"])
    assert "Работник принимается на работу" in text
    assert {"1.1", "1.2", "2.1"} <= {s["clause"] for s in doc["spans"]}
    original = server.get(f"/api/documents/{doc['id']}/files/{file['id']}/original")
    assert original.status_code == 200 and original.content == buffer.getvalue()


# --- Распознавание подготовленной копии частями (parse_in_parts) -----------------------------

def multipage(tmp_path, count: int, text=True) -> Path:
    """Подготовленная копия на count страниц: строки текста с номером страницы."""
    frames = []
    for number in range(count):
        image = page(text=False).convert("L") if not text else page(text=True).convert("L")
        if text:
            ImageDraw.Draw(image).text((120, 1500), f"Страница договора {number + 1}", fill=0,
                                       font=ImageFont.truetype(ensure_reading_font() or "arial.ttf", 30))
        frames.append(image)
    path = tmp_path / "prepared.tiff"
    frames[0].save(path, format="TIFF", save_all=True, append_images=frames[1:], compression="tiff_deflate", dpi=(150, 150))
    return path


@pytest.mark.skipif(not shutil.which("tesseract"), reason="нужен Tesseract")
def test_parts_give_the_same_result_as_one_pass(tmp_path):
    """Две части параллельно: те же фрагменты, ID, смещения, страницы и картинки страниц."""
    from app.parsing import parse_file
    from punkt_v2.scan_prep import parse_in_parts
    path = multipage(tmp_path, 6)
    whole = parse_file(path, "f" * 32, "d" * 32, tmp_path / "whole")
    seen = []
    parted = parse_in_parts(path, 6, parse_file, "f" * 32, "d" * 32, tmp_path / "parts", parts=2,
                            progress=lambda stage, done, total: seen.append((done, total)))
    assert parted == whole
    assert sorted(p.name for p in (tmp_path / "parts").iterdir()) == sorted(p.name for p in (tmp_path / "whole").iterdir())
    assert seen[-1] == (6, 6) and all(total == 6 for _, total in seen)
    assert not list(tmp_path.glob(".parts-*"))                       # временные части удалены


def fake_parse(calls):
    """parse_file без Tesseract: по фрагменту на страницу, страницы page-N.png в output_dir."""
    from app.parsing import ParseError

    def parse(path, file_id, document_id, output_dir, progress=None, cancelled=None):
        calls.append(Path(path).name)
        with Image.open(path) as image:
            count = getattr(image, "n_frames", 1)
        if "part-1" in Path(path).name and "fail" in calls:
            raise ParseError("Распознавание страницы превысило лимит времени", "ocr_timeout")
        deadline = time.monotonic() + (2 if "slow" in calls and "part-0" in Path(path).name else 0)
        while time.monotonic() < deadline:
            if cancelled and cancelled():
                from app.parsing import ParseCancelled
                raise ParseCancelled()
            time.sleep(0.01)
        Path(output_dir).mkdir(parents=True, exist_ok=True)
        spans, start = [], 0
        for number in range(1, count + 1):
            Image.new("L", (10, 10)).save(Path(output_dir) / f"page-{number}.png")
            text = f"текст {number}"
            spans.append({"id": "x", "page": number, "page_index": number - 1, "text": text, "file_name": Path(path).name,
                          "char_start": start, "char_end": start + len(text)})
            start += len(text) + 1
            if progress:
                progress("Распознано страниц", number, count)
        return {"spans": spans, "pages": count, "page_sizes": [[10, 10]] * count, "mime": "image/tiff",
                "warnings": [f"Страница {count}: читаемый текст не обнаружен."], "ocr_pages": [{"page": n} for n in range(1, count + 1)],
                "source_complete": False, "source_limitations": ["page_without_readable_text"]}
    return parse


def test_parts_renumber_pages_warnings_and_offsets(tmp_path):
    from punkt_v2.scan_prep import parse_in_parts
    calls = []
    out = parse_in_parts(multipage(tmp_path, 7, text=False), 7, fake_parse(calls), "f", "d", tmp_path / "pages", parts=2)
    assert calls == ["part-0.tiff", "part-1.tiff"]                    # 7 страниц: части 0–3 и 4–7 (по порядку)
    assert [s["page"] for s in out["spans"]] == list(range(1, 8)) and [s["text"] for s in out["spans"]][3:5] == ["текст 4", "текст 1"]
    assert all(b["char_start"] == a["char_end"] + 1 for a, b in zip(out["spans"], out["spans"][1:]))
    assert len({s["id"] for s in out["spans"]}) == 7 and {s["file_name"] for s in out["spans"]} == {"prepared.tiff"}
    assert out["warnings"] == ["Страница 4: читаемый текст не обнаружен.", "Страница 7: читаемый текст не обнаружен."]
    assert [p["page"] for p in out["ocr_pages"]] == list(range(1, 8)) and out["source_limitations"] == ["page_without_readable_text"]
    assert sorted(p.name for p in (tmp_path / "pages").iterdir()) == sorted(f"page-{n}.png" for n in range(1, 8))


def test_short_scan_is_read_in_one_pass(tmp_path):
    from punkt_v2.scan_prep import parse_in_parts
    calls = []
    parse_in_parts(multipage(tmp_path, 5, text=False), 5, fake_parse(calls), "f", "d", tmp_path / "pages", parts=4)
    assert calls == ["prepared.tiff"]


def test_failed_part_stops_the_others_and_is_raised(tmp_path):
    """Сбой одной части: остальные останавливаются, наружу идёт сама ошибка, а не отмена."""
    from punkt_v2.scan_prep import parse_in_parts
    calls = ["fail", "slow"]
    started = time.monotonic()
    with pytest.raises(ParseError) as error:
        parse_in_parts(multipage(tmp_path, 6, text=False), 6, fake_parse(calls), "f", "d", tmp_path / "pages", parts=2)
    assert error.value.code == "ocr_timeout" and time.monotonic() - started < 1.5
    assert not (tmp_path / "pages").exists() and not list(tmp_path.glob(".parts-*"))


def test_user_cancel_is_cancel(tmp_path):
    from app.parsing import ParseCancelled
    from punkt_v2.scan_prep import parse_in_parts
    calls, stop_at = ["slow"], time.monotonic() + 0.3
    with pytest.raises(ParseCancelled):
        parse_in_parts(multipage(tmp_path, 6, text=False), 6, fake_parse(calls), "f", "d", tmp_path / "pages",
                       parts=2, cancelled=lambda: time.monotonic() > stop_at)
