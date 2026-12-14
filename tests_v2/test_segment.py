"""Нарезка по пунктам (punkt_v2/segment.py) на реальных договорах из data/.

Файлы читаются настоящим парсером (app/parsing.py: parse_file), как в
punkt_v2/jobs.py; на каждый файл один разбор на весь модуль.
"""
from __future__ import annotations

import copy
import re
from pathlib import Path

import pytest

from app.chat_scope import validate_answer_scope
from app.parsing import parse_file
from punkt_v2.qa_graph import build_qa_graph
from punkt_v2.segment import segment_parsed, segment_spans
from punkt_v2.settings import ensure_reading_font

ROOT = Path(__file__).resolve().parents[1]
OHRANA = ROOT / "data/goszakupki/raw/egov66/223_ohrana.docx"
MICRO = ROOT / "data/labor/rostrud_td_mikropredpriyatie_pp858.docx"
MICRO_TXT = ROOT / "data/labor/txt/rostrud_td_mikropredpriyatie_pp858.txt"
BESSROCHNYJ = ROOT / "data/labor/txt/rostrud_td_bessrochnyj.txt"


def norm(text: str) -> str:
    return " ".join(text.split())


@pytest.fixture(scope="module")
def parsed(tmp_path_factory):
    """Разбор файла парсером один раз на модуль: путь → результат parse_file."""
    if not ensure_reading_font():
        pytest.skip("нет шрифта с кириллицей для копии чтения")
    cache = {}

    def read(path: Path) -> dict:
        if path not in cache:
            cache[path] = parse_file(path, "f" * 32, "d" * 32, tmp_path_factory.mktemp("pages"))
        return copy.deepcopy(cache[path])
    return read


def segmented(parsed, path: Path) -> dict:
    return segment_parsed(parsed(path), path, "d" * 32, "f" * 32)


def find(spans, start: str) -> dict:
    return next(s for s in spans if s["text"].startswith(start))


# --- 223_ohrana.docx: номер после переноса строки (w:br), сноски ----------------------

def test_number_after_line_break_is_cut_with_own_box(parsed):
    """«Вариант II. Указывается…⏎3.7. Заказчик…» в одном абзаце Word: две части, у второй номер 3.7."""
    raw = parsed(OHRANA)["spans"]
    source = next(s for s in raw if s["text"].startswith("Вариант II. Указывается в проекте договора при оказании услуг по Графику"))
    assert source["clause"] == ""                          # так было до нарезки
    out = segment_spans(raw)[0]
    head = find(out, "Вариант II. Указывается в проекте договора при оказании услуг по Графику")
    tail = find(out, "3.7. Заказчик оплачивает фактически оказанные услуги")
    assert (tail["clause"], tail["clause_origin"]) == ("3.7", "text")
    assert (head["clause"], head["clause_origin"]) == ("3.7", "inherited")   # вариант пункта 3.7
    assert norm(head["text"] + " " + tail["text"]) == norm(source["text"])   # цитата дословная, ничего не потеряно
    # Рамки подсветки: внутри исходной, вторая ниже первой.
    for part in (head, tail):
        assert part["page"] == source["page"]
        assert source["bbox"][1] - 1e-6 <= part["bbox"][1] < part["bbox"][3] <= source["bbox"][3] + 1e-6
    assert head["bbox"][3] <= tail["bbox"][1] + 1e-6
    # Смещения в тексте файла указывают на ту же строку.
    assert tail["char_start"] - source["char_start"] == source["text"].index("3.7. Заказчик оплачивает фактически")


def test_inner_clauses_2_4_2_to_2_4_4_found(parsed):
    out = segment_spans(parsed(OHRANA)["spans"])[0]
    clauses = [s["clause"] for s in out if s["clause_origin"] == "text"]
    for expected in ("2.4.1", "2.4.2", "2.4.3", "2.4.4", "2.4.5"):
        assert expected in clauses


def test_glued_footnote_digits_stay_in_quote(parsed):
    """«договора8»: цифра сноски остаётся в цитате, номер пункта не ломается."""
    out = segment_spans(parsed(OHRANA)["spans"])[0]
    glued = next(s for s in out if "договора8" in s["text"])
    assert glued["clause"] == "3.7"


def test_docx_footnotes_become_fragments_and_banner_goes(parsed):
    before = parsed(OHRANA)
    assert before["source_complete"] is False and "headers_footnotes_excluded" in before["source_limitations"]
    result = segmented(parsed, OHRANA)
    notes = [s for s in result["spans"] if s.get("note", "").startswith("сноска")]
    assert len(notes) == result["segment"]["docx_notes"] == 19
    assert [n["note"] for n in notes][:3] == ["сноска 1", "сноска 2", "сноска 3"]
    # Сноска к пункту 2.4.5 стоит сразу после него и несёт его номер и страницу.
    note5 = next(n for n in notes if n["note"] == "сноска 5")
    assert note5["clause"] == "2.4.5" and note5["clause_origin"] == "note"
    assert note5["text"].startswith("Указывается Заказчиком в зависимости от времени")
    # Колонтитул только с номером страницы: баннер «часть исходника не прочитана» снят.
    assert result["source_complete"] is True and result["source_limitations"] == []
    assert not any(w.startswith("Колонтитулы и сноски DOCX") for w in result["warnings"])


# --- Форма для микропредприятий: каждая строка отдельным абзацем ------------------------

def test_micro_form_lines_glued_into_clauses(parsed):
    raw = parsed(MICRO)["spans"]
    out = segment_spans(raw)[0]
    assert sum(1 for s in raw if s["clause"]) / len(raw) < 0.2          # было 10%
    assert sum(1 for s in out if s["clause"]) / len(out) > 0.9
    salary = next(s for s in out if s["clause"] == "14" and s["clause_origin"] == "text")
    assert "должностной оклад в размере" in salary["text"]           # пункт 14 целиком с продолжением
    # Строки «-----» не остаются отдельными фрагментами.
    assert not any(re.fullmatch(r"[\s\-_,.;]*", s["text"]) for s in out)
    # Подпункты и разделы.
    assert find(out, "а) предоставление работы")["clause"] == "10а"
    assert find(out, "а) предоставление работы")["clause_parent"] == "10"
    assert find(out, "IV. Оплата труда работника")["clause"] == "IV"
    assert find(out, "15. ")["section"] == "IV. Оплата труда работника"
    # Склейка дословная: текст = части через перевод строки, смещения от первой до последней.
    first = raw.index(next(s for s in raw if s["text"].startswith("14. Работнику устанавливается")))
    assert salary["text"] == raw[first]["text"] + "\n" + raw[first + 1]["text"]
    assert (salary["char_start"], salary["char_end"]) == (raw[first]["char_start"], raw[first + 1]["char_end"])


def test_answer_cites_clause_from_store_after_segmentation(parsed):
    """Граф без модели: цитата и номер пункта из хранилища, область ответа проверяется."""
    spans = segmented(parsed, MICRO)["spans"]
    for s in spans:
        s.update(file_name=MICRO.name, revision=1)
    document = {"id": "d" * 32, "profile": "employment", "party": "employee", "source_revision": 1,
                "files": [{"id": "f" * 32, "name": MICRO.name, "sha256": "0" * 64}], "spans": spans}
    state = build_qa_graph(None).invoke({"question": "Какая зарплата и когда её выплачивают?", "document": document})
    answer = state["answer"]
    by_id = {s["id"]: s for s in spans}
    assert answer["citations"]
    for c in answer["citations"]:
        span = by_id[c["source_id"]]
        assert (c["text"], c["clause"], c["page"]) == (span["text"], span["clause"], span["page"])
    assert all(c["clause"] for c in answer["citations"])               # раньше номера не было ни у одной
    validate_answer_scope(answer, spans)                               # чужих ID нет


# --- Трудовой договор Роструда: «2.7.*» ---------------------------------------------------

def test_number_with_footnote_star(parsed):
    raw = parsed(BESSROCHNYJ)["spans"]
    glued = next(s for s in raw if s["text"].startswith("2.6.") and "2.7.*" in s["text"])
    assert glued["clause"] == "2.6"                                    # парсер склеил 2.6 и 2.7
    out = segment_spans(raw)[0]
    assert "2.7.*" not in find(out, "2.6.")["text"]
    part = find(out, "2.7.*")
    assert (part["clause"], part["clause_origin"]) == ("2.7", "text")
    assert "работнику предоставляе" in part["text"]


def test_letter_subpoints_inside_paragraph_stay_with_clause(parsed):
    """TXT: «18. …⏎а) …⏎б) …» один абзац. Номер 18 у всего пункта, подпункты не отрезаются
    (иначе поиск BM25 находит подпункт вместо пункта 18, вопрос lab_m_schedule)."""
    out = segment_spans(parsed(MICRO_TXT)["spans"])[0]
    clause_18 = next(s for s in out if s["text"].startswith("18. Работнику устанавливается"))
    assert clause_18["clause"] == "18" and "б) продолжительность ежедневной работы" in clause_18["text"]
    clause_12 = next(s for s in out if s["text"].startswith("12. Работодатель имеет право"))
    assert "г) привлекать работника" in clause_12["text"]


# --- Правила на коротких примерах -------------------------------------------------------

def span(index: int, text: str, page: int = 1, method: str = "docx") -> dict:
    top = 0.05 + index * 0.02
    return {"id": f"src_{index:024d}", "file_id": "f", "page": page, "text": text, "original_text": text,
            "clause": "", "bbox": [0.07, top, 0.9, top + 0.016], "method": method,
            "char_start": index * 100, "char_end": index * 100 + len(text)}


def test_inheritance_letters_and_parent():
    out = segment_spans([span(0, "3.3. Заказчик обязан принять и оплатить услуги в срок, установленный договором."),
                         span(1, "а) принять оказанные услуги по документу о приемке в течение десяти рабочих дней;"),
                         span(2, "б) оплатить оказанные услуги в течение семи рабочих дней со дня подписания акта;"),
                         span(3, "Указывается в проекте договора, заключаемом по результатам конкурентной закупки.")])[0]
    assert [(s["clause"], s["clause_origin"], s["clause_parent"]) for s in out] == [
        ("3.3", "text", "3"), ("3.3а", "text", "3.3"), ("3.3б", "text", "3.3"), ("3.3б", "inherited", "3.3")]
    assert out[3]["context"].startswith("б) оплатить")                 # для поиска: чей это абзац


def test_cross_reference_in_pdf_line_is_not_a_clause():
    """Строка PDF, начатая ссылкой «3.6. договора», не режет пункт 3.7."""
    text = "3.7. Заказчик оплачивает услуги в соответствии с пунктом\n3.6. договора на банковский счет Исполнителя."
    out = segment_spans([span(0, text, method="pdf_text")])[0]
    assert len(out) == 1 and out[0]["clause"] == "3.7"


def test_heading_resets_inheritance_and_fills_section():
    out = segment_spans([span(0, "3.11. В случае возникновения задолженности стороны проводят сверку расчетов."),
                         span(1, "ПОРЯДОК ПРИЕМКИ ОКАЗАННЫХ УСЛУГ"),
                         span(2, "Заказчик принимает услуги по документу о приемке в течение пяти рабочих дней."),
                         span(3, "4.1. По завершении оказания услуг Исполнитель направляет документы."),
                         span(4, "Приложение № 1 к договору"),
                         span(5, "Форма акта сдачи-приемки оказанных услуг заполняется сторонами по образцу.")])[0]
    assert [s["clause"] for s in out] == ["3.11", "", "", "4.1", "", ""]
    assert out[3]["section"] == "ПОРЯДОК ПРИЕМКИ ОКАЗАННЫХ УСЛУГ"
    assert out[5]["section"] == "Приложение № 1 к договору"


def test_ids_stable_and_unique(parsed):
    raw = parsed(OHRANA)["spans"]
    first = segment_parsed({"spans": copy.deepcopy(raw)}, OHRANA, "d" * 32, "f" * 32)["spans"]
    second = segment_parsed({"spans": copy.deepcopy(raw)}, OHRANA, "d" * 32, "f" * 32)["spans"]
    assert [s["id"] for s in first] == [s["id"] for s in second]
    assert len({s["id"] for s in first}) == len(first)
    # Нетронутый фрагмент сохраняет ID парсера; новый разбор того же файла даёт те же ID парсера.
    untouched = [s for s in first if "segment_from" not in s]
    assert untouched and {s["id"] for s in untouched} <= {s["id"] for s in raw}
    assert raw == parsed(OHRANA)["spans"]                              # вход не изменён


# --- Задача 1.10: потерянная автонумерация, граница страницы, колонтитулы -------------------

def clauses(out):
    return [(s["clause"], s["clause_origin"]) for s in out]


def test_lost_autonumbering_is_inferred():
    """DOCX из Pages через LibreOffice: у заголовков 3–5 и пунктов 3.1, 4.1 номеров нет."""
    out = segment_spans([span(0, "2.4.5. Получать сведения об условиях труда."),
                         span(1, "ОПЛАТА ТРУДА"),
                         span(2, "Работнику устанавливается должностной оклад 90 000 рублей в месяц."),
                         span(3, "3.2. Заработная плата выплачивается дважды в месяц."),
                         span(4, "РАБОЧЕЕ ВРЕМЯ И ВРЕМЯ ОТДЫХА"),
                         span(5, "Работнику устанавливается пятидневная рабочая неделя."),
                         span(6, "Начало работы - 10:00."),
                         span(7, "Окончание работы - 19:00."),
                         span(8, "4.2. Праздничные дни являются нерабочими."),
                         span(9, "ОТПУСК"),
                         span(10, "5.1. Работнику предоставляется ежегодный отпуск 28 календарных дней.")])[0]
    assert clauses(out) == [("2.4.5", "text"), ("3", "inferred"), ("3.1", "inferred"), ("3.2", "text"),
                            ("4", "inferred"), ("4.1", "inferred"), ("4.2", "text"), ("5", "inferred"), ("5.1", "text")]
    # Строки «метка – значение» склеены с пунктом 4.1 дословно.
    assert out[5]["text"] == ("Работнику устанавливается пятидневная рабочая неделя.\n"
                              "Начало работы - 10:00.\nОкончание работы - 19:00.")
    assert out[2]["clause_parent"] == "3" and out[5]["context"].startswith("РАБОЧЕЕ ВРЕМЯ")


def test_false_restart_numbers_from_libreoffice_are_replaced():
    """TXT/PDF из LibreOffice: вместо «3.» и «3.1.» нарисованы «1.» и «1.1.»."""
    out = segment_spans([span(0, "2.4.5. Получать сведения об условиях труда.", method="text"),
                         span(1, "1. ОПЛАТА ТРУДА", method="text"),
                         span(2, "1.1. Работнику устанавливается должностной оклад.", method="text"),
                         span(3, "3.2. Заработная плата выплачивается дважды в месяц.", method="text")])[0]
    assert clauses(out) == [("2.4.5", "text"), ("3", "inferred"), ("3.1", "inferred"), ("3.2", "text")]
    assert out[2]["text"] == "1.1. Работнику устанавливается должностной оклад."      # цитата не меняется


@pytest.mark.parametrize("texts", [
    # Приложение: своя нумерация с 1.
    ["9.3. Споры решаются в суде.", "Приложение № 1 к договору", "1. ОБЩИЕ ПОЛОЖЕНИЯ",
     "1.1. Настоящее положение определяет порядок.", "1.2. Положение утверждается приказом."],
    # Раздел перепрыгнул (3.4 → 5.2): не знаем, чей абзац.
    ["3.4. Оплата производится ежемесячно.", "ОТВЕТСТВЕННОСТЬ СТОРОН", "Стороны несут ответственность.",
     "5.2. Неустойка начисляется за каждый день."],
    # Перед N.1 абзац без номера: номер ему не выдумываем.
    ["3.11. Стороны проводят сверку.", "ПОРЯДОК ПРИЕМКИ ОКАЗАННЫХ УСЛУГ",
     "Заказчик принимает услуги в течение пяти дней.", "4.1. Исполнитель направляет документы."],
])
def test_no_numbers_are_invented(texts):
    out = segment_spans([span(i, t) for i, t in enumerate(texts)])[0]
    assert not any(s["clause_origin"] == "inferred" for s in out)
    # Номера только те, что написаны в тексте, или унаследованные от них.
    written = {s["clause"] for s in out if s["clause_origin"] == "text"}
    assert {s["clause"] for s in out if s["clause"]} <= written


def test_clause_cut_by_page_break_is_glued():
    first = span(0, "6.3. Работник выносит документы из офиса только по письменному", page=4)
    out = segment_spans([first, span(1, "согласию руководителя.", page=5), span(2, "6.4. Результаты труда принадлежат Обществу.", page=5)])[0]
    assert len(out) == 2
    glued = out[0]
    assert glued["text"] == first["text"] + "\nсогласию руководителя."                     # как парсер соединяет фрагменты
    assert (glued["page"], glued["bbox"], glued["continued_on_page"]) == (4, first["bbox"], 5)
    assert (glued["char_start"], glued["char_end"]) == (0, 100 + len("согласию руководителя."))


def test_new_sentence_on_next_page_is_not_glued():
    out = segment_spans([span(0, "6.3. Работнику запрещается выносить документы.", page=4),
                         span(1, "Работник сообщает о болезни в тот же день.", page=5)])[0]
    assert len(out) == 2 and "continued_on_page" not in out[0]


def pdf_page(page: int, lines: list[str], start: int) -> dict:
    text = "\n".join(lines)
    return {"id": f"p{page}", "file_id": "f", "page": page, "text": text, "original_text": text, "clause": "",
            "bbox": [0.1, 0.1, 0.9, 0.1 + 0.02 * len(lines)], "method": "pdf_text",
            "char_start": start, "char_end": start + len(text)}


def test_pdf_running_footer_is_cut_before_segmentation():
    from punkt_v2.segment import strip_running_lines
    spans, start = [], 0
    for page in range(1, 5):
        words = ["Работник", "Работодатель", "Стороны", "Общество"][page - 1]
        body = pdf_page(page, [f"{page}.1. {words} исполняет обязанности.", f"{page}.2. {words} соблюдает правила."], start)
        start = body["char_end"] + 1
        footer = pdf_page(page, [str(page), "Подпись сотрудника"], start)
        footer["id"] = f"f{page}"
        start = footer["char_end"] + 1
        spans += [body, footer]
    spans[2]["text"] = spans[2]["original_text"] = spans[2]["text"] + "\n3\nПодпись сотрудника"   # приклеен к пункту
    spans[2]["char_end"] = spans[2]["char_start"] + len(spans[2]["text"])
    out, removed = strip_running_lines(spans)
    assert not any("Подпись сотрудника" in s["text"] for s in out)
    assert [s["id"] for s in out] == ["p1", "p2", "p3", "p4"] and set(removed) == {"Подпись сотрудника", "1", "2", "3", "4"}
    glued = out[1]
    assert glued["text"] == "2.1. Работодатель исполняет обязанности.\n2.2. Работодатель соблюдает правила."
    assert glued["char_end"] - glued["char_start"] == len(glued["text"]) and glued["bbox"][3] < spans[2]["bbox"][3]
    # Меньше трёх страниц: колонтитул не определить, ничего не трогаем.
    assert strip_running_lines(spans[:4])[0] == spans[:4]


def docx_with_footer(path: Path, footer: str) -> Path:
    from docx import Document
    document = Document()
    document.add_paragraph("1.1. Работник принимается на должность инженера.")
    document.add_paragraph("1.2. Испытательный срок – два месяца.")
    document.sections[0].footer.paragraphs[0].text = footer
    document.save(path)
    return path


@pytest.mark.parametrize("footer, banner", [
    ("Подпись сотрудника", False),
    ("Настоящий договор является коммерческой тайной Общества и не подлежит передаче третьим лицам", True),
])
def test_service_docx_footer_does_not_raise_banner(tmp_path, footer, banner):
    if not ensure_reading_font():
        pytest.skip("нет шрифта с кириллицей для копии чтения")
    path = docx_with_footer(tmp_path / "td.docx", footer)
    raw = parse_file(path, "f" * 32, "d" * 32, tmp_path / "pages")
    assert "headers_footnotes_excluded" in raw["source_limitations"]
    result = segment_parsed(raw, path, "d" * 32, "f" * 32)
    assert ("headers_footnotes_excluded" in result["source_limitations"]) is banner
    if not banner:
        assert result["source_complete"] is True
        assert any("«Подпись сотрудника»" in w for w in result["warnings"])       # текст показан, не спрятан


def test_footnote_context_is_its_own_clause(parsed):
    """Контекст сноски — начало пункта, где на неё ссылаются, а не родительского раздела."""
    notes = [s for s in segmented(parsed, OHRANA)["spans"] if s.get("note") == "сноска 5"]
    assert notes and "2.4.5." in notes[0]["context"]


# --- Задача 33: номера на скане, испорченные OCR ----------------------------------------

def ocr(texts: list[str]) -> list[tuple[str, str]]:
    """Нарезка коротких фрагментов скана: (номер, откуда номер) по порядку."""
    return clauses(segment_spans([span(i, t, method="ocr") for i, t in enumerate(texts)])[0])


@pytest.mark.parametrize("texts, expected", [
    # Запятая вместо точки после номера и между числами: номер из текста.
    (["3.4.1. Соблюдать законы.\n3.4.2, Предоставлять работу."], [("3.4.1", "text"), ("3.4.2", "text")]),
    (["12.3. Выплачивается пособие.\n12.4, Работодатель может предоставить льготы."],
     [("12.3", "text"), ("12.4", "text")]),
    (["14. ЗАКЛЮЧИТЕЛЬНЫЕ ПОЛОЖЕНИЯ\n14.1, Договор составлен в двух экземплярах."],
     [("14", "text"), ("14.1", "text")]),
    # «\», «V» вместо единицы.
    (["7. ИСПЫТАТЕЛЬНЫЙ СРОК\n7.\\. Работнику устанавливается испытание."], [("7", "text"), ("7.1", "text")]),
    (["13.2.2. Воздерживаться от поведения.\n\\3.2.3. Незамедлительно информировать."],
     [("13.2.2", "text"), ("13.2.3", "text")]),
    # Пропала точка: «43.» после 4.2.2 это 4.3, «42.1» после 4.2 это 4.2.1. Догадка: inferred.
    (["4.2.2. Надбавку к окладу.", "43. Заработная плата выплачивается дважды."], [("4.2.2", "text"), ("4.3", "inferred")]),
    (["4.2. Работодатель устанавливает:", "42.1 ежемесячный оклад;"], [("4.2", "text"), ("4.2.1", "inferred")]),
    (["4.4. Дополнительные выплаты.", "45, Заработная плата перечисляется на карту."], [("4.4", "text"), ("4.5", "inferred")]),
    (["8.1. Отпуск 28 дней.", "82. Порядок отпуска по графику."], [("8.1", "text"), ("8.2", "inferred")]),
    (["14.1. Договор вступает в силу.", "142. Изменения оформляются письменно.", "143. Недействительность пункта."],
     [("14.1", "text"), ("14.2", "inferred"), ("14.3", "inferred")]),
    (["12.2. Гарантии по закону.", "123. При расторжении выплачивается пособие.\n12.4, Работодатель может.\n125, К льготам относится ДМС."],
     [("12.2", "text"), ("12.3", "inferred"), ("12.4", "text"), ("12.5", "inferred")]),
])
def test_ocr_broken_numbers_are_read(texts, expected):
    assert ocr(texts) == expected


def test_ocr_section_number_repeated_after_heading_is_first_subclause():
    """«4.1.» прочитан как «4.»: сразу после заголовка «4. ОПЛАТА ТРУДА» это подпункт 4.1."""
    assert ocr(["4. ОПЛАТА ТРУДА", "4. Размер оплаты устанавливается положением.\n4,2. Работодатель устанавливает:"]) == [
        ("4", "text"), ("4.1", "inferred"), ("4.2", "text")]


def test_ocr_lost_section_heading_number_is_inferred_from_next_clause():
    """«11.» прочитан как «1,», «11.1.» как «V1.1.»: 11.1 по тексту, заголовок 11 выводится."""
    out = segment_spans([span(0, "10.2. Работник согласен с условиями.", method="ocr"),
                         span(1, "1, — ТРУДОВЫЕ СПОРЫ\nV1.1. Все споры решаются переговорами.", method="ocr")])[0]
    assert clauses(out) == [("10.2", "text"), ("11", "inferred"), ("11.1", "text")]
    assert out[2]["text"].startswith("V1.1.")                              # цитата не меняется


@pytest.mark.parametrize("texts", [
    # Суммы, дробь, дата, статья ТК в начале строки: продолжение пункта.
    ["4.4. Работнику выплачивается оклад в размере", "45 000 (сорок пять тысяч) рублей в месяц."],
    ["4.4. Оклад составляет", "45,5 тысячи рублей в месяц."],
    ["4.4. Договор заключён", "12.05.2024 г. и действует бессрочно."],
    ["9.1. Основания прекращения указаны в статье", "81 ТК РФ и иных законах."],
    ["9.1. Основания прекращения указаны в статье", "81. ТК РФ и иных законах."],
    # Номер не следующий по порядку: не догадываемся.
    ["3.4.1. Соблюдать законы.", "3.4.5, Предоставлять работу."],
    ["4.2.2. Надбавку к окладу.", "47. Заработная плата выплачивается."],
])
def test_ocr_fix_leaves_numbers_that_are_not_clauses(texts):
    out = ocr(texts)
    # Вторая строка продолжает первый пункт: склеена с ним или наследует его номер.
    assert out[0][1] == "text" and all(item == (out[0][0], "inherited") for item in out[1:])


@pytest.mark.parametrize("texts, expected", [
    # «Вариант II: 14.» повторяет номер законно.
    (["14. ОПЛАТА ТРУДА", "Вариант II: 14. Работнику устанавливается оклад."], [("14", "text"), ("14", "text")]),
    # Повтор пункта верхнего уровня без заголовка (снимок страницы с перекрытием): не подпункт.
    (["14. Работнику выплачивается премия.", "14. Работнику выплачивается премия."], [("14", "text"), ("14", "text")]),
])
def test_ocr_repeated_top_number_without_heading_stays(texts, expected):
    assert ocr(texts) == expected


def test_broken_numbers_are_fixed_only_on_scans():
    """Не скан (PDF с текстом, DOCX): номера как написаны, без поправок OCR."""
    texts = ["4. ОПЛАТА ТРУДА", "4. Размер оплаты устанавливается положением.", "43. Заработная плата выплачивается."]
    for method in ("pdf_text", "docx"):
        out = segment_spans([span(i, t, method=method) for i, t in enumerate(texts)])[0]
        assert clauses(out)[:2] == [("4", "text"), ("4", "text")]
        assert not any(origin == "inferred" for _, origin in clauses(out))

# --- Задача 44: скан в 300 dpi — номера и латиница в русской строке --------------------------

@pytest.mark.parametrize("texts, expected", [
    # Точка пропала во втором числе: «3.42.» после 3.4.1 — это 3.4.2 (догадка), дальше нумерация цела.
    (["3.4.1. Соблюдать законы.", "3.42. Предоставлять работу.", "3.4.3. Беречь имущество."],
     [("3.4.1", "text"), ("3.4.2", "inferred"), ("3.4.3", "text")]),
    # Строка 3.4.2 потерялась целиком: 3.4.3 рядом с 3.4.1, это номер.
    (["3.4.1. Соблюдать законы.", "3.4.3. Беречь имущество."], [("3.4.1", "text"), ("3.4.3", "text")]),
    # «6. 1.» с пробелом после точки: подпункт 6.1, в том числе в начале файла без предыдущего номера.
    (["6. ОХРАНА ТРУДА", "6. 1. Работодатель обязуется обеспечить безопасность."], [("6", "text"), ("6.1", "text")]),
    (["6. 3. Работодатель гарантирует права на охрану труда."], [("6.3", "text")]),
])
def test_ocr_numbers_at_300_dpi(texts, expected):
    assert ocr(texts) == expected


def test_far_number_does_not_break_numbering():
    """«3.47.» после 3.4.1 без поправки к следующему номеру: не номер, а 3.4.2 потом читается."""
    out = ocr(["3.4.1. Соблюдать законы.", "3.47. строка текста продолжения", "3.4.2. Предоставлять работу."])
    assert ("3.47", "text") not in out and out[-1] == ("3.4.2", "text")
    assert all(clause == "3.4.1" for clause, _ in out[:-1])


@pytest.mark.parametrize("line, flagged", [
    ("Работник He вправе разглашать сведения", True),         # «He» латиницей вместо «не»
    ("3.1. Работник имеет право Ha:", True),
    ("обязанности CTOPOH по договору", True),
    ("в соответствии с ero должностной инструкцией", True),
    ("Работник обязан соблюдать правила.", False),
    ("Адрес электронной почты: info@firma.ru, сайт www.firma.ru", False),   # почта и сайт не в счёт
    ("This agreement is made in English", False),              # строка на английском
    ("Работник обязан соблюдать рaбoчий рeжим", True),          # латинские a, o, e внутри русских слов
    ("Премия выплачивается при достижении KPI по усмотрению", False),  # сокращение латиницей
    ("ТРУДОВОЙ ДОГОВОР № DEMO-01", False),                     # код с цифрами
    ("Уведомление по e-mail или через систему HR", False),
    # ошибки скана № 858, которые пометка должна ловить
    ("получает плату 3a выполненную работу", True),            # «3a» вместо «за»
    ("оплата производится из COOCTBEHHBIX средств работодателя в полном объёме", True),            # «BI» вместо «Ы»
    ("CtpaxoBoe обеспечение работника", True),
    ("и HU одна из сторон не вправе", True),
    ("условия JOroBOpa и приложений к нему", True),
    # номера разделов и коды не помечаются
    ("IV. Оплата труда работника", False),
    ("XI. Заключительные положения", False),
    ("Код формы B2B и шифр 5А-12 указаны в приложении", False),
])
def test_latin_in_russian_line(line, flagged):
    from punkt_v2.segment import latin_in_russian
    assert latin_in_russian(line) is flagged


def test_latin_marks_only_scan_fragments():
    raw = {"spans": [span(0, "1.1. Работник He вправе разглашать сведения.", method="ocr"),
                     span(1, "1.2. Работник He вправе разглашать сведения.", method="pdf_text"),
                     span(2, "1.3. Работник обязан соблюдать правила.", method="ocr")]}
    for s in raw["spans"]:
        s["quality"] = "normal"
    result = segment_parsed(raw, Path("scan.pdf"), "d" * 32, "f" * 32)
    marks = [(s["clause"], s["quality"], s.get("ocr_latin", False)) for s in result["spans"]]
    assert marks == [("1.1", "needs_review", True), ("1.2", "normal", False), ("1.3", "normal", False)]
    assert result["segment"]["ocr_latin"] == 1


def test_scan_page_number_is_cut_from_page_edges():
    """Скан № 858: номер страницы «12» первой строкой стр. 13 попадал в ответ цитатой п. 22."""
    from punkt_v2.segment import strip_scan_page_numbers
    spans = [span(0, "12\nVI. Охрана труда", method="ocr"), span(1, "22. Работник обязан соблюдать.", method="ocr"),
             span(2, "- 13 -", method="ocr"),
             span(3, "3\n4. Дальний номер не номер страницы.", method="ocr"),
             span(4, "12\nТекст PDF с текстовым слоем.", method="pdf_text"),
             span(5, "12. Пункт с точкой остаётся.", method="ocr")]
    for s, page in zip(spans, [13, 13, 13, 13, 13, 14]):
        s["page"] = page
    spans[3]["page"] = spans[4]["page"] = 20     # стр. 20: «3» далеко от 20, PDF не трогаем
    out, count = strip_scan_page_numbers(spans)
    assert count == 2 and [s["text"] for s in out] == [
        "VI. Охрана труда", "22. Работник обязан соблюдать.", "3\n4. Дальний номер не номер страницы.",
        "12\nТекст PDF с текстовым слоем.", "12. Пункт с точкой остаётся."]
    assert out[0]["char_start"] == spans[0]["char_start"] + 3
