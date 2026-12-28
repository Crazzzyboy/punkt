"""Сравнение версий ответов: лист без имён версий и вывод по правилу (scripts/compare_answers.py). Без сети и модели."""
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import compare_answers as ca  # noqa: E402

ITEMS = [{"id": f"q{n}", "question": f"Вопрос {n}?", "answerable": n < 4, "expected_clauses": ["1.1"] if n < 4 else [], "reference_answer": f"Эталон {n}."} for n in range(5)]


def row(id_: str, answer: str | None, repeat: int = 0, doubt: str | None = None) -> dict:
    return {"id": id_, "repeat": repeat, "mode": "llm" if answer else "extractive", "answer": answer or "Фрагменты", "doubt": doubt,
            "clauses": ["1.1"], "calls": [{"seconds": 1.0}]}


def test_sheet_hides_versions_and_keeps_marks(tmp_path):
    rows = [row("q0", "Ответ один."), row("q0", "Ответ два."), row("q0", "Ответ один."), row("q1", None), row("q2", None, doubt="Кажется, так.")]
    assert ca.write_sheet(ITEMS, rows, tmp_path) == 3
    sheet, marks = (tmp_path / "лист.md").read_text(encoding="utf-8"), ca.read(tmp_path / "оценки.json")
    assert sheet.count("Ответ один.") == 1 and "Эталон 0." in sheet and "СОМНЕВАЕТСЯ" in sheet and "Вопрос 1?" not in sheet
    assert set(marks.values()) == {""} and not re.search(r"\b[AGD]\b", sheet)
    first = next(iter(marks))
    ca.write(tmp_path / "оценки.json", {**marks, first: "верно"})
    ca.write_sheet(ITEMS, rows, tmp_path)  # повторный запуск оценок не стирает
    assert ca.read(tmp_path / "оценки.json")[first] == "верно"


def test_every_kind_of_answer_is_counted():
    rows = [row("q0", "Верный."), row("q1", "Неверный."), row("q2", None), row("q3", None, doubt="Верный."), row("q4", None)]
    marks = {ca.key(r): "неверно" if r["answer"] == "Неверный." else "верно" for r in rows}
    assert ca.averages(ITEMS, rows, marks) == {ca.RIGHT: [2], ca.WRONG: [1], ca.LOST: [1], ca.HONEST: [1]}


@pytest.mark.parametrize("right, wrong, honest, taken", [
    ([39, 39, 39], [7, 7, 7], [10, 10, 10], True), ([39, 39, 38], [6, 6, 6], [11, 11, 11], False),
    ([42, 42, 42], [8, 7, 7], [11, 11, 11], False), ([42, 42, 42], [6, 6, 6], [10, 10, 9], False)])
def test_the_rule(right, wrong, honest, taken):
    old = {ca.RIGHT: [37, 37, 37], ca.WRONG: [6, 6, 6], ca.HONEST: [11, 11, 11]}
    assert all(ca.take_new(old, {ca.RIGHT: right, ca.WRONG: wrong, ca.HONEST: honest}).values()) is taken


def test_the_numbers_are_the_written_ones():
    text = (ROOT / "data" / "eval" / "answers_choice_rule.md").read_text(encoding="utf-8")
    assert f"**плюс {ca.MORE_RIGHT}**" in text and f"**плюс {ca.MORE_WRONG}**" in text and f"**минус {ca.LESS_HONEST}**" in text
    assert ca.VERSIONS["A"][0] in text


def test_no_decision_without_all_marks_and_no_real_contracts(tmp_path):
    ca.write(tmp_path / "set.json", [{**ITEMS[0], "doc": "data/real/x.txt"}])
    ca.write(tmp_path / "оценки.json", {"k1": "верно", "k2": ""})
    with pytest.raises(SystemExit, match="Не оценено 1 из 2"):
        ca.decide(SimpleNamespace(work=tmp_path, set=tmp_path / "set.json"))
    (tmp_path / "data" / "real").mkdir(parents=True)
    (tmp_path / "data" / "real" / "x.txt").write_text("1.1. Договор.", encoding="utf-8")
    with pytest.raises(SystemExit, match="нельзя отправить"):
        ca.run(SimpleNamespace(work=tmp_path / "w", set=tmp_path / "set.json", docs_root=tmp_path))


def test_decision_is_printed(tmp_path, capsys):
    ca.write(tmp_path / "set.json", ITEMS)
    marks = {}
    for name, rows in (("A", [row("q0", None), row("q1", None), row("q4", None)]), ("G", [row("q0", "Да."), row("q1", "Да."), row("q4", None)])):
        ca.write(tmp_path / f"answers_{name}.json", rows)
        marks |= {ca.key(r): "верно" for r in rows if r["mode"] == "llm"}
    ca.write(tmp_path / "оценки.json", marks)
    ca.decide(SimpleNamespace(work=tmp_path, set=tmp_path / "set.json"))
    assert capsys.readouterr().out.rstrip().endswith("РЕШЕНИЕ: берём G.")
