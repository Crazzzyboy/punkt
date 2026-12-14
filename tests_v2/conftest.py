"""Общие данные тестов v2: маленький синтетический трудовой договор в формате хранилища."""
from __future__ import annotations

import pytest


def make_document() -> dict:
    file_id = "f" * 32
    spans = [
        ("1.1", "Работник принимается на должность менеджера по продажам в отдел продаж."),
        ("3.1", "Работнику устанавливается должностной оклад 80 000 рублей в месяц до удержания НДФЛ."),
        ("5.2", "Работник обязан предупредить работодателя о расторжении договора за две недели."),
        ("6.1", "Режим рабочего времени: пятидневная рабочая неделя с двумя выходными днями."),
    ]
    return {
        "id": "a" * 32,
        "profile": "employment",
        "party": "employee",
        "source_revision": 1,
        "files": [{"id": file_id, "name": "договор.txt", "sha256": "0" * 64}],
        "spans": [{"id": f"s-{index}", "file_id": file_id, "file_name": "договор.txt", "page": 1,
                   "clause": clause, "text": text, "quality": "ok", "revision": 1}
                  for index, (clause, text) in enumerate(spans)],
    }


@pytest.fixture
def document() -> dict:
    return make_document()
