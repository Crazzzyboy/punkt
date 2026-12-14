"""Подготовка скана или фото к распознаванию: выровненные страницы в многостраничном TIFF.

Вариант А из опыта #41 (%LOCALAPPDATA%/punkt-exp/ocr/ОТЧЁТ_41.md). Старый парсер
(app/parsing.py, заморожен) рендерит скан PDF в 144 dpi и отдаёт Tesseract как есть;
фото под углом он почти не читает. Здесь, до parse_file, страницы готовятся:
300 dpi, поиск листа и выпрямление перспективы, выравнивание наклона, снятие тени,
выпрямление изгиба строк. Результат — серый многостраничный TIFF, который
parse_file читает своим путём для изображений (_Parser.images) тем же Tesseract.

Что готовится: изображение (PNG, JPEG, TIFF) и PDF, где ни на одной странице нет
текстового слоя (меньше 25 знаков, тот же порог, что в парсере). PDF с текстом,
в том числе смешанный, и DOCX не трогаются. Любая ошибка подготовки не роняет
разбор: prepare_scan возвращает path=None и причину, разбирается исходный файл.

Лимиты парсера соблюдаются: страница не больше max_render_pixels, документ не
больше max_total_pixels (при 300 dpi это около 20 страниц A4; дальше dpi снижается
до 200, ниже готовить не стоит — тогда исходный путь). Исходное изображение больше
max_image_pixels не готовится: такой файл отклонит сам парсер.

Распознавание подготовленной копии (parse_in_parts): Tesseract с tessdata_best тратит
около 5 с на страницу A4 и не быстрее на 200 dpi (время идёт на строки, а не на
пиксели), плюс около 1 с на определение поворота. Скан № 858 (18 страниц) читался одним
процессом около 135 с, под нагрузкой дольше лимита парсера 180 с, и приложение
откатывалось на исходный скан. Поэтому копия от 6 страниц делится на части по порядку
страниц, каждая читается своим parse_file (свой процесс и свой лимит времени), части идут
параллельно, затем результат склеивается: номера страниц, смещения текста и ID фрагментов
те же, что дал бы один проход по всей копии.
"""
from __future__ import annotations

import hashlib
import math
import os
import re
import shutil
import tempfile
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from app.parsing import PARSER_LIMITS, _IMAGE_FORMATS, ParseCancelled, ParseError

SCAN_DPI = 300
MIN_DPI = 200
TEXT_CHARS = 25           # меньше знаков на странице PDF: текстового слоя нет (app/parsing.py: pdf)
PIXEL_SHARE = 0.9         # запас до max_total_pixels парсера
SHEET_AREA = (0.35, 0.95) # лист выпрямляется, если его четырёхугольник занимает такую долю кадра
A4_WIDTH_INCH = 210 / 25.4
SCAN_SUFFIXES = {".pdf", *_IMAGE_FORMATS}  # что может оказаться сканом; остальное не готовится
PART_PAGES = 3           # меньше страниц на часть не делим: запуск процесса чтения стоит около 1 с
PARTS = max(1, min(4, (os.cpu_count() or 2) // 2))  # Tesseract в процессе чтения берёт 2 потока
_PAGE_WARNING = re.compile(r"^Страница (\d+):")
NOTE = ("Скан подготовлен к распознаванию: страницы выровнены, тень убрана. "
        "Просмотр показывает подготовленную копию, оригинал можно скачать.")


@dataclass(frozen=True)
class Prepared:
    """path — TIFF для parse_file или None (разбирать исходный файл). info — поля для трассы."""
    path: Path | None
    info: dict = field(default_factory=dict)


def prepare_scan(source: Path, destination: Path, *, cancelled: Callable[[], bool] | None = None,
                 progress: Callable[[str, int, int], None] | None = None,
                 limits: dict | None = None) -> Prepared:
    """Подготовить скан или фото; при любой ошибке path=None и причина в info, без исключения."""
    limits = dict(PARSER_LIMITS) if limits is None else limits
    started = time.perf_counter()
    suffix = source.suffix.lower()
    try:
        if suffix == ".pdf":
            pages = _pdf_pages(source, limits)
        elif suffix in _IMAGE_FORMATS:
            pages = _image_pages(source, limits)
        else:
            return Prepared(None, {"scan_prep": "skipped", "scan_reason": "not_scan"})
        if isinstance(pages, str):
            return Prepared(None, {"scan_prep": "skipped", "scan_reason": pages})
        frames, sheets, count, dpi = [], 0, len(pages.sources), pages.dpi
        try:
            for index, load in enumerate(pages.sources):
                if cancelled and cancelled():
                    return Prepared(None, {"scan_prep": "skipped", "scan_reason": "cancelled"})
                if progress:
                    progress("Готовим скан к распознаванию", index, count)
                gray, found = prepare_page(load(), dpi)
                sheets += found
                frames.append(gray)
        finally:
            pages.close()
        _write_tiff(frames, destination, dpi or SCAN_DPI)
        if destination.stat().st_size > limits["max_file_bytes"]:
            destination.unlink(missing_ok=True)
            return Prepared(None, {"scan_prep": "skipped", "scan_reason": "tiff_too_large"})
        return Prepared(destination, {"scan_prep": "applied", "scan_dpi": dpi or 0, "page_count": count,
                                      "sheet_found": sheets, "scan_seconds": round(time.perf_counter() - started, 2)})
    except Exception as exc:  # noqa: BLE001. Подготовка необязательна: откат на исходный файл
        destination.unlink(missing_ok=True)
        return Prepared(None, {"scan_prep": "failed", "scan_reason": type(exc).__name__})


# --- Распознавание копии частями ---------------------------------------------------

def parse_in_parts(path: Path, page_count: int, parse: Callable, file_id: str, document_id: str,
                   output_dir: Path, *, progress: Callable | None = None,
                   cancelled: Callable[[], bool] | None = None, parts: int | None = None) -> dict:
    """parse_file по подготовленному TIFF: от 2 * PART_PAGES страниц частями параллельно.

    parse — app.parsing.parse_file (передаётся снаружи, чтобы тесты могли его подменить).
    Результат и страницы page-N.png в output_dir такие же, как у одного вызова parse по
    всей копии. Ошибка любой части останавливает остальные и поднимается дальше (jobs
    тогда читает исходный файл); отмена пользователем даёт ParseCancelled. Часть без
    текста (no_text, например чистые страницы в конце) не ошибка всего скана: тогда копия
    читается одним вызовом, как раньше.
    """
    parts = min(parts or PARTS, max(1, page_count // PART_PAGES))
    if parts <= 1:
        return parse(path, file_id, document_id, output_dir, progress=progress, cancelled=cancelled)
    bounds = [round(i * page_count / parts) for i in range(parts + 1)]
    work = Path(tempfile.mkdtemp(prefix=".parts-", dir=Path(output_dir).parent))
    try:
        files = _split_tiff(Path(path), bounds, work)
        failed, lock, done = threading.Event(), threading.Lock(), [0] * parts

        def stop() -> bool:
            return failed.is_set() or bool(cancelled and cancelled())

        def run(index: int) -> dict:
            def step(stage, value=0, total=1) -> None:
                if not progress:
                    return
                with lock:  # parse_file зовёт progress из своего потока; счёт страниц общий
                    if str(stage).startswith("Распознано"):
                        done[index] = int(value)
                    progress(stage, sum(done), page_count)
            try:
                return parse(files[index], file_id, document_id, work / f"part-{index}",
                             progress=step, cancelled=stop)
            except BaseException:
                failed.set()
                raise

        with ThreadPoolExecutor(parts, thread_name_prefix="punkt-ocr") as pool:
            futures = [pool.submit(run, index) for index in range(parts)]
        errors = [f.exception() for f in futures if f.exception() is not None]
        if cancelled and cancelled():
            raise ParseCancelled()
        if errors:
            error = next((e for e in errors if not isinstance(e, ParseCancelled)), errors[0])
            if isinstance(error, ParseError) and error.code == "no_text":
                return parse(path, file_id, document_id, output_dir, progress=progress, cancelled=cancelled)
            raise error
        results = [f.result() for f in futures]
        merged = _merge_parts(results, bounds, Path(path).name, file_id, document_id)
        destination = Path(output_dir)
        destination.mkdir(parents=True, exist_ok=True)
        for old in destination.glob("page-*.png"):
            if re.fullmatch(r"page-\d+\.png", old.name):
                old.unlink()
        for index, start in enumerate(bounds[:-1]):
            for number in range(1, len(results[index]["page_sizes"]) + 1):
                os.replace(work / f"part-{index}" / f"page-{number}.png", destination / f"page-{start + number}.png")
        return merged
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _split_tiff(path: Path, bounds: list[int], folder: Path) -> list[Path]:
    """Многостраничный TIFF → части по границам bounds (страницы по порядку), тот же dpi."""
    from PIL import Image
    files = []
    with Image.open(path, formats=["TIFF"]) as image:
        dpi = round((image.info.get("dpi") or (SCAN_DPI,))[0])
        for index in range(len(bounds) - 1):
            frames = []
            for number in range(bounds[index], bounds[index + 1]):
                image.seek(number)
                frames.append(np.asarray(image.convert("L")))
            files.append(folder / f"part-{index}.tiff")
            _write_tiff(frames, files[-1], dpi)
    return files


def _merge_parts(results: list[dict], bounds: list[int], file_name: str, file_id: str, document_id: str) -> dict:
    """Результаты частей → результат одного прохода: страницы и ID как в app/parsing.py:add_span."""
    spans, sizes, ocr_pages, warnings, limitations = [], [], [], [], []
    for result, start in zip(results, bounds):
        for span in result["spans"]:
            page, text = span["page"] + start, span["text"]
            char_start = spans[-1]["char_end"] + 1 if spans else 0
            stable = f"{document_id}\0{file_id}\0{page}\0{len(spans)}\0{text}"
            spans.append({**span, "id": "src_" + hashlib.sha256(stable.encode()).hexdigest()[:24],
                          "file_name": file_name, "page": page, "page_index": page - 1,
                          "char_start": char_start, "char_end": char_start + len(text)})
        sizes += result["page_sizes"]
        ocr_pages += [{**item, "page": item["page"] + start} for item in result["ocr_pages"]]
        warnings += [_PAGE_WARNING.sub(lambda m, s=start: f"Страница {int(m.group(1)) + s}:", w) for w in result["warnings"]]
        limitations += result["source_limitations"]
    if sum(len(s["text"]) for s in spans) > PARSER_LIMITS["max_text_chars"]:
        raise ParseError("Слишком большой объём извлечённого текста", "text_limit")
    limitations = list(dict.fromkeys(limitations))
    return {"spans": spans, "pages": len(sizes), "page_sizes": sizes, "warnings": list(dict.fromkeys(warnings)),
            "mime": results[0]["mime"], "ocr_pages": ocr_pages, "source_complete": not limitations,
            "source_limitations": limitations}


# --- Источники страниц -------------------------------------------------------------

@dataclass
class _Pages:
    sources: list[Callable[[], np.ndarray]]  # страница RGB по требованию: в памяти одна исходная
    dpi: int | None                           # None: фото, разрешение неизвестно
    close: Callable[[], None] = lambda: None


def _pdf_pages(path: Path, limits: dict) -> _Pages | str:
    import pypdfium2 as pdfium
    document = pdfium.PdfDocument(str(path))
    try:
        return _pdf_scan_pages(document, limits)
    except BaseException:
        document.close()
        raise


def _pdf_scan_pages(document, limits: dict) -> _Pages | str:
    count = len(document)
    if not 0 < count <= limits["max_pages"]:
        document.close()
        return "page_count"
    areas = []
    for index in range(count):
        page = document[index]
        text = page.get_textpage()
        chars = sum(not c.isspace() for c in text.get_text_range())
        text.close()
        width, height = page.get_size()
        page.close()
        if chars >= TEXT_CHARS or width <= 0 or height <= 0 or max(width, height) > 15_000:
            document.close()
            return "text_layer" if chars >= TEXT_CHARS else "page_size"
        areas.append(width * height / 72 ** 2)  # дюймы²
    dpi = min(SCAN_DPI, math.sqrt(PIXEL_SHARE * limits["max_total_pixels"] / sum(areas)),
              math.sqrt(limits["max_render_pixels"] / max(areas)))
    if dpi < MIN_DPI:
        document.close()
        return "too_many_pixels"
    dpi = int(dpi)

    def loader(index: int) -> Callable[[], np.ndarray]:
        def load() -> np.ndarray:
            page = document[index]
            bitmap = page.render(scale=dpi / 72)
            image = np.array(bitmap.to_pil().convert("RGB"))
            bitmap.close()
            page.close()
            return image
        return load
    return _Pages([loader(i) for i in range(count)], dpi, document.close)


def _image_pages(path: Path, limits: dict) -> _Pages | str:
    from PIL import Image, ImageOps
    with Image.open(path, formats=[_IMAGE_FORMATS[path.suffix.lower()]]) as image:
        count = getattr(image, "n_frames", 1)
        if count > limits["max_pages"]:
            return "page_count"
        for index in range(count):
            image.seek(index)
            if image.width * image.height > limits["max_image_pixels"]:
                return "pixel_limit"  # такой файл отклонит парсер; не обходим его проверку

    def loader(index: int) -> Callable[[], np.ndarray]:
        def load() -> np.ndarray:
            with Image.open(path, formats=[_IMAGE_FORMATS[path.suffix.lower()]]) as image:
                image.seek(index)
                frame = image.copy()
            # Поворот из EXIF телефона: в TIFF метаданные не переносятся.
            return np.array(ImageOps.exif_transpose(frame).convert("RGB"))
        return load
    return _Pages([loader(i) for i in range(count)], None)


def _write_tiff(frames: list[np.ndarray], destination: Path, dpi: int) -> None:
    from PIL import Image
    images = [Image.fromarray(f) for f in frames]
    images[0].save(destination, format="TIFF", save_all=True, append_images=images[1:],
                   compression="tiff_deflate", dpi=(dpi, dpi))


# --- Одна страница -----------------------------------------------------------------

def prepare_page(image: np.ndarray, dpi: int | None) -> tuple[np.ndarray, bool]:
    """RGB страницы → серая выровненная страница и найден ли лист.

    Лист (фото под углом) выпрямляется на A4 при dpi (у фото 300 dpi), затем наклон,
    тень и изгиб строк. Если листа нет, страница остаётся в своём размере, но не больше
    max_render_pixels парсера.
    """
    import cv2
    image, found = flatten_page(image, round(A4_WIDTH_INCH * (dpi or SCAN_DPI)))
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    limit = PARSER_LIMITS["max_render_pixels"]
    if gray.size > limit:
        factor = math.sqrt(limit / gray.size) * 0.999
        gray = cv2.resize(gray, None, fx=factor, fy=factor, interpolation=cv2.INTER_AREA)
    angle = estimate_skew(gray)
    if abs(angle) >= 0.2:
        gray = rotate(gray, angle)
    gray = remove_shadow(gray)
    gray, _ = dewarp_strips(gray)
    return gray, found


def estimate_skew(gray: np.ndarray, limit: float = 10.0) -> float:
    """Угол наклона строк (градусы) по максимуму дисперсии горизонтальной проекции."""
    import cv2
    scale = 1000 / max(gray.shape)
    small = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    ink = cv2.adaptiveThreshold(small, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 15)
    h, w = ink.shape
    centre = (w / 2, h / 2)

    def score(angle):
        m = cv2.getRotationMatrix2D(centre, angle, 1.0)
        rotated = cv2.warpAffine(ink, m, (w, h), flags=cv2.INTER_NEAREST)
        return float(np.var(np.diff(rotated.sum(axis=1, dtype=np.float64))))

    best = max(np.arange(-limit, limit + 0.01, 0.5), key=score)
    return float(max(np.arange(best - 0.5, best + 0.51, 0.1), key=score))


def rotate(gray: np.ndarray, angle: float) -> np.ndarray:
    import cv2
    h, w = gray.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(gray, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=255)


def remove_shadow(gray: np.ndarray) -> np.ndarray:
    """Фон (дилатация + медиана) делится из изображения: тень и неравномерный свет уходят."""
    import cv2
    k = max(7, int(round(gray.shape[1] / 350)) | 1)
    background = cv2.medianBlur(cv2.dilate(gray, np.ones((k, k), np.uint8)), 21 if gray.shape[1] < 3000 else 31)
    return cv2.normalize(cv2.divide(gray, background, scale=255), None, 0, 255, cv2.NORM_MINMAX)


def _order_quad(points: np.ndarray) -> np.ndarray:
    s, d = points.sum(axis=1), np.diff(points, axis=1).ravel()
    return np.array([points[np.argmin(s)], points[np.argmin(d)], points[np.argmax(s)], points[np.argmax(d)]],
                    dtype=np.float32)


def flatten_page(image: np.ndarray, out_width: int) -> tuple[np.ndarray, bool]:
    """Фото: самый большой светлый выпуклый четырёхугольник → перспектива на A4.

    Выпрямляется, только если четырёхугольник занимает 35–95% кадра (SHEET_AREA):
    у скана во весь кадр и у снимка, где лист не найден, изображение остаётся как есть.
    Лист шире высоты кладётся альбомным A4 (поворот страницы потом делает OSD парсера).
    """
    import cv2
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    scale = 800 / max(gray.shape)
    small = cv2.GaussianBlur(cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA), (5, 5), 0)
    _, mask = cv2.threshold(small, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return image, False
    hull = cv2.convexHull(max(contours, key=cv2.contourArea))
    quad = None
    for eps in (0.01, 0.02, 0.03, 0.05):
        approx = cv2.approxPolyDP(hull, eps * cv2.arcLength(hull, True), True)
        if len(approx) == 4 and cv2.isContourConvex(approx):
            quad = approx
            break
    if quad is None or not SHEET_AREA[0] <= cv2.contourArea(quad) / small.size <= SHEET_AREA[1]:
        return image, False
    src = _order_quad(quad.reshape(4, 2).astype(np.float32) / scale)
    top, left = np.linalg.norm(src[1] - src[0]), np.linalg.norm(src[3] - src[0])
    width, height = out_width, round(out_width * 297 / 210)
    if top > left:  # альбомный лист
        width, height = height, width
    dst = np.array([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]], dtype=np.float32)
    matrix = cv2.getPerspectiveTransform(src, dst)
    return cv2.warpPerspective(image, matrix, (width, height), flags=cv2.INTER_CUBIC,
                               borderMode=cv2.BORDER_REPLICATE), True


def dewarp_strips(gray: np.ndarray, strips: int = 24, max_shift: int = 60) -> tuple[np.ndarray, float]:
    """Изгиб страницы, у которого сдвиг строк по вертикали зависит от x (лист изогнут как цилиндр).

    Профиль строк каждой вертикальной полосы совмещается с соседней, сдвиги копятся от
    центра, сглаживаются полиномом 4-й степени и снимаются remap. Возвращает изображение
    и наибольший сдвиг в пикселях.
    """
    import cv2
    h, w = gray.shape
    if h <= 2 * max_shift + 10 or w < strips * 4:
        return gray, 0.0
    ink = cv2.adaptiveThreshold(gray, 1, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 15).astype(np.float32)
    edges = np.linspace(0, w, strips + 1).astype(int)
    profiles = []
    for a, b in zip(edges[:-1], edges[1:]):
        p = cv2.GaussianBlur(ink[:, a:b].sum(axis=1).reshape(-1, 1), (1, 9), 0).ravel()
        profiles.append(p - p.mean())
    weights = np.array([float(np.abs(p).sum()) for p in profiles])
    if weights.max() <= 0:
        return gray, 0.0
    centre, shifts = strips // 2, np.zeros(strips)

    def best_shift(p, q):  # сдвиг q относительно p; между соседними полосами он мал
        values = {s: float(np.dot(p[max_shift:-max_shift], np.roll(q, -s)[max_shift:-max_shift]))
                  for s in range(-max_shift // 4, max_shift // 4 + 1)}
        return max(values, key=values.get)

    for i in range(centre + 1, strips):
        shifts[i] = shifts[i - 1] + (best_shift(profiles[i - 1], profiles[i]) if weights[i] > 0.05 * weights.max() else 0)
    for i in range(centre - 1, -1, -1):
        shifts[i] = shifts[i + 1] + (best_shift(profiles[i + 1], profiles[i]) if weights[i] > 0.05 * weights.max() else 0)
    xs = (edges[:-1] + edges[1:]) / 2
    dy = np.polyval(np.polyfit(xs, shifts, 4, w=np.sqrt(weights + 1e-6)), np.arange(w)).astype(np.float32)
    dy -= dy[w // 2]
    map_x, map_y = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    out = cv2.remap(gray, map_x, map_y + dy[None, :], cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    return out, float(np.abs(dy).max())
