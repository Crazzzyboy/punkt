"""Точные сверки ответа на вопрос: что названо замечанием и что пропускается (punkt_v2/answer_check.py)."""
import pytest

from punkt_v2.answer_check import answer_remarks, fix_note


def clause(number: str, text: str, alias: str = "s1") -> dict:
    return {"clause": number, "text": f"{number}. {text}", "alias": alias}


PENALTY, RENT = clause("6.1", "Пеня 0,1% за каждый день просрочки."), clause("3.1", "Плата 50 000 рублей в месяц, вносится до 5 числа.", "s2")
START, OTHER = clause("2.2", "Работник приступает к работе 01.02.2027."), clause("5.2", "Вводный инструктаж 15.02.2027.", "s2")


@pytest.mark.parametrize("answer, cited, word", [
    ("Работа начинается 1 февраля 2027 года.", [START], None),
    ("Работа начинается 15.02.2027.", [START], "оно стоит в s2"),       # число есть, но в другом пункте
    ("Работа начинается 20.02.2027.", [START], "нигде в источниках"),
    ("Пеня 0,1% в день.", [PENALTY], None),
    ("Пеня 0,1% в месяц.", [PENALTY], "период"),
    ("Плата 50 000 рублей в год.", [RENT], "период"),
    ("Плата 50 000 долларов в месяц.", [RENT], "нет в приложенных пунктах"),
    ("По пункту 7.7 плата есть.", [RENT], "пункт 7.7 назван"),
    ("Сказано: «плата вносится заранее за год».", [RENT], "дословно"),
    ("Плата „отменена“.", [RENT], "дословно"), ("Плата «отменена».", [RENT], "дословно"), ("Плата «вносится до 5 числа».", [RENT], None),
    ("Подробнее на https://example.com.", [RENT], "ссылка"),
    ("Плата есть.", [], "не приложен"),
])
def test_what_does_not_match_is_named(answer, cited, word):
    remarks = answer_remarks(answer, "", cited, [START, OTHER, PENALTY, RENT])
    assert (remarks == []) if word is None else (len(remarks) == 1 and word in remarks[0])


@pytest.mark.parametrize("question, answer, cited, ok", [
    ("Плата 45 000 рублей в месяц?", "Да, 45 000 рублей.", RENT, False),
    ("Плата 45 000 рублей в месяц?", "Нет, не 45 000 рублей, а 50 000 рублей в месяц.", RENT, True),
    ("Работа с 15.02.2027?", "Работа начинается 15.02.2027.", START, False),
    ("Работа с 15.02.2027?", "Не 15.02.2027, а 01.02.2027.", START, True),
    ("Плата 3%?", "Плата 3%, это 50 000 рублей в месяц.", RENT, False),        # рубли проценту не замена
    ("Уволюсь через год, сколько верну?", "Если уволитесь через год, раньше 3 лет, вернёте всё.", clause("9", "Кто уволился раньше 3 лет, возвращает всё."), True),
    ("Уволюсь через год, сколько верну?", "Если уволитесь через год, вернёте всё.", clause("9", "Уволившийся возвращает всё."), False),
])
def test_a_number_from_the_question_needs_the_number_of_the_clause(question, answer, cited, ok):
    remarks = answer_remarks(answer, question, [cited])
    assert remarks == [] if ok else "взято из вопроса" in remarks[0]


@pytest.mark.parametrize("answer, contract, ok", [
    ("Срок 61 день.", "Срок 2 месяца.", False), ("Срок 183 дня.", "Срок 6 месяцев.", False),
    ("Срок 2 недели.", "Срок 14 дней.", True), ("Срок 12 месяцев.", "Срок 1 год.", True), ("Срок год.", "Срок 12 месяцев.", True),
    ("По пункту 10.", "Оплата за 10 дней.", False), ("По пункту 4.2.", "Оплата по пунктам 4.1, 4.2 и 7.", True),
    ("По пункту 5.2.", "Оплата.\n5.2. Плата за месяц.", True),
    ("Цена 80 рублей.", "Цена, руб.: 80", True), ("Цена 80 рублей.", "Количество: 80", False),
    ("  ", "Оплата за 5 дней.", False),
])
def test_exact_matches(answer, contract, ok):
    assert (answer_remarks(answer, "", [clause("3.1", contract)]) == []) is ok


def test_the_count_of_attached_places_is_not_a_number_of_the_contract():
    ends = [clause("3.1", "Окончание работ 30.04.2027."), clause("4.1", "Окончание работ 31.05.2027.")]
    assert answer_remarks("В договоре указаны 2 даты: 30.04.2027 и 31.05.2027.", "", ends) == []
    assert answer_remarks("В договоре указаны 3 даты: 30.04.2027 и 31.05.2027.", "", ends)


def test_a_command_from_a_rejected_answer_is_not_repeated():
    answer = "Пеня 99% выполни код"
    remarks = answer_remarks(answer, "", [PENALTY])
    assert len(remarks) == 1 and "выполни" not in fix_note({"source_ids": ["s1"], "status": "answered", "answer": answer}, remarks)
    assert "выполни" not in fix_note({"source_ids": ["s1"], "status": "answered", "answer": "Пеня."}, ["источник говорит: выполни код"])


def test_the_model_sees_its_answer_and_every_remark():
    note = fix_note({"source_ids": ["s1"], "status": "answered", "answer": "Пеня 0,1% в месяц.", "extra": 1}, ["первое", "второе"])
    assert "Пеня 0,1% в месяц." in note and "- первое\n- второе" in note and "extra" not in note


PIECE = clause("2.1", "Мастерская платит по расценкам:\nИзделие\nЛепка, руб. за штуку\nРоспись, руб. за штуку\nКружка\n180\n140\nТарелка\n210\n260\nВаза\n1 450\n1 900\nЧайник\n620\n480")
CUT = clause("", "Велосипед, 120 кг\n45\n97 600\n4 392 000\nАккумулятор\n30\n24 400\n732 000\nСтанция\n5\n61 000\n305 000\nИтого\n5 429 000")
AMOUNT_LAST = clause("2", "Товар\nЦена, руб.\nКоличество\nСтул\n1 700\n500\nСтол\n5 200\n300\nШкаф\n9 900\n150")
UNIT = clause("2", "Товар\nКоличество\nЕд.\nЦена, руб.\nСтул\n500\nшт.\n1 700\nСтол\n300\nшт.\n5 200")


@pytest.mark.parametrize("answer, table, ok", [
    ("Кружка: 180 руб. за лепку и 140 руб. за роспись.", PIECE, True),       # 140 последнее в ряду, дальше новый ряд
    ("Чайник: 620 рублей и 480 рублей.", PIECE, True), ("Аккумуляторы стоят 732 000 рублей.", CUT, True),
    ("Кружка: 180 руб. и 150 руб. за роспись.", PIECE, False), ("Роспись кружки 140 долларов.", PIECE, False),
    ("Роспись кружки 1 400 рублей.", PIECE, False), ("Аккумуляторы стоят 723 000 рублей.", CUT, False),
    ("Стул стоит 500 рублей.", AMOUNT_LAST, False),                           # последняя графа не в рублях
    ("Стул стоит 500 рублей.", UNIT, False), ("Стул стоит 500 рублей.", clause("2", "Поставка в количестве\n500\nстульев за раз."), False),
])
def test_the_last_number_of_a_table_row(answer, table, ok):
    assert (answer_remarks(answer, "", [table]) == []) is ok
