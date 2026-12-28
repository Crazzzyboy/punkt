"""Ошибки, исправленные 26.12.2026: решение по замечанию, период ставки, плательщик неустойки, номер пункта
в «Моём итоге», короткие пункты, удаление файлов."""
from __future__ import annotations

import json
import os

import pytest

from app.brief import _clean, build_brief
from app.exporting import export_brief, export_report
from punkt_v2.legal_words import legal_words_supported
from punkt_v2.number_check import numbers_supported, rate_periods_supported
from punkt_v2.model_boundary import StubModel
from punkt_v2.answer_check import answer_remarks, attach_named
from punkt_v2.qa_graph import build_qa_graph, has_content
from punkt_v2.risks import penalty_loser
from punkt_v2.runtime import DELETED_PREFIX, Runtime
from condition_text import condition_text_supported
from test_documents_api import server, upload, wait  # noqa: F401 (server: фикстура)


# --- Решение по замечанию правил, которое потом повторила модель ---

@pytest.mark.parametrize("mark, kept", [({"status": "discuss"}, True), ({"note": "Мой вопрос"}, True),
                                        ({"status": "open", "note": ""}, False), ({}, False)])
def test_decision_on_a_rules_finding_survives_the_model(mark, kept):
    rule = {"id": "rule-probation", "title": "Испытание по правилам", "found_by": "rules", "superseded_by": "model:probation", **mark}
    doc = {"id": "d", "title": "Договор", "version": 1, "profile": "employment", "party": "neutral", "spans": [], "fields": [],
           "files": [], "findings": [{"id": "model:probation", "title": "Испытательный срок", "found_by": "model", "status": "open"}, rule]}
    assert ("rule-probation" in [f["id"] for f in build_brief(doc)["findings"]]) is kept
    for text in (export_brief(doc, "txt")[0], export_report(doc, "html")[0]):
        assert ("Испытание по правилам" in text.decode("utf-8")) is kept


# --- Период ставки и платы ---

@pytest.mark.parametrize("text, contract, same", [
    ("Пеня 0,1% в день.", "Пеня 0,1% в месяц.", False),
    ("Пеня 0,1% за каждый день просрочки.", "Пеня 0,1% за каждый месяц просрочки.", False),
    ("Пеня 0,1% в день.", "Пеня 0,1% за каждый рабочий день.", False),
    ("Пеня 0,1% за каждый рабочий день.", "Пеня 0,1% за каждый день.", False),
    ("Плата 10% годовых.", "Плата 10% в месяц.", False),
    ("Штраф 500 рублей за каждый день.", "Штраф 500 рублей за каждый месяц просрочки.", False),
    ("Пеня 0,1% в день.", "Пеня 0,1% (ноль целых одна десятая процента) от цены за каждый календарный день просрочки.", True),
    ("Плата 10% годовых.", "Плата 10% в год.", True), ("Плата 5 000 рублей ежемесячно.", "Плата 5 000 рублей в месяц.", True),
    # Рядом две ставки: у каждой свой период.
    ("Пеня 0,1% в день, проценты 2% в месяц.", "Пеня 0,1% за каждый день. Проценты 2% в месяц.", True),
    ("Пеня 0,1% в месяц, проценты 2% в месяц.", "Пеня 0,1% за каждый день. Проценты 2% в месяц.", False),
    # Между процентом и периодом есть другой период: подходит любой названный.
    ("Пеня 0,1% за каждый день.", "Пеня 0,1% от платы, причитающейся в месяц, за каждый день просрочки.", True),
    # «В день подписания» это срок, а не период платы.
    ("Аванс 5 000 рублей в месяц.", "Аванс 5 000 рублей в день подписания договора.", True),
    ("Плата 50 000 рублей в месяц, вносится в день, указанный в графике.", "Плата 50 000 рублей в месяц.", True),
    # Период другой ставки стоит перед ней.
    ("Пеня 0,1% за каждый день, а за рассрочку в месяц 2%.", "Пеня 0,1% за каждый день. Рассрочка 2% в месяц.", True),
])
def test_rate_period_is_not_swapped(text, contract, same):
    assert rate_periods_supported(text, contract) is same


def test_wrong_period_is_not_shown_but_can_be_asked_for():
    contract = "Пеня составляет 0,1% за каждый день просрочки."
    assert condition_text_supported("Пеня составляет 0,1% в день.", contract)
    assert not condition_text_supported("Пеня составляет 0,1% в месяц.", contract)
    assert not numbers_supported("Пеня 0,1% в месяц.", contract)
    assert numbers_supported("Просим установить пеню 0,1% в месяц.", contract, request=True)


# --- Кто платит неустойку ---

@pytest.mark.parametrize("text, loser", [
    ("Заказчик получает пеню в размере 1% в день, которую платит Исполнитель.", None),
    ("Заказчик удерживает пеню 1% за каждый день, которую уплачивает Исполнитель.", None),
    ("Заказчик начисляет пеню 1% в день, а Исполнитель её уплачивает.", "provider"),
    ("Заказчик взыскивает пеню 1% в день, Исполнитель уплачивает её за 5 дней.", "provider"),
    ("Заказчик, получивший счёт, при просрочке уплачивает пеню 1% в день.", "client"),
    ("Исполнитель уплачивает Заказчику пеню 1% за каждый день просрочки.", "provider"),
    # Платят обе стороны, глагол один на двоих.
    ("За просрочку оплаты Заказчик, а за просрочку услуг Исполнитель уплачивает неустойку 0,1% за каждый день.", None),
])
def test_the_side_that_receives_a_penalty_does_not_pay_it(text, loser):
    assert penalty_loser([{"text": text}], "services") == loser


# --- «Мой итог»: номер пункта и начало условия ---

@pytest.mark.parametrize("value, shown", [
    ("31.12.2027 включительно", "31.12.2027 включительно"), ("01.02.2027 – 31.12.2027", "01.02.2027 – 31.12.2027"),
    ("01.02.27 г. по акту", "01.02.27 г. по акту"), ("1.5 года с даты передачи", "1.5 года с даты передачи"),
    ("0.1 % в день", "0.1 % в день"), ("3.1 Срок 30 дней", "Срок 30 дней"), ("3.1. срок 30 дней", "срок 30 дней"),
    ("5.1. «Товар» новый", "«Товар» новый"), ("1. Первое\n2) Второе", "Первое Второе")])
def test_only_clause_numbers_are_cut(value, shown):
    assert _clean(value) == shown


# --- Короткие пункты ---

@pytest.mark.parametrize("clause, text, useful", [
    ("2.1", "2.1. Аванс 50%.", True), ("2.2", "2.2. Пеня 1%.", True), ("3.1", "3.1. Цена 500 000 руб.", True),
    ("4.1", "4.1. Срок 10 рабочих дней.", True), ("4.2", "4.2. Срок 31.12.2027.", True),
    ("", "Аванс 50%.", False), ("2", "2. Цена.", False), ("5.1", "5.1. 2027 г.", False)])
def test_short_clause_with_a_number_is_searched(clause, text, useful):
    assert has_content({"clause": clause, "text": text}) is useful


# --- Удаление ---

def test_contract_with_a_busy_file_stays_in_the_list(server, monkeypatch):  # noqa: F811
    doc = wait(server, upload(server)["id"])
    folder = server.app.state.runtime.data_dir / "documents" / doc["id"]
    assert folder.is_dir()

    def busy(self, target):
        raise PermissionError(13, "файл занят")
    with monkeypatch.context() as patch:
        patch.setattr(type(folder), "replace", busy)
        refused = server.delete(f"/api/documents/{doc['id']}")
    assert refused.status_code == 423 and "открыт в другой программе" in refused.json()["detail"]
    assert folder.is_dir() and server.get(f"/api/documents/{doc['id']}").status_code == 200
    assert server.delete(f"/api/documents/{doc['id']}").json() == {"deleted": True}
    assert not list(folder.parent.iterdir()) and server.get(f"/api/documents/{doc['id']}").status_code == 404


@pytest.mark.skipif(os.name != "nt", reason="открытый файл мешает переименованию только на Windows")
def test_open_file_really_blocks_deletion_on_windows(server):  # noqa: F811
    doc = wait(server, upload(server)["id"])
    folder = server.app.state.runtime.data_dir / "documents" / doc["id"]
    with next(p for p in folder.rglob("*") if p.is_file()).open("rb"):
        assert server.delete(f"/api/documents/{doc['id']}").status_code == 423
    assert server.delete(f"/api/documents/{doc['id']}").status_code == 200 and not folder.exists()


def test_contract_still_in_the_list_gets_its_files_back_on_start(tmp_path):
    """Программу остановили между переименованием папки и удалением записи."""
    runtime = Runtime(tmp_path)
    runtime.store.put({"id": "abc", "status": "ready", "updated_at": "2026-12-27"})
    runtime.close()
    left = tmp_path / "documents" / (DELETED_PREFIX + "abc")
    left.mkdir()
    (left / "dogovor.txt").write_text("текст", encoding="utf-8")
    runtime = Runtime(tmp_path)
    try:
        assert not left.exists() and (tmp_path / "documents" / "abc" / "dogovor.txt").is_file()
    finally:
        runtime.close()


def test_leftovers_of_a_deleted_contract_are_erased_on_start(tmp_path):
    left = tmp_path / "documents" / (DELETED_PREFIX + "abc")
    left.mkdir(parents=True)
    (left / "dogovor.txt").write_text("текст", encoding="utf-8")
    runtime = Runtime(tmp_path)
    try:
        assert not left.exists()
    finally:
        runtime.close()


# --- Верные ответы, которые проверка отклоняла (разбор закрытого набора 27.12.2026), и похожие неверные ---

TABLE = "№\nНаименование\nКоличество, шт.\nЦена за штуку, руб.\nСумма, руб.\nСрок\n1\nЯблоня Антоновка\n400\n850\n340 000\nдо 25.03.2027\n2\nВишня Владимирская\n350\n780\n273 000\nдо 10.04.2027"


@pytest.mark.parametrize("answer, good", [
    ("Одна вишня стоит 780 рублей.", True), ("Вишня стоит 780 рублей за штуку, все 350 штук 273 000 рублей.", True),
    ("Одна вишня стоит 790 рублей.", False), ("Одна вишня стоит 780 долларов.", False)])
def test_price_from_a_table_with_the_currency_in_the_header(answer, good):
    assert (answer_remarks(answer, "Почём вишня?", [{"text": TABLE}]) == []) is good


MONTHLY = "3.1. Стоимость услуг за один месяц составляет 18 400 рублей, за весь срок договора 220 800 рублей. НДС не облагается."
RENT = "3.2. Арендная плата составляет 186 000 рублей в месяц. НДС не облагается."
FLAT = "3.1. За весь срок аренды размер платы не меняется и составляет 50 000 рублей в месяц."
MIXED = "3.1. Услуги стоят 100 000 рублей, НДС не облагается.\n3.2. Материалы стоят 50 000 рублей"


@pytest.mark.parametrize("answer, contract, good", [
    ("Весь договор обойдётся в 220 800 рублей. НДС не облагается.", MONTHLY, True),
    ("Весь договор обойдётся в 220 800 рублей.", MONTHLY, True),
    ("Арендная плата 220 800 рублей в месяц.", MONTHLY, False),
    ("Весь договор обойдётся в 220 800 рублей, в том числе НДС.", MONTHLY, False),
    ("Весь договор обойдётся в 220 800 рублей. Это в том числе НДС.", MONTHLY, False),
    ("Арендная плата 186 000 рублей в месяц.", RENT, True), ("Арендная плата 186 000 рублей в год.", RENT, False),
    ("Весь договор обойдётся в 220 800 рублей плюс НДС.", MONTHLY, False),
    ("Весь договор обойдётся в 220 800 рублей, НДС уже включён.", MONTHLY, False),
    ("Весь договор обойдётся в 220 800 рублей. Сверху добавится налог.", MONTHLY, False),
    ("Весь договор обойдётся в 220 800 рублей. Исполнитель не освобождён от НДС.", MONTHLY, False),
    ("Материалы стоят 50 000 рублей, НДС не облагается.", MIXED + " плюс НДС.", False),
    ("Материалы стоят 50 000 рублей, НДС не облагается.", MIXED + ".", False),
    # «За весь срок» рядом с ценой за месяц: это цена за месяц, а не итог.
    ("Плата составляет 50 000 рублей в месяц.", FLAT, True), ("За весь срок аренды вы платите 50 000 рублей в месяц.", FLAT, True),
    ("За весь срок аренды вы заплатите 50 000 рублей.", FLAT, False),
    ("За весь срок вы заплатите 50 000 рублей.", "За весь срок аренды ежемесячная плата составляет 50 000 рублей.", False),
    # «Без НДС» и «в том числе НДС» меняют сумму к оплате: пропускать нельзя.
    ("Арендная плата 186 000 рублей в месяц.", RENT.replace("НДС не облагается", "Сумма указана без НДС"), False),
    ("Цена договора 50 000 рублей.", "Цена договора 50 000 рублей без НДС.", False),
    ("Оклад 78 000 рублей в месяц.", "Оклад 78 000 рублей в месяц до удержания НДФЛ.", False),
])
def test_total_for_the_whole_term_and_vat_exemption(answer, contract, good):
    assert condition_text_supported(answer, contract) is good


ASPHALT = [{"clause": "3.1", "text": "3.1. Подрядчик завершает работы до 30.06.2027."},
           {"clause": "4.1", "text": "4.1. Заказчик передаёт площадку по акту. Если он опоздал, срок работ сдвигается на время опоздания."},
           {"clause": "4.2", "text": "4.2. Подрядчик вывозит мусор."},
           {"clause": "4.3", "text": "4.3. При отказе Заказчика Подрядчик удерживает 30% аванса."}]


@pytest.mark.parametrize("answer, added", [
    ("Работы завершатся до 30.06.2027. По пункту 4.1 срок сдвигается, если Заказчик опоздал.", ["4.1"]),
    ("Срок указан в пункте 9.9.", []), ("До 30.06.2027 (пункт 3.1).", []), ("Срок указан в пункте 5.1.", [])])
def test_a_clause_the_answer_names_is_attached_when_its_number_is_single(answer, added):
    twice = [{"clause": "5.1", "text": "5.1. Первый."}, {"clause": "5.1", "text": "5.1. Второй."}]
    assert [s["clause"] for s in attach_named(answer, ASPHALT[:1], ASPHALT + twice)] == added


class Citing(StubModel):
    """Заглушка, которая прикладывает пункт с этим номером."""

    def __init__(self, clause: str, answer: str):
        super().__init__([{"answer": answer}])
        self.clause = clause

    def answer(self, schema, system, prompt):
        sources = json.loads(prompt.split("ДАННЫЕ:\n", 1)[1])["sources"]
        self.replies[0]["source_ids"] = [s["id"] for s in sources if s["clause"] == self.clause]
        return super().answer(schema, system, prompt)


SHIFT = "Срок сдвигается, если Заказчик опоздал с передачей площадки. В пункте 3.1 сказано, что работы завершаются до 30.06.2027"
OPENING = "Работы завершаются до 30.06.2027. В пункте 9.1 срок окончания работ нужен для открытия стоянки"


@pytest.mark.parametrize("attached, answer, second, cited, announced", [
    ("3.1", OPENING + ".", "15 августа 2027 г.", ["3.1", "9.1"], True),    # другая дата в пункте, который добавил код
    ("4.1", SHIFT + ".", "15 августа 2027 г.", ["4.1", "3.1", "9.1"], True),  # дата ответа из пункта, который добавил код
    # Обе даты названы или даты одинаковые: предупреждать не о чем.
    ("3.1", OPENING + ": 15 августа 2027 года.", "15 августа 2027 г.", ["3.1", "9.1"], False),
    ("4.1", SHIFT + ".", "30 июня 2027 г.", ["4.1", "3.1"], False),
    ("3.1", OPENING + ".", "30 июня 2027 г.", ["3.1", "9.1"], False)])
def test_another_end_date_is_announced_with_clauses_named_by_number(attached, answer, second, cited, announced):
    texts = {"3.1": "3.1. Работы завершаются до 30.06.2027.", "4.1": ASPHALT[1]["text"],
             "9.1": f"9.1. Для открытия стоянки срок окончания работ {second}"}
    spans = [{"id": c, "clause": c, "text": t, "page": 1, "file_id": "f", "quality": "good", "revision": 1} for c, t in texts.items()]
    document = {"id": "d", "profile": "other", "source_revision": 1, "files": [{"id": "f", "name": "a.txt", "sha256": "x"}], "spans": spans}
    result = build_qa_graph(Citing(attached, answer)).invoke({"question": "Когда завершаются работы?", "document": document})["answer"]
    assert result["mode"] == "llm" and [c["clause"] for c in result["citations"]] == cited
    assert ("В пункте 9.1 указана другая дата: 15.08.2027." in result["answer"]) is announced


@pytest.mark.parametrize("text, support, good", [
    ("В сроки, установленные ТК РФ.", "в сроки, установленные Трудовым кодексом Российской Федерации", True),
    ("По Гражданскому кодексу.", "по основаниям ГК РФ", True),
    ("В сроки, установленные ТК РФ.", "по основаниям Гражданского кодекса", False),
    ("По Гражданскому кодексу.", "по основаниям ТК РФ", False), ("Действует Трудовой кодекс.", "по правилам ГК РФ", False),
    ("По Гражданскому кодексу.", "по Трудовому кодексу", False), ("Действует Трудовой кодекс.", "по основаниям ТК РФ", True),
    ("Это соответствует ТК РФ.", "в сроки, установленные Трудовым кодексом", False)])
def test_short_and_full_name_of_a_code(text, support, good):
    assert legal_words_supported(text, support) is good
