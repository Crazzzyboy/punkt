"""Список правок Word «было / стало» (app/word_edits.py): что в него входит, где стоит правка и куда удалённый текст не попадает."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

import pytest
from docx import Document
from fastapi.testclient import TestClient

from app.exporting import export_report
from app.parsing import parse_file
from app.word_edits import MAX_EDIT_CHARS, MAX_EDITS, list_edits
from punkt_v2.api import create_app
from punkt_v2.risks import StubRisksModel
from punkt_v2.segment import segment_parsed
from punkt_v2.settings import Settings, ensure_reading_font

from test_documents_api import upload, wait
from test_reading_gaps import FIELD, LINK, NS, body, cut, ins, moved, para, r, read, row, table, usual, with_notes

LIBREOFFICE = Path(__file__).parent / "files" / "libreoffice_edits.docx"


def moved_to(inner, name="m1"):
    return f'<w:moveToRangeStart w:id="20" w:name="{name}"/>{inner}<w:moveToRangeEnd w:id="20"/>'


def moved_from(inner, name="m1"):
    return f'<w:moveFromRangeStart w:id="21" w:name="{name}"/>{inner}<w:moveFromRangeEnd w:id="21"/>'


def here(text):
    return f'<w:moveTo w:id="22" w:author="Б">{r(text)}</w:moveTo>'


def listed(result) -> list[tuple]:
    """Правки словами: (место, было, стало) и пометка о перемещении."""
    spans = {s["id"]: s for s in result["spans"]}
    found = []
    for edit in result.get("edits", {"items": []})["items"]:
        source = spans.get(edit["source_id"])
        place = f"после {source['clause']}" if edit.get("after") and source else (source or {}).get("clause")
        place = edit["number"] if edit.get("number") else place
        found.append((place, edit["was"], edit["now"], *(["перемещено"] if edit.get("moved") else [])))
    return found


@pytest.mark.parametrize("blocks, expected", [
    # Замена: удаление и вставка рядом, в любом порядке; общая точка в конце не показана.
    ([para(r("5. Неустойка ") + cut("0,1% от долга.") + ins(r("10% от цены.")))], [("5", "0,1% от долга", "10% от цены")]),
    ([para(r("5. Неустойка ") + ins(r("10%")) + cut("0,1%") + r(" от цены."))], [("5", "0,1%", "10%")]),
    ([para(r("5. Уведомление ") + cut("в письменной форме ") + r("за 30 дней."))], [("5", "в письменной форме", "")]),
    ([para(r("5. Привлекает третьих лиц") + ins(r(" без согласия")) + r("."))], [("5", "", "без согласия")]),
    # Word режет одну правку на куски: они склеены. Две правки в разных местах остаются двумя.
    ([para(r("5. Оплата ") + cut("в те") + cut("чение") + r(" ") + cut("десяти") + ins(r("за пять")) + r(" дней, пеня ") + cut("1%") + ins(r("2%")))],
     [("5", "в течение десяти", "за пять"), ("5", "1%", "2%")]),
    # Куски слов показаны целыми словами.
    ([para(r("5. Срок 10") + ins(r("0")) + r(" дней."))], [("5", "10", "100")]),
    ([para(r("5. Сумма 1") + cut("0") + r("2") + ins(r("3")) + r(" (сто) рублей."))], [("5", "102", "123")]),
    ([para(r("5. Сторона не") + cut("обходимо") + r(" вправе."))], [("5", "необходимо", "не")]),
    ([para(r("5. Приёмка (") + cut("акт") + ins(r("накладная")) + r("), оплата."))], [("5", "акт", "накладная")]),
    # Абзац целиком: одна правка. Номер удалённого пункта из его текста, без номера место рядом.
    ([para(cut("4.1. Удалённый пункт."), "del"), para(r("5. Стоит."))], [("4.1", "Удалённый пункт.", "")]),
    ([para(cut("Удалённый абзац."), "del"), para(r("5. Стоит."))], [("после 3", "Удалённый абзац.", "")]),
    ([para(cut("4. Первый."), "del"), para(cut("5. Второй."), "del"), para(r("6. Стоит."))], [("4", "Первый.", ""), ("5", "Второй.", "")]),
    ([para(ins(r("4. Новый пункт.")), "ins"), para(r("5. Стоит."))], [("4", "", "Новый пункт.")]),
    ([para(r("4. Стоит."), "ins"), para(ins(r("5. Новый пункт.")))], [("5", "", "Новый пункт.")]),  # Enter в конце абзаца
    # Пункт переписали заново: с тем же номером это замена, с другим две правки.
    ([para(cut("4. Срок год."), "del"), para("", "del"), para(ins(r("4. Срок два года.")), "ins")], [("4", "Срок год", "Срок два года")]),
    ([para(cut("4. Срок год."), "del"), para(ins(r("5. Аванс.")), "ins")], [("4", "Срок год.", ""), ("5", "", "Аванс.")]),
    ([para(cut("4. Срок год."), "del"), para(ins(r("Без номера.")), "ins")], [("4", "Срок год.", ""), ("3", "", "Без номера.")]),
    # Удалили через границу абзацев: правка одна.
    ([para(r("4. Срок год") + cut(" и месяц."), "del"), para(cut("5. Аванс") + r(" платится сразу."))], [("4", "и месяц. 5. Аванс", "")]),
    # Перемещение: одна строка на новом месте. Правка внутри перемещённого видна отдельно.
    ([moved_from(para(moved("4. Переехал."), "moveFrom")), para(r("5. Стоит.")), moved_to(para(here("6. Переехал."), "moveTo"))],
     [("6", "", "Переехал.", "перемещено")]),
    ([moved_from(para(moved("4. Аванс 10%."), "moveFrom")), moved_to(para(here("5. Аванс ") + cut("10%") + ins(r("50%")) + here("."), "moveTo"))],
     [("5", "", "Аванс 50%.", "перемещено"), ("5", "10%", "50%")]),
    ([moved_from(para(moved("4. Пропал."), "moveFrom")), para(r("5. Стоит."))], [("4", "Пропал.", "")]),  # второй половины нет
    ([para(cut("4. Тот же текст."), "del"), para(r("5. Стоит.")), para(ins(r("4. Тот же текст.")), "ins")], [("4", "", "Тот же текст.", "перемещено")]),
    # Вставили и тут же удалили: в договоре этого не было и нет.
    ([para(ins(r("5. Аванс ") + cut("50%") + r("30%.")))], [("5", "", "Аванс 30%.")]),
    ([para(r("5. Сумма ") + FIELD.format("begin") + r("REF цена", "w:instrText") + FIELD.format("separate") + cut("100") + ins(r("200"))
           + FIELD.format("end") + r(" рублей."))], [("5", "100", "200")]),
    # Таблица: строка целиком это одна правка, ячейки не склеиваются.
    ([table(row("Окна", "5 дней", mark="del"), row("Полы", "9 дней"), row("Двери", "7 дней", mark="ins"))],
     [("после 3", "Окна | 5 дней", ""), ("3", "", "Двери | 7 дней")]),
    ([table(row("Цена", "100", "90", cell_marks={1: "cellDel", 2: "cellIns"}))], [("после 3", "100", ""), ("3", "", "90")]),
])
def test_edits_are_listed_as_a_person_sees_them(tmp_path, blocks, expected):
    result = read(tmp_path, body(*blocks))
    assert listed(result) == expected and result["edits"]["total"] == len(expected)


@pytest.mark.parametrize("build", [
    usual,
    body(para(r("5. Два") + ins(r("  ")) + r(" слова.")), para(r("6. Разделили"), "ins"), para(r("абзац."))),  # одни пробелы и Enter
    body('<w:p><w:r><w:rPr><w:b/><w:rPrChange w:id="9" w:author="Б"><w:rPr/></w:rPrChange></w:rPr><w:t>5. Жирный.</w:t></w:r></w:p>'),
    body(para(r("5. Тот же") + cut(" текст") + ins(r(" текст")))),
])
def test_spaces_and_formatting_are_not_edits(tmp_path, build):
    assert "edits" not in read(tmp_path, build)


def test_edit_in_one_of_equal_clauses_points_to_the_right_one(tmp_path):
    """Рядом с правкой одинаковый текст в трёх пунктах: место выбрано по порядку, а не первое похожее."""
    same = "Срок оплаты по этому пункту договора "
    blocks = []
    for number in (5, 6, 7):
        change = ins(r("не более ")) if number == 6 else r("не более ")
        blocks += [para(r(f"{number}. Этап работ номер {number}.")), para(r(same) + change + r("десяти дней с даты акта."))]
    assert listed(read(tmp_path, body(*blocks))) == [("6", "", "не более")]


def test_edits_in_footnotes_are_listed(tmp_path):
    result = with_notes(tmp_path, LINK.format(2) + f'<w:del w:id="1" w:author="Б">{LINK.format(3)}</w:del>',
                        {2: r("Ставка ") + cut("20%") + ins(r("22%")), 3: r("Вторая сноска.")})
    notes = {s["id"]: s["note"] for s in result["spans"] if s.get("note")}
    assert [(notes.get(e["source_id"]), e["note"], e["was"], e["now"]) for e in result["edits"]["items"]] == [
        ("сноска 1", True, "20%", "22%"), (None, True, "Вторая сноска.", "")]


def test_file_edited_in_libreoffice(tmp_path):
    """Файл с записанными правками сделал сам LibreOffice; текст ниже: его же «Принять все»."""
    if not ensure_reading_font():
        pytest.skip("нет шрифта с кириллицей для копии чтения")
    result = segment_parsed(parse_file(LIBREOFFICE, "f" * 32, "d" * 32, tmp_path / "pages"), LIBREOFFICE, "d" * 32, "f" * 32)
    accepted = ["ДОГОВОР ОКАЗАНИЯ УСЛУГ", "1.1. Исполнитель убирает офис заказчика каждую неделю.",
                "2.2. Заказчик платит в течение 100 рабочих дней после акта.", "2.1. Стоимость услуг составляет 55 000 рублей в месяц.",
                "3.1. За просрочку заказчик платит неустойку 10% от цены договора за каждый день.",
                "4.1. Сторона может отказаться от договора, уведомив другую за 30 дней.",
                "4.2. Исполнитель вправе привлекать третьих лиц без согласия заказчика.", "5.1. Договор действует до 31.12.2027.",
                "5.2. Договор продлевается на год, если стороны молчат.", "Реквизиты и подписи сторон.",
                "Уборка кухни", "6 000 рублей", "Вывоз мусора", "2 000 рублей"]
    assert re.sub(r"[\s\u200d]", "", "".join(s["text"] for s in result["spans"])) == re.sub(r"\s", "", "".join(accepted))
    assert result["source_complete"] and [(*edit, item["author"]) for edit, item in zip(listed(result), result["edits"]["items"])] == [
        ("2.2", "", "Заказчик платит в течение 100 рабочих дней после акта.", "Анна"), ("2.1", "40 000", "55 000", "Борис"),
        ("2.2", "Заказчик платит в течение 10 рабочих дней после акта.", "", "Анна"),
        ("3.1", "0,1% от суммы долга", "10% от цены договора", "Анна"), ("4.1", "в письменной форме", "", "Анна"),
        ("4.2", "", "без согласия заказчика", "Анна"), ("4.3", "Споры рассматривает суд по месту нахождения ответчика.", "", "Анна"),
        ("5.2", "", "Договор продлевается на год, если стороны молчат.", "Анна"),
        ("5.2", "5 000 рублей", "6 000 рублей", "Борис"), ("после 5.2", "Мытьё окон | 7 000 рублей", "", "Борис")]


def test_author_is_kept_only_when_there_are_several(tmp_path):
    one = f'<w:del w:id="1" w:author="Анна">{r("1%", "w:delText")}</w:del>'
    two = '<w:ins w:id="2" w:author="{}">' + r("2%") + "</w:ins>"
    alone = read(tmp_path, body(para(r("5. Пеня ") + one + two.format("Анна"))))["edits"]["items"]
    both = read(tmp_path, body(para(r("5. Пеня ") + one + two.format("Борис"))))["edits"]["items"]
    assert "author" not in alone[0] and both[0]["author"] == "Анна, Борис"


def test_broken_file_cannot_bloat_the_database(tmp_path):
    many = [para(r(f"{n}. Цена ") + cut("1") + ins(r("2")) + r(" рубль.")) for n in range(5, 5 + MAX_EDITS + 5)]
    edits = read(tmp_path, body(para(cut("слово " * 5000), "del"), *many))["edits"]
    assert edits["total"] == MAX_EDITS + 6 and len(edits["items"]) == MAX_EDITS
    assert len(edits["items"][0]["was"]) <= MAX_EDIT_CHARS + 1 and edits["items"][0]["was"].endswith("…")


def test_heavily_edited_contract_is_listed_fast(tmp_path):
    """Переписанный заново договор: пары ищутся по ключу, а не перебором (перебор занимал больше минуты)."""
    document = Document()
    body(*(para(cut(f"Старый абзац {n}."), "del") for n in range(3000)), *(para(ins(r(f"Новый абзац {n}.")), "ins") for n in range(3000)),
         para("".join(r("слово за словом ") + cut(f"{n} ") + ins(r(f"{n + 1} ")) for n in range(2000))))(document)
    document.save(tmp_path / "договор.docx")
    started = time.monotonic()
    assert list_edits(document.element.body, tmp_path / "договор.docx")["total"] == 5999 + 2000
    assert time.monotonic() - started < 10


SECRET = "Зарубин отменяет штраф в сорок тысяч"


@pytest.fixture
def edited(tmp_path):
    """Договор с удалённым пунктом: файл и сервер с моделью, которая запоминает запросы."""
    if not ensure_reading_font():
        pytest.skip("нет шрифта с кириллицей для копии чтения")
    document = Document()
    author = '<w:ins w:id="1" w:author="Аристарх">' + r("заказчик платит штраф 5% &lt;b&gt;") + "</w:ins>"
    body(para(cut(f"4. {SECRET}."), "del"), para(r("5. При просрочке ") + author))(document)
    path = tmp_path / "договор.docx"
    document.save(path)
    model = StubRisksModel()
    settings = Settings(data_dir=tmp_path / "data", retriever="legacy", fields_model=False)
    with TestClient(create_app(settings, model=model), base_url="http://127.0.0.1") as client:
        client.headers["X-CSRF-Token"] = client.get("/api/health").json()["csrf_token"]
        identifier = upload(client, path=path, profile="services", party="client")["id"]
        wait(client, identifier)
        assert client.app.state.runtime.jobs.wait_idle(30)
        yield client, client.get(f"/api/documents/{identifier}").json(), model, tmp_path / "data"


def stored(folder) -> dict[str, str]:
    return {p.name: p.read_bytes().decode("utf-8", "ignore") for p in folder.rglob("*") if p.is_file() and p.name != ".runtime.lock"}


def test_deleted_text_stays_in_the_list_only(edited):
    client, doc, model, folder = edited
    assert doc["files"][0]["edits"]["items"][0]["was"] == SECRET + "."
    assert "Аристарх" in json.dumps(doc["files"], ensure_ascii=False)  # авторов двое
    others = {key: value for key, value in doc.items() if key != "files"}
    logs = "".join(text for name, text in stored(folder).items() if name.endswith(".jsonl"))
    assert model.prompts and logs
    for word in ("Зарубин", "Аристарх"):
        for place in (json.dumps(others, ensure_ascii=False), "\n".join(model.prompts), logs):
            assert word not in place and json.dumps(word)[1:-1] not in place, word


def test_deleting_the_contract_erases_the_list(edited):
    client, doc, _, folder = edited
    forms = (SECRET, json.dumps(SECRET)[1:-1])
    assert any(form in text for text in stored(folder).values() for form in forms)
    assert client.delete(f"/api/documents/{doc['id']}").status_code < 300
    client.__exit__(None, None, None)  # журнал SQLite сливается в базу при закрытии
    assert not any(form in text for text in stored(folder).values() for form in forms)


def test_full_report_has_the_list(edited):
    _, doc, _, _ = edited
    text = export_report(doc, "html")[0].decode("utf-8")
    assert "<h2>Правки в файле «договор.docx»: 2</h2>" in text
    assert f"<p>п. 4: удалено «{SECRET}.» (Б)</p>" in text
    assert "<p>п. 5: добавлено «заказчик платит штраф 5% &lt;b&gt;» (Аристарх)</p>" in text
    doc["files"][0].pop("edits")  # договор, разобранный раньше
    assert "Правки в файле" not in export_report(doc, "html")[0].decode("utf-8")


def test_report_names_every_kind_of_edit():
    spans = [{"id": "a", "clause": "3.1", "text": "3.1. Неустойка", "page": 1}, {"id": "b", "clause": "", "text": "Реквизиты и подписи сторон", "page": 1}]
    items = [{"was": "1%", "now": "2%", "source_id": "a"}, {"was": "", "now": "Пункт", "source_id": "b", "moved": True},
             {"was": "Абзац", "now": "", "source_id": "a", "number": "", "after": True}, {"was": "Сноска", "now": "", "source_id": None, "note": True}]
    doc = {"title": "Д", "version": 1, "spans": spans, "files": [{"id": "f", "name": "д.docx", "edits": {"total": 9, "items": items}}]}
    text = export_report(doc, "html")[0].decode("utf-8")
    for line in ("п. 3.1: было «1%», стало «2%»", "«Реквизиты и подписи…»: перемещено сюда «Пункт»", "после п. 3.1: удалено «Абзац»",
                 "сноска: удалено «Сноска»", "Показаны первые 4. Остальные посмотрите в Word."):
        assert f"<p>{line}</p>" in text
