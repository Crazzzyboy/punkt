"""User-facing summary regressions: no disappearing qualifiers or private metadata."""
import copy
import io
import json
import zipfile
from html import unescape
from xml.etree import ElementTree

import pytest

from app.analysis import analyse_document
from app.brief import build_brief
from app.exporting import export_brief, export_report, local_time


def source(text, identifier="s1", quality="normal", clause="3.1"):
    return {"id": identifier, "document_id": "d1", "file_id": "f1", "file_name": "Договор.docx",
            "page": 1, "clause": clause, "text": text, "quality": quality,
            "method": "text", "revision": 1, "bbox": [0, 0, 1, .2]}


def document(spans=None, profile="employment"):
    spans = spans or [source("Ежемесячный оклад работника составляет 120 000 рублей до удержания НДФЛ."),
                      source("Работнику может выплачиваться премия до 60 000 рублей в месяц при достижении KPI по усмотрению работодателя. Выплата премии не гарантируется.", "s2", clause="3.2"),
                      source("Дата начала работы: 01.11.2026. Договор заключён на неопределённый срок.", "s3", clause="2.1"),
                      source("Испытательный срок составляет 6 месяцев.", "s4", clause="2.2"),
                      source("Режим работы: пятидневная рабочая неделя, 40 часов в неделю; выходные — суббота и воскресенье.", "s5", clause="2.3"),
                      source("Работник обязан соблюдать правила внутреннего распорядка и предоставлять отчёты.", "s6", clause="4.2")]
    return {"id": "d1", "title": "Мой договор", "version": 2, "party": "employee", "spans": spans,
            "notes": "", "questions": [], "suggestions": [], "messages": [],
            "updated_at": "2026-10-22T12:00:00Z", **analyse_document(spans, profile=profile)}


def fields(brief):
    return {f["key"]: f for f in brief["highlights"] + brief["other_fields"]}


def test_employment_priority_keeps_salary_bonus_and_money_qualifiers_separate():
    doc = document()
    original = copy.deepcopy(doc)
    brief = build_brief(doc)
    assert [f["key"] for f in brief["highlights"]] == ["salary", "bonus", "start_date", "probation", "work_schedule", "obligations"]
    f = fields(brief)
    assert f["salary"]["value"] == "120 000 ₽ / мес."
    assert f["salary"]["detail"] == "До удержания НДФЛ"
    assert f["bonus"]["value"] == "до 60 000 ₽ / мес."
    assert "не гарантируется" in f["bonus"]["detail"]
    assert "По усмотрению работодателя" in f["bonus"]["detail"]
    assert "KPI" in f["bonus"]["detail"]
    assert f["start_date"]["value"] == "01.11.2026"
    assert f["probation"]["value"] == "6 месяцев"
    assert f["work_schedule"]["value"] == "40 ч / неделю"
    assert "суббота и воскресенье" in f["work_schedule"]["detail"]
    assert "price" not in f
    assert "180 000" not in json.dumps(brief, ensure_ascii=False)
    assert doc == original


def test_compaction_does_not_move_bonus_upper_bound_to_salary():
    doc = document([source("Ежемесячный оклад составляет 120 000 рублей, премия до 60 000 рублей в год.")])
    f = fields(build_brief(doc))
    assert f["salary"]["value"] == "120 000 ₽ / мес."
    assert f["bonus"]["value"] == "до 60 000 ₽ / год"
    assert f["bonus"]["detail"] == "Выплата зависит от условий"


@pytest.mark.parametrize("qualifier,detail", [
    ("до удержания НДФЛ", "До удержания НДФЛ"),
    ("после удержания НДФЛ", "После удержания налога"),
])
def test_salary_gross_and_net_compaction_keeps_tax_qualification(qualifier, detail):
    doc = document([source(f"Ежемесячный оклад составляет 120 000 рублей {qualifier}.")])
    salary = fields(build_brief(doc))["salary"]
    assert salary["value"] == "120 000 ₽ / мес."
    assert salary["detail"] == detail


QUALIFIED_EMPLOYMENT_FIELDS = [
    ("work_schedule", "Режим работы: не более 40 часов в неделю."),
    ("work_schedule", "Режим работы: не менее 20 часов в неделю."),
    ("work_schedule", "Режим работы: не более40 часов в неделю."),
    ("work_schedule", "Режим работы: не 40 часов в неделю, а 20 часов в неделю."),
    ("work_schedule", "Режим работы: от 20 до 40 часов в неделю."),
    ("work_schedule", "Режим работы: 20–40 часов в неделю."),
    ("work_schedule", "Режим работы: 40 часов в неделю или 20 часов в неделю по соглашению сторон."),
    ("work_schedule", "Режим работы: 40 часов в неделю при полной занятости, иначе 20 часов в неделю."),
    ("work_schedule", "Режим работы: 40 часов в неделю; ночная работа исключена."),
    ("work_schedule", "Режим работы: 40 часов в неделю. "
     "Порядок распределения рабочего времени определяется соглашением сторон с учётом потребностей работника "
     "и согласованного графика подразделения; при совмещении с обучением — не более 20 часов в неделю."),
    ("probation", "Испытательный срок составляет не более 3 месяцев."),
    ("probation", "Испытательный срок составляет не менее 3 месяцев."),
    ("probation", "Испытательный срок составляет не более3месяцев."),
    ("probation", "Испытательный срок не составляет 3 месяца."),
    ("probation", "Испытательный срок составляет от 1 до 3 месяцев."),
    ("probation", "Испытательный срок составляет 1–3 месяца."),
    ("probation", "Испытательный срок составляет 3 месяца или 1 месяц по соглашению сторон."),
    ("probation", "Испытательный срок составляет 3 месяца при назначении руководителем, иначе не устанавливается."),
    ("probation", "Испытательный срок составляет 3 месяца. "
     "Указанное условие применяется с учётом письменного соглашения сторон, особенностей трудовой функции "
     "и согласованного порядка назначения на должность; при переводе испытание не устанавливается."),
]

QUALIFIED_COMPACTOR_FIELDS = [
    ("salary", "Оклад не составляет 120 000 рублей."),
    ("salary", "Оклад составляет 120 000 (при полной занятости) рублей."),
    ("salary", "Ежемесячный оклад составляет 120 000 рублей при полной занятости; при неполной занятости оплата пропорциональна времени."),
    ("salary", "Оклад составляет 120 000 рублей в месяц только после прохождения испытания."),
    ("bonus", "Премия не составляет 60 000 рублей в месяц."),
    ("bonus", "Премия составляет 60 000 рублей в месяц при подписании акта, иначе не выплачивается."),
    ("price", "Цена договора не составляет 180 000 рублей."),
    ("price", "Цена договора составляет 180 000 (при полной поставке) рублей."),
    ("price", "Цена договора составляет 180 000 рублей при полной поставке; при частичной поставке цена рассчитывается отдельно."),
    ("start_date", "Дата начала работы: 01.11.2026 при условии получения разрешения."),
    ("start_date", "Дата начала работы: 01.11.2026 или 02.11.2026 по соглашению сторон."),
    ("term", "Договор действует до 01.11.2026 при условии получения разрешения."),
    ("payments", "Заработная плата выплачивается 5-го и 20-го числа каждого месяца при условии подписания акта."),
    ("payments", "Заработная плата выплачивается не 5-го и 20-го числа каждого месяца, а в согласованные даты."),
    ("salary", "Ежемесячный оклад составляет 120 000 рублей. "
     "Указанная сумма применяется с учётом согласованного штатного расписания и установленной работнику нормы "
     "рабочего времени на соответствующий период; при неполной занятости оплата пропорциональна времени."),
]


@pytest.mark.parametrize("key,text", QUALIFIED_COMPACTOR_FIELDS)
def test_all_compactors_keep_qualifiers_through_real_analysis(key, text):
    doc = document([source(text)], profile="services" if key == "price" else "employment")
    original = copy.deepcopy(doc)
    extracted = next(field for field in doc["fields"] if field["key"] == key)
    assert extracted["status"] == "found"
    field = fields(build_brief(doc))[key]
    assert field["value"] == text
    assert field["excerpt"] == extracted["value"]
    assert field["source_ids"] == ["s1"]
    assert field["status"] == extracted["status"]
    assert doc == original


@pytest.mark.parametrize("key,text", QUALIFIED_COMPACTOR_FIELDS)
def test_all_compactors_keep_qualifiers_with_confirmed_projection_metadata(key, text):
    doc = document([source(text)], profile="services" if key == "price" else "employment")
    normalised = {"amount": 180000 if key == "price" else 60000 if key == "bonus" else 120000,
                  "currency": "RUB", "conditional": key == "bonus"}
    doc["fields"] = [{"key": key, "value": text, "status": "found", "source_ids": ["s1"],
                      "normalised": normalised}]
    original = copy.deepcopy(doc)
    field = fields(build_brief(doc))[key]
    assert field["value"] == field["excerpt"] == text
    assert field["status"] == "found"
    assert field["source_ids"] == ["s1"]
    assert doc == original


@pytest.mark.parametrize("key,text,expected,detail", [
    ("bonus", "Премия составляет 60 000 рублей в месяц. Выплата премии гарантируется.",
     "60 000 ₽ / мес.", "Выплата гарантируется"),
    ("bonus", "Премия составляет до 60 000 рублей в месяц. Выплата премии не гарантируется.",
     "до 60 000 ₽ / мес.", "Выплата не гарантируется"),
    ("salary", "Оклад составляет не более 120 000 рублей в месяц.", "не более 120 000 ₽ / мес.", ""),
    ("salary", "Оклад составляет не менее 120 000 рублей в месяц.", "не менее 120 000 ₽ / мес.", ""),
    ("salary", "Почасовой оклад составляет 120 000 рублей.", "120 000 ₽ / час", ""),
    ("start_date", "Дата начала работы: не ранее 01.11.2026.", "не ранее 01.11.2026", ""),
    ("term", "Договор действует до 01.11.2026.", "до 01.11.2026", ""),
    ("term", "Срок действия договора: с 01.11.2026 по 01.11.2027.",
     "Срок действия договора: с 01.11.2026 по 01.11.2027.", ""),
    ("payments", "Заработная плата выплачивается 5-го и 20-го числа каждого месяца.",
     "5-го и 20-го числа", "Каждого месяца"),
])
def test_plain_compactors_keep_supported_material_qualifiers(key, text, expected, detail):
    doc = document([source(text)])
    field = fields(build_brief(doc))[key]
    assert field["value"] == expected
    assert field["detail"] == detail


def test_bonus_conditional_wording_does_not_depend_on_normalised_flag():
    text = "Работнику может выплачиваться премия 60 000 рублей в месяц."
    doc = document([source(text)])
    next(field for field in doc["fields"] if field["key"] == "bonus")["normalised"]["conditional"] = False
    bonus = fields(build_brief(doc))["bonus"]
    assert bonus["value"] == "60 000 ₽ / мес."
    assert bonus["detail"] == "Выплата зависит от условий"


def test_unclear_money_with_parenthetical_conditions_keeps_complete_excerpts():
    texts = ["Оклад составляет 120 000 (при полной занятости) рублей в месяц.",
             "Оклад составляет 150 000 (при переводе) рублей в месяц."]
    doc = document([source(texts[0]), source(texts[1], "s2")])
    salary = fields(build_brief(doc))["salary"]
    assert salary["status"] == "unclear"
    assert salary["value"] == "\n".join(texts)
    assert salary["source_ids"] == ["s1", "s2"]


@pytest.mark.parametrize("fmt", ["txt", "html", "docx", "json"])
@pytest.mark.parametrize("key,text", QUALIFIED_COMPACTOR_FIELDS)
def test_all_compactors_keep_qualifiers_in_exports(key, text, fmt):
    doc = document([source(text)], profile="services" if key == "price" else "employment")
    # Exercise the public projection directly even if extraction metadata changes.
    field = next(field for field in doc["fields"] if field["key"] == key)
    doc["fields"] = [field]
    data, _ = export_brief(doc, fmt)
    if fmt == "docx":
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            rendered = "".join(ElementTree.fromstring(archive.read("word/document.xml")).itertext())
    elif fmt == "json":
        rendered = fields(json.loads(data))[key]["value"]
    else:
        rendered = unescape(data.decode())
    assert text in rendered


def employment_field_document(key, text):
    doc = document([source(text)])
    doc["fields"] = [{"key": key, "value": text, "status": "found", "source_ids": ["s1"],
                      "normalised": {"months": 3} if key == "probation" else {}}]
    return doc


@pytest.mark.parametrize("key,text", QUALIFIED_EMPLOYMENT_FIELDS)
def test_bounded_duration_and_schedule_remain_source_faithful(key, text):
    doc = employment_field_document(key, text)
    original = copy.deepcopy(doc)
    field = fields(build_brief(doc))[key]
    assert field["value"] == text
    assert field["excerpt"] == text
    assert field["source_ids"] == ["s1"]
    assert field["status"] == "found"
    assert doc == original


@pytest.mark.parametrize("fmt", ["txt", "html", "docx", "json"])
@pytest.mark.parametrize("key,text", QUALIFIED_EMPLOYMENT_FIELDS)
def test_personal_exports_preserve_qualified_duration_and_schedule(key, text, fmt):
    doc = employment_field_document(key, text)
    original = copy.deepcopy(doc)
    data, _ = export_brief(doc, fmt)
    if fmt == "docx":
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            rendered = "".join(ElementTree.fromstring(archive.read("word/document.xml")).itertext())
    elif fmt == "json":
        rendered = fields(json.loads(data))[key]["value"]
    else:
        rendered = unescape(data.decode())
    assert text in rendered
    assert doc == original


@pytest.mark.parametrize("key,text,expected", [
    ("work_schedule", "40 часов в неделю", "40 ч / неделю"),
    ("work_schedule", "Режим работы: 20 часов в неделю.", "20 ч / неделю"),
    ("probation", "3 месяца", "3 месяца"),
    ("probation", "Испытательный срок составляет 6 месяцев.", "6 месяцев"),
])
def test_unqualified_duration_and_schedule_can_still_be_compact(key, text, expected):
    assert fields(build_brief(employment_field_document(key, text)))[key]["value"] == expected


@pytest.mark.parametrize("key", ["work_schedule", "probation"])
@pytest.mark.parametrize("status", ["found", "unclear", "conflict", "needs_attachment"])
def test_multiple_regimes_keep_all_sources_and_prior_status(key, status):
    texts = (["Режим работы: 40 часов в неделю.", "Режим работы: 20 часов в неделю при обучении."]
             if key == "work_schedule" else
             ["Испытательный срок составляет 3 месяца.", "Испытательный срок не устанавливается при переводе."])
    text = "\n".join(texts)
    doc = employment_field_document(key, text)
    doc["spans"] = [source(texts[0]), source(texts[1], "s2")]
    doc["fields"][0].update(status=status, source_ids=["s1", "s2"])
    original = copy.deepcopy(doc)
    field = fields(build_brief(doc))[key]
    assert field["value"] == field["excerpt"] == text
    assert field["source_ids"] == ["s1", "s2"]
    assert field["status"] == status
    assert doc == original


@pytest.mark.parametrize("key,text", [
    ("work_schedule", "Режим работы: не более 40 часов в неделю."),
    ("probation", "Испытательный срок составляет не более 3 месяцев."),
])
def test_qualified_employment_fields_do_not_upgrade_ocr_confidence(key, text):
    doc = employment_field_document(key, text)
    doc["spans"][0]["quality"] = "needs_review"
    original = copy.deepcopy(doc)
    field = fields(build_brief(doc))[key]
    assert field["status"] == "unclear"
    assert field["value"] == "Проверьте распознавание"
    assert field["excerpt"] == text
    assert field["source_ids"] == ["s1"]
    assert doc == original


def test_conflicting_amounts_remain_both_visible_without_picking_one():
    doc = document([source("Оклад составляет 120 000 рублей в месяц.", "s1"),
                    source("Оклад составляет 150 000 рублей в месяц.", "s2")])
    salary = fields(build_brief(doc))["salary"]
    assert salary["status"] == "unclear"
    assert salary["value"] == "120 000 ₽ / 150 000 ₽"
    assert salary["detail"] == "Разные суммы в источниках"
    assert salary["source_ids"] == ["s1", "s2"]


def test_equal_amounts_with_different_periods_are_not_merged():
    doc = document([source("Оклад составляет 120 000 рублей в месяц.", "s1"),
                    source("Оклад составляет 120 000 рублей в год.", "s2")])
    salary = fields(build_brief(doc))["salary"]
    assert salary["status"] == "unclear"
    assert salary["value"].count("120 000") == 2
    assert "в месяц" in salary["value"] and "в год" in salary["value"]
    assert "normalised" not in next(field for field in doc["fields"] if field["key"] == "salary")


def test_unreadable_money_and_missing_conditions_stay_explicit():
    doc = document([source("Оклад составляет 120 000 рублей в месяц.", quality="needs_review")])
    f = fields(build_brief(doc))
    assert f["salary"]["status"] == "unclear"
    assert f["salary"]["value"] == "Проверьте распознавание"
    assert "120 000" in f["salary"]["detail"]
    assert f["bonus"]["value"] == "Не найдено в тексте"
    assert f["bonus"]["source_ids"] == []


def test_orphaned_sources_do_not_create_confirmed_numeric_headline():
    doc = document()
    doc["spans"] = []
    salary = fields(build_brief(doc))["salary"]
    assert salary["status"] == "unclear"
    assert salary["detail"] == "Источник не подтверждён"
    assert salary["source_ids"] == []
    assert salary["value"] != "120 000 ₽ / мес."


def test_multiple_start_dates_and_date_bounds_are_not_discarded():
    doc = document([source("Дата начала работы: не позднее 01.11.2026.")])
    assert fields(build_brief(doc))["start_date"]["value"] == "не позднее 01.11.2026"
    doc = document([source("Дата начала работы: 01.11.2026.", "s1"),
                    source("Дата начала работы: 02.11.2026.", "s2")])
    value = fields(build_brief(doc))["start_date"]["value"]
    assert "01.11.2026" in value and "02.11.2026" in value


@pytest.mark.parametrize("text", ["Ориентировочная дата начала работы: 01.11.2026.",
                                  "Дата начала работы: не 01.11.2026, а 02.11.2026."])
def test_uncertain_or_negated_date_is_not_a_definite_headline(text):
    value = fields(build_brief(document([source(text)])))["start_date"]["value"]
    assert value != "01.11.2026"
    assert value == text


def test_business_summary_prioritises_price_and_preserves_vat_status():
    doc = document([source("Цена договора составляет 180 000 рублей. НДС не облагается.")], profile="services")
    brief = build_brief(doc)
    assert brief["highlights"][0]["key"] == "price"
    assert brief["highlights"][0]["value"] == "180 000 ₽"
    assert brief["highlights"][0]["detail"] == "Без НДС"


def test_personal_summary_counts_add_up():
    """Числа в начале «Моего итога» названы как кнопки и в сумме дают все замечания."""
    doc = document()
    doc["findings"] = [{"id": f"f{i}", "title": f"Замечание {i}", "status": status, "source_ids": ["s1"]}
                       for i, status in enumerate(("open", "open", "discuss", "accepted", "resolved"))]
    text = export_brief(doc, "txt")[0].decode("utf-8")
    assert "Замечаний: 5. Спрошу контрагента: 1. Меня устраивает: 2. Ещё не решил: 2." in text


def test_personal_review_counts_decisions_and_excludes_unrelated_history():
    doc = document()
    doc["notes"] = "Личная заметка"
    doc["questions"] = ["Когда предоставят положение о премировании?"]
    doc["findings"] = [{"id": f"f{i}", "title": f"Замечание {i}", "status": status,
                        "note": "Мой выбор" if status == "accepted" else "", "source_ids": ["s1"]}
                       for i, status in enumerate(("open", "discuss", "accepted", "resolved"))]
    doc["_path"] = "/private/runtime/secret.db"
    doc["messages"] = [{"question": "CHAT_SECRET", "answer": "CHAT_SECRET"}]
    doc["review_history"] = [{"note": "PREVIOUS_VERSION_SECRET"}]
    doc["files"] = [{"_path": "FILE_PATH_SECRET"}]
    brief = build_brief(doc)
    assert brief["counts"] == {"open": 1, "discuss": 1, "accepted": 1, "resolved": 1,
                                "total": 4, "reviewed": 3, "outstanding": 2}
    assert [f["status_label"] for f in brief["decisions"]] == ["Спрошу контрагента", "Меня устраивает", "Меня устраивает"]
    assert brief["notes"] == "Личная заметка"
    assert "Мой выбор" in json.dumps(brief, ensure_ascii=False)
    encoded = json.dumps(brief, ensure_ascii=False)
    assert all(secret not in encoded for secret in ("CHAT_SECRET", "PREVIOUS_VERSION_SECRET", "FILE_PATH_SECRET", "/private/runtime"))


def test_personal_exports_are_escaped_cited_and_labelled_and_full_report_still_works():
    doc = document()
    doc["notes"] = '<script>alert("x")</script>'
    doc["findings"][0]["status"] = "discuss"
    data, mime = export_brief(doc, "txt")
    text = data.decode()
    assert mime == "text/plain; charset=utf-8"
    assert "Для себя. Включает личные заметки" in text
    assert "Моё решение: Спрошу контрагента" in text
    assert "Договор.docx, п. 3.1, стр. 1" in text
    assert "Семантическая проверка" not in text
    data, mime = export_brief(doc, "html")
    assert mime.startswith("text/html")
    assert doc["notes"] not in data.decode()
    assert "&lt;script&gt;" in data.decode()
    data, mime = export_brief(doc, "json")
    assert json.loads(data)["notes"] == doc["notes"]
    assert mime == "application/json"
    data, mime = export_brief(doc, "docx")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        xml = archive.read("word/document.xml").decode()
    assert "личная сводка" in xml and "120 000" in xml and "Спрошу контрагента" in xml
    full, mime = export_report(doc, "html")
    assert "режиме исправлений Word" in full.decode()


def test_unknown_brief_format_is_rejected():
    with pytest.raises(ValueError, match="формат"):
        export_brief(document(), "pdf")


@pytest.mark.parametrize("basic_status", [None, "resolved"])
@pytest.mark.parametrize("fmt", ["txt", "html", "docx", "json"])
def test_personal_scope_keeps_basic_decisions_separate_from_sol_and_tk(basic_status, fmt):
    doc = document()
    doc["findings"] = [] if basic_status is None else [{"id": "basic", "title": "BASIC_MARKER", "status": basic_status}]
    doc["_sol_report"] = {"findings": [{"title": "SOL_PRIVATE_MARKER", "status": "open"}]}
    doc["_sol_messages"] = [{"answer": "SOL_CHAT_MARKER"}]
    doc["_clause_audit_variants"] = {"qwen_quality": {"items": [{"text": "TK_VARIANT_MARKER", "status": "possible_conflict"}]}}
    doc["messages"] = [{"answer": "QWEN_CHAT_MARKER"}]
    doc["review_history"] = [{"note": "HISTORY_MARKER"}]
    doc["notes"] = "PERSONAL_NOTE_MARKER"
    doc["questions"] = ["PERSONAL_QUESTION_MARKER"]
    original = copy.deepcopy(doc)
    brief = build_brief(doc)
    assert brief["scope"] == {"findings": "basic", "available_reports": {"sol": True, "tk": True}}
    assert brief["counts"]["total"] == (0 if basic_status is None else 1)
    assert brief["counts"]["outstanding"] == 0
    data, _ = export_brief(doc, fmt)
    if fmt == "docx":
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            text = archive.read("word/document.xml").decode()
    else:
        text = data.decode()
    for excluded in ("SOL_PRIVATE_MARKER", "SOL_CHAT_MARKER", "TK_VARIANT_MARKER", "QWEN_CHAT_MARKER", "HISTORY_MARKER"):
        assert excluded not in text
    assert "PERSONAL_NOTE_MARKER" in text and "PERSONAL_QUESTION_MARKER" in text
    if fmt != "json":
        assert "Замечаний:" in text
        assert "Сохранён отдельный отчёт по ТК РФ" in text and "Sol" not in text
        assert "Его выводы и решения не входят в личный итог" in text
        assert "Для себя. Включает личные заметки" in text
        assert "история изменений сюда не входят" in text
        assert local_time("2026-10-22T12:00:00Z") in text and "2026-10-22T12" not in text
        if basic_status is None:
            assert "Для выбранной стороны замечаний нет" in text
        else:
            assert "Решения отмечены по всем замечаниям" in text
    assert doc == original


def test_brief_report_availability_does_not_invent_reports_or_expose_content():
    doc = document()
    assert build_brief(doc)["scope"]["available_reports"] == {"sol": False, "tk": False}
    assert "Отдельные отчёты" not in export_brief(doc, "txt")[0].decode("utf-8")
    doc.update(sol_report={"executive_summary": "PUBLIC_SOL_SECRET"}, clause_audit={"items": []})
    brief = build_brief(doc)
    assert brief["scope"]["available_reports"] == {"sol": True, "tk": True}
    assert "PUBLIC_SOL_SECRET" not in json.dumps(brief)


@pytest.mark.parametrize("status", ["found", "unclear"])
def test_human_ocr_review_clears_only_content_uncertainty(status):
    import hashlib
    span = source("Оклад составляет 120 000 рублей в месяц.", quality="needs_review")
    doc = document([span])
    salary = next(field for field in doc["fields"] if field["key"] == "salary")
    salary["status"] = status
    assert fields(build_brief(doc))["salary"]["value"] == "Проверьте распознавание"
    span["_ocr_review"] = {"revision": 1, "text_sha256": hashlib.sha256(span["text"].encode()).hexdigest()}
    reviewed = fields(build_brief(doc))["salary"]
    assert reviewed["status"] == status
    assert reviewed["value"] != "Проверьте распознавание"
    span["text"] += " Изменение после подтверждения."
    assert fields(build_brief(doc))["salary"]["value"] == "Проверьте распознавание"
