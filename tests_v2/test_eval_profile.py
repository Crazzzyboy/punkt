"""Оценка типа договора (scripts/eval_profile.py): без разбора файлов и без модели."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import eval_profile as ep  # noqa: E402

from app.analysis import PROFILE_WORDS, _profile  # noqa: E402

from conftest import repo_only  # noqa: E402


def spans(text: str) -> list[dict]:
    return [{"id": "1", "text": text}]


@pytest.mark.parametrize("text", [
    # Названия договора нет: тип решает подсчёт слов.
    "Работодатель и работник. Должностной оклад.",
    "Исполнитель начинает оказание услуг, заказчик платит исполнителю.",
    "Поставщик обязан поставить товар, покупатель платит. Заказчик.",
    "Арендодатель, арендатор, арендная плата.",
    "Заказчик платит, поставщик везёт, заказчик принимает, поставщик меняет товар.",
    "Подрядчик ведёт текущий ремонт, заказчик принимает. Смета приложена.",
])
def test_word_counts_explain_the_same_choice_as_the_app(text):
    counts = {k: v["count"] for k, v in ep.word_counts(spans(text)).items()}
    assert max(counts, key=counts.get) == _profile(spans(text), "auto")


@repo_only("описаний договоров госзакупок (data/goszakupki/processed)")
def test_collect_takes_types_from_the_dataset():
    items = {i["name"]: i for i in ep.collect()}
    assert items["44_neft_v3"]["kind"] == "поставка" and items["44_neft_v3"]["contract"] == "44_neft"
    assert items["44_kap_remont_v1"]["kind"] == "подряд" and ep.EXPECTED["подряд"] == "works"
    assert items["prikaz_44-OD_2023"]["kind"] == ep.NOT_CONTRACT
    assert items["rostrud_td_bessrochnyj"]["kind"] == "трудовой" and items["services"]["kind"] == "услуги"
    assert items["fed_postavka_tsr"]["doc"].endswith(".docx")
    assert items["belogorsk_kommercheskij_najm_2025"]["kind"] == "аренда или наём"


def test_held_out_contracts_need_an_explicit_flag():
    held = ep.held_out()
    assert len(held) == 7 and not held & {i["name"] for i in ep.collect()}
    assert {i["name"] for i in ep.collect("test")} == held


def row(name: str, kind: str, got: str) -> dict:
    counts = {p: {"count": 3, "top": [["заказчик", 3]]} for p in PROFILE_WORDS}
    return {"name": name, "contract": name.split("_v")[0], "kind": kind, "expected": ep.EXPECTED[kind], "got": got,
            "ok": got == ep.EXPECTED[kind], "words": counts}


def test_editions_count_as_one_contract_and_orders_apart(tmp_path):
    rows = [row("a_v1", "поставка", "supply"), row("a_v2", "поставка", "services"), row("b", "подряд", "works"),
            row("p", ep.NOT_CONTRACT, "services")]
    s = ep.summarize(rows)
    assert s["all"] == {"files": 3, "files_ok": 2, "contracts": 2, "contracts_ok": 1}
    assert s["not_contracts"]["files_ok"] == 0 and s["matrix"]["поставка"]["services"] == 1
    ep.write_md({"summary": s, "rows": rows, "generated": "сегодня"}, tmp_path / "r.md")
    text = (tmp_path / "r.md").read_text(encoding="utf-8")
    assert "2/3 (67%)" in text and "1/2 (50%)" in text and "| a_v2 | поставка | услуги |" in text
