"""Bounded local parsing and source geometry for the Пункт application.

Each parse runs in a spawned process: callbacks and application state stay in
the parent. Pages are committed only after successful completion. No library
here uploads a document, follows DOCX links or executes embedded content.
"""
from __future__ import annotations

import csv
import hashlib
import io
import math
import multiprocessing as mp
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile
import time
import zipfile
from collections import Counter


PARSER_LIMITS = {
    "max_file_bytes": 25 * 1024 * 1024,
    "max_pages": 50,
    "max_image_pixels": 40_000_000,
    "max_render_pixels": 16_000_000,
    "max_total_pixels": 180_000_000,
    "max_text_chars": 2_000_000,
    "max_zip_entries": 2000,
    "max_zip_bytes": 80 * 1024 * 1024,
    "max_zip_member_bytes": 30 * 1024 * 1024,
    "timeout_seconds": 180,
    "ocr_timeout_seconds": 35,
}
_MIMES = {".pdf": "application/pdf", ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".txt": "text/plain", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".tif": "image/tiff", ".tiff": "image/tiff"}
_IMAGE_FORMATS = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".tif": "TIFF", ".tiff": "TIFF"}
_CLAUSE = re.compile(r"^\s*(?:(\d{1,3}(?:\.\d{1,3}){1,6})[.)]?(?:\s|$)|(\d{1,3})[.)](?:\s|$))")
_TOKEN = re.compile(r"[^\W_]+")
_LAYER_MIN_WORDS = 20     # столько уверенно распознанных слов нужно, чтобы сверить с ними текст PDF
_LAYER_MAX_MISSING = .05  # какой доли распознанных слов может не быть в тексте PDF (ошибки Tesseract)
_LAYER_MAX_MISSING_NUMBERS = .1  # чисел на странице мало: одна ошибка на десять; при испорченной кодировке неверны почти все


class ParseError(ValueError):
    def __init__(self, message: str, code: str = "parse_error"):
        super().__init__(message)
        self.code = code


class ParseCancelled(ParseError):
    def __init__(self, message: str = "Обработка отменена"):
        super().__init__(message, "cancelled")


def ocr_status() -> dict:
    """Inspect the actual local executable and language resources, bounded."""
    executable = shutil.which("tesseract")
    if not executable:
        return {"available": False, "languages": [], "error": "Tesseract не установлен"}
    command = [executable, "--list-langs"]
    try:
        completed = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5, check=False)
        lines = (completed.stdout + "\n" + completed.stderr).splitlines()
        languages = sorted({line.strip() for line in lines if re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_/-]*", line.strip())})
        available = completed.returncode == 0 and {"rus", "eng"}.issubset(languages)
        return {"available": available, "languages": languages, **({} if available else {"error": "Для OCR требуются локальные языки rus и eng"})}
    except (OSError, subprocess.TimeoutExpired):
        return {"available": False, "languages": [], "error": "Не удалось проверить локальный Tesseract"}


def _preflight(path: Path, limits: dict, deep: bool = True) -> str:
    if not path.is_file():
        raise ParseError("Загруженный файл не найден", "file_missing")
    if path.stat().st_size > limits["max_file_bytes"]:
        raise ParseError("Файл превышает допустимый размер", "file_too_large")
    extension = path.suffix.lower()
    if extension not in _MIMES:
        raise ParseError("Поддерживаются PDF, DOCX, PNG, JPEG, TIFF и TXT", "unsupported_format")
    with path.open("rb") as stream:
        magic = stream.read(16)
    if extension == ".pdf" and not magic.startswith(b"%PDF-"):
        raise ParseError("Содержимое файла не соответствует PDF", "invalid_pdf")
    if extension in _IMAGE_FORMATS:
        valid_magic = {"PNG": magic.startswith(b"\x89PNG\r\n\x1a\n"),
                       "JPEG": magic.startswith(b"\xff\xd8\xff"),
                       "TIFF": magic[:4] in {b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+"}}
        if not valid_magic[_IMAGE_FORMATS[extension]]:
            raise ParseError("Содержимое изображения не соответствует расширению. Сохраните его как PNG, JPEG или TIFF.", "invalid_image_format")
    if extension == ".docx" and deep:
        try:
            with zipfile.ZipFile(path) as archive:
                infos = archive.infolist()
                names = {info.filename for info in infos}
                if "word/document.xml" not in names or "[Content_Types].xml" not in names:
                    raise ParseError("Архив не содержит документа DOCX", "invalid_docx")
                if len(infos) > limits["max_zip_entries"] or sum(i.file_size for i in infos) > limits["max_zip_bytes"]:
                    raise ParseError("Слишком большой распакованный DOCX", "unsafe_archive")
                for info in infos:
                    parts = Path(info.filename.replace("\\", "/")).parts
                    if info.filename.startswith(("/", "\\")) or ".." in parts or info.flag_bits & 1:
                        raise ParseError("Небезопасный или зашифрованный DOCX", "unsafe_archive")
                    if info.file_size > limits["max_zip_member_bytes"]:
                        raise ParseError("Слишком большой компонент DOCX", "unsafe_archive")
                    if info.file_size > 1_000_000 and info.file_size / max(info.compress_size, 1) > 300:
                        raise ParseError("Подозрительная степень сжатия DOCX", "unsafe_archive")
                    if info.filename.lower().endswith(("vbaproject.bin", ".exe", ".dll")):
                        raise ParseError("DOCX содержит исполняемое вложение", "unsafe_archive")
                # Do not allow an XML entity expansion attack before python-docx.
                for info in infos:
                    if info.filename.endswith((".xml", ".rels")):
                        data = archive.read(info)
                        if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
                            raise ParseError("DOCX содержит запрещённые XML-объявления", "unsafe_archive")
        except (zipfile.BadZipFile, RuntimeError) as exc:
            raise ParseError("Повреждённый или защищённый DOCX", "invalid_docx") from exc
    return extension


def _stop_worker(process) -> None:
    if process.is_alive():
        try:
            if os.name == "posix" and os.getpgid(process.pid) == process.pid:
                os.killpg(process.pid, signal.SIGTERM)
            else:
                process.terminate()
        except ProcessLookupError:
            pass
        process.join(timeout=1)
        if process.is_alive():
            try:
                if os.name == "posix" and os.getpgid(process.pid) == process.pid:
                    os.killpg(process.pid, signal.SIGKILL)
                else:
                    process.kill()
            except ProcessLookupError:
                pass
            process.join(timeout=1)


def _has_message(connection) -> bool:
    """Осталось ли что-то в канале завершившегося процесса. Результат мог прийти уже после последней
    проверки канала: на загруженной машине он терялся, и чтение считалось неудачным."""
    try:
        return connection.poll()
    except (EOFError, OSError):  # канал пуст и закрыт
        return False


def parse_file(path, file_id, document_id, output_dir, progress=None, cancelled=None, *, allow_empty_ocr=False) -> dict:
    """Parse a file and write page-N.png files. All boxes use PNG coordinates.

    Raises ParseError(code) for input/dependency failures, ParseCancelled when
    the callback asks to stop. Safe for calls from FastAPI worker threads and
    for macOS spawn: neither callback is passed to the spawned process.
    """
    if cancelled and cancelled():
        raise ParseCancelled()
    source = Path(path).resolve()
    destination = Path(output_dir).resolve()
    limits = dict(PARSER_LIMITS)
    limits["allow_empty_ocr"] = bool(allow_empty_ocr)
    extension = _preflight(source, limits, deep=False)
    destination.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".parse-", dir=destination))
    context = mp.get_context("spawn")
    receive, send = context.Pipe(duplex=False)
    process = context.Process(target=_parse_worker, args=(str(source), extension, str(file_id), str(document_id), str(staging), limits, send), daemon=False)
    started = time.monotonic()
    result = None
    try:
        process.start()
        send.close()
        while True:
            if cancelled and cancelled():
                raise ParseCancelled()
            if time.monotonic() - started > limits["timeout_seconds"]:
                raise ParseError("Обработка превысила лимит времени. Попробуйте меньший файл", "parse_timeout")
            if receive.poll(0.1):
                try:
                    message = receive.recv()
                except EOFError:
                    break
                if message["kind"] == "progress" and progress:
                    progress(message["stage"], message["done"], message["total"])
                elif message["kind"] == "error":
                    raise ParseError(message["message"], message["code"])
                elif message["kind"] == "result":
                    result = message["value"]
                    break
            elif not process.is_alive() and not _has_message(receive):
                break
        if result is None:
            raise ParseError("Процесс чтения файла завершился без результата", "parser_failed")
        process.join(timeout=2)
        if cancelled and cancelled():
            raise ParseCancelled()
        # Only server-created output names are committed; never extract names
        # supplied by an archive into the filesystem.
        for old in destination.glob("page-*.png"):
            if re.fullmatch(r"page-\d+\.png", old.name):
                old.unlink()
        for artifact in staging.iterdir():
            if re.fullmatch(r"page-\d+\.png", artifact.name) or artifact.name == "reading-copy.pdf":
                os.replace(artifact, destination / artifact.name)
        return result
    finally:
        _stop_worker(process)
        receive.close()
        send.close()
        shutil.rmtree(staging, ignore_errors=True)


def without_credentials(environment) -> dict[str, str]:
    """Окружение для внешних программ и разбора файлов: без ключей и паролей (AITUNNEL_KEY, PUNKT_LLM_API_KEY…)."""
    return {name: value for name, value in environment.items()
            if not re.search(r"(?:KEY|TOKEN|SECRET|PASSWORD)$", name, re.I)}


def _parse_worker(path, extension, file_id, document_id, output_dir, limits, connection):
    try:
        for credential in set(os.environ) - set(without_credentials(os.environ)):
            os.environ.pop(credential, None)
        os.environ["OPENBLAS_NUM_THREADS"] = "1"
        os.environ["OMP_THREAD_LIMIT"] = "2"
        if os.name == "posix":
            os.setsid()
            try:
                import resource
                cpu_seconds = max(1, math.ceil(limits["timeout_seconds"]))
                resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 5))
                # RLIMIT_AS on macOS is not a reliable resident-memory limit.
                if os.uname().sysname == "Linux":
                    resource.setrlimit(resource.RLIMIT_AS, (2 * 1024**3, 2 * 1024**3))
            except (ImportError, OSError, ValueError):
                pass
        _preflight(Path(path), limits)
        parser = _Parser(Path(path), file_id, document_id, Path(output_dir), limits, connection)
        if extension == ".pdf":
            parser.pdf()
        elif extension == ".docx":
            parser.docx()
        elif extension == ".txt":
            parser.text()
        else:
            parser.images()
        if not parser.spans and not (limits.get("allow_empty_ocr") and parser.ocr_pages):
            raise ParseError("Читаемый текст не найден. Загрузите более чёткий документ", "no_text")
        value = {"spans": parser.spans, "pages": len(parser.page_sizes), "page_sizes": parser.page_sizes, "warnings": list(dict.fromkeys(parser.warnings)), "mime": _MIMES[extension],
                 "ocr_pages": parser.ocr_pages, "source_complete": not parser.source_limitations, "source_limitations": list(dict.fromkeys(parser.source_limitations))}
        if extension == ".docx":
            value.update(auto_numbered=parser.auto_numbered, source_notes=parser.source_notes, word_edits=parser.word_edits)
        connection.send({"kind": "result", "value": value})
    except ParseError as exc:
        connection.send({"kind": "error", "message": str(exc), "code": exc.code})
    except MemoryError:
        connection.send({"kind": "error", "message": "Документ требует слишком много памяти", "code": "memory_limit"})
    except Exception:
        # Do not put document text, parser internals or local paths in UI errors.
        connection.send({"kind": "error", "message": "Не удалось прочитать файл: повреждённый или неподдерживаемый документ", "code": "parse_error"})
    finally:
        connection.close()


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
_ADDED, _DROPPED = (_W + "ins", _W + "moveTo"), (_W + "del", _W + "moveFrom")
_OLD_FORMATTING = tuple(_W + name + "Change" for name in ("rPr", "pPr", "sectPr", "tblPr", "tblPrEx", "tblGrid", "trPr", "tcPr", "numbering"))


def accept_changes(root) -> bool:
    """Принять правки в разметке Word, как кнопка «Принять все»: вставленное входит в текст, удалённое нет.

    Меняет дерево на месте. True, если правили текст (одна смена оформления не в счёт). Правки внутри
    формул и вставленные формулы остаются неразобранными: формул парсер не читает и честно об этом скажет.
    """
    def drop(node):
        if node.getparent() is not None:
            node.getparent().remove(node)

    for node in list(root.iter(*_OLD_FORMATTING)):  # раньше остального: в прежнем оформлении лежат и старые отметки
        drop(node)
    edited, open_ended = False, {}  # open_ended: абзацы с удалённым знаком конца, они сливаются со следующими
    for node in list(root.iter(*_ADDED, *_DROPPED, _W + "cellIns", _W + "cellDel")):
        holder, removed = node.getparent(), node.tag in (*_DROPPED, _W + "cellDel")
        if holder.tag == _W + "numPr":
            drop(node)  # вставлен номер списка, а не текст
            continue
        if holder.tag in (_W + "trPr", _W + "tcPr"):
            drop(holder.getparent() if removed else node)
        elif holder.tag == _W + "rPr" and holder.getparent().tag == _W + "pPr":
            if removed:
                open_ended[holder.getparent().getparent()] = True
            drop(node)
        elif holder.tag == _W + "rPr" or holder.tag.startswith(_M) or not removed and next(node.iter(_M + "t"), None) is not None:
            continue
        else:
            if not removed:
                for child in list(node):
                    node.addprevious(child)
            drop(node)
        edited = True
    for paragraph in open_ended:
        while paragraph.getparent() is not None:
            following = paragraph.getnext()
            while following is not None and following.tag != _W + "p" and not len(following):
                following = following.getnext()  # закладки и границы примечаний между абзацами
            if following is None or following.tag != _W + "p":
                break  # дальше таблица или конец ячейки: сливать не с чем
            if not any((t.text or "").strip() for t in paragraph.iter(_W + "t")):  # от абзаца ничего не осталось
                for properties in paragraph.findall(_W + "pPr"):
                    paragraph.remove(properties)
                paragraph[:0] = following.findall(_W + "pPr")
            for child in list(following):
                if child.tag != _W + "pPr":
                    paragraph.append(child)
            drop(following)
            if following not in open_ended:
                break
    return edited


class _Parser:
    def __init__(self, path, file_id, document_id, output_dir, limits, connection):
        self.path, self.file_id, self.document_id = path, file_id, document_id
        self.output_dir, self.limits, self.connection = output_dir, limits, connection
        self.spans, self.page_sizes, self.warnings = [], [], []
        self.source_limitations = []
        self.source_notes = []  # что учесть, хотя прочитано всё
        self.auto_numbered = []  # начала абзацев DOCX, у которых номер ставит Word
        self.ocr_pages = []
        self.total_pixels = self.total_chars = 0
        self._ocr_checked = False

    def progress(self, stage, done, total):
        self.connection.send({"kind": "progress", "stage": stage, "done": done, "total": total})

    def incomplete(self, code, message):
        self.source_limitations.append(code)
        self.warnings.append(message)

    def save_page(self, image):
        if len(self.page_sizes) >= self.limits["max_pages"]:
            raise ParseError("Превышен лимит страниц", "too_many_pages")
        width, height = image.size
        if width <= 0 or height <= 0 or width * height > self.limits["max_render_pixels"]:
            raise ParseError("Страница имеет слишком большое разрешение", "pixel_limit")
        self.total_pixels += width * height
        if self.total_pixels > self.limits["max_total_pixels"]:
            raise ParseError("Суммарное разрешение документа слишком велико", "pixel_limit")
        page = len(self.page_sizes) + 1
        image.convert("RGB").save(self.output_dir / f"page-{page}.png", optimize=False)
        self.page_sizes.append([width, height])
        return page

    def add_span(self, text, bbox, page, method, quality="normal", clause=None):
        text = text.strip()
        if not text:
            return
        self.total_chars += len(text)
        if self.total_chars > self.limits["max_text_chars"]:
            raise ParseError("Слишком большой объём извлечённого текста", "text_limit")
        box = [round(max(0.0, min(1.0, float(v))), 7) for v in bbox]
        if box[2] <= box[0] or box[3] <= box[1]:
            return
        if clause is None:
            match = _CLAUSE.match(text)
            clause = (match.group(1) or match.group(2)) if match else ""
        stable = f"{self.document_id}\0{self.file_id}\0{page}\0{len(self.spans)}\0{text}"
        source_id = "src_" + hashlib.sha256(stable.encode()).hexdigest()[:24]
        # Character offsets address the immutable extracted file text, not PDF
        # bytes, Word XML or a later user-corrected span. One LF joins adjacent
        # spans; embedded newlines inside a span are retained verbatim.
        char_start = self.spans[-1]["char_end"] + 1 if self.spans else 0
        self.spans.append({
            "id": source_id, "document_id": self.document_id, "file_id": self.file_id,
            "file_name": self.path.name, "page": page, "page_index": page - 1,
            "printed_page_label": None, "clause": clause, "clause_path": clause,
            "text": text, "original_text": text, "char_start": char_start,
            "char_end": char_start + len(text), "offset_basis": "extracted_file_text_v1",
            "bbox": box, "method": method, "quality": quality,
            "revision": 1, "parse_revision": 1,
        })

    def _ocr(self, image):
        if not self._ocr_checked:
            status = ocr_status()
            if not status["available"]:
                raise ParseError(status["error"] + ". Установите tesseract и языковые данные rus+eng", "ocr_unavailable")
            self._ocr_checked = True
        temporary = self.output_dir / "ocr-input.png"
        image.convert("RGB").save(temporary)
        executable = shutil.which("tesseract")
        # Flags work even when TESSDATA_PREFIX contains only traineddata files
        # and not the optional share/tessdata/configs/tsv installation file.
        command = [executable, str(temporary), "stdout", "-l", "rus+eng", "--psm", "3", "-c", "tessedit_create_tsv=1", "-c", "tessedit_create_txt=0"]
        try:
            result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", timeout=self.limits["ocr_timeout_seconds"], check=False, env={**os.environ, "OMP_THREAD_LIMIT": "2"})
        except subprocess.TimeoutExpired as exc:
            raise ParseError("Распознавание страницы превысило лимит времени", "ocr_timeout") from exc
        finally:
            temporary.unlink(missing_ok=True)
        if result.returncode:
            raise ParseError("Локальный OCR не смог распознать страницу", "ocr_failed")
        if len(result.stdout) > 10_000_000:
            raise ParseError("Слишком большой результат OCR", "text_limit")
        if not result.stdout.startswith("level\tpage_num\t"):
            raise ParseError("Локальный OCR не вернул координаты текста", "ocr_failed")
        groups = {}
        for item in csv.DictReader(io.StringIO(result.stdout), delimiter="\t", quoting=csv.QUOTE_NONE):
            if item.get("level") != "5" or not (item.get("text") or "").strip():
                continue
            try:
                confidence = float(item["conf"])
                left, top, width, height = (int(item[key]) for key in ("left", "top", "width", "height"))
            except (ValueError, KeyError):
                continue
            key = tuple(item.get(k, "") for k in ("block_num", "par_num", "line_num"))
            groups.setdefault(key, []).append({"text": item["text"], "x0": left, "top": top, "x1": left + width, "bottom": top + height, "confidence": confidence})
        lines = [{**_words_line(words), "words": words} for words in groups.values()]
        lines.sort(key=lambda line: (line["top"], line["x0"]))
        return lines

    def _orient(self, image):
        """Use EXIF first and local OSD only when it has adequate evidence."""
        from PIL import ImageOps
        image = ImageOps.exif_transpose(image).convert("RGB")
        temporary = self.output_dir / "orientation.png"
        status = ocr_status()
        if not status["available"] or "osd" not in status["languages"]:
            return image
        image.save(temporary)
        try:
            result = subprocess.run([shutil.which("tesseract"), str(temporary), "stdout", "-l", "osd", "--psm", "0"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=min(8, self.limits["ocr_timeout_seconds"]), check=False, env={**os.environ, "OMP_THREAD_LIMIT": "2"})
            rotation = re.search(r"Rotate:\s*(90|180|270)", result.stdout)
            confidence = re.search(r"Orientation confidence:\s*([\d.]+)", result.stdout)
            if result.returncode == 0 and rotation and confidence and float(confidence.group(1)) >= 5:
                image = image.rotate(-int(rotation.group(1)), expand=True)
                self.warnings.append("Ориентация страницы исправлена локальным OCR; просмотр показывает исправленную копию.")
        except (subprocess.TimeoutExpired, OSError):
            pass
        finally:
            temporary.unlink(missing_ok=True)
        return image

    def _image_spans(self, image, method="ocr", layer=()):
        """Распознать страницу. layer: видимые слова PDF на ней (_visible_words); если распознанное с ними
        сошлось, фрагменты не создаются и возвращается номер страницы: вызывающий берёт точный текст PDF."""
        image = self._orient(image)
        page = self.save_page(image)
        reason = None
        try:
            lines = self._ocr(image)
        except ParseError as exc:
            if not self.limits.get("allow_empty_ocr") or exc.code not in {"ocr_unavailable", "ocr_timeout", "ocr_failed"}:
                raise
            lines, reason = [], exc.code
        if layer and _layer_matches(layer, lines):
            return page
        self._lines_to_spans(lines, page, image.width, image.height, method)
        self.ocr_pages.append({"page": page, "status": "tesseract" if lines else "unresolved", "reason": reason or (None if lines else "no_text")})
        if not lines:
            self.incomplete("page_without_readable_text", f"Страница {page}: читаемый текст не обнаружен.")

    def _lines_to_spans(self, lines, page, width, height, method, origin=(0, 0)):
        paragraphs = []
        current = []
        previous = None
        for line in lines:
            gap = line["top"] - previous["bottom"] if previous else 0
            line_height = max(1, line["bottom"] - line["top"])
            starts_clause = bool(_CLAUSE.match(line["text"]))
            if current and (starts_clause or gap > line_height * 0.85):
                paragraphs.append(current)
                current = []
            current.append(line)
            previous = line
        if current:
            paragraphs.append(current)
        for group in paragraphs:
            text = "\n".join(line["text"] for line in group)
            box = [(min(line["x0"] for line in group) - origin[0]) / width, (min(line["top"] for line in group) - origin[1]) / height, (max(line["x1"] for line in group) - origin[0]) / width, (max(line["bottom"] for line in group) - origin[1]) / height]
            quality = "needs_review" if any(line.get("review", False) for line in group) else "normal"
            self.add_span(text, box, page, method, quality)

    def pdf(self):
        import pdfplumber
        import pypdfium2 as pdfium
        try:
            rendering = pdfium.PdfDocument(str(self.path))
        except Exception as exc:
            raise ParseError("PDF повреждён или защищён паролем. Загрузите доступную копию", "invalid_or_encrypted_pdf") from exc
        try:
            count = len(rendering)
            if not 0 < count <= self.limits["max_pages"]:
                raise ParseError("PDF превышает лимит страниц или пуст", "too_many_pages")
            try:
                text_document = pdfplumber.open(self.path)
            except Exception as exc:
                raise ParseError("Не удалось прочитать текстовую структуру PDF", "invalid_pdf") from exc
            layer_hidden = False
            with text_document:
                if text_document.doc.encryption:
                    raise ParseError("Зашифрованный PDF не поддерживается. Загрузите незашифрованную копию", "encrypted_pdf")
                for index, source_page in enumerate(text_document.pages):
                    self.progress("Чтение PDF", index, count)
                    page = rendering[index]
                    width, height = page.get_size()
                    if width <= 0 or height <= 0 or max(width, height) > 15_000:
                        raise ParseError("Недопустимый размер страницы PDF", "pixel_limit")
                    scale = min(2.0, math.sqrt(self.limits["max_render_pixels"] / (width * height)))
                    bitmap = page.render(scale=scale)
                    image = bitmap.to_pil().convert("RGB")
                    bitmap.close()
                    view = source_page
                    crop = source_page.cropbox
                    if crop and tuple(crop) != tuple(source_page.bbox):
                        try:
                            view = source_page.crop(crop)
                        except ValueError:
                            self.warnings.append(f"Страница {index + 1}: нестандартная область обрезки PDF.")
                    words = view.extract_words(x_tolerance=2, y_tolerance=3, keep_blank_chars=False, use_text_flow=False)
                    character_count = sum(len(word.get("text", "")) for word in words)
                    image_area = sum(max(0, min(float(img.get("x1", 0)), view.bbox[2]) - max(float(img.get("x0", 0)), view.bbox[0])) * max(0, min(float(img.get("bottom", 0)), view.bbox[3]) - max(float(img.get("top", 0)), view.bbox[1])) for img in view.images)
                    needs_ocr = character_count < 25 or image_area > view.width * view.height * .25
                    if needs_ocr:
                        # Картинка может быть сканом, а может быть фоном под обычным текстом: решает сверка с распознанным.
                        noted = len(self.warnings)
                        layer = [] if layer_hidden else _visible_words(page, scale, view, words, image)
                        layer_hidden = layer_hidden or bool(words) and not layer  # длинный скан: не тратим время на каждую страницу
                        page_no = self._image_spans(image, layer=layer)
                        if character_count and not page_no:
                            self.warnings.insert(noted, f"Страница {index + 1}: смешанное содержимое, выполнено полностраничное OCR.")
                    else:
                        page_no = self.save_page(image)
                    if page_no:
                        lines = _pdf_word_lines(words)
                        self._lines_to_spans(lines, page_no, view.width, view.height, "pdf_text", (view.bbox[0], view.bbox[1]))
                    page.close()
                    image.close()
                    source_page.close()
                    self.progress("Прочитано страниц", index + 1, count)
        finally:
            rendering.close()

    def images(self):
        from PIL import Image
        Image.MAX_IMAGE_PIXELS = self.limits["max_image_pixels"]
        try:
            with Image.open(self.path, formats=[_IMAGE_FORMATS[self.path.suffix.lower()]]) as image:
                count = getattr(image, "n_frames", 1)
                if count > self.limits["max_pages"]:
                    raise ParseError("Слишком много страниц изображения", "too_many_pages")
                for index in range(count):
                    image.seek(index)
                    if image.width * image.height > self.limits["max_image_pixels"]:
                        raise ParseError("Слишком большое изображение", "pixel_limit")
                    frame = image.copy()
                    if frame.width * frame.height > self.limits["max_render_pixels"]:
                        factor = math.sqrt(self.limits["max_render_pixels"] / (frame.width * frame.height))
                        frame = frame.resize((max(1, int(frame.width * factor)), max(1, int(frame.height * factor))))
                        self.warnings.append("Изображение уменьшено до допустимого разрешения; проверьте мелкий текст.")
                    self.progress("Распознавание изображения", index, count)
                    self._image_spans(frame)
                    frame.close()
                    self.progress("Распознано страниц", index + 1, count)
        except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
            raise ParseError("Изображение превышает безопасное разрешение", "pixel_limit") from exc

    def text(self):
        data = self.path.read_bytes()
        if len(data) > self.limits["max_text_chars"] * 4:
            raise ParseError("Слишком большой текстовый файл", "text_limit")
        try:
            # Блокнот сохраняет «Юникод» как UTF-16, с меткой порядка байтов в начале файла.
            content = data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
        except UnicodeDecodeError:
            try:
                content = data.decode("cp1251")
                self.warnings.append("TXT прочитан в кодировке Windows-1251.")
            except UnicodeDecodeError as exc:
                raise ParseError("TXT должен быть в UTF-8 или Windows-1251", "invalid_text") from exc
        if any(ord(char) < 32 and char not in "\t\r\n" for char in content):
            raise ParseError("Файл содержит бинарные данные вместо текста", "invalid_text")
        if len(content) > self.limits["max_text_chars"]:
            raise ParseError("Слишком большой текстовый файл", "text_limit")
        blocks = []
        for paragraph in re.split(r"\n\s*\n", content.replace("\r\n", "\n")):
            lines = paragraph.splitlines()
            part = []
            for line in lines:
                if _CLAUSE.match(line) and part:
                    blocks.append(("text", "\n".join(part)))
                    part = []
                part.append(line)
            if part:
                blocks.append(("text", "\n".join(part)))
        self._reading_copy(blocks, "text")

    def docx(self):
        from docx import Document
        from docx.text.paragraph import Paragraph
        from docx.oxml.ns import qn
        from .word_edits import list_edits
        document = Document(self.path)
        self.word_edits = list_edits(document.element.body, self.path)  # до принятия правок: потом удалённого уже нет
        edited = accept_changes(document.element)
        blocks = []
        incomplete = "DOCX содержит исправления или неподдерживаемые текстовые блоки. Анализ неполный: загрузите согласованный PDF-экспорт."
        tracked_tags = {qn("w:" + name) for name in ("ins", "del", "moveFrom", "moveTo")}
        object_tags = {qn("w:altChunk"), qn("w:object")}
        excluded_tags = tracked_tags | object_tags | {qn("w:txbxContent"), qn("w:pict")}
        ignored_tags = {qn("w:" + name) for name in ("pPr", "rPr", "sdtPr", "sdtEndPr", "tblPr", "tblGrid", "trPr", "tcPr", "sectPr")}
        transparent = {qn("w:" + name) for name in ("customXml", "smartTag")}

        numbering = next((rel.target_part.element for rel in document.part.rels.values()
                          if rel.reltype.endswith("/numbering") and not rel.is_external), None)
        list_kinds = {}  # абстрактный список → {уровень: вид номера}
        lists = {}       # numId абзаца → виды номеров по уровням
        if numbering is not None:
            for abstract in numbering.findall(qn("w:abstractNum")):
                list_kinds[abstract.get(qn("w:abstractNumId"))] = {
                    level.get(qn("w:ilvl")): kind.get(qn("w:val"))
                    for level in abstract.findall(qn("w:lvl")) if (kind := level.find(qn("w:numFmt"))) is not None}
            for item in numbering.findall(qn("w:num")):
                if (link := item.find(qn("w:abstractNumId"))) is not None:
                    lists[item.get(qn("w:numId"))] = list_kinds.get(link.get(qn("w:val")), {})

        def omit(node):
            """Что пропущено, отдельным кодом: по нему страница говорит, что делать (simple.js, readingLines)."""
            if node.tag in tracked_tags:
                code = "docx_tracked_changes"
            elif any((item.text or "").strip() for item in node.iter(qn("w:t"))):
                code = "docx_text_box"
            elif node.tag in object_tags or any(item.tag.endswith(("}blip", "}imagedata")) for item in node.iter()):
                code = "docx_embedded_object"
            else:
                code = "docx_shape_without_text"  # линия или рамка: текста не потеряно
            self.incomplete(code, incomplete)

        def numbered_by_word(paragraph):
            """Номер есть только в разметке: у самого абзаца или у его стиля. Маркеры и снятая нумерация не в счёт."""
            number = level = None
            holder, style = paragraph._p, paragraph.style
            for _ in range(10):  # стили наследуются; предел на случай круга в испорченном файле
                found = holder.find(qn("w:pPr") + "/" + qn("w:numPr"))
                if found is not None:
                    values = {child.tag: child.get(qn("w:val")) for child in found}
                    number, level = number or values.get(qn("w:numId")), level or values.get(qn("w:ilvl"))
                if number or style is None:
                    break
                holder, style = style.element, style.base_style
            return number in lists and lists[number].get(level or "0", "decimal") not in {"bullet", "none"}

        def content_children(element):
            """Unwrap content controls without interpreting their metadata."""
            for child in element:
                if child.tag in excluded_tags:
                    omit(child)
                elif child.tag == qn("w:sdt"):
                    content = child.find(qn("w:sdtContent"))
                    if content is not None:
                        yield from content_children(content)
                elif child.tag in transparent:
                    yield from content_children(child)
                elif child.tag not in ignored_tags:
                    yield child

        def paragraph_parts(element):
            paragraph = Paragraph(element, document)
            style_name = paragraph.style.name.lower() if paragraph.style is not None else ""
            if element.xpath("./w:pPr/w:numPr") or "list number" in style_name:
                self.warnings.append("Автоматическая нумерация Word не восстановлена: номера пунктов берутся только из текста. Для точной исходной нумерации загрузите PDF-экспорт.")
            text, images = [], []

            def visit(parent):
                for child in content_children(parent):
                    if child.tag == qn("w:t"):
                        text.append(child.text or "")
                    elif child.tag in {qn("w:tab"), qn("w:br"), qn("w:cr")}:
                        text.append("\t" if child.tag == qn("w:tab") else "\n")
                    elif child.tag in {qn("w:noBreakHyphen"), qn("w:softHyphen")}:
                        text.append("\u2011" if child.tag == qn("w:noBreakHyphen") else "\u00ad")
                    elif child.tag == qn("a:blip"):
                        relationship = child.get(qn("r:embed"))
                        if relationship and relationship in document.part.related_parts:
                            images.append(document.part.related_parts[relationship].blob)
                        else:
                            self.incomplete("linked_image_unavailable", "Связанное изображение DOCX недоступно локально. Для полного анализа загрузите PDF-экспорт.")
                    elif child.tag.endswith("}AlternateContent"):
                        # Both Choice and Fallback can contain the same visible
                        # text. Do not silently duplicate or select a variant.
                        omit(child)
                    elif child.tag.startswith(_M) and any((t.text or "").strip() for t in child.iter(_M + "t")):
                        self.incomplete("docx_formula", incomplete)
                    elif child.tag == qn("w:sym"):
                        self.incomplete("unsupported_docx_symbol", incomplete)
                    else:
                        visit(child)
            visit(element)
            text = "".join(text)
            if text.strip() and numbered_by_word(paragraph):
                self.auto_numbered.append("".join(text.split())[:40])
            return text, images

        def table_parts(table):
            rows, images = [], []
            for row in content_children(table):
                if row.tag != qn("w:tr"):
                    if any(n.tag == qn("w:t") for n in row.iter()):
                        self.incomplete("unsupported_docx_content", incomplete)
                    continue
                cells = []
                for cell in content_children(row):
                    if cell.tag != qn("w:tc"):
                        continue
                    pieces = []
                    for item in content_children(cell):
                        if item.tag == qn("w:p"):
                            text, pictures = paragraph_parts(item)
                            pieces.append(text)
                            images.extend(pictures)
                        elif item.tag == qn("w:tbl"):
                            nested_rows, pictures = table_parts(item)
                            pieces.extend("\n".join(values) for values in nested_rows)
                            images.extend(pictures)
                            self.warnings.append("Вложенные таблицы DOCX перенесены в текст ячейки в порядке чтения; их оформление упрощено.")
                        elif any(n.tag == qn("w:t") for n in item.iter()):
                            self.incomplete("unsupported_docx_content", incomplete)
                    # Physical cells avoid python-docx's duplicate references
                    # for merged cells while retaining every nested paragraph.
                    cells.append("\n".join(piece for piece in pieces if piece.strip()))
                if any(value.strip() for value in cells):
                    rows.append(cells)
            return rows, images

        for child in content_children(document.element.body):
            if child.tag == qn("w:p"):
                text, images = paragraph_parts(child)
                if text.strip():
                    blocks.append(("text", text))
                blocks.extend(("image", blob) for blob in images)
            elif child.tag == qn("w:tbl"):
                rows, images = table_parts(child)
                blocks.extend(("row", values) for values in rows)
                blocks.extend(("image", blob) for blob in images)
                if images:
                    self.warnings.append("Изображения таблицы DOCX показаны после её текста; расположение упрощено.")
            elif any(n.tag in {qn("w:t"), qn("a:blip")} for n in child.iter()):
                self.incomplete("unsupported_docx_content", incomplete)
        extracted_chars = sum(len(content) if kind == "text" else sum(map(len, content)) if kind == "row" else 0 for kind, content in blocks)
        if extracted_chars > self.limits["max_text_chars"]:
            raise ParseError("Слишком большой текстовый файл", "text_limit")
        self.warnings.append("DOCX показан как фиксированная копия для чтения: страницы и переносы отличаются от исходной раскладки Word.")
        with zipfile.ZipFile(self.path) as archive:
            names = archive.namelist()
            excluded = [name for name in names if re.match(r"word/(header\d+|footer\d+|footnotes|endnotes)\.xml$", name)]
            if excluded:
                self.incomplete("headers_footnotes_excluded", "Колонтитулы и сноски DOCX не входят в основную копию для чтения; для их анализа загрузите PDF-экспорт.")
            for node in document.element.body.iter():
                if node.tag in excluded_tags:
                    omit(node)
            # Сноски читает punkt_v2/segment.py, тоже с принятыми правками.
            if edited or any(re.search(rb"<w:(?:ins|del|moveFrom|moveTo)\b", archive.read(name))
                             for name in names if name in ("word/footnotes.xml", "word/endnotes.xml")):
                self.source_notes.append("docx_changes_accepted")
                self.warnings.append("В файле есть правки Word. Разобран текст с принятыми правками.")
        self._reading_copy(blocks, "docx")

    def _reading_copy(self, blocks, method):
        from PIL import Image, ImageDraw, ImageFont
        from reportlab.pdfgen import canvas
        font_path = _find_font()
        font = ImageFont.truetype(font_path, 23)
        small = ImageFont.truetype(font_path, 16)
        width, height, margin, line_height = 1240, 1754, 84, 34
        bottom = height - 90
        image = draw = None
        y = 0
        pending = []

        def start_page():
            nonlocal image, draw, y, pending
            image = Image.new("RGB", (width, height), "white")
            draw = ImageDraw.Draw(image)
            draw.text((margin, 32), "ПУНКТ · КОПИЯ ДЛЯ ЧТЕНИЯ", font=small, fill="#5c6570")
            y, pending = 84, []

        def finish_page():
            nonlocal image
            if image is None:
                return
            if pending:
                draw.text((width - margin - 100, height - 50), str(len(self.page_sizes) + 1), font=small, fill="#5c6570")
                page = self.save_page(image)
                for text, box in pending:
                    self.add_span(text, [box[0] / width, box[1] / height, box[2] / width, box[3] / height], page, method)
            image.close()
            image = None

        start_page()
        for block_index, (kind, content) in enumerate(blocks):
            self.progress("Создание копии для чтения", block_index, len(blocks))
            if kind == "image":
                finish_page()
                try:
                    with Image.open(io.BytesIO(content), formats=["PNG", "JPEG", "TIFF"]) as embedded:
                        if embedded.width * embedded.height > self.limits["max_image_pixels"]:
                            raise ParseError("Слишком большое встроенное изображение", "pixel_limit")
                        if getattr(embedded, "n_frames", 1) > 1:
                            self.incomplete("embedded_frames_excluded", "Встроенное изображение DOCX содержит несколько кадров. Прочитан первый кадр; для остальных загрузите исходное изображение отдельно.")
                        embedded = embedded.convert("RGB")
                        factor = min(1, math.sqrt(self.limits["max_render_pixels"] / (embedded.width * embedded.height)))
                        if factor < 1:
                            embedded = embedded.resize((int(embedded.width * factor), int(embedded.height * factor)))
                        self._image_spans(embedded)
                except ParseError:
                    raise
                except Exception:
                    self.incomplete("embedded_image_unreadable", "Одно встроенное изображение DOCX не прочитано. Для полного анализа загрузите PDF-экспорт.")
                start_page()
                continue
            columns = [content] if kind == "text" else content
            columns = [text.strip() for text in columns]
            count = len(columns)
            if not count or not any(columns):
                continue
            cell_width = (width - margin * 2) / count
            wrapped = [_wrap_lines(text, font, cell_width - (20 if count > 1 else 0)) for text in columns]
            offset = 0
            max_lines = max(len(lines) for lines in wrapped)
            while offset < max_lines:
                available = int((bottom - y) / line_height)
                if available < 1:
                    finish_page()
                    start_page()
                    available = int((bottom - y) / line_height)
                take = min(available, max_lines - offset)
                row_fragments = []
                for col, (text, lines) in enumerate(zip(columns, wrapped)):
                    selected = lines[offset:offset + take]
                    if not selected:
                        continue
                    x = margin + col * cell_width + (8 if count > 1 else 0)
                    for n, (line, begin, end) in enumerate(selected):
                        draw.text((x, y + n * line_height), line, font=font, fill="#17212c", anchor="lt")
                    exact = text[selected[0][1]:selected[-1][2]]
                    text_width = max(font.getlength(line[0]) for line in selected)
                    fragment = (exact, [x, y, x + max(text_width, 1), y + (len(selected) - 1) * line_height + 29])
                    if kind == "row":
                        row_fragments.append(fragment)
                    else:
                        pending.append(fragment)
                    if count > 1:
                        draw.rectangle((margin + col * cell_width, y - 5, margin + (col + 1) * cell_width, y + take * line_height + 1), outline="#b3bac2", width=1)
                if row_fragments:
                    # A row is one semantic source, retaining a label beside
                    # its value. Separate cell spans would lose this context.
                    boxes = [fragment[1] for fragment in row_fragments]
                    pending.append(("\n".join(fragment[0] for fragment in row_fragments), [min(box[0] for box in boxes), min(box[1] for box in boxes), max(box[2] for box in boxes), max(box[3] for box in boxes)]))
                y += take * line_height + (14 if kind == "text" else 6)
                offset += take
                if offset < max_lines:
                    finish_page()
                    start_page()
        finish_page()
        if self.page_sizes:
            fixed_pdf = canvas.Canvas(str(self.output_dir / "reading-copy.pdf"), pagesize=(595.276, 841.89), invariant=1)
            fixed_pdf.setTitle("Фиксированная копия для чтения")
            for page_no, (page_width, page_height) in enumerate(self.page_sizes, 1):
                pdf_height = 595.276 * page_height / page_width
                fixed_pdf.setPageSize((595.276, pdf_height))
                fixed_pdf.drawImage(str(self.output_dir / f"page-{page_no}.png"), 0, 0, width=595.276, height=pdf_height)
                fixed_pdf.showPage()
            fixed_pdf.save()
        self.progress("Копия для чтения готова", len(blocks), len(blocks))


def _find_font():
    override = os.environ.get("PUNKT_READING_FONT")
    candidates = [override, "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial.ttf", "/System/Library/Fonts/Supplemental/Arial Unicode.ttf"]
    for path in candidates:
        if path and Path(path).is_file():
            return path
    raise ParseError("Для копии чтения нужен шрифт с кириллицей. Укажите PUNKT_READING_FONT", "font_missing")


def _wrap_lines(text, font, width):
    lines, line, begin, end = [], "", None, None
    for match in re.finditer(r"[^\S\n]*\n|\S+", text):
        token = match.group()
        if "\n" in token:
            if line:
                lines.append((line, begin, end))
                line, begin, end = "", None, None
            continue
        pieces = []
        part, start = "", match.start()
        for offset, char in enumerate(token):
            if part and font.getlength(part + char) > width:
                pieces.append((part, start, match.start() + offset))
                part, start = char, match.start() + offset
            else:
                part += char
        if part:
            pieces.append((part, start, match.end()))
        for token, token_start, token_end in pieces:
            candidate = line + (" " if line else "") + token
            if line and font.getlength(candidate) > width:
                lines.append((line, begin, end))
                line, begin, end = "", None, None
            if begin is None:
                begin = token_start
            line += (" " if line else "") + token
            end = token_end
    if line:
        lines.append((line, begin, end))
    return lines


def _words_line(words):
    words = sorted(words, key=lambda word: word["x0"])
    confidences = [word.get("confidence", 100) for word in words]
    review = min(confidences, default=100) < 60 or sum(confidences) / max(len(confidences), 1) < 85
    review = review or any(word.get("confidence", 100) < 85 and (re.search(r"\d", word["text"]) or word["text"].lower() in {"не", "без"}) for word in words)
    return {"text": " ".join(word["text"] for word in words), "x0": min(word["x0"] for word in words), "top": min(word["top"] for word in words), "x1": max(word["x1"] for word in words), "bottom": max(word["bottom"] for word in words), "review": review}


def _visible_words(page, scale, view, words, image):
    """Слова текста PDF с рамками в пикселях снимка image. Пусто, если хоть одного слова на странице не видно.

    Так отличается скан со скрытым распознанным слоем: его цифры никто не сверял, и он читается как
    скан. page: страница pdfium, её текст после вызова скрыт. Сбой сверки чтение файла не роняет.
    """
    import pypdfium2.raw as pdfium_c
    from PIL import ImageChops
    try:
        for item in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_TEXT]):
            pdfium_c.FPDFTextObj_SetTextRenderMode(item.raw, pdfium_c.FPDF_TEXTRENDERMODE_INVISIBLE)
        bitmap = page.render(scale=scale)
        ink = ImageChops.difference(image, bitmap.to_pil().convert("RGB"))
        bitmap.close()
        left, top = view.bbox[:2]
        placed = [{"text": word["text"], "x0": (word["x0"] - left) * scale, "top": (word["top"] - top) * scale,
                   "x1": (word["x1"] - left) * scale, "bottom": (word["bottom"] - top) * scale} for word in words]
        visible = all(ink.crop((math.floor(word["x0"]), math.floor(word["top"]), math.ceil(word["x1"]), math.ceil(word["bottom"]))).getbbox()
                      for word in placed)
        return placed if visible else []
    except Exception:
        return []


def _layer_matches(layer, lines):
    """Говорит ли распознанная страница то же, что текст PDF: вне его слов ничего не прочитано, а сами слова и числа те же."""
    def count(texts):
        return Counter(token for text in texts for token in _TOKEN.findall(text.lower().replace("ё", "е")))

    def on_layer(word):
        x, y = (word["x0"] + word["x1"]) / 2, (word["top"] + word["bottom"]) / 2
        # Запас по ширине: Tesseract склеивает соседние слова, и середина склейки попадает в пробел.
        return any(own["top"] <= y <= own["bottom"] and abs(x - (own["x0"] + own["x1"]) / 2) <= (own["x1"] - own["x0"] + own["bottom"] - own["top"]) / 2
                   for own in layer)

    if not all(on_layer(word) for line in lines for word in line["words"] if _TOKEN.search(word["text"])):
        return False  # на картинке есть своя надпись
    read = count(line["text"] for line in lines if not line["review"])
    numbers = Counter({token: number for token, number in read.items() if token.isdigit()})
    own = count(word["text"] for word in layer)
    return (read.total() >= _LAYER_MIN_WORDS and (read - own).total() <= read.total() * _LAYER_MAX_MISSING
            and (numbers - own).total() <= numbers.total() * _LAYER_MAX_MISSING_NUMBERS)


def _pdf_word_lines(words):
    groups = []
    for word in sorted(words, key=lambda value: (round(value["top"] / 3), value["x0"])):
        if groups and abs(groups[-1][0]["top"] - word["top"]) <= 3:
            groups[-1].append(word)
        else:
            groups.append([word])
    return [_words_line(group) for group in groups]
