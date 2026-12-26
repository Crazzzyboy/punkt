"""Темы второй стороны: работодатель, исполнитель, арендодатель, поставщик, подрядчик (type_topics.SECOND_TOPICS).

Набор и замер: data/eval/risks_second_side.json, scripts/check_sides_set.py, scripts/eval_sides.py --file. Без сети.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from punkt_v2 import risks
from punkt_v2.type_topics import SECOND_IDS, SECOND_TOPICS, TWINS

from test_documents_api import upload
from test_new_types import spans
from test_risks import server, settled  # noqa: F401 (server: фикстура)

ROOT = Path(__file__).resolve().parents[1]
PARTY_WORD = {"employment": "работодатель", "services": "исполнитель", "lease": "арендодатель", "supply": "поставщик", "works": "подрядчик"}


def ask(profile, text, topic, party=None, worse_for=None, more=None, why="Условие тяжёлое для одной стороны."):
    """Модель назвала риск по пункту text. Возвращает {тема: запись} для стороны party (без неё: вторая)."""
    item = {"source_ids": ["s2"], "verdict": "risk", "severity": "high", "why": why, "worse_for": worse_for or PARTY_WORD[profile], "question": ""}
    document = {"id": "d", "files": [], "spans": spans("Договор.", text)}
    replies = {topic: item, **{t: {**item, **values} for t, values in (more or {}).items()}}

    class Model(risks.StubRisksModel):
        def answer(self, schema, system, prompt):
            self.replies = [{k: v for k, v in replies.items() if k in schema.model_fields}]
            return super().answer(schema, system, prompt)
    result = risks.extract_risks(document, Model(), profile=profile, party=party or risks.SIDES[profile][1])
    return {t["topic"]: t for t in result.topics}, result


RISKY = [
    ("employment", "quit_notice", "Работник вправе расторгнуть договор, предупредив Работодателя за 3 (три) дня."),
    ("employment", "severance", "При увольнении по любому основанию работнику выплачивают пособие в размере 12 окладов."),
    ("employment", "training_return", "Обучение оплачивает работодатель. При увольнении работник стоимость обучения не возвращает."),
    ("services", "extra_work", "Исполнитель без доплаты вносит любые правки."),
    ("services", "extra_work", "Исполнитель обязан оказывать иные услуги, хоть и не поименованные в Приложении № 1."),
    ("services", "customer_delay", "Если заказчик передал тексты с опозданием, срок услуг не продлевается."),
    ("lease", "tenant_leaves", "Арендатор вправе отказаться от договора в любой день, предупредив за 3 дня."),
    ("lease", "nonpayment", "Арендодатель не вправе расторгнуть договор, в том числе при неуплате."),
    ("lease", "sublease", "Арендатор вправе сдавать помещение в субаренду без согласия арендодателя."),
    ("supply", "goods_return", "Покупатель вправе вернуть любой товар без объяснения причин."),
    ("supply", "payment_terms", "Покупатель оплачивает товар в течение 90 (девяноста) дней после приёмки."),
    ("supply", "payment_terms", "Покупатель оплачивает товар после того, как продаст его."),
    ("supply", "buyer_refusal", "Покупатель вправе отказаться от договора в любой день. Расходы поставщику не возмещаются."),
    ("works", "extra_work", "Подрядчик выполняет любые дополнительные работы без увеличения цены."),
    ("works", "payment_terms", "Заказчик оплачивает работы в течение 6 месяцев после подписания акта."),
    ("works", "customer_delay", "Простой из-за того, что заказчик не передал материалы, подрядчику не оплачивается."),
]
# Похожие обычные условия, где модель на замере сказала «риск» или могла бы: замечания быть не должно.
USUAL = [
    ("employment", "quit_notice", "Работник вправе расторгнуть договор, предупредив Работодателя за две недели."),
    ("employment", "quit_notice", "В период испытания работник вправе расторгнуть договор, предупредив за 3 дня."),
    ("employment", "training_return", "При увольнении в течение 3 лет работник возмещает стоимость обучения в полном размере независимо от отработанного."),
    ("services", "extra_work", "Дополнительные услуги заказчик оплачивает по согласованной цене."),
    ("services", "extra_work", "Исполнитель за свой счёт и без доплаты исправляет недостатки, производит доработки."),
    ("services", "customer_delay", "Заказчик передаёт документы в течение 5 дней. При задержке срок услуг продлевается."),
    ("lease", "tenant_leaves", "Арендатор вправе отказаться от договора, предупредив арендодателя за 60 дней."),
    ("lease", "tenant_leaves", "Договор расторгается по требованию арендатора, если помещение окажется непригодным."),
    ("lease", "nonpayment", "За просрочку арендной платы арендатор неустойку не уплачивает."),
    ("supply", "goods_return", "Покупатель вправе вернуть товар с недостатками по акту."),
    ("supply", "payment_terms", "Покупатель перечисляет 100% цены в течение 3 рабочих дней после подписания договора."),
    ("supply", "payment_terms", "Покупатель оплачивает товар в течение 30 дней после приёмки."),
    ("supply", "buyer_refusal", "Покупатель вправе отказаться от договора при существенном нарушении."),
    ("works", "extra_work", "Дополнительные работы выполняются после подписания соглашения об их цене."),
    ("works", "payment_terms", "Заказчик оплачивает работы в течение 5 дней после подписания акта."),
]


@pytest.mark.parametrize("profile, topic, text", RISKY)
def test_the_second_side_sees_what_hurts_it(profile, topic, text):
    found = ask(profile, text, topic)[0][topic]
    sides = list(risks.side_names(profile, profile))
    assert found["shown"], found["reason"]
    assert found["title"].endswith(": невыгодно " + risks.DATIVE[sides[1]])
    assert found["question"] == risks.TOPIC[profile, topic].question  # свой вопрос, а не общий MIRROR_QUESTION
    # Первой стороне условие выгодно: замечания нет, даже если модель ответила «обе стороны».
    for worse_for in (None, risks.BOTH):
        assert not ask(profile, text, topic, party=risks.SIDES[profile][0], worse_for=worse_for)[0][topic]["shown"]
    assert ask(profile, text, topic, party="neutral")[0][topic]["shown"]


@pytest.mark.parametrize("profile, topic, text", USUAL)
def test_usual_terms_are_not_a_risk_even_if_the_model_says_so(profile, topic, text):
    topics, result = ask(profile, text, topic)
    assert not topics[topic]["shown"] and topics[topic]["reason"] in ("no_risk_words", "sources_off_topic")
    assert [t["topic"] for t in result.rejected_topics] == [topic]  # страница назовёт тему, а не промолчит


def test_topic_of_the_second_side_never_speaks_for_the_first():
    """Предоплату 70% модель назвала риском покупателя в теме поставщика: о ней говорит прежняя тема."""
    text = "Покупатель оплачивает товар в течение 90 дней."
    for party in ("buyer", "seller", "neutral"):
        topics, result = ask("supply", text, "payment_terms", party=party, worse_for="покупатель")
        assert topics["payment_terms"]["reason"] == "first_side" and not topics["payment_terms"]["shown"]
        assert result.rejected_topics == [] and result.other_side_count == 0


def test_one_condition_gives_one_card():
    """Прежняя тема уже показала тот же пункт поставщику: второй карточки нет. Показала другой пункт: есть обе."""
    text = "Покупатель вправе вернуть любой товар без объяснения причин."
    topics, result = ask("supply", text, "goods_return", more={"acceptance": {}})
    assert topics["acceptance"]["shown"] and (topics["goods_return"]["shown"], topics["goods_return"]["reason"]) == (False, "twin")
    assert result.rejected_topics == []
    assert ask("supply", text, "goods_return", more={"acceptance": {"verdict": "no_risk"}})[0]["goods_return"]["shown"]
    assert ask("supply", text, "goods_return", more={"acceptance": {"source_ids": ["s1"]}})[0]["goods_return"]["shown"]
    for (profile, new), old in TWINS.items():
        assert new in SECOND_IDS[profile] and (profile, old) in risks.TOPIC and old not in SECOND_IDS[profile]


def test_each_type_has_two_to_four_topics_with_a_checked_norm():
    law = json.loads((ROOT / "data/legal/second_side_articles.json").read_text(encoding="utf-8"))
    corpus = {a["article"]: a for a in json.loads((ROOT / "data/legal/tk_corpus.json").read_text(encoding="utf-8"))["articles"]}
    types = json.loads((ROOT / "data/legal/new_types_articles.json").read_text(encoding="utf-8"))["articles"]
    for key, entry in law["articles"].items():  # цитаты из снимков в репозитории дословны
        code, number = key.split()
        source = corpus.get(number, {}).get("paragraphs") if code == "tk" else types.get(key, {}).get("paragraphs")
        assert entry["quotes"] and entry["url"].startswith("http") and (source is None or set(entry["quotes"]) <= set(source)), key
    assert set(SECOND_IDS) == set(risks.SIDES) and all(2 <= len(ids) <= 4 for ids in SECOND_IDS.values())
    cited = set()
    for topic in SECOND_TOPICS:
        for basis in (topic["basis"], *(v["basis"] for v in topic.get("variants", {}).values())):
            found = {("tk " if code == "ТК" else "gk ") + n for n, code in re.findall(r"ст\. (\d+(?:\.\d+)?) (ТК|ГК) РФ", basis)}
            assert found and found <= set(law["articles"]), topic["id"]
            assert not re.search(r"незаконн|запрещ|нарушени\w* закона", basis)
            cited |= found
    assert cited == set(law["articles"])
    hire = {t.id: t for t in risks.topics_for("lease", "hire")}
    assert risks.basis_refs(hire["tenant_leaves"]) == ["п. 1 ст. 687 ГК РФ"] and risks.basis_refs(hire["sublease"]) == ["п. 1 ст. 685 ГК РФ"]
    assert all(t.checked_on == "2026-12-25" for t in risks.TOPICS if risks.second_side(t))


class Answers(risks.StubRisksModel):
    """Отвечает «риск» по темам из said, если у темы есть кандидат с её словом. {тема: (слово, кому хуже)}"""

    def __init__(self, said):
        super().__init__()
        self.said = said

    def answer(self, schema, system, prompt):
        payload, _ = json.JSONDecoder().raw_decode(prompt.split("ДАННЫЕ:\n", 1)[1])
        texts, reply = {s["id"]: s["text"] for s in payload["sources"]}, {}
        for topic in payload["topics"]:
            word, side = self.said.get(topic["id"], ("", ""))
            hit = next((a for a in topic["candidates"] if word and word in texts[a]), None)
            if hit:
                reply[topic["id"]] = {"source_ids": [hit], "verdict": "risk", "severity": "high", "worse_for": side,
                                      "why": "Условие тяжёлое для одной стороны.", "question": ""}
        self.replies = [reply]
        return super().answer(schema, system, prompt)


CONTRACT = """ТРУДОВОЙ ДОГОВОР
1. Работодатель принимает работника на должность кладовщика.
2. За опоздание работник уплачивает штраф 1 000 рублей.
3. Премия выплачивается по усмотрению работодателя.
4. Работник вправе расторгнуть договор, предупредив работодателя за две недели.
5. При увольнении по любому основанию работодатель выплачивает работнику пособие 12 окладов.
""".encode()
SAID = {"fines": ("штраф", "работник"), "bonus_discretion": ("Премия", "работник"), "quit_notice": ("две недели", "работодатель")}


def test_page_and_summary_say_what_is_hidden(server):  # noqa: F811
    client = server(Answers(SAID))
    doc = settled(client, upload(client, data=CONTRACT, profile="employment", party="employer")["id"])
    step = doc["analysis"]["risks_model"]
    assert (step["risk_count"], step["other_side"], step["rejected_count"]) == (0, 2, 1)
    assert step["rejected"] == [{"topic": "quit_notice", "label": "увольнение работника"}]
    assert not any(f["found_by"] == "model" for f in doc["findings"])


def test_empty_summary_names_the_side():
    from app.exporting import export_brief
    doc = {"title": "Договор", "profile": "employment", "party": "employer", "files": [], "spans": [], "fields": [], "findings": [],
           "analysis": {"risks_model": {"state": "done", "other_side": 2}}}
    text = export_brief(doc, "txt")[0].decode()
    assert "Для выбранной стороны замечаний нет. Условий, невыгодных только другой стороне: 2. Это не подтверждает" in text
    assert "Проверки не нашли замечаний. Это не подтверждает" in export_brief({**doc, "party": "neutral", "analysis": {}}, "txt")[0].decode()


def test_set_is_consistent():
    done = subprocess.run([sys.executable, str(ROOT / "scripts" / "check_sides_set.py"), str(ROOT / "data/eval/risks_second_side.json")],
                          capture_output=True, timeout=120)
    assert done.returncode == 0, done.stdout.decode("utf-8", "replace")
