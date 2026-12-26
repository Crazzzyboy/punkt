"""Судья смысла (scripts/eval_meaning.py) и лист для людей (scripts/meaning_review.py): без сети, на заглушке."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import eval_meaning as em  # noqa: E402
import meaning_review as mr  # noqa: E402

from punkt_v2.model_boundary import ModelBoundaryError  # noqa: E402

from conftest import repo_only  # noqa: E402


class FakeJudge:
    """«Нет» по критерию, если в промпте есть слово из bad; запоминает, что видел."""

    last_usage = {"input_tokens": 100, "output_tokens": 10}

    def __init__(self, bad: str = "плохо", error: Exception | None = None):
        self.bad, self.error, self.seen = bad, error, []

    def answer(self, schema, system, prompt):
        self.seen.append((system, prompt))
        if self.error:
            raise self.error
        return schema(reason="проверено", verdict="no" if self.bad in prompt else "yes")


def case(id_="q1", answer="Срок 5 дней.", **extra) -> dict:
    return {"id": id_, "set": "labor", "split": "dev", "answerable": True, "question": "Какой срок?", "answer": answer,
            "quotes": [{"clause": "2.1", "text": "2.1. Срок 5 дней."}], "passed_code": True} | extra


def run_row(id_: str, mode: str, refused: bool, answerable: bool = True, answer: str = "Срок 5 дней.") -> dict:
    return {"id": id_, "set": "labor", "split": "dev", "doc": "data/x.txt", "question": "Какой срок?",
            "answerable": answerable,
            "runs": [{"mode": mode, "refused": refused, "passed": True, "answer": answer,
                      "quotes": [{"clause": "2.1", "text": "2.1. Срок 5 дней."}]}]}


REFERENCES = {q: {"reference_answer": "Пять дней по эталону."} for q in ("q1", "q2", "q3", "q4", "q5")}


def test_each_criterion_sees_only_its_material():
    judge = FakeJudge()
    (row,) = em.judge_cases([case()], REFERENCES, judge, em.Usage("gpt-5.4-mini"), workers=1)
    assert row["grounded"]["verdict"] is True and row["correct"]["verdict"] is True
    (grounded_system, grounded), (correct_system, correct) = judge.seen
    assert "Срок 5 дней" in grounded and "эталон" not in grounded.lower()
    assert "Пять дней по эталону" in correct and "ЦИТАТЫ" not in correct
    assert grounded_system != correct_system


def test_reason_goes_before_verdict():
    assert list(em.Verdict.model_fields) == ["reason", "verdict"]


def test_judge_error_and_budget_give_no_verdict():
    (row,) = em.judge_cases([case()], REFERENCES, FakeJudge(error=ModelBoundaryError("model_timeout")),
                            em.Usage("gpt-5.4-mini"), workers=1)
    assert row["grounded"]["verdict"] is None and "model_timeout" in row["grounded"]["reason"]
    # Потолок расходов держат ворота облака: судья получает отказ, вердикта нет, код остаётся в записи.
    (limited,) = em.judge_cases([case()], REFERENCES, FakeJudge(error=ModelBoundaryError("cloud_limit")),
                                em.Usage("gpt-5.4-mini"), workers=1)
    assert limited["correct"]["verdict"] is None and limited["correct"]["error"] == "cloud_limit"
    assert em.share([row], "grounded") == {"yes": 0, "total": 0}


def test_fragments_and_refusals_are_not_judged():
    report = {"rows": [run_row("q1", "llm", False), run_row("q2", "extractive", False),
                       run_row("q3", "extractive", True), run_row("q4", "extractive", True, answerable=False),
                       # фраза «в источниках нет» внутри ответа: слова модели показаны, их судим
                       run_row("q5", "llm", True, answer="Срок 5 дней. Остальное плохо видно.")]}
    cases = em.cases_from_run(report)
    assert [c["id"] for c in cases] == ["q1", "q5"]
    judged = em.judge_cases(cases, REFERENCES, FakeJudge(), em.Usage("gpt-5.4-mini"), workers=1)
    summary = em.summarize(report, judged)
    assert summary["groups"]["all"]["both"] == {"yes": 1, "total": 2}
    assert summary["answerable"] == {"good_answer": 1, "fragments": 1, "refusal": 1, "bad_answer": 1}
    assert summary["unanswerable"] == {"refusal": 1} and summary["passed_code_but_bad"] == 1


def test_run_report_is_written(tmp_path):
    report = {"rows": [run_row("q1", "llm", False), run_row("q2", "llm", False, answer="плохо")]}
    rows = em.judge_cases(em.cases_from_run(report), REFERENCES, FakeJudge(), em.Usage("gpt-5.4-mini"), workers=1)
    em.write_run_md({"run": "r.json", "generated": "сегодня", "answer_model": "m", "answer_method": "f", "judge": "j",
                     "calls": 4, "cost_rub": 0.1, "summary": em.summarize(report, rows), "rows": rows}, tmp_path / "r.md")
    text = (tmp_path / "r.md").read_text(encoding="utf-8")
    assert "Судью сверили с одним человеком" in text and "### q2" in text and "### q1" not in text


# --- Лист для людей ---------------------------------------------------------------

CASES = [case(f"q{n}", f"Ответ номер {n}.") for n in range(1, 7)]
BROKEN = [{"id": "q1", "kind": "другое число", "breaks": ["grounded", "correct"], "answer": "Срок 9 дней."},
          {"id": "q2", "kind": "ответ не на тот вопрос", "breaks": ["correct"], "from": "q3"}]
DOCS = {f"q{n}": "data/x.txt" for n in range(1, 7)}


def fill(sheet: str, answers: dict[int, tuple[str, str]]) -> str:
    """Вписать ответы человека: (опора, верность) по номеру пары."""
    parts = sheet.split("\n## ")
    for n, words in answers.items():
        for question, word in zip(mr.QUESTIONS.values(), words):
            parts[n] = parts[n].replace(f"{question} {mr.HINT} ", f"{question} {mr.HINT} {word}")
    return "\n## ".join(parts)


def test_sheet_hides_the_key_and_donor_question():
    items = mr.build_items(CASES, BROKEN, DOCS, size=4)
    assert [i["n"] for i in items] == [1, 2, 3, 4]
    assert {i["id"] for i in items if i["broken"]} == {"q1", "q2"}
    assert "q3" not in {i["id"] for i in items}  # иначе один ответ стоял бы в листе дважды
    assert next(i for i in items if i["id"] == "q2")["answer"] == "Ответ номер 3."
    sheet = mr.render_sheet(items)
    assert "Срок 9 дней." in sheet
    for hint in ("испорчен", "другое число", "не на тот вопрос", "судь", "q1", "meaning_broken", "meaning_key"):
        assert hint not in sheet
    assert mr.build_items(CASES, BROKEN, DOCS, size=4) == items  # порядок воспроизводим


def test_sheet_is_read_back():
    sheet = mr.render_sheet(mr.build_items(CASES, BROKEN, DOCS, size=4))
    empty = mr.parse_sheet(sheet)
    assert len(empty) == 4 and all(v is None for a in empty.values() for v in a.values())
    answers = mr.parse_sheet(fill(sheet, {1: ("да", "**Нет**"), 2: ("не уверен", "да.")}))
    assert answers[1] == {"grounded": True, "correct": False}
    assert answers[2] == {"grounded": None, "correct": True}
    with pytest.raises(SystemExit, match="Пара 3"):
        mr.parse_sheet(fill(sheet, {3: ("наверное", "да")}))


def test_agreement_numbers():
    # человек, судья: 2 согласия «да», 1 пойманная ошибка, 1 пропущенная, 1 придирка
    result = mr.agreement([(True, True), (True, True), (False, False), (False, True), (True, False)])
    assert result["agree"] == {"yes": 3, "total": 5}
    assert result["caught"] == {"yes": 1, "total": 2} and result["nitpicks"] == {"yes": 1, "total": 3}
    assert result["kappa"] == pytest.approx((0.6 - 0.52) / 0.48, abs=1e-3)
    assert mr.kappa([(True, True)] * 3) is None and mr.kappa([]) is None


def test_compare_skips_unsure_and_lists_disagreements(tmp_path):
    judge = {1: {"grounded": True, "correct": False}, 2: {"grounded": False, "correct": True}}
    people = {1: {"grounded": True, "correct": True}, 2: {"grounded": None, "correct": True}}
    result = mr.compare(people, judge)
    assert result["grounded"]["agree"] == {"yes": 1, "total": 1} and result["grounded"]["skipped"] == 1
    assert result["correct"]["disagree"] == [1]
    mr.write_md([{"name": "лист", "result": result}], result, tmp_path / "r.md")
    assert "Два человека между собой" in (tmp_path / "r.md").read_text(encoding="utf-8")


@repo_only("листа и ключа слепой проверки ответов")
def test_repo_sheet_matches_key():
    """Лист в репозитории собран по ключу: 40 пар, около трети испорчены, вердикт судьи есть у каждой."""
    key = json.loads(em.KEY.read_text(encoding="utf-8"))
    broken = [i for i in key["items"] if i["broken"]]
    assert len(key["items"]) == mr.SIZE and 12 <= len(broken) <= 15
    assert sorted(mr.parse_sheet(mr.SHEET.read_text(encoding="utf-8"))) == [i["n"] for i in key["items"]]
    assert len(mr.judge_verdicts(key)) == mr.SIZE


def test_judge_without_a_price_is_refused_before_paid_calls(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["eval_meaning.py", "--check", "--judge", "модель-без-цены"])
    monkeypatch.setattr(em.types_sets, "cloud_model", lambda *a, **k: pytest.fail("платный вызов"))
    with pytest.raises(SystemExit, match="--max-rub"):
        em.main()
