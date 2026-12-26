"""Нарезка по пунктам поверх фрагментов парсера (app/parsing.py: parse_file).

Парсер отдаёт фрагмент на абзац Word, строку PDF или абзац TXT и ставит номер
пункта, только если текст фрагмента с него начинается. Отсюда 45% фрагментов
без номера (reports/smoke_v2_documents.md). Здесь фрагменты одного файла
проходят по порядку, и каждому ставится пункт:

1. Номер в начале текста: «3.1.», «2.4.6.5», «2.7.*» (маркер сноски), «14.»,
   «Вариант I: 3.1.», «Вариант 1. <39> 4.1.». clause_origin = "text".
2. Абзац, который начинается с подпункта «а)», после пункта 3.3 получает «3.3а»
   (формат эталонов data/eval и eval_retrieval.same_or_parent). Буквы внутри
   одного абзаца («18.⏎а)…⏎б)…» в TXT) не отрезаются: пункт остаётся целым.
   Списки «1)», «-» номером не считаются.
3. Фрагмент без номера наследует последний пункт: продолжение абзаца, абзац на
   следующей странице, «Вариант II…», строки после подпункта.
   clause_origin = "inherited".
4. Номер в начале строки внутри фрагмента (перенос w:br в DOCX, «2.7.*» в TXT)
   режет фрагмент на части. Рамка подсветки каждой части считается по строкам
   копии для чтения (DOCX, TXT) или строкам PDF. Если раскладку восстановить
   нельзя (строка таблицы), фрагмент не режется, а получает номер первой
   нумерованной строки: clause_origin = "first_line".
5. Короткие построчные абзацы (форма для микропредприятий: каждая строка
   документа отдельным абзацем, пустые поля «-----») склеиваются в один
   фрагмент до следующего номера. Текст склейки дословный: части через «\\n»,
   как их соединяет сам парсер в смещениях char_start / char_end.
6. Заголовки разделов («3. ЦЕНА ДОГОВОРА», «II. Права и обязанности»,
   «ПРЕДМЕТ ДОГОВОРА») идут в поле section, а section и начало родительского
   пункта в поле context: для поиска, не для цитаты. Римский раздел сам
   получает номер «II», числа после него не сбрасываются.
7. Примечания «<39> Выбирается…» в конце типовых контрактов и сноски DOCX
   (word/footnotes.xml, endnotes.xml) получают пункт, в котором стоит ссылка
   на них: clause_origin = "note", поле note = «сноска 39».
8. Потерянная автонумерация (Pages через LibreOffice, списки Word): заголовок
   без номера и абзац под ним между пунктами раздела N-1 и пунктом N.2 получают
   номера N и N.1, clause_origin = "inferred". Так же чинятся «1.» и «1.1.»,
   которыми LibreOffice подменяет номера 3 и 3.1. См. _infer_lost_numbers.
9. Пункт, разрезанный границей страницы («…только по письменному» |
   «согласию сторон.»), склеивается обратно; подсветка остаётся на первой странице,
   поле continued_on_page говорит, где продолжение.
10. До нарезки (segment_parsed): строки PDF, которые повторяются вверху или
   внизу большинства страниц (колонтитул, номер страницы), вырезаются из
   фрагментов (strip_running_lines), иначе они попадают в текст пунктов. На скане
   номер страницы первой или последней строкой страницы срезается отдельно
   (strip_scan_page_numbers): там он распознаётся не на каждой странице.
11. Скан (method == "ocr"): номер, испорченный распознаванием («4,2.», «7.\\.»,
   «V1.1.», «43.» вместо 4.3), читается с поправкой, только если после неё он
   ровно следующий по порядку (_ocr_number); догадка со вставленной точкой
   получает clause_origin = "inferred". «4.» сразу за заголовком «4. ОПЛАТА ТРУДА»
   считается подпунктом 4.1 (inferred): OCR потерял «1». Точка, пропавшая в любом
   числе («3.42.» после 3.4.1 → 3.4.2), тоже догадка; номер, который оборвал бы
   нумерацию (далёкий от текущего, _near), остаётся строкой текста. «6. 1.» с
   пробелом после точки читается как 6.1. Поправки проверены на скане в 144 и 300 dpi.
12. Скан: фрагмент, где в русской строке есть слово с латиницей («He» вместо «не»,
   «Ha», «ero»), получает quality = "needs_review" и ocr_latin = True
   (mark_latin_in_russian): Tesseract уверен в таких подменах, и правило
   уверенности парсера их не помечает.

Текст цитаты не меняется: номера сносок, приклеенные к словам («договора8»),
остаются, распознавание смотрит только на начало строки. ID фрагментов
детерминированы: нетронутый фрагмент сохраняет ID парсера, у разрезанных и
склеенных ID считается от ID исходных фрагментов, поэтому повторный разбор
того же файла даёт те же ID.
"""
from __future__ import annotations

import functools
import hashlib
import math
import re
import zipfile
from collections import Counter
from pathlib import Path

SEGMENT_VERSION = 1

LINE_MAX = 85         # строка «пишущей машинки»: такие абзацы-строки склеиваются
MERGE_MAX = 1000      # склейка не длиннее (как CHUNK_MAX в scripts/retrieval_exp.py)
PARENT_CONTEXT = 200  # столько знаков родительского пункта идёт в context
HEADING_MAX = 200     # заголовок раздела не длиннее
PAGE_MERGE_MAX = 3000 # склейка пункта через границу страницы не длиннее

# --- Распознавание номера в начале строки ---------------------------------------

# Перед номером может стоять «Вариант I:» / «Вариант 1.» и маркер примечания «<39>».
_PREFIX = r"(?:Вариант\s+(?:[IVX]+|\d{1,2})\s*[:.]?\s*)?(?:<\d{1,3}>\s*)?"
# «3.1.», «2.4.6.5», «2.7.*»; первая часть до 39, чтобы коды ОКПД «85.42.19» и даты
# «01.02.2026» не стали пунктами (ноль в начале не допускается).
_MULTI = re.compile(_PREFIX + r"((?:[1-9]|[1-3]\d)(?:\.\d{1,3}){1,6})(?:\.?\*{1,2}|\.)?(?=\s|$)")
# «14. Работнику…», «3. ЦЕНА КОНТРАКТА»: одна часть, точка обязательна.
_TOP = re.compile(_PREFIX + r"([1-9]\d?)(?:\.\*{0,2})(?=\s|$)")
_LETTER = re.compile(r"([а-яё])\)(?=\s|$)")           # «а) предоставление работы…»
_ROMAN = re.compile(r"(?:Раздел\s+)?([IVXL]{1,6})\.\s+\S")   # «II. Права и обязанности»
_ARTICLE = re.compile(r"(?:Статья|Раздел)\s+(\d{1,2})\.?\s+\S")
_NOTE_BODY = re.compile(r"<(\d{1,3})>\s")              # «<39> Выбирается в случае…»
_NOTE_REF = re.compile(r"<(\d{1,3})>")
_APPENDIX = re.compile(r"Приложение\s*(?:№|N)?\s*\d*(?:[\s,.]|$)")
_VARIANT = re.compile(r"Вариант\s+([IVX]+|\d{1,2})\b")
_FILLER = re.compile(r"[\s\-_–—.,;:]*")               # строка из одних «-----» и «____»
# Строка «метка – значение»: «Начало работы – 10:00», «Адрес: …» (режим работы, реквизиты).
_LABEL_LINE = re.compile(r"[А-ЯЁA-Z][^\n]{0,60}?\s[-–—]\s*\S|[А-ЯЁA-Z][^\n:]{0,40}:\s*\S")
_BARE_NUMBER = re.compile(r"\d{1,2}(?:\.\d{1,2})*\.?")  # «1.» без текста: номер потерянного списка

# Копия для чтения DOCX и TXT (app/parsing.py: _reading_copy): страница 1240 x 1754,
# поле 84, шрифт 23, строка 34 пикселя, высота последней строки 29.
_COPY_W, _COPY_H, _COPY_MARGIN, _COPY_FONT, _COPY_LINE, _COPY_LAST = 1240, 1754, 84, 23, 34, 29
_COPY_METHODS = {"docx", "text"}
_LINE_METHODS = {"pdf_text", "ocr"}  # там каждая строка текста = строка на странице


def _key(clause: str) -> tuple[int, ...]:
    """Числа номера для сравнения: «11а» → (11,), «2.4.6» → (2, 4, 6)."""
    return tuple(int(x) for x in re.findall(r"\d+", clause))


def _plausible(prev: str, new: str) -> bool:
    """Номер в середине текста похож на следующий пункт, а не на ссылку «пунктом 3.6.».

    Новый номер не меньше текущего и не прыгает больше чем на два раздела вперёд.
    Равный допускается: «Вариант II» повторяет номер пункта.
    """
    a, b = _key(prev), _key(new)
    if not a or not b:
        return True
    return b >= a and b[0] - a[0] <= 2


def parent_of(clause: str) -> str:
    """Родитель: «3.3а» → «3.3», «2.4.6» → «2.4», «14» → ""."""
    if not clause or not re.fullmatch(r"[\d.]+[а-яё]?", clause):
        return ""
    if clause[-1].isalpha():
        return clause[:-1]
    return clause.rsplit(".", 1)[0] if "." in clause else ""


def is_heading(text: str) -> bool:
    """Заголовок: одна строка, хотя бы два слова, в основном заглавные буквы
    («ЦЕНА ДОГОВОРА И ПОРЯДОК РАСЧЕТА»). Строки таблиц реквизитов («ИНН ____⏎ИНН»,
    «ЗАКАЗЧИК:⏎ИСПОЛНИТЕЛЬ:») заголовками не считаются: в них перенос между ячейками."""
    letters = [c for c in text if c.isalpha()]
    words = re.findall(r"[^\W\d_]{2,}", text)
    return (len(text) <= HEADING_MAX and "\n" not in text.strip() and len(words) >= 2 and len(letters) >= 6
            and sum(c.isupper() for c in letters) / len(letters) > 0.7)


def _clean_heading(text: str) -> str:
    """Заголовок для поля section: одна строка, без маркеров и номеров сносок («КОНТРАКТА29»)."""
    text = _NOTE_REF.sub("", " ".join(text.split()))
    return re.sub(r"(?<=[А-ЯЁA-Z»)])\d{1,3}$", "", text).strip()


def _number(line: str, current: str = "", ocr: bool = False) -> tuple[str, str, str] | None:
    """Номер пункта в начале строки, остаток строки и откуда номер («text» или «inferred»), или None.

    На скане (ocr) номер, который не читается или не продолжает нумерацию после current,
    пробуется прочитать с поправкой OCR (_ocr_number); «6. 1.» с пробелом читается как 6.1;
    номер, далёкий от current (_near: «3.42.» после 3.4.1), номером не считается.
    """
    m = _MULTI.match(line) or _TOP.match(line)
    found = (m.group(1), line[m.end():].strip(), "text") if m else None
    if not ocr:
        return found
    spaced = _SPACED.match(line)
    if spaced:  # «6. 1.» → 6.1, если это следующий номер или сверять не с чем (иначе «6.» взял бы _TOP)
        number = spaced.group(1) + "." + spaced.group(2).replace(" ", "")
        if not _key(current) or _key(number) in _successors(current):
            return number, line[spaced.end():].strip(), "text"
    if not _key(current):
        return found
    if found and _key(found[0]) in _successors(current):
        return found
    fixed = _ocr_number(line, current)
    if fixed:
        return fixed
    if found and _plausible(current, found[0]) and not _near(current, found[0]):
        return None  # «3.42.» после 3.4.1: такой номер оборвал бы нумерацию, это строка текста
    return found


def _near(current: str, new: str, step: int = 3) -> bool:
    """Номер скана недалеко от current: на первом отличном уровне шаг не больше step, глубже
    части не больше step (новая ветка начинается с 1). После 3.4.1: 3.4.3 (строка 3.4.2 пропала),
    3.5, 4.1 близко; 3.42 («3.4.2.» без точки) и 3.4.9 далеко."""
    a, b = _key(current), _key(new)
    i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    if i == len(b):
        return True  # совпадает с началом current: это решает _plausible
    jump = b[i] - (a[i] if i < len(a) else 0)
    return 0 < jump <= step and all(x <= step for x in b[i + 1:])


# «6. 1.»: OCR вставил пробел после точки внутри номера.
_SPACED = re.compile(r"([1-9]\d?)\.\s((?:[1-9]\d{0,2})(?:\.\s?[1-9]\d{0,2})?)\.(?=\s|$)")
# Начало строки скана, похожее на испорченный номер: «4,2.», «42.1», «43.», «7.\.», «\3.2.3.», «V1.1.», «14.1,».
_OCR_TOKEN = re.compile(r"(?:V(?=\d)|[\\|])?[\d\\|]+(?:[.,][\d\\|]+)*[.,]?(?=\s|$)")


def _successors(current: str) -> set[tuple[int, ...]]:
    """Номера, которые идут сразу за current: первый подпункт, следующий на любом уровне,
    первый подпункт следующего раздела (если OCR испортил его заголовок). После 4.2.2:
    4.2.2.1, 4.2.3, 4.3, 5, 5.1."""
    key = _key(current)
    if not key:
        return set()
    return {key + (1,), (key[0] + 1, 1), *(key[:i] + (key[i] + 1,) for i in range(len(key)))}


def _ocr_number(line: str, current: str) -> tuple[str, str, str] | None:
    """Номер, испорченный OCR, если после поправки он ровно следующий за current (_successors).

    Поправки: запятая читается как точка («4,2.», «14.1,»), «\\», «|» и «V» перед цифрой
    как «1» («7.\\.», «\\3.2.3.», «V1.1.»): это номер из текста, clause_origin = "text".
    Если номер всё ещё не следующий, в первое число вставляется точка («43.» → 4.3,
    «123.» → 12.3, «42.1» → 4.2.1): это догадка, clause_origin = "inferred".
    Суммы «45 000», «45,5», даты «12.05.2024», «ст. 81» не трогаются: голое число и
    десятичная дробь без точки в конце номером не считаются, число с нулём в начале тоже,
    и номер принимается, только если он следующий по порядку.
    """
    want = _successors(current)
    m = _OCR_TOKEN.match(line)
    if not m:
        return None
    token = m.group(0)
    if "." not in token and token[-1] != ",":
        return None
    parts = re.sub(r"V(?=\d)|[\\|]", "1", token).replace(",", ".").rstrip(".").split(".")
    rest = line[m.end():].strip()

    def fits(numbers: list[str]) -> bool:
        return (all(x.isdigit() and len(x) <= 3 and x[0] != "0" for x in numbers)
                and tuple(int(x) for x in numbers) in want)

    if fits(parts):
        return ".".join(parts), rest, "text"
    for i, part in enumerate(parts):  # точка пропала в любом числе: «43.» → 4.3, «3.42.» → 3.4.2
        for cut in range(1, len(part)):
            guess = [*parts[:i], part[:cut], part[cut:], *parts[i + 1:]]
            if fits(guess):
                return ".".join(guess), rest, "inferred"
    return None


def _lost_first_sub(line: str, found: tuple[str, str, str], current: str, section_no: str) -> bool:
    """На скане «4.1.» прочитан как «4.»: сразу за заголовком «4. ОПЛАТА ТРУДА» снова номер
    раздела, но уже не заголовок. Такой номер считается подпунктом 4.1. «Вариант II: 14.»
    повторяет номер законно и сюда не попадает."""
    return ("." not in found[0] and found[0] == current == section_no and not is_heading(found[1])
            and not _VARIANT.match(line))


# --- Геометрия частей фрагмента ---------------------------------------------------

@functools.lru_cache(maxsize=1)
def _copy_font():
    """Тот же шрифт, что рисовал копию для чтения (PUNKT_READING_FONT)."""
    from PIL import ImageFont

    from app.parsing import _find_font
    return ImageFont.truetype(_find_font(), _COPY_FONT)


def _visual_lines(span: dict) -> list[tuple[int, list[float]]] | None:
    """Строки фрагмента на странице: (смещение начала строки в тексте, рамка).

    None, если раскладку восстановить нельзя: тогда фрагмент не режется.
    """
    text, box, method = span["text"], span.get("bbox") or [], span.get("method")
    if len(box) != 4:
        return None
    x0, y0, x1, y1 = box
    if method in _LINE_METHODS:
        starts = [0] + [m.end() for m in re.finditer("\n", text)]
        step = (y1 - y0) / len(starts)
        return [(s, [x0, y0 + i * step, x1, y0 + (i + 1) * step]) for i, s in enumerate(starts)]
    if method not in _COPY_METHODS:
        return None
    try:
        from app.parsing import _wrap_lines
        font = _copy_font()
        wrapped = _wrap_lines(text, font, _COPY_W - 2 * _COPY_MARGIN)
    except Exception:  # noqa: BLE001. Нет шрифта или другая раскладка: без резки
        return None
    # Сколько строк на странице занимает рамка; не совпало с переносом (строка
    # таблицы из нескольких ячеек): раскладка не наша, режем без неё.
    count = round(((y1 - y0) * _COPY_H - _COPY_LAST) / _COPY_LINE) + 1
    if not wrapped or count != len(wrapped):
        return None
    lines = []
    for i, (line, begin, _end) in enumerate(wrapped):
        top = y0 + i * _COPY_LINE / _COPY_H
        right = min(x1, x0 + max(font.getlength(line), 1) / _COPY_W)
        lines.append((begin, [x0, top, right, top + _COPY_LAST / _COPY_H]))
    return lines


def _union(boxes: list[list[float]]) -> list[float]:
    return [round(min(b[0] for b in boxes), 7), round(min(b[1] for b in boxes), 7),
            round(max(b[2] for b in boxes), 7), round(max(b[3] for b in boxes), 7)]


def _sha_id(*parts: str) -> str:
    return "src_" + hashlib.sha256("\0".join(parts).encode()).hexdigest()[:24]


# --- Резка по строкам с номером ---------------------------------------------------

def _split_points(text: str, current: str, ocr: bool = False, section_no: str = "") -> list[tuple[int, str]]:
    """Смещения строк внутри текста, с которых начинается новый пункт, и их номера.

    Проверка идёт по ходу текста: «3.7» после «3.6» режет, ссылка «пунктом 3.6.»
    после 3.7 не режет. Буквенные подпункты «а)» внутри абзаца не режутся: пункт
    со своим списком остаётся одним фрагментом (так его находит поиск BM25,
    см. lab_m_schedule в reports/retrieval_exp_v2.md); отдельный абзац «а)»
    получает номер «18а» в основном проходе. На скане (ocr) номера читаются
    с поправкой OCR (_ocr_number).
    """
    points = []
    first = text.lstrip().split("\n", 1)[0]
    own = _number(first, current, ocr)
    if own:  # фрагмент сам начинается с номера: дальше сравниваем с ним
        current = own[0] + (".1" if ocr and _lost_first_sub(first, own, current, section_no) else "")
    for m in re.finditer(r"\n[^\S\n]*", text):
        found = _number(text[m.end():].split("\n", 1)[0], current, ocr)
        if found and _plausible(current, found[0]):
            points.append((m.end(), found[0]))
            current = found[0]
    return points


def _cut(span: dict, points: list[int]) -> list[dict] | None:
    """Разрезать фрагмент по смещениям; None, если рамки частей не восстановить."""
    lines = _visual_lines(span)
    if lines is None:
        return None
    text = span["text"]
    bounds = [0, *points, len(text)]
    parts = []
    for i in range(len(bounds) - 1):
        raw = text[bounds[i]:bounds[i + 1]]
        lead = len(raw) - len(raw.lstrip())
        piece = raw.strip()
        if not piece:
            continue
        start = bounds[i] + lead
        boxes = [box for begin, box in lines if start <= begin < bounds[i + 1]]
        if not boxes:
            return None
        part = dict(span)
        part.update(text=piece, original_text=piece, bbox=_union(boxes),
                    id=_sha_id(span["id"], "split", str(i), piece), segment_from=[span["id"]])
        if isinstance(span.get("char_start"), int):
            part.update(char_start=span["char_start"] + start, char_end=span["char_start"] + start + len(piece))
        parts.append(part)
    return parts


# --- Склейка построчных абзацев ---------------------------------------------------

def _mergeable(prev: dict, part: dict) -> bool:
    """Абзац-строка продолжает предыдущий: форма, где каждая строка отдельным абзацем,
    строки «метка – значение» (режим работы) или пункт, разрезанный границей страницы."""
    if prev.get("file_id") != part.get("file_id") or prev.get("note") or prev.get("_heading"):
        return False
    if prev.get("page") != part.get("page"):
        return _page_continuation(prev, part)
    if len(prev["text"]) + len(part["text"]) + 1 > MERGE_MAX:
        return False
    last = prev["text"].rsplit("\n", 1)[-1].strip()
    first = part["text"].split("\n", 1)[0].strip()
    filler = bool(_FILLER.fullmatch(first))
    if len(last) > LINE_MAX or (len(first) > LINE_MAX and not filler):
        return False
    unfinished = not re.search(r"[.;!?]$", last)
    label = "\n" not in part["text"].strip() and bool(_LABEL_LINE.match(first))
    return unfinished or filler or first.startswith("(") or first[:1].islower() or label


def _page_continuation(prev: dict, part: dict) -> bool:
    """Начало следующей страницы продолжает фразу: прошлый абзац без точки в конце,
    новый со строчной буквы («…только по письменному» | «со разрешения.»)."""
    page = prev.get("page")
    if not isinstance(page, int) or part.get("page") != page + 1:
        return False
    if len(prev["text"]) + len(part["text"]) + 1 > PAGE_MERGE_MAX:
        return False
    tail, head = prev["text"].rstrip(), part["text"].lstrip()
    return bool(tail) and tail[-1] not in ".;:!?" and head[:1].islower()


def _merge(prev: dict, part: dict) -> None:
    """Дописать part в prev: текст через «\\n», рамка охватывает обе части."""
    sources = prev.get("segment_from") or [prev["id"]]
    sources = [*sources, *(part.get("segment_from") or [part["id"]])]
    text = prev["text"] + "\n" + part["text"]
    prev.update(text=text, original_text=text, id=_sha_id(*sources, "merge"), segment_from=sources)
    if prev.get("page") == part.get("page"):
        prev["bbox"] = _union([prev["bbox"], part["bbox"]])
    else:
        # Рамка у фрагмента одна и на одной странице: подсвечиваем начало пункта.
        prev["continued_on_page"] = part.get("page")
    if isinstance(part.get("char_end"), int):
        prev["char_end"] = part["char_end"]
    if part.get("quality") == "needs_review":
        prev["quality"] = "needs_review"


# --- Основной проход ----------------------------------------------------------------

def segment_spans(spans: list[dict]) -> tuple[list[dict], dict]:
    """Нарезать фрагменты одного файла по пунктам. Вход не меняется.

    Возвращает новые фрагменты и счётчики для отчёта о разборе.
    """
    out: list[dict] = []
    stats = {"version": SEGMENT_VERSION, "input": len(spans), "split": 0, "split_no_geometry": 0,
             "merged": 0, "notes": 0, "inferred": 0}
    current = base = letter = section = variant = note_open = section_no = ""
    heads: dict[str, str] = {}      # пункт → текст фрагмента, где стоит его номер
    note_refs: dict[str, str] = {}  # номер примечания «<39>» → пункт, где на него ссылаются

    for span in spans:
        # Абзац DOCX или TXT, который начинается с номера, начинает пункт: это не перенос строки PDF.
        trusted_start = span.get("method") in _COPY_METHODS
        ocr = span.get("method") == "ocr"  # скан: номера читаются с поправкой OCR
        points = _split_points(span["text"], current or base, ocr, section_no)
        parts = _cut(span, [p for p, _ in points]) if points else [dict(span)]
        inner: list[str] = []  # номера строк внутри фрагмента, который не удалось разрезать
        if parts is None:
            stats["split_no_geometry"] += 1
            parts = [dict(span)]
            inner = [number for _, number in points]
        elif len(parts) > 1:
            stats["split"] += 1

        for n, part in enumerate(parts):
            text = part["text"].strip()
            line = text.split("\n", 1)[0].strip()
            found = _number(line, current or base, ocr)
            roman, article, lm, vm = _ROMAN.match(line), _ARTICLE.match(line), _LETTER.match(line), _VARIANT.match(line)
            nb = _NOTE_BODY.match(line)
            origin, clause, heading, note = "", "", False, ""
            if nb and nb.group(1) in note_refs:
                # «<39> Выбирается…»: текст примечания идёт после ссылки на него; пункт проставится по ссылке.
                note = note_open = nb.group(1)
            elif _APPENDIX.match(line) and len(text) <= 150:
                # Приложение: нумерация пунктов начинается заново, наследовать нечего.
                current = base = letter = variant = note_open = ""
                section, heading = _clean_heading(text), True
            elif roman and not found:
                current, base, letter, note_open = roman.group(1), "", "", ""
                clause, origin, heading, section = current, "text", True, _clean_heading(text)
            elif article:
                current = base = article.group(1)
                letter, note_open, clause, origin, heading = "", "", current, "text", True
                section = _clean_heading(text)
            elif found and (n > 0 or trusted_start or _plausible(current or base, found[0])):
                origin = found[2]
                if ocr and _lost_first_sub(line, found, current, section_no):
                    current = base = found[0] + ".1"
                    origin = "inferred"
                else:
                    current = base = found[0]
                letter, note_open, clause = "", "", current
                variant = vm.group(0) if vm else ""
                if "." not in current and is_heading(found[1]):
                    section, heading, section_no = _clean_heading(text), True, current
            elif lm and base:
                letter = lm.group(1)
                current = base + letter
                note_open, clause, origin = "", current, "text"
            elif is_heading(text) and not _FILLER.fullmatch(text):
                note_open = ""
                if out and out[-1].get("_heading") and out[-1].get("file_id") == part.get("file_id"):
                    section = _clean_heading(section + " " + text)  # вторая строка заголовка
                    clause, origin, heading = current, "inherited" if current else "", True
                else:
                    section, heading, current, letter = _clean_heading(text), True, "", ""
            elif note_open:
                note = note_open                 # продолжение примечания на следующей странице
            else:
                if vm:
                    variant = vm.group(0)        # «Вариант II: …» без номера: вариант текущего пункта
                clause = current
                origin = "inherited" if clause else ""
            if inner:
                # Не разрезали: номер первой нумерованной строки, если своего нет, а следующие
                # фрагменты наследуют номер последней.
                if not clause:
                    clause, origin = inner[0], "first_line"
                current = base = inner[-1]
                letter = ""

            if not note:
                for ref in _NOTE_REF.finditer(text):
                    note_refs.setdefault(ref.group(1), clause)
            if clause and origin in ("text", "first_line", "inferred"):
                heads.setdefault(clause, text)
            stats["inferred"] += origin == "inferred"
            part.update(clause=clause, clause_path=clause, clause_origin=origin, clause_parent=parent_of(clause),
                        section=section, variant=variant, _heading=heading, _note=note)
            if inner:
                part["inner_clauses"] = inner
            plain = not heading and not note and origin in ("", "inherited")
            if plain and out and out[-1].get("clause", "") == clause and not out[-1].get("_note") \
                    and _mergeable(out[-1], part):
                _merge(out[-1], part)
                stats["merged"] += 1
                continue
            out.append(part)

    stats["inferred"] += _infer_lost_numbers(out, heads)
    # Примечания «<39> …» получают пункт, где на них ссылаются.
    for part in out:
        number = part.pop("_note", "")
        if number:
            clause = note_refs.get(number, "")
            part.update(clause=clause, clause_path=clause, clause_parent=parent_of(clause),
                        clause_origin="note" if clause else "", note=f"примечание {number}")
            stats["notes"] += 1
    for part in out:
        part.pop("_heading", None)
        part["context"] = _context(part, heads)
    return out, stats


def _restart(clause: str) -> bool:
    """«1», «1.1», «1.1.1»: так выглядит номер списка, который начался заново."""
    return bool(clause) and set(_key(clause)) == {1}


def _title(part: dict) -> bool:
    """Заголовок раздела, в том числе из одного слова («ОТПУСК», «1.ОТПУСК»): is_heading
    требует двух слов, поэтому такой заголовок наследует номер предыдущего пункта."""
    if part.get("_heading"):
        return True
    text = re.sub(r"^\d{1,2}(?:\.\d{1,2})*\.?\s*", "", part["text"].strip())
    letters = [c for c in text if c.isalpha()]
    return (len(text) <= 40 and "\n" not in text and len(letters) >= 4 and not text.endswith(":")
            and all(c.isupper() for c in letters))


def _infer_lost_numbers(out: list[dict], heads: dict[str, str]) -> int:
    """Номера, потерянные автонумерацией: «ОПЛАТА ТРУДА» и «Должностной оклад…» между 2.4.5 и 3.2.

    Пробел: подряд идущие фрагменты без номера после заголовка (или с ложным «1», «1.1»
    меньше предыдущего номера: так LibreOffice рисует потерянный список; или заголовок из
    одного слова, унаследовавший номер прошлого пункта). За пробелом
    пункт N.2 (или N.1), перед ним последний номер из раздела N-1, в пробеле есть
    заголовок. Тогда заголовок получает N, первый абзац под ним N.1 (только если дальше
    N.2), остальные наследуют N.1. Во всех прочих случаях ничего не меняется.
    Возвращает число фрагментов с выведенным номером.
    """
    def member(part: dict, last: str) -> bool:
        if part.get("_note"):
            return False
        clause = part.get("clause", "")
        if not clause:
            return part.get("clause_origin", "") == ""
        if part.get("clause_origin") == "inherited" and _title(part):
            return True
        return bool(last) and _restart(clause) and _key(clause) < _key(last)

    inferred, last, i = 0, "", 0
    while i < len(out):
        if not member(out[i], last):
            if out[i].get("clause_origin") in ("text", "first_line") and out[i].get("clause"):
                last = out[i]["clause"]
            i += 1
            continue
        j = i
        while j < len(out) and member(out[j], last):
            j += 1
        gap, nxt = out[i:j], out[j] if j < len(out) else None
        i = j
        if nxt is None or nxt.get("clause_origin") != "text" or not last:
            continue
        a, b = _key(last), _key(nxt["clause"])
        if len(b) != 2 or not a or b[0] != a[0] + 1 or b[1] not in (1, 2):
            continue
        if any(_APPENDIX.match(p["text"].strip()) for p in gap):
            continue  # приложение: нумерация там своя
        heads_only = [_title(p) or bool(_BARE_NUMBER.fullmatch(p["text"].strip())) for p in gap]
        if not any(_title(p) for p in gap):
            continue
        if b[1] == 1 and not all(heads_only):
            continue  # перед N.1 текст без номера: не знаем, чей он
        section, first = str(b[0]), f"{b[0]}.1"
        seen_body = False
        for part, is_head in zip(gap, heads_only):
            if is_head and not seen_body:
                clause, origin = section, "inferred"
            elif not seen_body:
                clause, origin, seen_body = first, "inferred", True
            else:
                clause, origin = first, "inherited"
            part.update(clause=clause, clause_path=clause, clause_origin=origin, clause_parent=parent_of(clause))
            if origin == "inferred":
                heads.setdefault(clause, part["text"])
            inferred += origin == "inferred"
    return inferred


def _context(part: dict, heads: dict[str, str]) -> str:
    """Контекст для поиска: заголовок раздела и начало пункта-владельца (не цитата)."""
    clause = part.get("clause", "")
    owner = clause if part.get("clause_origin") in ("inherited", "note") else parent_of(clause)
    lead = " ".join(heads.get(owner, "").split())[:PARENT_CONTEXT]
    pieces = [part.get("section", "")]
    if lead and lead != " ".join(part["text"].split())[:PARENT_CONTEXT]:
        pieces.append(lead)
    return " ".join(p for p in pieces if p)


# --- Колонтитулы PDF -------------------------------------------------------------

RUNNING_EDGE = 3         # сколько непустых строк сверху и снизу страницы проверять
RUNNING_SHARE = 0.6      # строка повторяется хотя бы на такой доле страниц
RUNNING_MIN_PAGES = 3    # и хотя бы на стольких страницах


def _running_key(line: str) -> str:
    """Строка колонтитула без различия номеров: «3 Подпись сотрудника» = «4 Подпись сотрудника»."""
    return re.sub(r"\d+", "#", " ".join(line.split())).casefold()


def _trim_edge(span: dict, keys: set[str], bottom: bool) -> tuple[dict | None, list[str], bool]:
    """Срезать с конца (bottom) или начала фрагмента PDF строки из keys.

    Возвращает (фрагмент или None, если он весь из колонтитула; срезанные строки;
    дошли ли до строки, которая колонтитулом не является).
    """
    text = span["text"]
    lines = text.split("\n")
    order = range(len(lines) - 1, -1, -1) if bottom else range(len(lines))
    removed, stop, cut = [], False, None
    for n in order:
        line = lines[n]
        if not line.strip():
            continue
        if _running_key(line) not in keys or len(removed) >= RUNNING_EDGE:
            stop = True
            break
        removed.append(line.strip())
        cut = n
    if not removed:
        return span, [], True
    starts = [0]
    for line in lines[:-1]:
        starts.append(starts[-1] + len(line) + 1)
    rest = text[:starts[cut]].rstrip() if bottom else text[starts[cut] + len(lines[cut]):].lstrip()
    if not rest.strip():
        return None, removed, stop
    part = dict(span)
    kept = len(rest.split("\n"))
    part.update(text=rest, original_text=rest)
    if isinstance(span.get("char_start"), int):
        start = span["char_start"] if bottom else span["char_start"] + len(text) - len(rest)
        part.update(char_start=start, char_end=start + len(rest))
    box = span.get("bbox") or []
    if len(box) == 4:  # строки PDF во фрагменте одной высоты (как в _visual_lines)
        step = (box[3] - box[1]) / len(lines)
        part["bbox"] = ([box[0], box[1], box[2], round(box[1] + kept * step, 7)] if bottom
                        else [box[0], round(box[3] - kept * step, 7), box[2], box[3]])
    return part, removed, True


def strip_running_lines(spans: list[dict]) -> tuple[list[dict], list[str]]:
    """Убрать из фрагментов PDF колонтитулы и номера страниц: строки, которые стоят среди
    первых или последних RUNNING_EDGE строк страницы на большинстве страниц.

    Вход не меняется. Возвращает новые фрагменты и срезанные строки (для предупреждения).
    """
    pages: dict[int, list[int]] = {}
    for n, span in enumerate(spans):
        if span.get("method") == "pdf_text" and isinstance(span.get("page"), int):
            pages.setdefault(span["page"], []).append(n)
    if len(pages) < RUNNING_MIN_PAGES:
        return spans, []
    tops, bottoms = Counter(), Counter()
    for indexes in pages.values():
        lines = [line for n in indexes for line in spans[n]["text"].split("\n") if line.strip()]
        tops.update({_running_key(line) for line in lines[:RUNNING_EDGE]})
        bottoms.update({_running_key(line) for line in lines[-RUNNING_EDGE:]})
    need = max(RUNNING_MIN_PAGES, math.ceil(RUNNING_SHARE * len(pages)))
    top_keys = {k for k, count in tops.items() if count >= need}
    bottom_keys = {k for k, count in bottoms.items() if count >= need}
    if not top_keys and not bottom_keys:
        return spans, []
    result: list[dict | None] = list(spans)
    removed: list[str] = []
    for indexes in pages.values():
        for keys, bottom in ((bottom_keys, True), (top_keys, False)):
            if not keys:
                continue
            for n in (reversed(indexes) if bottom else indexes):
                if result[n] is None:
                    continue
                result[n], cut, stop = _trim_edge(result[n], keys, bottom)
                removed.extend(cut)
                if stop:
                    break
    return [s for s in result if s is not None], list(dict.fromkeys(removed))


_PAGE_NUMBER = re.compile(r"[-–—]?\s*(\d{1,3})\s*[-–—]?")


def strip_scan_page_numbers(spans: list[dict]) -> tuple[list[dict], int]:
    """Скан: номер страницы («12», «- 12 -») первой или последней строкой страницы OCR.

    strip_running_lines его не берёт: на скане номер распознаётся не на каждой странице
    (№ 858: на 8 из 18), и строка «12» попадала в ответ цитатой п. 22. Срезается только
    строка из одного числа, которое отличается от номера страницы файла не больше чем на 2
    (печатный номер часто на 1 меньше: титул без номера). Возвращает фрагменты и число срезов.
    """
    pages: dict[int, list[int]] = {}
    for n, span in enumerate(spans):
        if span.get("method") == "ocr" and isinstance(span.get("page"), int):
            pages.setdefault(span["page"], []).append(n)
    result: list[dict | None] = list(spans)
    count = 0
    for page, indexes in pages.items():
        for n, bottom in ((indexes[0], False), (indexes[-1], True)):
            span = result[n]
            lines = [line for line in span["text"].split("\n") if line.strip()] if span else []
            match = _PAGE_NUMBER.fullmatch(lines[-1 if bottom else 0].strip()) if lines else None
            if match and abs(int(match.group(1)) - page) <= 2:
                result[n], cut, _ = _trim_edge(span, {_running_key(lines[-1 if bottom else 0])}, bottom)
                count += len(cut)
    return [s for s in result if s is not None], count


# --- Сноски DOCX ------------------------------------------------------------------

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_EXCLUDED_CODE = "headers_footnotes_excluded"


def _xml(archive: zipfile.ZipFile, name: str):
    from docx.oxml import parse_xml  # парсер python-docx: внешние сущности не разворачиваются
    return parse_xml(archive.read(name))


def _plain(element) -> str:
    """Текст абзацев элемента: w:t, переносы w:br как «\\n», табуляция как «\\t»."""
    paragraphs = []
    for p in element.iter(_W + "p"):
        chunks = []
        for node in p.iter():
            if node.tag == _W + "t":
                chunks.append(node.text or "")
            elif node.tag in (_W + "br", _W + "cr"):
                chunks.append("\n")
            elif node.tag == _W + "tab":
                chunks.append("\t")
        paragraphs.append("".join(chunks))
    return "\n".join(p for p in paragraphs if p.strip()).strip()


def _accepted(root):
    """Та же разметка с принятыми правками Word: сноски читаются так же, как текст договора."""
    from app.parsing import accept_changes
    accept_changes(root)
    return root


def _note_links(document) -> set[tuple[str, str]]:
    return {(kind, node.get(_W + "id")) for kind in ("footnote", "endnote") for node in document.iter(f"{_W}{kind}Reference")}


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _service_header(text: str) -> bool:
    """Служебный колонтитул: номер страницы и короткая подпись («Подпись сотрудника»,
    «Страница 1 из 7»), не больше трёх слов. Такой текст потерей не считается."""
    words = re.findall(r"[^\W\d_]+", text)
    return len(words) <= 3 and sum(len(w) for w in words) <= 40


def read_docx_notes(path: Path) -> dict:
    """Сноски и концевые сноски DOCX и где на них ссылается основной текст.

    Возвращает {"notes": [(вид, номер, текст, текст перед ссылкой)], "headers_have_text": bool,
    "service_headers": [служебные колонтитулы без номеров страниц]}.
    Номер сноски = порядок ссылки в документе, как её показывает Word.
    """
    notes, headers_text, service = [], False, []
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        for name in sorted(names):
            if re.fullmatch(r"word/(header|footer)\d*\.xml", name):
                # Колонтитул с номером страницы и короткой подписью потерей текста не считается.
                text = _plain(_accepted(_xml(archive, name)))
                if not re.search(r"[^\W\d_]", text):
                    continue
                if _service_header(text):
                    service.append(" ".join(re.sub(r"\d+", " ", text).split()))
                else:
                    headers_text = True
        bodies = {}
        for kind, part in (("footnote", "word/footnotes.xml"), ("endnote", "word/endnotes.xml")):
            if part in names:
                for note in _accepted(_xml(archive, part)).iter(_W + kind):
                    if note.get(_W + "type") in (None, "normal"):
                        bodies[(kind, note.get(_W + "id"))] = _plain(note)
        document = _xml(archive, "word/document.xml")
        linked = _note_links(document)
        for link in linked - _note_links(_accepted(document)):  # ссылку на сноску удалили правкой: сноски нет
            bodies.pop(link, None)
        counters = {"footnote": 0, "endnote": 0}
        for p in document.iter(_W + "p"):
            before = []
            for node in p.iter():
                if node.tag == _W + "t":
                    before.append(node.text or "")
                elif node.tag in (_W + "footnoteReference", _W + "endnoteReference"):
                    kind = "footnote" if node.tag == _W + "footnoteReference" else "endnote"
                    text = bodies.pop((kind, node.get(_W + "id")), None)
                    if text is None:
                        continue
                    counters[kind] += 1
                    notes.append((kind, str(counters[kind]), text, "".join(before)))
        # Сноски без ссылки в тексте тоже текст документа: кладём их в конец.
        for (kind, _id), text in bodies.items():
            if text:
                counters[kind] += 1
                notes.append((kind, str(counters[kind]), text, ""))
    return {"notes": [n for n in notes if n[2]], "headers_have_text": headers_text,
            "service_headers": list(dict.fromkeys(service))}


def add_docx_notes(spans: list[dict], path: Path, document_id: str, file_id: str) -> tuple[list[dict], int, bool]:
    """Вставить сноски фрагментами сразу после фрагмента со ссылкой на них.

    Сноска получает страницу и рамку этого фрагмента (на копии для чтения сносок
    нет, подсвечивается абзац со ссылкой), его пункт и поле note. Возвращает
    фрагменты, число сносок и признак «колонтитулы с текстом остались непрочитанными».
    """
    info = read_docx_notes(path)
    if not info["notes"]:
        return spans, 0, info["headers_have_text"]
    squashed = [_squash(s["text"]) for s in spans]
    after: dict[int, list[dict]] = {}
    pointer = 0
    for kind, number, text, before in info["notes"]:
        key = _squash(before)[-30:]
        anchor = None
        if key:
            anchor = next((i for i in range(pointer, len(spans)) if key in squashed[i]), None)
            if anchor is None:  # порядок фрагментов и XML разошёлся: ищем с начала
                anchor = next((i for i, value in enumerate(squashed) if key in value), None)
        if anchor is None:
            if not spans:
                continue
            anchor = pointer  # ссылка в начале абзаца или текст не найден: рядом с предыдущей сноской
        pointer = anchor
        host = spans[anchor]
        label = ("сноска " if kind == "footnote" else "концевая сноска ") + number
        clause = host.get("clause", "")
        context = host.get("context", "")
        if host.get("clause_origin") in ("text", "first_line", "inferred"):
            # Как _context для clause_origin="note": раздел и начало своего пункта, а не родительского.
            lead = " ".join(host["text"].split())[:PARENT_CONTEXT]
            context = " ".join(p for p in (host.get("section", ""), lead) if p)
        note = {k: host.get(k) for k in ("document_id", "file_id", "file_name", "page", "page_index",
                                          "printed_page_label", "bbox", "method", "quality", "section", "variant")}
        note.update(id=_sha_id(document_id, file_id, kind, number, text), text=text, original_text=text,
                    clause=clause, clause_path=clause, clause_parent=parent_of(clause),
                    clause_origin="note" if clause else "", note=label, char_start=None, char_end=None,
                    offset_basis="docx_notes_text_v1", revision=1, parse_revision=1, segment_from=[host["id"]],
                    context=context)
        after.setdefault(anchor, []).append(note)
    merged = []
    for i, span in enumerate(spans):
        merged.append(span)
        merged.extend(after.get(i, []))
    return merged, sum(len(v) for v in after.values()), info["headers_have_text"]


def lost_numbers(starts: list[str], spans: list[dict]) -> int:
    """Сколько пунктов DOCX остались без своего номера: его ставит Word, и по соседним пунктам он не восстановлен.
    starts: начала таких абзацев без пробелов (app/parsing.py, auto_numbered)."""
    numbered = [_squash(s["text"]) for s in spans if s.get("clause_origin") in ("text", "first_line", "inferred")]
    return sum(not any(text.startswith(start) for text in numbered) for start in starts)


def place_edits(edits: list[dict], spans: list[dict]) -> list[dict]:
    """Правкам Word (app/word_edits.py) находит фрагмент договора: по тексту рядом, из одинаковых мест ближайшее.

    У удалённого абзаца своего места нет: остаётся номер из удалённого текста, а без номера фрагмент перед ним (after).
    """
    body, notes, start = [], [], 0
    for span in spans:
        text = _squash(span["text"])
        if span.get("note"):
            notes.append((0, text, span["id"]))
        else:
            body.append((start, text, span["id"]))
            start += len(text)
    placed = []
    for edit in edits:
        before, now, after, position = edit["before"], edit["key"], edit["after"], edit["position"]
        gone = not edit["now"] and "number" in edit
        near = [before, before[-15:], before[-8:], before[-3:]] if gone else [before[-15:] + (now or after[:15]), now + after[:15], now, before, after]
        source = None
        for text in filter(None, near):
            places = [(max(at - position, position - at - len(words), 0), identifier)
                      for at, words, identifier in (notes if edit["place"] == "note" else body) if text in words]
            if places:
                source = min(places, key=lambda place: place[0])[1]
                break
        item = {"was": edit["was"], "now": edit["now"], "source_id": source}
        if edit.get("moved"):
            item["moved"] = True
        if edit["place"] == "note":
            item["note"] = True
        if gone:
            item.update(number=edit["number"], after=True)
        if edit.get("author"):
            item["author"] = edit["author"]
        placed.append(item)
    return placed


# --- Вход из очереди разбора --------------------------------------------------------

def segment_parsed(result: dict, path: Path, document_id: str, file_id: str) -> dict:
    """Результат parse_file → тот же результат с нарезкой по пунктам и сносками DOCX.

    Предупреждение «Колонтитулы и сноски не входят…» снимается, если сноски
    прочитаны, а в колонтитулах нет текста, кроме номеров страниц и короткой
    служебной подписи (её текст выносится в предупреждение). Колонтитулы PDF
    вырезаются до нарезки (strip_running_lines).
    """
    result = dict(result)
    raw, running = strip_running_lines(result.get("spans", []))
    raw, page_numbers = strip_scan_page_numbers(raw)
    spans, stats = segment_spans(raw)
    if page_numbers:
        stats["scan_page_numbers"] = page_numbers
    if running:
        stats["running_lines"] = len(running)
        shown = "», «".join(line[:60] for line in running[:3])
        result["warnings"] = [*result.get("warnings", []),
                              f"Повторяющиеся колонтитулы и номера страниц PDF не включены в текст пунктов: «{shown}»."]
    limitations = list(result.get("source_limitations") or [])
    if Path(path).suffix.lower() == ".docx" and spans:
        try:
            spans, stats["docx_notes"], headers_text = add_docx_notes(spans, Path(path), document_id, file_id)
        except (KeyError, zipfile.BadZipFile, ValueError, SyntaxError) as exc:
            stats["docx_notes_error"] = type(exc).__name__
        else:
            if _EXCLUDED_CODE in limitations and not headers_text:
                limitations = [c for c in limitations if c != _EXCLUDED_CODE]
                result["warnings"] = [w for w in result.get("warnings", []) if not w.startswith("Колонтитулы и сноски DOCX")]
                result.update(source_limitations=limitations, source_complete=not limitations)
                service = read_docx_notes(Path(path))["service_headers"]
                if service:  # текст служебного колонтитула показываем, а не прячем
                    shown = "», «".join(line[:60] for line in service[:3])
                    result["warnings"] = [*result["warnings"],
                                          f"Служебный колонтитул DOCX не входит в копию для чтения: «{shown}»."]
    stats["ocr_latin"] = mark_latin_in_russian(spans)
    stats["numbers_lost"] = lost_numbers(result.get("auto_numbered", []), spans)
    result["spans"] = spans
    result["segment"] = stats
    found = result.pop("word_edits", None)
    if found and found["total"]:
        result["edits"] = {"total": found["total"], "items": place_edits(found["edits"], spans)}
    return result


# --- Скан: латинские двойники в русской строке ----------------------------------------

_LATIN = re.compile(r"[A-Za-z]")
_CYRILLIC = re.compile(r"[А-Яа-яЁё]")
_LATIN_OK = re.compile(r"@|://|www\.|\.(?:ru|com|org|net|su)\b|\be-mail\b", re.IGNORECASE)  # почта и сайты
_LETTERS = re.compile(r"[A-Za-zА-Яа-яЁё]+")
_ROMAN_PART = re.compile(r"[IVX]+")  # номера разделов «I.», «IV.», «XI.»
# Латинские буквы, которые Tesseract ставит вместо похожих русских (скан № 858): «He» (не),
# «CTOPOH», «ero» (r вместо г), «HU» (U вместо И), «CtpaxoBoe» (t вместо т), «3a» (за).
_LOOKALIKE = frozenset("ABCEHKMOPTUXYaceknoprtuxy")


def _swapped_word(word: str) -> bool:
    """Слово с подменой букв: латиница вперемешку с кириллицей («рaбoтник») или латинские
    двойники русских букв («He», «CTOPOH», «COOCTBEHHBIX» с BI вместо Ы, «3a» вместо «за»).

    Не в счёт сокращения и коды: в них есть буквы без русского двойника (KPI, HR, DEMO),
    коды с цифрами заглавными буквами (DEMO-01, B2B), римские номера разделов. Длинное слово
    (от 5 букв), где двойников не меньше 85% («JOroBOpa»), считается подменой.
    """
    if _LATIN_OK.search(word):
        return False
    digits = any(ch.isdigit() for ch in word)
    for part in _LETTERS.findall(word):
        if not _LATIN.search(part):
            continue
        if _CYRILLIC.search(part):
            return True
        if _ROMAN_PART.fullmatch(part):
            continue
        if digits:  # «3a» (строчные двойники рядом с цифрой) — подмена, «DEMO-01» — код
            if part.islower() and set(part) <= _LOOKALIKE:
                return True
            continue
        letters = part.replace("BI", "").replace("bI", "") or part  # «BI» так OCR читает «Ы»
        share = sum(ch in _LOOKALIKE for ch in letters) / len(letters)
        if share == 1 or (len(part) >= 5 and share >= 0.85):
            return True
    return False


def latin_in_russian(line: str) -> bool:
    """Строка по-русски, а в слове латинские буквы: «He» вместо «не», «Ha», «OT», «ero», «CTOPOH»,
    «рaбoтник» с латинскими a и o.

    Tesseract в таких словах уверен, поэтому правило уверенности парсера их не помечает
    (так пропущена большая часть ошибок скана № 858). Кириллицы в строке должно
    быть хотя бы вдвое больше латиницы: строки на английском не помечаются. Адреса почты
    и сайтов, латинские сокращения и коды (KPI, DEMO-01) не в счёт.
    """
    if not any(_swapped_word(w) for w in line.split()):
        return False
    return len(_CYRILLIC.findall(line)) >= 2 * len(_LATIN.findall(line))


def mark_latin_in_russian(spans: list[dict]) -> int:
    """Фрагмент скана с такой строкой получает quality=needs_review и ocr_latin=True.
    Подтверждение текста человеком (ocr-review) снимает пометку как обычно. Возвращает число фрагментов."""
    count = 0
    for span in spans:
        if span.get("method") == "ocr" and any(latin_in_russian(line) for line in span["text"].split("\n")):
            span.update(quality="needs_review", ocr_latin=True)
            count += 1
    return count
