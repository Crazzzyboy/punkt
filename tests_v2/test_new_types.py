"""Аренда и наём, поставка, подряд: тип договора, буквы-двойники, условия, темы рисков, стороны.

Модель: заглушка, сеть не нужна. Договоры из data/eval/*_types.json с пометкой test здесь не читаются.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

import pytest

from app.analysis import _PROFILE_FIELDS, _extract_fields, _profile, analyse_document, bare_title, folded, is_hire, party_kind
from app.brief import build_brief
from app.config import PROFILES
from app.retrieval import fold_lookalikes, normalise
from punkt_v2 import fields, risks
from punkt_v2.model_boundary import OPEN_DATA_DIRS
from punkt_v2.retrieval import Retrieved, index_text, legacy_search
from punkt_v2.type_topics import SECOND_GROUP, SECOND_IDS, SECOND_TOPICS, TYPE_TOPICS

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
NEW = ("lease", "supply", "works")


def spans(*texts, file_id="f"):
    return [{"id": f"s{n}", "file_id": file_id, "clause": str(n), "text": t, "quality": "ok", "page": 1}
            for n, t in enumerate(texts, 1)]


def profile(*texts):
    return _profile(spans(*texts), "auto")


# --- Старые типы не изменились ------------------------------------------------------

def test_old_types_keep_topics_descriptions_groups_and_prompt():
    """Трудовые и услуги: risks-v2.1 (27.12.2026, изменена подсудность у услуг), условия fields-v2.2.
    Меняете намеренно: обновите хэш и перемерьте.
    26.12.2026: у испытания сменился вопрос из кода (Topic.question), в запрос он не идёт: сохранённые ответы подошли все."""
    def digest(value):
        return hashlib.sha256(json.dumps(value, ensure_ascii=False).encode()).hexdigest()[:16]
    topics = [[t.id, t.profile, t.title, t.what, t.keywords, t.basis, t.source, t.question, risks.model_basis(t), risks.basis_refs(t),
               risks.who_loses(t, list(risks.side_names(p)))]
              for p in ("employment", "services") for t in risks.topics_for(p, risks.variant_of(p, [])) if not risks.second_side(t)]
    # Темы второй стороны (25.12.2026) спрашиваются своей группой, последней: прежние группы те же.
    assert all(groups[-1] == (SECOND_GROUP, SECOND_IDS[p]) for p, groups in risks.GROUPS.items())
    groups = [risks.GROUPS["employment"][:-1], risks.GROUPS["services"][:-1], risks.PROMPT, risks.PROMPT_VERSION]
    conditions = [fields.DESCRIPTIONS, fields.GROUPS, fields.PROMPT, fields.PROMPT_VERSION,
                  {k: [fields.condition_label(k, p), fields.description(k, p)] for p in ("employment", "services") for k in fields.DESCRIPTIONS}]
    assert (digest(topics), digest(groups), digest(conditions)) == ("6a102a4310fa5843", "27960931b16ffc11", "1a6a3262be176800")


# --- Тип договора ---------------------------------------------------------------------

@pytest.mark.parametrize("expected,title", [
    ("lease", "ДОГОВОР АРЕНДЫ нежилого помещения № 7"), ("lease", "Договор коммерческого найма жилого помещения"),
    ("lease", "Договор найма квартиры"), ("supply", "ГОСУДАРСТВЕННЫЙ КОНТРАКТ № 3 на поставку нефтепродуктов"),
    ("supply", "Договор купли-продажи оборудования"), ("works", "Договор строительного подряда"),
    ("works", "Контракт на выполнение работ по капитальному ремонту"), ("works", "Договор на ремонт квартиры"),
    ("services", "Договор возмездного оказания услуг"), ("services", "Контракт на оказание услуг по ремонту и поставке картриджей"),
    ("employment", "Трудовой договор с водителем"), ("other", "Договор займа № 5"), ("other", "Кредитный договор"),
])
def test_title_beats_word_count(expected, title):
    # В теле договора слово «заказчик» и роли другого типа встречаются намного чаще.
    noise = "Заказчик платит, исполнитель оказывает. Заказчик проверяет, исполнитель исправляет."
    assert profile(title, noise, noise, noise) == expected


def test_words_decide_without_a_title():
    assert profile("Заказчик принимает товар.", "Поставщик привозит товар, заказчик платит.", "Поставщик меняет брак.") == "supply"
    assert profile("Подрядчик начинает.", "Подрядчик сдаёт работу заказчику, заказчик и исполнитель подписывают акт.") == "works"
    assert profile("Просто письмо другу.") == "other"


@pytest.mark.parametrize("head", ["ПРИКАЗ № 5", "О внесении изменений в примерные контракты", "Акт приёма-передачи",
                                  "Претензия", "Доверенность № 2"])
def test_other_papers_are_not_contracts(head):
    text = "Поставщик и заказчик исполнили контракт на поставку. Поставщик, заказчик, исполнитель, оказание услуг."
    assert profile(head, text, text) == "other"


def test_contract_attached_to_an_order_is_a_contract():
    assert profile("ПРИКАЗ Об утверждении типового контракта на поставку лекарств",
                   "Минздрав, именуемый в дальнейшем «Заказчик», и поставщик заключили контракт.") == "supply"
    # Два файла: акт и сам договор. Тип берём у договора.
    both = spans("Акт приёма-передачи") + [{**s, "id": "x" + s["id"]} for s in spans("Договор аренды гаража", file_id="g")]
    assert _profile(both, "auto") == "lease"


def test_old_works_document_stored_as_services_still_opens():
    assert {"services", "works"} <= PROFILES
    texts = spans("Договор подряда. Заказчик и Подрядчик.", "Цена работ 100 000 рублей.")
    result = analyse_document(texts, profile="services", party="provider", legal_pack=None, llm=None)
    brief = build_brief({"profile": "services", "party": "provider", "spans": texts, "fields": result["fields"]})
    assert result["profile"] == "services" and brief["party_label"] == "Исполнитель"


# --- Латинские буквы внутри русских слов ------------------------------------------------

MIXED = "Аpендатоp вносит аpендную плату 5 000 рублей до 10 числа."  # латинские p, как в формах Мурманска


def test_lookalikes_are_folded_for_search_but_quote_stays_verbatim():
    assert re.search("[a-z]", MIXED) and not re.search("[a-z]", fold_lookalikes(MIXED)) and len(MIXED) == len(fold_lookalikes(MIXED))
    # Латинские слова, номера и слова с буквой без двойника не меняются.
    for text in ("PDF и HTTPсервер", "ООО «Contoso»", "п. 3 a", "v2"):
        assert fold_lookalikes(text) == text
    assert normalise("договоp") == "договор"
    found = spans("Предмет: гараж.", MIXED)
    assert legacy_search("арендатор вносит плату", found, 1).spans[0]["text"] == MIXED
    assert "арендную" in index_text(found[1])
    price = next(f for f in _extract_fields(found, "lease") if f["key"] == "price")
    assert price["normalised"]["amount"] == 5000 and price["value"] == MIXED
    assert folded(found)[0] is found[0] and found[1]["text"] == MIXED


def test_model_sees_russian_letters_and_result_points_to_the_stored_text():
    document = {"id": "d", "party": "tenant", "files": [], "spans": spans(
        "Договор аpенды.", "Аpендодатель вправе в одностороннем поpядке менять pазмеp аpендной платы.")}
    model = risks.StubRisksModel([{"rent_change": {"source_ids": ["s2"], "verdict": "risk", "why": "Арендодатель меняет плату сам."}}])
    result = risks.extract_risks(document, model, profile="lease")
    assert not re.search(r"[а-яё][a-z]|[a-z][а-яё]", model.prompts[0])
    assert result.shown[0]["topic"] == "rent_change" and result.shown[0]["source_ids"] == ["s2"]


# --- Условия ----------------------------------------------------------------------------

@pytest.mark.parametrize("kind", NEW)
def test_each_type_shows_only_its_own_conditions(kind):
    keys = [f["key"] for f in _extract_fields(spans("Договор."), kind)]
    gold = json.loads((ROOT / "data/eval/fields_types.json").read_text(encoding="utf-8"))["keys"][kind]
    assert keys == list(_PROFILE_FIELDS[kind]) == gold
    grouped = [k for _, ids in fields.TYPE_GROUPS[kind] for k in ids]
    assert sorted(grouped) == sorted(keys)
    assert all(fields.description(k, kind) and fields.condition_label(k, kind) for k in keys)
    # У старых типов новых условий нет.
    assert not {"deposit", "repairs", "warranty", "materials"} & {f["key"] for f in _extract_fields(spans("Договор."), "services")}


def test_type_descriptions_and_labels_reach_the_model():
    document = {"id": "d", "files": [], "spans": spans("Договор аренды.", "Арендная плата 5 000 рублей в месяц.", "Депозит 5 000 рублей.")}
    model = fields.StubConditionsModel()
    result = fields.extract_conditions(document, model, profile="lease")
    money = next(p for p in model.prompts if '"deposit"' in p)
    assert "Плата за аренду или наём" in money and '"label": "Плата"' in money
    assert {f["key"]: f["label"] for f in result.fields}["price"] == "Плата"
    assert fields.condition_label("deadline", "works") == "Срок работ" and fields.condition_label("price") == "Цена"


# --- Темы рисков --------------------------------------------------------------------------

def test_shared_topic_has_its_own_norm_in_each_type():
    def refs(kind, topic, variant=""):
        return risks.basis_refs(next(t for t in risks.topics_for(kind, variant) if t.id == topic))
    assert refs("services", "unilateral_refusal") == ["ст. 782 ГК РФ"]
    assert refs("works", "unilateral_refusal") == ["ст. 717 ГК РФ"]
    assert refs("lease", "unilateral_refusal") == ["ст. 619 ГК РФ", "п. 2 ст. 310 ГК РФ"]
    assert refs("supply", "acceptance") == ["п. 2 ст. 513 ГК РФ"] and refs("works", "acceptance") == ["п. 1 ст. 720 ГК РФ"]
    # Наём жилья: глава 35, спор по ГПК РФ; аренда: глава 34 и АПК РФ. Статьи не смешиваются.
    hire = {n for t in risks.topics_for("lease", "hire") for n in re.findall(r"ст\. (\d+)", t.basis)}
    rent = {n for t in risks.topics_for("lease", "lease") for n in re.findall(r"ст\. (\d+)", t.basis)}
    assert {"681", "682", "687"} <= hire and not {"614", "616", "619", "623", "35", "37"} & hire
    assert {"614", "616", "619", "623"} <= rent and not {"681", "682", "687"} & rent
    # Применимость ст. 623 к найму не сверена: замечание без ссылки на закон.
    improvements = next(t for t in risks.topics_for("lease", "hire") if t.id == "improvements")
    assert improvements.basis == "" and risks.basis_refs(improvements) == []


def test_norms_are_only_from_the_checked_list():
    """Каждая статья в опорах новых тем есть в docs/NEW_TYPES.md (дословность там проверяет check_types_set.py)."""
    spec = (ROOT / "docs/NEW_TYPES.md").read_text(encoding="utf-8")
    checked = set(re.findall(r"\[(gk|gpk|apk|zpp) ([\d.]+)\]", spec))
    codes = {"ГК РФ": "gk", "ГПК РФ": "gpk", "АПК РФ": "apk"}
    for topic in TYPE_TOPICS:
        for basis in [topic["basis"], *(v.get("basis", "") for v in topic.get("variants", {}).values())]:
            cited = re.findall(r"ст\.\s(\d+(?:\.\d+)?)\s(ГК РФ|ГПК РФ|АПК РФ|закона о защите прав потребителей)", basis)
            assert cited or not basis
            assert {(codes.get(code, "zpp"), number) for number, code in cited} <= checked, topic["id"]
            # Норма, которую договор может изменить, не выдаётся за запрет.
            assert not re.search(r"незаконн|запрещ|нарушени\w* закона", basis)


def test_dispositive_norms_say_that_the_contract_may_differ():
    optional = {("lease", "rent_change"), ("lease", "deposit"), ("lease", "repairs"), ("lease", "improvements"), ("works", "unilateral_refusal")}
    for kind, topic in optional:
        for variant in (kind, "hire"):
            basis = next(t for t in risks.topics_for(kind, variant) if t.id == topic).basis
            assert not basis or re.search(r"[Дд]оговор может|соглашением сторон", basis), topic


def test_new_topics_have_short_labels():
    from punkt_v2.type_topics import SHORT_LABELS
    old = {t.id for p in ("employment", "services") for t in risks.topics_for(p) if not risks.second_side(t)}
    assert set(SHORT_LABELS) == {t["id"] for t in (*TYPE_TOPICS, *SECOND_TOPICS)} - old


def test_penalty_and_deposit_words():
    penalty = risks.TOPIC["lease", "penalty"].pattern
    assert penalty.search("уплачивает 0,1% за каждый день") and penalty.search("при просрочке платежа")
    assert not risks.TOPIC["services", "penalty"].pattern.search("уплачивает 0,1% за каждый день")
    draft = {"verdict": "risk", "severity": "medium", "why": "Платит только арендатор.", "question": ""}
    cited = spans("Арендатор уплачивает 0,1% за каждый день.")
    assert risks.check_risk(draft, cited, risks.TOPIC["lease", "penalty"]).shown


@pytest.mark.parametrize("profile,first,second", [
    ("services", "Заказчик", "Исполнитель"), ("lease", "Арендатор", "Арендодатель"), ("supply", "Покупатель", "Поставщик"),
])
def test_jurisdiction_gets_party_locations_only_as_context(profile, first, second):
    head, court, details = spans(f"ООО «Лён» (г. Тула), именуемое «{first}», заключило договор.",
                                 "Споры рассматривает Арбитражный суд Калужской области.",
                                 f"{second}. Место нахождения: г. Калуга, ул. Лесная, д. 7.")

    def ask(parts, verdict):
        # Поиск не принёс адреса даже соседними абзацами.
        reply = {"jurisdiction": {"source_ids": "first", "verdict": verdict}}
        if verdict == "risk":
            reply["jurisdiction"].update(worse_for=first.lower(), why="Суд в другом регионе.")
        model = risks.StubRisksModel([reply] * len(risks.GROUPS[profile]))
        result = risks.extract_risks({"spans": parts}, model, profile=profile, retriever=lambda *args: Retrieved([court], "legacy"))
        return result, [json.loads(p.split("ДАННЫЕ:\n", 1)[1]) for p in model.prompts]

    result, requests = ask([head, court, details], "risk")
    assert result.shown[0]["source_ids"] == [court["id"]]
    topic = next(t for request in requests for t in request["topics"] if t["id"] == "jurisdiction")
    assert topic.pop("party_locations") == [head["text"], details["text"]]
    assert "unclear" in topic["what"] and "no_risk" in topic["what"]
    missing, without = ask([court], "unclear")
    assert next(t for t in missing.topics if t["topic"] == "jurisdiction")["verdict"] == "unclear"
    assert requests == without  # в том числе соседние темы группы, их кандидаты и тексты для цитат


def test_jurisdiction_quotes_court_before_its_neighbours():
    document = {"spans": spans("Заказчик: г. Тула.", "Споры рассматривает Арбитражный суд Калужской области.",
                               "Исполнитель: г. Калуга.")}
    reply = {"jurisdiction": {"source_ids": "first", "verdict": "risk", "worse_for": "заказчик", "why": "Суд в другом регионе."}}
    result = risks.extract_risks(document, risks.StubRisksModel([reply]), profile="services")
    assert result.shown[0]["source_ids"] == ["s2"]


@pytest.mark.parametrize("texts,variant,party,label", [
    (("Договор найма квартиры", "1.1. Наймодатель — Образцов Пётр Ильич. Наниматель — Учебная Анна Олеговна."), "hire", "tenant", "наниматель"),
    (("Договор аренды квартиры", "Арендодатель — Образцов Пётр Ильич, паспорт. Арендатор — Учебная Анна Олеговна, паспорт."), "hire", "tenant", "наниматель"),
    (("Договор аренды квартиры", "Арендодатель — Образцов Пётр Ильич. Арендатор — ООО «Пример», в лице директора."), "lease", "tenant", "арендатор"),
    (("Договор аренды склада", "ООО «Пример», именуемое Арендодатель, с одной стороны, и ИП Учебный, именуемый Арендатор"), "lease", "landlord", "арендодатель"),
    (("Договор подряда", "Заказчик — Учебная Анна Олеговна. Подрядчик — ООО «Ремонт»."), "consumer", "provider", "подрядчик"),
    (("Договор подряда", "Заказчик — ООО «Пример». Подрядчик — ООО «Ремонт»."), "works", "provider", "подрядчик"),
])
def test_law_and_party_name_follow_who_signs(texts, variant, party, label):
    document = {"id": "d", "files": [], "spans": spans(*texts, "Стороны решают споры в суде. Гарантия на работы 1 год. Ремонт делает сторона.")}
    kind = "lease" if "аренд" in texts[0] or "найм" in texts[0] else "works"
    model = risks.StubRisksModel()
    result = risks.extract_risks(document, model, profile=kind, party=party)
    assert result.variant == variant
    names = risks.side_names(kind, variant)
    assert names[label] == party and f"Стороны договора: {' и '.join(list(names)[:2])}." in model.prompts[0]


def test_consumer_law_only_for_a_citizen_customer():
    assert "потребител" not in " ".join(t.basis for t in risks.topics_for("works", "works"))
    assert "закона о защите прав потребителей" in " ".join(risks.basis_refs(next(
        t for t in risks.topics_for("works", "consumer") if t.id == "unilateral_refusal")))
    assert party_kind(spans("Заказчик — ИП Петров Пётр Ильич."), "заказчик") == "business"
    assert party_kind(spans("Заказчик и подрядчик договорились."), "заказчик") == ""


def test_findings_carry_the_norm_of_their_type():
    document = {"id": "d", "party": "client", "files": [], "spans": spans("Договор подряда.", "Заказчик не вправе отказаться от договора.")}
    reply = {"unilateral_refusal": {"source_ids": ["s2"], "verdict": "risk", "severity": "high", "why": "Уйти нельзя."}}
    result = risks.extract_risks(document, risks.StubRisksModel([reply, reply]), profile="works")
    finding = risks.to_document_findings([], result)[0]
    assert finding["legal_refs"] == ["ст. 717 ГК РФ"] and finding["legal_checked_on"] == "2026-12-23"
    assert finding["title"] == "Отказ от договора: проверьте условие"


# --- Сводка, стороны, данные -----------------------------------------------------------------

def test_brief_names_parties_as_the_contract_does():
    hire = spans("Договор найма. Наймодатель и Наниматель.")
    assert is_hire(hire)
    brief = build_brief({"profile": "lease", "party": "tenant", "spans": hire, "fields": []})
    assert brief["party_label"] == "Наниматель" and brief["party_names"]["landlord"] == "Наймодатель"
    assert build_brief({"profile": "lease", "party": "tenant", "spans": spans("Арендатор"), "fields": []})["party_label"] == "Арендатор"
    works = build_brief({"profile": "works", "party": "provider", "spans": [], "fields": []})
    assert (works["profile_label"], works["party_label"]) == ("Подряд", "Подрядчик")


def test_rules_compare_penalties_of_the_new_roles():
    texts = spans("Договор подряда.", "Неустойка: подрядчик уплачивает 0,01% за каждый день.", "Неустойка: заказчик уплачивает 1% за каждый день.")
    found = analyse_document(texts, profile="works", party="client", legal_pack=None, llm=None)["findings"]
    assert any(f["rule_id"] == "asymmetric_penalty" for f in found)


def test_lease_forms_are_open_data():
    assert ROOT / "data" / "lease" in OPEN_DATA_DIRS


def test_eval_sets_take_dev_unless_asked():
    import types_sets
    for name in ("fields_types", "risks_types"):
        assert {d["split"] for d in types_sets.load(name, "dev")["docs"]} == {"dev"}
    assert {q["split"] for q in types_sets.load("questions_types", None)} == {"dev"}
    assert {d["party"] for d in types_sets.load("risks_types", "dev")["docs"]} == {"tenant", "buyer", "client"}
    with pytest.raises(SystemExit):  # договор из test по имени без --split test не возьмётся
        types_sets.load("fields_types", "dev", ["lease_risky_b"])


def test_reply_cache_pays_once(tmp_path):
    import types_sets

    class Paid(risks.StubRisksModel):
        provider, name = "dev_cloud", "m"
    inner = Paid()
    inner.last_usage = {"input_tokens": 10, "output_tokens": 2}
    model = types_sets.cached(inner, tmp_path)
    schema = risks.make_group_schema(["penalty"], ["s1"], ["заказчик", "исполнитель", risks.BOTH, risks.NOBODY])
    prompt = 'ДАННЫЕ:\n{"topics": [{"id": "penalty", "candidates": ["s1"]}]}'
    assert model.answer(schema, "s", prompt) == model.answer(schema, "s", prompt)
    assert len(inner.prompts) == 1 and model.last_usage["input_tokens"] == 10
    assert len((tmp_path / "calls.jsonl").read_text(encoding="utf-8").splitlines()) == 1


# --- Цена: заголовок раздела не цена ------------------------------------------------------

@pytest.mark.parametrize("text,title", [
    ("Договор займа № 5", True), ("2. Цена договора и порядок расчётов", True), ("3. ЦЕНА ДОГОВОРА И ПОРЯДОК РАСЧЕТА", True),
    ("II. Стоимость услуг", True), ("Цена договора: 500 000 рублей", False), ("Цена определяется по смете", False),
    ("Стоимость услуг согласована сторонами", False), ("Цена: ______", False), ("2.1. Цена договора", False)])
def test_bare_title(text, title):
    assert bare_title(text) is title


def test_price_is_taken_from_the_section_not_from_its_title():
    def price(*rows, kind="other"):
        items = [{**s, "clause": clause} for s, (clause, _) in zip(spans(*(t for _, t in rows)), rows)]
        return next(f for f in _extract_fields(items, kind) if f["key"] == "price")
    head = ("2", "2. Цена договора и порядок расчётов")
    pay, fine = ("2.1", "2.1. За хранение Поклажедатель платит 15 000 рублей в месяц."), ("2.2", "2.2. Штраф 500 рублей.")
    for kind in ("other", "services"):
        found = price(("", "Договор хранения № 7"), ("1", "1. Предмет договора"), head, fine, pay, kind=kind)
        assert (found["value"], found["source_ids"], found["status"]) == (pay[1], ["s5"], "unclear")
    # В разделе нет ни суммы, ни других пунктов: цена не найдена, заголовок вместо неё не показываем.
    assert price(head)["status"] == "missing"
    # Пункт о цене есть: заголовок рядом с ним не печатаем, источники те же, что раньше.
    own = price(head, ("2.1", "2.1. Цена договора определяется по смете."))
    assert own["value"] == "2.1. Цена договора определяется по смете." and own["source_ids"] == ["s1", "s2"]


# --- Заголовок раздела рядом с самим пунктом --------------------------------------------------

def rows(*pairs):
    return [{**s, "clause": clause} for s, (clause, _) in zip(spans(*(t for _, t in pairs)), pairs)]


def field(items, key, kind="other"):
    return next(f for f in _extract_fields(items, kind) if f["key"] == key)


def test_section_title_is_not_printed_next_to_its_clause():
    items = rows(("2", "2. Цена договора и порядок расчётов"), ("2.1", "2.1. За хранение платят 15 000 рублей в месяц."),
                 ("2.2", "2.2. Оплата вносится до 5-го числа каждого месяца."), ("3", "3. Срок"),
                 ("3.1", "3.1. Договор действует до 31.12.2026."), ("II", "II. Ответственность сторон"),
                 ("7", "7. За просрочку платят неустойку 0,1%."))
    # Источники (они уходят модели) и даты прежние, меняется только показанный текст.
    for key, value, sources in (("payments", "2.2. Оплата вносится до 5-го числа каждого месяца.", ["s3", "s1"]),
                                ("term", "3.1. Договор действует до 31.12.2026.", ["s4", "s5"]),
                                ("liability", "7. За просрочку платят неустойку 0,1%.", ["s6", "s7"])):
        found = field(items, key)
        assert (found["value"], found["source_ids"], found["status"]) == (value, sources, "found")
    assert field(items, "term")["normalised"] == {"dates": ["2026-12-31"]}


@pytest.mark.parametrize("key,items", [
    # Пункта этого раздела среди найденного нет: заголовок остаётся единственной подсказкой.
    ("term", rows(("3", "3. Срок"), ("3.1", "3.1. Договор действует год."), ("4", "4. Прочее"), ("4.1", "4.1. Срок ответа десять дней."))),
    ("term", rows(("3", "3. Срок действия"))),
    # Условие без цифр и точки на заголовок похоже, но это условие.
    ("term", rows(("3", "3. Срок договора неопределённый"), ("3.1", "3.1. Окончание работ по акту."))),
    ("term", rows(("3", "3. Срок аренды одиннадцать месяцев"), ("3.1", "3.1. Срок продлевают письменно."))),
    ("term", rows(("3", "3. Срок договора: до сдачи объекта"), ("3.1", "3.1. Срок продлевают письменно."))),
    ("term", rows(("", "СРОК ДЕЙСТВИЯ ДОГОВОРА БЕССРОЧНЫЙ"), ("", "Срок продлевают письменно."))),
    ("term", rows(("3", "3. Договор заключён на срок проекта"), ("3.1", "3.1. Срок продлевают письменно."))),
    ("repairs", rows(("5", "5. Ремонт за счёт арендатора"), ("5.1", "5.1. Капитальный ремонт делает арендодатель."))),
])
def test_condition_is_never_dropped_as_a_title(key, items):
    found = field(items, key, "lease" if key == "repairs" else "other")
    assert items[0]["text"] in found["value"].split("\n")


def test_doubtful_title_still_marks_the_condition():
    items = rows(("3", "3. Срок"), ("3.1", "3.1. Договор действует до 31.12.2026."))
    items[0]["quality"] = "needs_review"
    found = field(items, "term")
    assert found["value"] == items[1]["text"] and found["status"] == "unclear"


# --- Преамбула главнее строки подписи (аудит 25.12.2026) ---

FIRM = "Общество с ограниченной ответственностью «Ремонт», именуемое в дальнейшем «Подрядчик», в лице директора Орлова Петра Ильича, действующего на основании Устава"
SIGNED = ("Подрядчик: ООО «Ремонт», директор Орлов П. И.", "Заказчик: Белова А. С.")


@pytest.mark.parametrize("preamble", [
    f"Гражданка Белова Анна Сергеевна, паспорт 00 00 000000, именуемая в дальнейшем «Заказчик», с одной стороны, и {FIRM}, с другой стороны, заключили договор.",
    f"{FIRM}, с одной стороны, и гражданка Белова Анна Сергеевна, именуемая в дальнейшем «Заказчик», с другой стороны, заключили договор.",
    f"{FIRM}, и гражданка Белова Анна Сергеевна, именуемая в дальнейшем «Заказчик», заключили договор.",
])
def test_signature_line_does_not_hide_a_citizen_customer(preamble):
    text = spans("Договор подряда на ремонт квартиры", preamble, "1.1. Подрядчик выполняет ремонт.", *SIGNED)
    assert party_kind(text, "заказчик") == "citizen" and party_kind(text, "подрядчик") == "business"
    assert risks.variant_of("works", text) == "consumer"


def test_company_customer_with_the_same_signature_is_not_a_consumer():
    preamble = f"ООО «Склад», именуемое в дальнейшем «Заказчик», в лице директора Беловой Анны Сергеевны, с одной стороны, и {FIRM}, с другой стороны"
    text = spans("Договор подряда", preamble, "1.1. Подрядчик выполняет ремонт.", *SIGNED)
    assert party_kind(text, "заказчик") == "business" and risks.variant_of("works", text) == "works"
    # Преамбула ничего не говорит о стороне: остаётся строка подписи.
    assert party_kind(spans("Договор подряда", "Заказчик: Белова Анна Сергеевна"), "заказчик") == "citizen"
    assert party_kind(spans("Договор подряда", *SIGNED), "заказчик") == ""
