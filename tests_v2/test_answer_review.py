"""Вторая проверка ответа той же моделью (punkt_v2/answer_review.py): что решает код и куда идёт граф. Без сети."""
import json

import pytest

from punkt_v2.answer_review import phrases, review_remarks
from punkt_v2.model_boundary import ModelBoundaryError, StubModel
from punkt_v2.qa_graph import LIMIT_DOUBT, LIMIT_NOT_FOUND, build_qa_graph
from punkt_v2.settings import Settings

SPANS = [{"id": f"doc:{i}", "file_id": "f", "file_name": "d.txt", "page": 1, "text": text, "original_text": text, "clause": text.split(". ")[0],
          "quality": "text", "revision": 1} for i, text in enumerate((
              "2.1. Оклад составляет 70 000 рублей в месяц.",
              "2.2. Работник приступает к работе 01.02.2027.",
              "5.2. Работник приступает к исполнению обязанностей 15.02.2027."))]
DOCUMENT = {"id": "d", "profile": "auto", "party": "neutral", "source_revision": 1, "files": [{"id": "f", "name": "d.txt", "sha256": "0" * 64}], "spans": SPANS}
CLEAN = {"places": [], "dispute": [], "checks": [], "answers_question": "yes", "remark": ""}


class Replies(StubModel):
    """Отдаёт ответы по очереди, не подставляя поля схемы ответа."""

    def answer(self, schema, system, prompt):
        self.calls.append(prompt)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return schema.model_validate({**reply, "needs_calculation": False} if "needs_calculation" in schema.model_fields else reply)


def ask(review: bool, *replies, question: str = "С какого числа выходить на работу?"):
    model = Replies(replies)
    return build_qa_graph(model, review=review).invoke({"question": question, "document": DOCUMENT})["answer"], model


def alias(clause: str, question: str = "С какого числа выходить на работу?") -> str:
    """Короткий ID пункта в этом вопросе."""
    _, model = ask(False, {"source_ids": [], "status": "not_found", "answer": "Нет."}, question=question)
    sources = json.loads(model.calls[0][model.calls[0].index("ДАННЫЕ:\n") + 8:])["sources"]
    return next(s["id"] for s in sources if s["clause"] == clause)


def test_code_draws_the_conclusion_from_the_review():
    assert phrases("Срок в п. 4.2 указан. Это так.") == ["Срок в п. 4.2 указан.", "Это так."]
    check = {"phrase": "1", "source_ids": ["s1"], "source_says": "другое", "difference": "", "verdict": "contradicts"}
    assert review_remarks({**CLEAN, "checks": [check]}, "answered", "Текст.", ["s1"])
    assert not review_remarks({**CLEAN, "checks": [{**check, "verdict": "advice"}]}, "answered", "Текст.", ["s1"])
    sides = {**CLEAN, "dispute": [{"source_id": "s1", "says": "1"}, {"source_id": "s2", "says": "2"}]}
    assert review_remarks(sides, "answered", "Текст.", ["s1"]) and not review_remarks(sides, "answered", "Текст.", ["s1", "s2"])


def test_one_sided_answer_is_returned_with_the_other_side():
    one, two = alias("2.2"), alias("5.2")
    answer, model = ask(True, {"source_ids": [one], "status": "answered", "answer": "Работа начинается 01.02.2027."},
                        {**CLEAN, "dispute": [{"source_id": one, "says": "01.02"}, {"source_id": two, "says": "15.02"}]},
                        {"source_ids": [one, two], "status": "partial", "answer": "В договоре две даты: 01.02.2027 и 15.02.2027."})
    assert answer["mode"] == "llm" and "15.02.2027" in answer["answer"] and len(answer["citations"]) == 2
    assert "Проверка нашла" in model.calls[2] and not model.replies


def test_a_worse_second_answer_does_not_replace_the_first():
    one, two = alias("2.2"), alias("5.2")
    answer, _ = ask(True, {"source_ids": [one], "status": "answered", "answer": "Работа начинается 01.02.2027."},
                    {**CLEAN, "dispute": [{"source_id": one, "says": "01.02"}, {"source_id": two, "says": "15.02"}]},
                    {"source_ids": [], "status": "not_found", "answer": "Ответа нет."})
    assert "01.02.2027" in answer["answer"] and LIMIT_DOUBT in answer["limitations"] and LIMIT_NOT_FOUND not in answer["limitations"]


def test_no_remarks_no_third_call_and_a_failed_review_does_not_hide_the_answer():
    good = {"source_ids": [alias("2.1")], "status": "answered", "answer": "Оклад 70 000 рублей в месяц."}
    for second in (CLEAN, ModelBoundaryError("model_connection_error")):
        answer, model = ask(True, good, second)
        assert answer["answer"] == good["answer"] and len(model.calls) == 2 and LIMIT_DOUBT not in answer["limitations"]


def test_a_refusal_is_asked_again_only_when_a_place_is_found():
    refusal, place = {"source_ids": [], "status": "not_found", "answer": "В договоре этого нет."}, {"source_id": alias("2.1"), "says": "70 000 рублей"}
    answer, model = ask(True, refusal, CLEAN)
    assert answer["mode"] == "extractive" and len(model.calls) == 2 and LIMIT_NOT_FOUND in answer["limitations"]
    answer, model = ask(True, refusal, {**CLEAN, "places": [place]}, {"source_ids": [alias("2.1")], "status": "answered", "answer": "Оклад 70 000 рублей в месяц."})
    assert answer["mode"] == "llm" and len(model.calls) == 3 and LIMIT_NOT_FOUND not in answer["limitations"]


def test_the_setting_is_off_by_default():
    assert not Settings.from_env({}).answer_review and Settings.from_env({"PUNKT_V2_ANSWER_REVIEW": "1"}).answer_review
    with pytest.raises(ValueError):
        Settings.from_env({"PUNKT_V2_ANSWER_REVIEW": "да"})
    nodes = [set(build_qa_graph(StubModel(), review=on).get_graph().nodes) for on in (False, True)]
    assert nodes[1] - nodes[0] == {"review"}
