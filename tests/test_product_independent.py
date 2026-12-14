"""Independent adversarial product probes, round 03.

Fixtures are synthetic. Doubles test acceptance/status boundaries only; no
assertion here is an LLM quality evaluation or legal corpus attestation.
"""

import pytest

from app.analysis import analyse_document, answer_question, describe_edit_changes
from app.retrieval import document_windows
from test_engine_audit import ModelDouble, source


def test_long_monetary_component_keeps_an_explicit_alternative_after_250_characters():
    text = ("Оклад составляет 100 000 рублей при выполнении работы исключительно в пределах согласованной "
            "трудовой функции с учётом предусмотренных настоящим договором требований к качеству исполнения, "
            "соблюдению внутренних процедур, взаимодействию с коллегами и документальному оформлению "
            "результатов соответствующей работы либо 120 000 рублей при выполнении дополнительной функции.")
    assert text.index("120 000") > 250
    item = source(text)
    result = analyse_document([item], profile="employment")
    field = next(f for f in result["fields"] if f["key"] == "salary")
    assert field["status"] == "unclear" and "normalised" not in field, field
    answer = answer_question([item], "Какой оклад указан?", profile="employment")
    assert "требует проверки" in answer["answer"]


def test_selected_monetary_evidence_includes_conflict_after_four_duplicates():
    spans = [source("Оклад составляет 100 000 рублей.", f"repeated-{i}") for i in range(4)]
    spans.append(source("Оклад составляет 120 000 рублей.", "conflicting-fifth"))
    result = analyse_document(spans, profile="employment")
    salary = next(f for f in result["fields"] if f["key"] == "salary")
    assert salary["status"] == "unclear"
    assert "conflicting-fifth" in salary["source_ids"], salary
    assert set(salary["source_ids"]) & {f"repeated-{i}" for i in range(4)}
    answer = answer_question(spans, "Какой оклад?", profile="employment")
    assert "conflicting-fifth" in {c["source_id"] for c in answer["citations"]}


@pytest.mark.parametrize("answer", [
    "Оклад составляет 100 000 рублей на руки. Премия до 60 000 рублей выплачивается по решению работодателя.",
    "Оклад составляет 100 000 рублей до удержания НДФЛ. Премия 60 000 рублей гарантирована.",
    "Оклад составляет 100 000 рублей до удержания НДФЛ. Премия составляет 60 000 рублей.",
])
def test_llm_monetary_answer_cannot_invert_known_tax_bound_or_condition(answer):
    item = source("Оклад составляет 100 000 рублей до удержания НДФЛ. Премия до 60 000 рублей выплачивается по решению работодателя.")
    model = ModelDouble({"answer": answer, "source_ids": ["s1"], "insufficient": False, "legal_refs": []})
    result = answer_question([item], "Какой оклад и премия?", model, profile="employment")
    assert result["mode"] == "extractive", result
    assert "до удержания ндфл" in result["answer"].lower()
    assert "до 60 000" in result["answer"].lower()


def test_llm_can_retain_known_monetary_qualifiers():
    text = "Оклад составляет 100 000 рублей до удержания НДФЛ. Премия до 60 000 рублей выплачивается по решению работодателя."
    model = ModelDouble({"answer": text, "source_ids": ["s1"], "insufficient": False, "legal_refs": []})
    result = answer_question([source(text)], "Какой оклад и премия?", model, profile="employment")
    assert result["mode"] == "llm"


@pytest.mark.parametrize("claim", ["Условие договора законно.", "Условие договора правомерно.", "Такой пункт разрешён законом."])
def test_explicit_legality_conclusions_need_verified_legal_support(claim):
    item = source("Заказчик обязан оплатить услуги после подписания акта.")
    model = ModelDouble({"answer": claim, "source_ids": ["s1"], "insufficient": False, "legal_refs": []})
    result = answer_question([item], "Законно ли такое условие оплаты?", model, profile="services", legal_pack=None)
    assert result["mode"] == "extractive", result
    assert item["text"] in result["answer"]


def test_window_partition_is_exact_at_many_adversarial_sizes():
    import random
    randomizer = random.Random(314159)
    for width in (256, 257, 1024, 12000):
        spans = [source("".join(randomizer.choice("абв🙂 \n\t0123") for _ in range(n)), f"s{i}")
                 for i, n in enumerate((0, 1, 127, 128, 255, 256, 257, width + 131, width * 3 + 17))]
        windows = document_windows(spans, max_chars=width, max_sources=3)
        assert all(sum(len(s["text"]) for s in w) <= width and len(w) <= 3 for w in windows)
        for original in spans:
            fragments = [s for w in windows for s in w if s["id"] == original["id"]]
            assert "".join(s["text"] for s in fragments) == original["text"]
            assert all(s["text"] == original["text"][s["start"]:s["end"]] for s in fragments)


def test_diff_reconstructs_all_text_for_adversarial_unicode_repetition():
    import random
    randomizer = random.Random(271828)
    for _ in range(120):
        before = "".join(randomizer.choice("абв🙂 \n\t.,\u0301") for _ in range(randomizer.randrange(600)))
        after = before[:len(before)//3] + " новая обязанность \n" + before[len(before)//2:]
        change = describe_edit_changes(before, after)
        assert "".join(s["text"] for s in change["segments"] if s["kind"] != "added") == before
        assert "".join(s["text"] for s in change["segments"] if s["kind"] != "removed") == after
        assert change["status"] == "unverified" and change["requires_review"]
