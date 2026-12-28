"""Обвязка scripts/eval_answers.py на маленьком договоре из conftest, без разбора файлов и сети."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import eval_answers as ea  # noqa: E402

from punkt_v2.model_boundary import StubModel  # noqa: E402

from conftest import make_document  # noqa: E402

DOC = "synthetic/employment.txt"
ITEMS = [
    {"id": "notice", "set": "labor", "split": "dev", "doc": DOC, "answerable": True,
     "question": "За сколько нужно предупредить о расторжении договора?",
     "expected_clauses": ["5.2"], "expected_quotes": ["предупредить работодателя о расторжении договора"]},
    {"id": "salary", "set": "labor", "split": "test", "doc": DOC, "answerable": True,
     "question": "Какой у работника оклад?",
     "expected_clauses": ["3.1"], "expected_quotes": ["должностной оклад 80 000 рублей в месяц"]},
    {"id": "vacation_none", "set": "services", "split": "dev", "doc": DOC, "answerable": False,
     "question": "Сколько дней отпуска положено?", "expected_clauses": [], "expected_quotes": []},
]
REFERENCES = {
    "notice": {"must_include": ["за две недели"]},
    "salary": {"must_include": ["оклад 80 000 рублей"]},
    "vacation_none": {"must_include": ["нет в договоре"]},
}


def load(_doc_path: str) -> tuple[dict, str]:
    document = make_document()
    return document, "\n".join(f"{s['clause']}. {s['text']}" for s in document["spans"])


def test_extractive_baseline_checks():
    rows = {r["id"]: r for r in ea.evaluate(ITEMS, REFERENCES, None, 1, load=load)}
    notice = rows["notice"]["runs"][0]
    assert notice["mode"] == "extractive" and notice["model_calls"] == 0
    assert notice["citations_verbatim"] and "5.2" in notice["expected_cited"] and notice["passed"]
    assert notice["recall"] == 1.0 and 0 < notice["precision"] <= 1.0
    # Число из эталона найдено, но только в цитатах: модели нет.
    salary = rows["salary"]["runs"][0]
    assert salary["facts"] == [{"fact": "оклад 80 000 рублей", "numbers": ["80000"], "found": True,
                                "basis": "citations"}]
    # Без модели граф показывает фрагменты и на вопрос без ответа: это провал «нет отказа».
    none = rows["vacation_none"]["runs"][0]
    assert none["recall"] is None and not none["refused"] and not none["passed"]


def test_stub_repeats_give_pass_at_k_and_pass_hat_k():
    # Первый прогон: модель честно отказывает (not_found), второй: «отвечает» по первому фрагменту.
    model = StubModel([{"status": "not_found", "source_ids": []}, {}])
    rows = ea.evaluate(ITEMS[2:], REFERENCES, model, 2, load=load)
    runs = rows[0]["runs"]
    assert [r["refused"] for r in runs] == [True, False]
    assert [r["model_calls"] for r in runs] == [1, 1] and runs[1]["mode"] == "llm"
    assert rows[0]["pass@k"] is True and rows[0]["pass^k"] is False
    summary = ea.summarize(rows)
    assert summary["passed"] == 0.5 and summary["pass@k"] == 1.0 and summary["pass^k"] == 0.0


def test_boundary_errors_are_recorded():
    from punkt_v2.model_boundary import ModelBoundaryError
    model = StubModel([ModelBoundaryError("model_schema_invalid", retryable=True), {}])
    run = ea.evaluate(ITEMS[:1], REFERENCES, model, 1, load=load)[0]["runs"][0]
    assert run["model_calls"] == 2 and run["boundary_errors"] == ["model_schema_invalid"]
    assert run["mode"] == "llm" and run["final_model_error"] is None


def test_citation_with_foreign_clause_number_fails():
    item = ITEMS[0]
    wrong = [{"text": "Работник обязан предупредить работодателя о расторжении договора за две недели.",
              "clause": "9.9"}]
    check = ea.check_citations(wrong, item, load(DOC)[1])
    assert check["clause_conflicts"] == 1 and not check["citations_ok"]
    made_up = [{"text": "Работник вправе уйти без предупреждения.", "clause": "5.2"}]
    assert not ea.check_citations(made_up, item, load(DOC)[1])["citations_verbatim"]


@pytest.mark.parametrize("text, refused", [
    ("В договоре об этом не сказано.", True),
    ("В представленных фрагментах договора нет сведений об отпуске.", True),
    ("Работник предупреждает за две недели.", False),
])
def test_refusal_phrase_in_model_answer(text, refused):
    answer = {"mode": "llm", "answer": text, "citations": []}
    assert ea.is_refusal(answer, {}) is refused


@pytest.mark.parametrize("fact,answer,basis", [
    ("30.06.2027", "До 30 июня 2027 г.", "answer"), ("1 марта 2027", "Приступить нужно 01.03.2027", "answer"),
    ("30.06.2027", "До 30 июля 2027 г.", None), ("30.06.2027", "До 30 июня 2028 г.", None),
    ("30.06.2027", "До конца июня", "citations"),
    ("5 дней после 30.06.2027", "До 30 июня 2027 г.", None),  # кроме даты есть другое число: его тоже нужно назвать
    ("80 000 рублей", "Оклад 80 000 рублей", "answer")])
def test_a_date_counts_in_any_writing(fact, answer, basis):
    cited = [{"text": "закончить до 30 июня 2027 года"}] if basis == "citations" else []
    found = ea.check_facts([fact], {"mode": "llm", "answer": answer, "citations": cited})
    assert [f["basis"] for f in found] == [basis]


def test_docx_contract_is_read_through_the_program():
    ea.ensure_reading_font()  # как в начале каждого замера
    document, text = ea.load_document("data/samples/services.docx")
    assert document["spans"] and all(ea.norm(s["text"]) in ea.norm(text) for s in document["spans"])


def test_every_type_and_kind_has_a_title(tmp_path):
    """Отчёт пишется после оплаченного прогона: падать на названии типа или вида ему нельзя."""
    from punkt_v2.risks import PROFILES
    items = [{**item, "id": f"{item['id']}-{kind}-{number}", "set": kind, "kind": name} for item in ITEMS
             for number, (kind, name) in enumerate((k, n) for k in PROFILES for n in ea.KIND_TITLES)]
    references = {i["id"]: REFERENCES[i["id"].split("-")[0]] for i in items}
    report = ea.build_report(ea.evaluate(items, references, StubModel(), 1, load=load), "stub", 1, 0.1)
    ea.write_md(report, tmp_path / "r.md")
    text = (tmp_path / "r.md").read_text(encoding="utf-8")
    assert all(f"| {title} |" in text for title in [ea.SET_TITLES[p] for p in PROFILES] + list(ea.KIND_TITLES.values()))
    assert not [k for k in ea.build_report(ea.evaluate(ITEMS, REFERENCES, None, 1, load=load), "none", 1, 0.1)["summary"] if k.startswith("kind:")]


def test_unanswerable_table_and_report_with_model(tmp_path):
    # Первый прогон: честный отказ; второй: ответ прошёл verify и показан («натянула»).
    model = StubModel([{"status": "not_found", "source_ids": []}, {}])
    model.last_usage = {"input_tokens": 1000, "output_tokens": 100}
    rows = ea.evaluate(ITEMS[2:], REFERENCES, model, 2, load=load)
    (row,) = ea.unanswerable_table(rows)
    assert (row["not_found"], row["shown"], row["rejected"], row["failed"], row["runs"]) == (1, 1, 0, 0, 2)
    report = ea.build_report(rows, "qwen3.5-9b", 2, 1.0, "legacy", "function_calling")
    assert report["tokens"] == {"input_tokens": 2000, "output_tokens": 200}
    assert report["cost_rub"] == round((2000 * 34 + 200 * 50) / 1e6, 2)
    assert ea.cost_rub("неизвестная", report["tokens"]) is None
    ea.write_md(report, tmp_path / "r.md")  # пустые группы dev/test пропускаются
    text = (tmp_path / "r.md").read_text(encoding="utf-8")
    assert "## Граница модели" in text and "| vacation_none |" in text


def test_quotes_and_model_draft_are_saved():
    """Судье нужен полный текст цитат, разбору ошибок ответ модели до проверки кодом."""
    model = StubModel([{"answer": "Оклад 999 000 рублей."}] * 2 + [{}])
    rejected, shown = (r["runs"][0] for r in ea.evaluate(ITEMS[:2], REFERENCES, model, 1, load=load))
    assert rejected["mode"] == "extractive" and rejected["draft"]["answer"] == "Оклад 999 000 рублей."
    assert rejected["draft"]["quotes"][0]["clause"] == rejected["found_clauses"][0]
    assert shown["mode"] == "llm" and shown["quotes"][0]["text"] and len(shown["quotes"]) == len(shown["citations"])
    assert ea.evaluate(ITEMS[:1], REFERENCES, None, 1, load=load)[0]["runs"][0]["draft"] is None


def test_parallel_questions_give_the_same_rows():
    def run(workers):
        rows = ea.evaluate(ITEMS, REFERENCES, StubModel(), 1, load=load, workers=workers)
        return [(r["id"], r["runs"][0]["passed"], r["runs"][0]["model_calls"]) for r in rows]
    assert run(3) == run(1) and [r[2] for r in run(3)] == [1, 1, 1]


def test_command_line_run_writes_reports(tmp_path, monkeypatch, capsys):
    """Запуск из командной строки целиком: аргументы, прогон, отчёты."""
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps([{"id": i, **r} for i, r in REFERENCES.items()], ensure_ascii=False), encoding="utf-8")
    for name, value in (("ROOT", tmp_path), ("REPORTS", tmp_path / "reports"), ("ANSWERS", answers),
                        ("load_items", lambda: ITEMS), ("load_document", load)):
        monkeypatch.setattr(ea, name, value)
    monkeypatch.setattr(sys, "argv", ["eval_answers.py", "--model", "stub", "--retriever", "legacy", "--split", "dev"])
    ea.main()
    report = json.loads((tmp_path / "reports" / "answers_eval_stub.json").read_text(encoding="utf-8"))
    assert report["questions"] == 2 and "2 вопросов x 1" in capsys.readouterr().out
    assert (tmp_path / "reports" / "answers_eval_stub.md").is_file()
