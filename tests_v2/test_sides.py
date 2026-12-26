"""Кому невыгодно условие: модель разбирает договор ни за кого, выбранную сторону применяет код (risks.py).

Набор и замер сторон: data/eval/risks_sides.json, scripts/check_sides_set.py, scripts/eval_sides.py. Без сети.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import eval_sides  # noqa: E402

from punkt_v2 import documents, risks  # noqa: E402
from punkt_v2.fields import StubConditionsModel, extract_conditions, without_contradiction  # noqa: E402
from punkt_v2.models import with_schema_text  # noqa: E402

from test_models import Server, cloud, completion, ollama, ollama_reply, tool_call  # noqa: E402
from test_new_types import spans  # noqa: E402
from test_risks import RISKY_A, PlantedModel, server, settled  # noqa: E402, F401
from test_documents_api import upload  # noqa: E402

# Договор владельца: неустойку платит заказчик, а Пункт писал «невыгодна исполнителю».
OWNER = "За просрочку оплаты ЗАКАЗЧИК уплачивает исполнителю неустойку в размере 10% от цены договора за каждый день."
CHANGE = "Исполнитель вправе в одностороннем порядке увеличить стоимость услуг."


def document(*texts):
    return {"id": "d", "files": [], "spans": spans("Договор оказания услуг.", *texts)}


def reply(topic, source="s2", worse_for="заказчик", **values):
    return {topic: {"source_ids": [source], "verdict": "risk", "severity": "high", "why": "Заказчик платит больше.",
                    "worse_for": worse_for, "question": "Можно ли это изменить?", **values}}


def shown(texts, answer, party, profile="services"):
    result = risks.extract_risks(document(*texts), risks.StubRisksModel([answer, answer]), profile=profile, party=party)
    return {t["topic"]: t for t in result.shown}, {t["topic"]: t for t in result.topics}


# --- Модель сторону не знает, код применяет ------------------------------------------------

def test_prompt_is_the_same_for_every_side():
    prompts = []
    for party in ("client", "provider", "neutral"):
        model = risks.StubRisksModel()
        risks.extract_risks(document(OWNER, CHANGE), model, profile="services", party=party)
        prompts.append(model.prompts)
    assert prompts[0] == prompts[1] == prompts[2] and "Стороны договора: заказчик и исполнитель." in prompts[0][0]


def test_finding_goes_only_to_the_side_that_loses():
    answer = reply("unilateral_change_services", source="s2")
    for party, visible in (("client", True), ("provider", False), ("neutral", True)):
        found, every = shown([CHANGE], answer, party)
        assert ("unilateral_change_services" in found) is visible, party
        topic = every["unilateral_change_services"]
        assert topic["bears"] == "client" and topic["reason"] == (None if visible else "other_side")
    both = reply("unilateral_change_services", worse_for="обе стороны")
    assert all("unilateral_change_services" in shown([CHANGE], both, party)[0] for party in ("client", "provider", "neutral"))


def test_side_of_another_contract_type_hides_nothing():
    """Тип сменили, а сторона осталась прежней («покупатель» у договора услуг): замечания видны, как для обеих сторон."""
    assert "unilateral_change_services" in shown([CHANGE], reply("unilateral_change_services"), "buyer")[0]


def test_owner_case_the_payer_is_read_from_the_text():
    """Модель ошиблась стороной, как в исходном случае: кто платит неустойку, решает текст договора."""
    wrong = reply("penalty", worse_for="исполнитель", why="Заказчик платит высокую неустойку.")
    assert shown([OWNER], wrong, "client")[0]["penalty"]["bears"] == "client"
    assert "penalty" not in shown([OWNER], wrong, "provider")[0]


@pytest.mark.parametrize("profile,text,loser", [
    ("services", OWNER, "client"),
    ("services", "За просрочку оплаты заказчик неустойку не уплачивает. За просрочку сдачи исполнитель уплачивает штраф 5%.", "provider"),
    ("lease", "За просрочку платы наниматель уплачивает пеню 1% от долга за каждый день.", "tenant"),
    # Платят обе стороны: хуже той, у которой ставка за день выше.
    ("services", "За просрочку Заказчик уплачивает неустойку 0,5% за каждый день.\nЗа просрочку Исполнитель уплачивает неустойку "
                 "0,1% за каждый день.", "client"),
    ("supply", "Покупатель уплачивает пеню 0,1% за каждый день. Поставщик уплачивает пеню 0,1% за каждый день.", None),
    # Любой след второй стороны: код не решает.
    ("services", "Исполнитель обязан уплатить пени 1%. При просрочке оплаты заказчиком начисляется пеня.", None),
    ("services", "Исполнитель уплачивает штраф 5%. Исполнитель вправе взыскать пени с заказчика.", None),
    # Кто платит одну из неустоек, не сказано: код ответ модели не подменяет (аудит).
    ("services", "При просрочке оплаты начисляется неустойка 1% за каждый день. Исполнитель уплачивает штраф 1 000 рублей.", None),
    ("services", "Исполнитель несёт ответственность в виде пени 3% в день.\nЗаказчик уплачивает пени 0,01% за каждый день.", "provider"),
    ("services", "Исполнитель не несёт ответственность в виде пени. Заказчик уплачивает пени 1%.", "client"),
    # Предел без имени плательщика это не вторая неустойка.
    ("lease", "Арендатор уплачивает пеню 2% от долга за каждый день. Общий размер пени не более 10% долга.", "tenant"),
    ("lease", "Арендатор уплачивает пеню 2% от долга за каждый день. Предельный размер пени не установлен.", "tenant"),
    ("services", "Заказчик не платит пени.", None), ("services", "Стороны уплачивают пени 1%.", None),
])
def test_penalty_loser(profile, text, loser):
    assert risks.penalty_loser([{"text": text}], profile) == loser


def test_every_topic_tells_who_loses():
    for topic in risks.TOPICS:
        sides = list(risks.side_names(topic.profile))
        text = risks.who_loses(topic, sides)
        assert text.endswith(".") and "{" not in text, topic.id
        assert "любой из сторон" not in topic.what, topic.id
    hire = list(risks.side_names("lease", "hire"))
    assert hire[:2] == ["наниматель", "наймодатель"]
    assert "нанимателю" in risks.who_loses(risks.TOPIC["lease", "deposit"], hire)


# --- Слова замечания подходят выбранной стороне --------------------------------------------

@pytest.mark.parametrize("question", [
    "Почему подрядчик продлевает срок без вашего согласия?", "Подтвердите, что вы согласны с удержанием.",
    "Согласны ли вы оплатить то, что я назову?", "Исключите ограничение ответственности исполнителя."])
def test_question_to_the_wrong_person_is_replaced(question):
    found, _ = shown([CHANGE], reply("unilateral_change_services", question=question), "client")
    assert found["unilateral_change_services"]["question"] == risks.TOPIC["services", "unilateral_change_services"].question


def test_mirrored_finding_has_its_own_title_and_question():
    """Тема депозита написана от лица арендатора: арендодателю нужен другой вопрос, а заголовок называет его."""
    text = "Обеспечительный платёж возвращается полностью, даже если есть долг."
    answer = reply("deposit", worse_for="арендодатель", why="Долг не удержать.", question="Вы согласны?")
    for party in ("landlord", "neutral"):
        result = risks.extract_risks(document(text), risks.StubRisksModel([answer, answer]), profile="lease", party=party)
        finding = next(f for f in risks.to_document_findings([], result) if f["topic"] == "deposit")
        assert (finding["title"], finding["action"]) == ("Депозит: невыгодно арендодателю", risks.MIRROR_QUESTION)
    own = reply("deposit", worse_for="арендатор", question="Вы согласны?")
    found = shown([text], own, "tenant", "lease")[0]["deposit"]
    assert (found["title"], found["question"]) == ("Депозит: невыгодно арендатору", risks.TOPIC["lease", "deposit"].question)


def test_title_names_the_subject_and_never_a_fact_nobody_checked():
    """Аудит: «Арендодатель может прекратить договор без причины» у договора, где это запрещено, и «Отпуск короче
    28 дней» у отпуска 28 дней. Заголовок зависит только от темы и стороны."""
    for topic in risks.TOPICS:
        variants = [topic.title, *(v["title"] for v in topic.variants.values() if "title" in v)]
        sides = list(risks.side_names(topic.profile))
        for bears in (*risks.SIDES[topic.profile], "both"):
            title = risks.finding_title(topic, sides, bears)
            assert title not in variants and title.endswith((": проверьте условие", ": невыгодно " + risks.DATIVE[sides[0]],
                                                             ": невыгодно " + risks.DATIVE[sides[1]])), title
        assert not risks.re.search(r"трудно|короче|длиннее|реже|рост|без ", risks.SHORT_LABELS[topic.id]), topic.id
    vacation = "Ежегодный отпуск 28 календарных дней, график утверждает работодатель."
    answer = reply("vacation", worse_for="работник", why="График утверждает работодатель.")
    assert shown([vacation], answer, "employee", "employment")[0]["vacation"]["title"] == "Отпуск: невыгодно работнику"
    hire = list(risks.side_names("lease", "hire"))
    assert risks.finding_title(risks.TOPIC["lease", "unilateral_refusal"], hire, "tenant") == "Отказ от договора: невыгодно нанимателю"
    assert risks.finding_title(risks.TOPIC["lease", "unilateral_refusal"], hire, "both") == "Отказ от договора: проверьте условие"


def test_contract_analysed_before_shows_the_neutral_title_too():
    """В базе остались прежние заголовки: страница, итог и отчёт показывают нейтральные, решение на месте."""
    from app.exporting import export_brief, export_report
    old = {"id": "model:unilateral_refusal", "rule_id": "model:unilateral_refusal", "title": "Наймодатель может прекратить договор без причины",
           "found_by": "model", "topic": "unilateral_refusal", "severity": "high", "explanation": "Депозит не вернут.", "action": "Почему?",
           "source_ids": ["s1"], "legal_refs": [], "status": "discuss", "note": ""}
    rule = {**old, "id": "risk-1", "rule_id": "auto_renewal", "title": "Договор продлевается автоматически", "found_by": "rules", "topic": None}
    doc = {**document("Депозит не возвращается."), "title": "Договор", "profile": "lease", "party": "tenant", "source_revision": 1, "version": 1, "fields": [],
           "findings": [old, rule], "review_history": [{"at": "2026-12-24T10:00:00+00:00", "reason": "x", "profile": "lease", "party": "tenant",
                                                        "source_revision": 1, "findings": [old], "suggestions": []}]}
    seen = documents.shown_document(doc)
    assert [f["title"] for f in seen["findings"]] == ["Отказ от договора: проверьте условие", rule["title"]]
    assert seen["findings"][0]["status"] == "discuss" and doc["findings"][0]["title"] == old["title"]  # хранилище не меняется
    pages = [export_report(seen, "html")[0], export_brief(seen, "html")[0]]
    assert all("Отказ от договора: проверьте условие" in p.decode() and "без причины" not in p.decode() for p in pages)


def test_switching_the_side_hides_and_returns_the_finding_with_its_note(server):  # noqa: F811
    class Workers(PlantedModel):
        """Штрафы и отпуск невыгодны работнику."""

        def answer(self, schema, system, prompt):
            super().answer(schema, system, prompt)
            for item in (reply := {k: dict(v) for k, v in self.last.items()}).values():
                item["worse_for"] = "работник"
            self.replies = [reply]
            return risks.StubRisksModel.answer(self, schema, system, prompt)

        @property
        def replies(self):
            return self._replies

        @replies.setter
        def replies(self, value):
            self._replies = value
            if value:
                self.last = value[0]

    client = server(Workers())
    doc = settled(client, upload(client, path=RISKY_A)["id"])
    path = f"/api/documents/{doc['id']}"
    assert any(f["id"] == "model:fines" for f in doc["findings"])
    assert client.patch(f"{path}/findings/model:fines", json={"status": "open", "note": "спросить"}).status_code == 200
    client.patch(path, json={"party": "employer"})
    other = settled(client, doc["id"])
    assert not any(f.get("found_by") == "model" for f in other["findings"])
    assert other["analysis"]["risks_model"]["rejected_count"] == 0  # не отказ проверки: невыгодно другой стороне
    client.patch(path, json={"party": "employee"})
    back = settled(client, doc["id"])
    assert next(f for f in back["findings"] if f["id"] == "model:fines")["note"] == "спросить"


# --- Схема у облака, Ollama и своего сервера -----------------------------------------------

def group_schema():
    return risks.make_group_schema(["penalty"], ["s1"], list(risks.side_names("services")))


ANSWER = {"penalty": {"source_ids": ["s1"], "verdict": "risk", "severity": "high", "why": "Платит заказчик.",
                      "worse_for": "заказчик", "question": ""}}


@pytest.mark.parametrize("model", [
    lambda: cloud(Server(completion({"tool_calls": [tool_call(ANSWER, "ContractRisks")]}, "tool_calls")))[0],
    lambda: cloud(Server(completion({"content": json.dumps(ANSWER, ensure_ascii=False)})), method="json_schema")[0],
    lambda: ollama(Server(ollama_reply(json.dumps(ANSWER, ensure_ascii=False)))),
])
def test_russian_side_names_pass_every_adapter(model):
    assert model().answer(group_schema(), "s", "p").penalty.worse_for == "заказчик"
    assert "обе стороны" in with_schema_text("s", group_schema())


# --- Условие не спорит само с собой --------------------------------------------------------

DATES = "1.2. Договор действует с 01.02.2027 по 31.12.2027."


@pytest.mark.parametrize("key,value,note,support,expected", [
    ("start_date", "Дата начала действия договора не указана. Срок действия начинается с 01.02.2027",
     "Дата начала не указана, требуется уточнение", DATES, ("Срок действия начинается с 01.02.2027", "")),
    ("start_date", "01.02.2027", "Дата начала не указана", DATES, ("01.02.2027", "")),
    ("start_date", "Дата начала не указана. Договор действует до 31.12.2027.", "", DATES, ("", "")),
    # Так написано в самом договоре, или приписка о другом: не трогаем.
    ("start_date", "Срок начала не установлен", "", "Срок начала работ не установлен.", ("Срок начала не установлен", "")),
    ("price", "100 000 рублей", "НДС не указан", "Цена 100 000 рублей.", ("100 000 рублей", "НДС не указан")),
])
def test_without_contradiction(key, value, note, support, expected):
    assert without_contradiction(key, value, note, support) == expected


def test_contradictory_start_date_reaches_the_page_clean():
    text = "Договор действует с 01.02.2027 по 31.12.2027."

    class Contradicting(StubConditionsModel):
        def answer(self, schema, system, prompt):
            source = next(s["id"] for s in json.loads(prompt.split("ДАННЫЕ:\n", 1)[1])["sources"] if "2027" in s["text"])
            self.replies = [{"start_date": {"source_ids": [source], "note": "Дата начала не указана, требуется уточнение",
                                            "value": "Дата начала действия договора не указана. Срок действия начинается с 01.02.2027"}}
                            if "start_date" in schema.model_fields else {}]
            return super().answer(schema, system, prompt)
    result = extract_conditions(document(text), Contradicting(), profile="services")
    start = next(f for f in result.fields if f["key"] == "start_date")
    assert (start["status"], start["value"], start["note"]) == ("present", "Срок действия начинается с 01.02.2027", "")


# --- Набор и замер ---------------------------------------------------------------------------

def test_set_is_consistent():
    done = subprocess.run([sys.executable, str(ROOT / "scripts" / "check_sides_set.py")], capture_output=True, timeout=120)
    assert done.returncode == 0, done.stdout.decode("utf-8", "replace")


def test_prompt_does_not_repeat_the_contracts_of_the_set():
    words = " ".join(risks.PROMPT.split()) + " ".join(str(v) for v in risks.WHO_LOSES.values())
    for path in (ROOT / "data" / "sides").glob("*.txt"):
        for line in path.read_text(encoding="utf-8").splitlines():
            tokens = line.split()
            assert not any(" ".join(tokens[n:n + 5]) in words for n in range(len(tokens) - 4)), line


def test_held_out_contracts_need_the_flag(tmp_path):
    held = tmp_path / "set.json"
    held.write_text(json.dumps({"docs": [{"doc": "x.txt", "type": "services", "split": "test", "items": [], "fields": []}]}), encoding="utf-8")
    with pytest.raises(SystemExit):
        eval_sides.read_set(held)
    assert eval_sides.read_set(held, open_test=True)["docs"]


def test_harm_without_a_topic_is_a_miss():
    gold = {"docs": [{"items": [{"party": "client"}, {"party": "provider"}], "extra": [
        {"party": "client", "verdict": "risk"}, {"party": "provider", "verdict": "risk"}, {"party": "provider", "verdict": "no_risk"}]},
        {"items": [{"party": "tenant"}]}]}
    found = eval_sides.without_topic(gold)
    assert found == {"first": 1, "second": 1}
    assert "2 (первой стороне 1, второй 1). С ними найдено 50% (3/6)" in eval_sides.without_topic_line(
        {"without_topic": found, "summary": {"found": [3, 4]}})
    assert eval_sides.without_topic_line({"without_topic": {"first": 0, "second": 0}, "summary": {"found": [3, 4]}}) == ""


def test_summary_counts_a_warning_to_the_winner_apart():
    def row(party, gold, visible, doubt=False, topic="penalty"):
        return {"doc": "d", "topic": topic, "party": party, "gold": gold, "shown": visible, "bears": "client", "gold_bears": "client",
                "one_sided": True, "fault": None, "reason": None, "doubt": doubt}
    rows = [row("client", "risk", True), row("provider", "no_risk", True), row("client", "risk", False, True, "acceptance")]
    every, sure = eval_sides.summarize(rows), eval_sides.summarize(eval_sides.sure(rows))
    assert every["found"] == [1, 2] and sure["found"] == [1, 1]
    assert every["false_favourable"] == [1, 1] and every["both_right"] == [0, 1] and every["right"] == [1, 3]
