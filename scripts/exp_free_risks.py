"""Опыт: риски ищет модель по целому договору, без списка тем, а затем та же модель отдельным вызовом проверяет каждое замечание.

Код сверяет только цитату и номер пункта. Это не часть приложения. Запросы и схемы, которые вошли в программу (find_prompt, check_prompt),
лежат в punkt_v2/more_risks.py, скрипт берёт их оттуда. Итог: reports/free_risks_2026-12-27.md.

  python scripts/exp_free_risks.py find  --set sides            # первый проход: свободный список замечаний
  python scripts/exp_free_risks.py check --set sides --how claim # проверка: claim | blind | list
  python scripts/exp_free_risks.py check --set sides --how weigh # проверка места без слов замечания и без стороны (weighlist: списком)
  python scripts/exp_free_risks.py both --set sides             # один вызов на договор сразу за обе стороны (parts: длинный договор частями)
  python scripts/exp_free_risks.py recheck --set sides          # каждое условие из both или parts проверяется отдельным вызовом
  python scripts/exp_free_risks.py topics --set sides           # «Пункт» как сейчас, для сравнения

Ответы лежат по файлу на вызов в .runtime/free_risks: готовое второй раз не оплачивается. Потолок и учёт расходов свои.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, create_model

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
import types_sets  # noqa: E402
from punkt_v2.more_risks import (BOTH, CHECK, NOBODY, PLACE, SYSTEM, check_prompt, condition_fields, condition_schema, find_prompt,  # noqa: E402
                                  locate, plain, strict)

RUNS = ROOT / ".runtime" / "free_risks"
LEDGER = RUNS / "spending.sqlite3"
MODEL = "qwen3.5-9b"
FIND_LIMIT, CHECK_LIMIT, LIST_LIMIT = 8000, 1200, 8000  # предел ответа в токенах
PORTION = 6  # сколько условий в одном вызове weighlist
WORDS = {"employee": "работник", "employer": "работодатель", "client": "заказчик", "provider": "исполнитель",
         "buyer": "покупатель", "seller": "поставщик", "tenant": "арендатор", "landlord": "арендодатель"}
WORKS = {"client": "заказчик", "provider": "подрядчик"}
HIRE = {"tenant": "наниматель", "landlord": "наймодатель"}
SETS = {"sides": "risks_sides.json", "vyd": "risks_sides_test.json", "holdout": "holdout_risks.json", "long": ""}

# Тот же запрос, что в сравнении с обычной нейросетью: его не подбирали.
FIND = ("Вот договор. Я {side} по этому договору. Найди в нём все условия, которые для меня невыгодны или рискованны. Дай пронумерованный "
        "список, по одному условию в пункте. Для каждого напиши номер пункта договора, точную цитату из договора и коротко, чем это мне "
        "грозит. Если таких условий нет, так и скажи.\n\nДОГОВОР:\n{text}")

# --- Договоры --------------------------------------------------------------------

# Открытые договоры и шаблоны подлиннее, все настроечные: на них видно, хватает ли одного вызова на длинный договор.
LONG = {"data/lease/txt/murmansk_arenda_zhilogo_2025.txt": "lease", "data/lease/txt/murmansk_arenda_nezhilogo_2024.txt": "lease",
        "data/lease/txt/belogorsk_kommercheskij_najm_2025.txt": "lease", "data/labor/txt/git27_obrazec_td_habarovsk.txt": "employment",
        "data/labor/txt/rostrud_td_bessrochnyj.txt": "employment", "data/goszakupki/interim/txt/44_ventilyaciya_usloviya.txt": "services"}
CODES = {"employment": ("employee", "employer"), "lease": ("tenant", "landlord"), "services": ("client", "provider")}


def documents(name: str, docs=()) -> list[dict]:
    """[{doc, path, type, text, sides: {код: слово}}]. Из sides_test берутся только выдуманные договоры."""
    if name == "long":
        return [{"doc": Path(p).stem, "path": p, "type": t, "text": text, "sides": {c: words.get(c, WORDS[c]) for c in CODES[t]}}
                for p, t in LONG.items() if not docs or Path(p).stem in docs
                for text in [(ROOT / p).read_text(encoding="utf-8-sig").strip()]
                for words in [HIRE if t == "lease" and re.search("наймодател", text, re.I) else {}]]
    data = json.loads((ROOT / "data" / "eval" / SETS[name]).read_text(encoding="utf-8-sig"))
    found = []
    for entry in data["docs"]:
        path = ROOT / entry["doc"]
        if name == "vyd" and not path.stem.startswith("vyd_") or docs and path.stem not in docs:
            continue
        own = WORKS if entry["type"] == "works" else {}
        if path.suffix == ".txt":
            text = path.read_text(encoding="utf-8-sig").strip()
        else:
            from eval_answers import load_document
            text = load_document(entry["doc"])[1]
        if entry["type"] == "lease" and re.search("наймодател", text, re.I):
            own = HIRE
        if path.stem == "podr_skvazhina":
            own = {**own, "client": "заказчица"}
        sides = {code: own.get(code, WORDS[code]) for code in dict.fromkeys(i["party"] for i in entry["items"])}
        found.append({"doc": path.stem, "path": entry["doc"], "type": entry["type"], "text": text, "sides": sides})
    return found


# --- Разбор свободного ответа и сверка цитаты (правила как в сравнении) -----------------

ITEM = re.compile(r"^\s{0,3}(?:#{1,6}\s*)?(?:\*\*)?\s*(\d{1,2})[.)](?!\d)")
TAIL = re.compile(r"^\s*(?:-{3,}|#{1,6}\s|\**(?:итог|вывод|рекоменд|общ|что делать|если хотите|важно|примечан))", re.I)


def split_findings(text: str) -> list[str]:
    lines, starts, want = text.splitlines(), [], 1
    for index, line in enumerate(lines):
        if (match := ITEM.match(line)) and int(match[1]) == want:
            starts.append(index)
            want += 1
    parts = []
    for start, end in zip(starts, starts[1:] + [len(lines)]):
        cut = next((i for i in range(start + 1, end) if TAIL.match(lines[i])), end) if end == len(lines) else end
        parts.append("\n".join(lines[start:cut]).strip())
    return parts


def norm(text: str) -> str:
    return plain(text)[0].strip(" .,;:-")


def verbatim(quote: str, text: str) -> bool:
    return locate(quote, text) is not None


def clause_exists(number: str, text: str) -> bool:
    number = number.strip(" .").removeprefix("п.").strip(" .")
    return bool(number) and bool(re.search(rf"^\s*(?:п\.\s*|пункт\s+)?{re.escape(number)}(?:[.)]|\s)", text, re.M))


# --- Вызовы ------------------------------------------------------------------------

class Calls:
    """Вызов модели с сохранением: один файл на вызов, готовый и с тем же запросом второй раз не посылается."""

    def __init__(self, max_rub: float):
        from punkt_v2.models import read_dotenv_value
        key = read_dotenv_value("AITUNNEL_KEY", ENV)
        if not key:
            sys.exit("Нет ключа AITUNNEL_KEY.")
        self.models = {limit: types_sets.cloud_model("aitunnel", MODEL, ledger=LEDGER, max_rub=max_rub, max_tokens=limit, key=key)
                       for limit in (FIND_LIMIT, CHECK_LIMIT)}
        self.app = types_sets.cloud_model("aitunnel", MODEL, ledger=LEDGER, max_rub=max_rub, key=key)  # пределы приложения, для topics

    def get(self, folder: str, name: str, prompt: str, schema: type[BaseModel] | None = None, limit: int = CHECK_LIMIT) -> dict:
        path = RUNS / folder / f"{name}.json"
        shape = json.dumps(schema.model_json_schema(), ensure_ascii=False) if schema else ""
        digest = hashlib.sha256(f"{SYSTEM if schema else ''}\n{prompt}\n{shape}\n{limit}".encode()).hexdigest()
        if path.is_file() and (saved := json.loads(path.read_text(encoding="utf-8")))["request"] == digest:
            return saved
        model, started, calls = self.models[limit], time.monotonic(), 0
        usage = {"input_tokens": 0, "output_tokens": 0}
        answer, error = None, None
        for _ in range(2):  # второй раз только при негодном по схеме ответе
            calls += 1
            try:
                if schema:
                    answer = model.answer(schema, SYSTEM, prompt).model_dump()
                    used = model.last_usage
                else:
                    from langchain_core.messages import HumanMessage
                    reply = model.chat.invoke([HumanMessage(prompt)])
                    answer, used = reply.content, reply.usage_metadata or {}
                    error = "length" if reply.response_metadata.get("finish_reason") == "length" else None
            except Exception as exc:  # noqa: BLE001: сбой одного вызова не должен остановить прогон
                error, used = getattr(exc, "code", type(exc).__name__), model.last_usage
            else:
                error = error if not schema else None
            for k in usage:
                usage[k] += int(used.get(k) or 0)
            if answer is not None or error not in ("model_schema_invalid", "model_output_truncated", "model_unexpected_tool_call", "model_no_raw_message"):
                break
        saved = {"request": digest, "answer": answer, "error": error, "calls": calls, "seconds": round(time.monotonic() - started, 1), **usage}
        if answer is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(saved, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        else:
            print(f"  {folder}/{name}: {error}", flush=True)
        return saved


ENV = ROOT / ".env"


# --- Проверка замечания ---------------------------------------------------------------

def claim_schema(sides: list[str]) -> type[BaseModel]:
    return strict("Check", **condition_fields(sides),
                  matches=(Literal["да", "нет"], Field(description="Замечание верно передаёт условие: есть ли в договоре то, что в нём сказано, и та ли сторона теряет.")),
                  usual=(Literal["обычное", "хуже обычного"], Field(description="Обычное ли это условие для таких договоров или оно заметно хуже обычного для стороны из worse_for.")),
                  why=(str, Field(description="Одно-два предложения простыми словами: чем условие грозит стороне из worse_for. Без ссылок на законы.")),
                  verdict=(Literal["оставить", "убрать"], Field(description="оставить: замечание верное и о заметном риске для той стороны, для которой написано; иначе убрать.")))


CLAIM = ("Договор:\n{text}\n\nСтороны договора: {a} и {b}. Кто-то проверил договор для стороны «{side}» и написал замечание ниже. Замечание могло "
         "получиться неверным: условия в договоре нет, перепутано, кто платит или теряет, условие на самом деле выгодно стороне «{side}» или оно "
         "самое обычное. Проверь его по тексту договора и заполни поля по порядку.\n\nЗамечание:\n{finding}")


def ask_claim(calls: Calls, folder: str, name: str, doc: dict, side: str, finding: str) -> dict:
    a, b = doc["sides"].values()
    return calls.get(folder, name, CLAIM.format(text=doc["text"], a=a, b=b, side=side, finding=finding), claim_schema([a, b]))


def blind_schema(sides: list[str]) -> type[BaseModel]:
    return strict("Condition", **condition_fields(sides),
                  why=(str, Field(description="Одно-два предложения простыми словами: чем условие грозит стороне из worse_for. Без ссылок на законы. Для «никто» пусто.")),
                  usual=(Literal["обычное", "хуже обычного"], Field(description="Обычное ли это условие для таких договоров или оно заметно хуже обычного для стороны из worse_for.")))


def place_of(finding: str) -> str:
    """Место условия без слов о вреде: номер пункта и цитата. По словам замечания модель угадывала бы, что от неё хотят."""
    quotes = ["".join(q) for q in re.findall(r"«((?:[^«»]|«[^«»]*»)+)»|“([^”]+)”|\"([^\"\n]+)\"", finding)]
    quotes = [q.strip() for q in quotes if len(q.split()) >= 4]
    rest = finding
    for quote in quotes:
        rest = rest.replace(quote, " ")
    numbers = re.findall(r"(?:п\.|пункт\w*|№)\s*(?:договора)?\W{0,6}(\d{1,2}(?:\.\d{1,2}){0,2})", rest, re.I) or re.findall(r"(?<![\d.,])\d{1,2}\.\d{1,2}(?:\.\d{1,2})?(?![\d%])", rest)
    where = f"пункт {', '.join(dict.fromkeys(numbers[:2]))}" if numbers else "пункт не назван"
    return f"{where}, цитата: «{quotes[0]}»" if quotes else f"{where}. {finding}"


def ask_blind(calls: Calls, folder: str, name: str, doc: dict, side: str, finding: str) -> dict:
    a, b = doc["sides"].values()
    return calls.get(folder, name, check_prompt(doc["text"], [a, b], place_of(finding)), blind_schema([a, b]))


LIST = CLAIM.replace("написал замечание ниже. Замечание могло получиться неверным", "написал замечания ниже. Часть из них могла получиться неверной").replace(
    "Проверь его по тексту договора и заполни поля по порядку.\n\nЗамечание:\n{finding}",
    "Проверь каждое по тексту договора и заполни поля по порядку, по одной записи на каждое замечание.\n\nЗамечания:\n{finding}")


def ask_list(calls: Calls, folder: str, name: str, doc: dict, side: str, findings: list[str]) -> dict:
    a, b = doc["sides"].values()
    one = claim_schema([a, b])
    item = create_model("CheckItem", __base__=one, number=(int, Field(description="Номер замечания.")))
    return calls.get(folder, name, LIST.format(text=doc["text"], a=a, b=b, side=side, finding="\n\n".join(findings)),
                     strict("Checks", checks=(list[item], ...)), LIST_LIMIT)


def ask_weigh(calls: Calls, folder: str, name: str, doc: dict, place: str) -> dict:
    a, b = doc["sides"].values()
    return calls.get(folder, name, check_prompt(doc["text"], [a, b], place), condition_schema([a, b]))


WEIGH_LIST = CHECK.replace("Разбери одно условие этого договора и определи, кому оно невыгодно.",
                           "Разбери каждое условие из списка и определи, кому оно невыгодно.").replace(
    "Заполни поля по порядку.\n\nУсловие: {place}", "Заполни поля по порядку, по одной записи на каждое условие.\n\nУсловия:\n{place}")


def ask_weigh_list(calls: Calls, folder: str, name: str, doc: dict, places: list[str]) -> dict:
    a, b = doc["sides"].values()
    return calls.get(folder, name, WEIGH_LIST.format(text=doc["text"], a=a, b=b, place="\n".join(f"{n}. {p}" for n, p in enumerate(places, 1))),
                     condition_schema([a, b], many=True), LIST_LIMIT)


def ask_both(calls: Calls, folder: str, name: str, doc: dict) -> dict:
    a, b = doc["sides"].values()
    return calls.get(folder, name, find_prompt(doc["text"], [a, b]), condition_schema([a, b], many=True), LIST_LIMIT)


PART_CHARS = 6000
PART_NOTE = ("\n\nДоговор длинный, поэтому сейчас ищи такие условия только в этой его части, а остальной текст используй, чтобы верно понять "
             "смысл:\n{part}")


def parts_of(text: str) -> list[str]:
    """Части договора примерно по PART_CHARS знаков, граница проходит по строке."""
    count, parts, size = -(-len(text) // PART_CHARS), [[]], 0
    for line in text.splitlines():
        if size > len(text) / count and len(parts) < count:
            parts.append([])
            size = 0
        parts[-1].append(line)
        size += len(line) + 1
    return ["\n".join(p) for p in parts]


def ask_part(calls: Calls, folder: str, name: str, doc: dict, part: str) -> dict:
    a, b = doc["sides"].values()
    prompt = find_prompt(doc["text"], [a, b]) + (PART_NOTE.format(part=part) if part != doc["text"] else "")
    return calls.get(folder, name, prompt, condition_schema([a, b], many=True), LIST_LIMIT)


def place_key(place: str) -> str:
    return hashlib.sha256(norm(place).encode()).hexdigest()[:12]


def places_of(options, doc: dict, rep: int) -> list[str]:
    """Места из замечаний для обеих сторон, каждое один раз: ответ проверки от выбранной стороны не зависит."""
    found = [place_of(f) for code in doc["sides"] for f in split_findings(found_text(options, doc["doc"], code, rep))]
    return list({place_key(p): p for p in found}.values())


# --- Прогоны ---------------------------------------------------------------------

def pairs(options) -> list[tuple[dict, str, str, int]]:
    return [(doc, code, word, rep) for rep in options.rep for doc in documents(options.set, options.docs) for code, word in doc["sides"].items()]


def found_text(options, doc: str, code: str, rep: int) -> str:
    return json.loads((RUNS / options.set / "find" / f"{doc}__{code}__{rep}.json").read_text(encoding="utf-8"))["answer"]


def run_find(options, calls: Calls) -> None:
    def one(job):
        doc, code, word, rep = job
        return calls.get(f"{options.set}/find", f"{doc['doc']}__{code}__{rep}", FIND.format(side=word, text=doc["text"]), limit=FIND_LIMIT)
    with ThreadPoolExecutor(options.workers) as pool:
        report(list(pool.map(one, pairs(options))))


def run_both(options, calls: Calls) -> None:
    jobs = [(doc, rep) for rep in options.rep for doc in documents(options.set, options.docs)]
    with ThreadPoolExecutor(options.workers) as pool:
        report(list(pool.map(lambda j: ask_both(calls, f"{options.set}/both", f"{j[0]['doc']}__{j[1]}", j[0]), jobs)))


def run_topics(options, calls: Calls) -> None:
    """«Пункт» как сейчас: темы, поиск e5 и проверки приложения. Ответ модели один на договор, сторону применяет код."""
    from eval_risks import load
    from punkt_v2.model_boundary import OpenDataRegistry
    from punkt_v2.risks import extract_risks, for_side, side_names
    docs = documents(options.set, options.docs)
    gold = {"docs": [{"doc": d["path"], "type": d["type"], "party": next(iter(d["sides"])), "topics": []} for d in docs]}
    loaded, retriever, keep = load(gold, "e5", options.workers)
    registry = OpenDataRegistry.from_dirs()

    def one(job):
        doc, (entry, document, rules), rep = job
        path, started = RUNS / options.set / "topics" / f"{doc['doc']}__{rep}.json", time.monotonic()
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
        result = extract_risks(document, calls.app, retriever=retriever, registry=registry, rules_findings=rules["findings"], profile=doc["type"])
        names = list(side_names(result.profile, result.variant))
        shown = {code: [{k: t[k] for k in ("topic", "title", "why", "question", "clauses", "reason")}
                        for t in for_side(result.answers, result.topic_map, names, code) if t["shown"]] for code in doc["sides"]}
        saved = {"answer": shown, "error": ", ".join(result.errors) or None, "calls": result.calls, "input_tokens": result.input_tokens,
                 "output_tokens": result.output_tokens, "seconds": round(time.monotonic() - started, 1)}
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(saved, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        return saved

    with ThreadPoolExecutor(options.workers) as pool:
        report(list(pool.map(one, [(d, l, rep) for rep in options.rep for d, l in zip(docs, loaded)])))
    keep.cleanup()


def run_parts(options, calls: Calls) -> None:
    jobs = [(doc, part, f"{doc['doc']}__{rep}__{n}") for rep in options.rep for doc in documents(options.set, options.docs)
            for n, part in enumerate(parts_of(doc["text"]))]
    with ThreadPoolExecutor(options.workers) as pool:
        report(list(pool.map(lambda j: ask_part(calls, f"{options.set}/parts", j[2], j[0], j[1]), jobs)))


def listed(options, doc: dict, rep: int) -> list[dict]:
    """Условия одного договора из both или parts, которые прошли сверку кодом: цитата и пункт есть в договоре, повтор пункта убран."""
    files = sorted((RUNS / options.set / options.source).glob(f"{doc['doc']}__{rep}*.json"))
    found = {}
    for item in (i for f in files for i in json.loads(f.read_text(encoding="utf-8"))["answer"]["items"]):
        if (item["usual"] != "обычное" and item["worse_for"] != NOBODY and verbatim(item["quote"], doc["text"])
                and clause_exists(re.split(r"[\s,]", item["clause"].strip(" .п"))[0], doc["text"])):
            found.setdefault((item["clause"].strip(" .п"), item["worse_for"]), item)
    return list(found.values())


def run_recheck(options, calls: Calls) -> None:
    """Вторая проверка: каждое найденное условие той же модели отдельным вызовом, без первого вывода."""
    jobs = []
    for rep in options.rep:
        for doc in documents(options.set, options.docs):
            for item in listed(options, doc, rep):
                place = PLACE.format(clause=item["clause"], quote=item["quote"])
                jobs.append((calls, f"{options.set}/{options.source}_weigh", f"{doc['doc']}__{rep}__{place_key(place)}", doc, place))
    with ThreadPoolExecutor(options.workers) as pool:
        report(list(pool.map(lambda j: ask_weigh(*j), jobs)))


def run_check(options, calls: Calls) -> None:
    if options.how.startswith("weigh"):
        return run_weigh(options, calls)
    folder, jobs = f"{options.set}/{options.how}", []
    for doc, code, word, rep in pairs(options):
        findings = split_findings(found_text(options, doc["doc"], code, rep))
        if options.how == "list":
            if findings:
                jobs.append((ask_list, f"{doc['doc']}__{code}__{rep}", doc, word, findings))
        else:
            ask = {"claim": ask_claim, "blind": ask_blind}[options.how]
            jobs += [(ask, f"{doc['doc']}__{code}__{rep}__{n}", doc, word, f) for n, f in enumerate(findings, 1)]
    with ThreadPoolExecutor(options.workers) as pool:
        report(list(pool.map(lambda j: j[0](calls, folder, *j[1:]), jobs)))


def run_weigh(options, calls: Calls) -> None:
    folder, jobs = f"{options.set}/{options.how}", []
    for rep in options.rep:
        for doc in documents(options.set, options.docs):
            places = places_of(options, doc, rep)
            if options.how == "weigh":
                jobs += [(ask_weigh, f"{doc['doc']}__{rep}__{place_key(p)}", doc, p) for p in places]
            else:  # порциями: длинный ответ модель чаще обрывает и путает
                jobs += [(ask_weigh_list, f"{doc['doc']}__{rep}__{n}", doc, places[n:n + PORTION]) for n in range(0, len(places), PORTION)]
    with ThreadPoolExecutor(options.workers) as pool:
        report(list(pool.map(lambda j: j[0](calls, folder, *j[1:]), jobs)))


def report(results: list[dict]) -> None:
    total = {k: sum(r[k] for r in results) for k in ("calls", "input_tokens", "output_tokens", "seconds")}
    print(f"вызовов {total['calls']}, вход {total['input_tokens']}, выход {total['output_tokens']}, секунд подряд {total['seconds']:.0f}, "
          f"без ответа {sum(r['answer'] is None for r in results)}, обрезано {sum(r['error'] == 'length' for r in results)}; "
          f"в учёте {types_sets.EvalSpending(LEDGER, 1).state()['spent_rub']} ₽")


def main() -> None:
    global ENV
    types_sets.start_script()
    from punkt_v2.settings import ensure_reading_font
    ensure_reading_font()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("step", choices=("topics", "find", "both", "parts", "recheck", "check"))
    parser.add_argument("--set", choices=tuple(SETS), default="sides")
    parser.add_argument("--open-test", action="store_true", help="разрешить закрытый набор holdout")
    parser.add_argument("--how", choices=("claim", "blind", "list", "weigh", "weighlist"), default="claim")
    parser.add_argument("--source", choices=("both", "parts"), default="both", help="чьи условия перепроверяет recheck")
    parser.add_argument("--docs", nargs="*", default=[])
    parser.add_argument("--rep", nargs="*", type=int, default=[1])
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--max-rub", type=float, default=100.0)
    parser.add_argument("--env", type=Path, default=ENV, help="файл .env с ключом, если он лежит не в корне")
    options = parser.parse_args()
    if options.set == "holdout" and not options.open_test:
        sys.exit("Закрытый набор открывают на готовых вариантах, с флагом --open-test.")
    ENV = options.env
    {"topics": run_topics, "find": run_find, "both": run_both, "parts": run_parts, "recheck": run_recheck, "check": run_check}[options.step](options, Calls(options.max_rub))


if __name__ == "__main__":
    main()
