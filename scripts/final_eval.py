"""Итоговый замер одной командой: части по важности, общий потолок, продолжение после обрыва, сводка.

Запуск из корня репозитория (окружение punkt/.venv):
    python scripts/final_eval.py plan                          # план и оценка расхода, без сети
    python scripts/final_eval.py balance                       # баланс AITunnel, бесплатно
    python scripts/final_eval.py probe --max-rub 25            # один вопрос модели и судье: цена и usage.cost_rub
    python scripts/final_eval.py run --max-rub 25 --open-test  # весь замер; прервали: та же команда продолжит
    python scripts/final_eval.py probe --provider ollama       # один вопрос на этом компьютере и прогноз времени
    python scripts/final_eval.py run --provider ollama --max-hours 6 --parts answers_types_dev,answers_old_dev
    python scripts/final_eval.py probe --provider server       # чужая модель: адрес и ключ в PUNKT_EVAL_* (eval_server.py)
    python scripts/final_eval.py run --provider server --workers 4   # её замер на настроечных договорах

Как устроено:
- часть = запуск готового скрипта (eval_answers, eval_risks, eval_sides, eval_fields, eval_meaning) отдельным процессом;
- две очереди идут одновременно: в одной части с поиском e5 (модель поиска занимает память, поэтому процесс
  всегда один), в другой судья. Внутри части несколько запросов к облаку идут параллельно;
- деньги: у замера свой учёт и потолок (--max-rub), расходы приложения сюда не входят. Часть начинается, только
  если на неё и на все более важные незаконченные части хватает по верхней оценке. Иначе она откладывается:
  половина набора ничего не говорит, а деньги на неё уже ушли бы. Для Ollama и своего сервера вместо денег часы (--max-hours);
- до пробы и после замера читается баланс AITunnel: это настоящая сумма, с ней сверяется учёт;
- ответы модели лежат в кэше папки замера: повторный запуск платит только за то, чего нет;
- сбой сети или облака не считается ошибкой модели: часть повторяется, а что не получено, названо в сводке;
- часть test новых типов запускается только с --open-test и после своей части dev. У своего сервера без этого
  флага закрыты все части test: модели сравнивают на настроечных договорах;
- закрытый набор 25.12 (data/eval/holdout_*.json) в обычный замер не входит. Его части называют явно, --parts holdout
  это все четыре, и нужен --open-test. Метка, папка кэша и учёт у него свои:
    python scripts/final_eval.py run --parts holdout --open-test --tag holdout --max-rub 35
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import httpx  # noqa: E402

import eval_server  # noqa: E402
import types_sets  # noqa: E402
from eval_answers import KIND_TITLES  # noqa: E402
from eval_meaning import JUDGE_MAX_TOKENS  # noqa: E402

from punkt_v2.cloud_guard import ESTIMATE_MARGIN  # noqa: E402
from punkt_v2.jobs import FIELDS_DEADLINE_SECONDS  # noqa: E402
from punkt_v2.locking import DataDirectoryLock  # noqa: E402
from punkt_v2.models import CLOUDS, MAX_OUTPUT_TOKENS, read_dotenv_value  # noqa: E402
from punkt_v2.settings import DEFAULT_OLLAMA_TIMEOUT  # noqa: E402

REPORTS = ROOT / "reports"
ARCHIVE = ROOT / "ARCHIVE.json"  # есть только в архиве для сокомандника (make_team_archive.py): git там нет
MODEL, LOCAL_MODEL, JUDGE = "qwen3.5-9b", "qwen3.5:9b", "gpt-5.4-mini"
# Нижняя граница: каталог api.aitunnel.ru/public/aitunnel/models, 23.12.2026. Верхняя: цена из
# punkt_v2/settings.py (самая высокая из увиденных) и запас на повторы.
CATALOG_RUB = {MODEL: (8.6, 12.6), JUDGE: (150, 900)}
RESERVE = 1.2
# Самый большой запрос каждой модели на dev, байт с запасом, и предел ответа. По ним видно, какой резерв
# ворота (cloud_guard.worst_case_rub) потребуют на один вызов: последним вызовам части его должно хватить.
LARGEST_CALL = {MODEL: (45_000, MAX_OUTPUT_TOKENS), JUDGE: (12_000, JUDGE_MAX_TOKENS)}
PROBE_ID = "guard_damage"  # часть dev, ответ в договоре есть
SIDES_SETS = {"dev": ROOT / "data" / "eval" / "risks_sides.json", "test": ROOT / "data" / "eval" / "risks_sides_test.json"}
ATTEMPTS = 3               # сколько раз запускать часть, если ответы сорвали сеть или облако
RETRY_PAUSE = 30.0
REPORT_EVERY = 15.0        # как часто печатать ход, с
LONGEST_PROMPT = 6600      # токенов: самая большая группа рисков на dev, 22 616 знаков по 0,29 токена
OLLAMA_WAIT = 1800.0       # сколько ждать первого слова на пробе: предел приложения измеряем, а не применяем


@dataclass(frozen=True)
class Part:
    """Часть замера. Порядок в PARTS и есть порядок важности."""

    name: str
    title: str
    kind: str           # answers | risks | sides | fields | meaning
    calls: int
    tokens: tuple[int, int]  # ввод и вывод: замеры 13.12 и 23.12, для остального по длине промптов
    split: str = ""     # dev | test; пусто: набор без деления
    types: bool = False
    after: str = ""     # без какой части эта не имеет смысла
    file: str = ""      # свой файл набора из data/eval: часть закрытого набора, запускается только по имени

    @property
    def model(self) -> str:
        return JUDGE if self.kind == "meaning" else MODEL

    def rub(self) -> tuple[float, float]:
        """От и до: по каталогу; по цене ворот с запасом."""
        top = types_sets.price_of("aitunnel", self.model)
        low, high = CATALOG_RUB[self.model], (top.input_rub * RESERVE, top.output_rub * RESERVE)
        return tuple(sum(t * p for t, p in zip(self.tokens, price)) / 1e6 for price in (low, high))

    def call_reserve(self) -> float:
        """Сколько ₽ ворота займут под самый большой вызов части (на деле он дешевле в несколько раз)."""
        (size, output), price = LARGEST_CALL[self.model], types_sets.price_of("aitunnel", self.model)
        return (size * price.input_rub + output * price.output_rub) / 1e6 * ESTIMATE_MARGIN


PARTS = (
    Part("answers_types_dev", "Вопросы, новые типы, dev", "answers", 18, (34_800, 2_000), "dev", True),
    Part("answers_types_test", "Вопросы, новые типы, test", "answers", 12, (23_200, 1_300), "test", True, "answers_types_dev"),
    Part("risks_types_dev", "Риски, новые типы, dev", "risks", 36, (158_600, 10_800), "dev", True),
    Part("risks_types_test", "Риски, новые типы, test", "risks", 21, (92_700, 6_300), "test", True, "risks_types_dev"),
    # Две стороны одного договора дают один и тот же запрос рисков: второй ответ берётся из кэша.
    Part("sides_dev", "Стороны договора, dev", "sides", 69, (159_000, 15_600), "dev", True),
    Part("sides_test", "Стороны договора, test", "sides", 69, (159_000, 15_600), "test", True, "sides_dev"),
    Part("fields_types_dev", "Условия, новые типы, dev", "fields", 36, (125_000, 9_400), "dev", True),
    Part("fields_types_test", "Условия, новые типы, test", "fields", 21, (73_000, 5_500), "test", True, "fields_types_dev"),
    Part("risks_old", "Риски, трудовые и услуги", "risks", 66, (235_900, 16_600)),
    Part("answers_old_dev", "Вопросы, трудовые и услуги, dev", "answers", 37, (73_800, 4_000), "dev"),
    Part("answers_old_test", "Вопросы, трудовые и услуги, test", "answers", 24, (47_400, 2_600), "test"),
    Part("meaning_types_test", "Смысл ответов, новые типы, test", "meaning", 18, (12_500, 620), "test", True, "answers_types_test"),
    Part("meaning_types_dev", "Смысл ответов, новые типы, dev", "meaning", 30, (20_900, 1_040), "dev", True, "answers_types_dev"),
    Part("meaning_old_test", "Смысл ответов, трудовые и услуги, test", "meaning", 38, (26_500, 1_310), "test", False, "answers_old_test"),
    Part("meaning_old_dev", "Смысл ответов, трудовые и услуги, dev", "meaning", 58, (41_200, 2_000), "dev", False, "answers_old_dev"),
    Part("fields_old", "Условия, трудовые и услуги", "fields", 44, (129_300, 11_500)),
    # Закрытый набор: длина запросов измерена на подставной модели, токены по отношению «знаки к токенам» из замеров 25.12.
    Part("holdout_answers", "Закрытый набор 25.12: вопросы", "answers", 60, (144_000, 6_800), "test", True, file="holdout_questions"),
    Part("holdout_sides", "Закрытый набор 25.12: риски за стороны", "sides", 36, (125_000, 12_000), "test", True, file="holdout_risks"),
    Part("holdout_fields", "Закрытый набор 25.12: условия", "fields", 36, (105_000, 9_000), "test", True, file="holdout_fields"),
    Part("holdout_meaning", "Закрытый набор 25.12: смысл ответов", "meaning", 112, (76_000, 4_000), "test", True, "holdout_answers", "holdout_questions"),
)
HOLDOUT = "holdout"  # --parts holdout: все части закрытого набора; так же по умолчанию называется метка


def model_of(options) -> str:
    """Имя модели, которую меряем, как его знает поставщик."""
    return {"ollama": LOCAL_MODEL, "server": options.server_model}.get(options.provider, MODEL)


def cache_dir(options) -> Path:
    """Кэш ответов. У своего сервера свой на каждый способ выключить рассуждения: это другие ответы, а в ключ кэша он не входит."""
    return options.run_dir / ("cache_" + options.choice[eval_server.THINKING_NAME] if options.choice else "cache")


def report_path(part: Part, options) -> Path:
    """Куда скрипт части пишет JSON (имена собирают сами скрипты)."""
    if part.kind in ("answers", "meaning"):
        model = answers_name(options)
        middle = f"{part.file or 'types'}_{part.split}_{options.tag}" if part.types else f"{part.split}_{options.tag}"
        return REPORTS / f"{part.kind}_eval_{model}_e5_{middle}.json"
    model = re.sub(r"[^\w.-]+", "_", f"{options.provider}:{model_of(options)}")
    if part.kind == "sides":
        return REPORTS / f"sides_eval_{model}_{sides_set(part).stem}_{options.tag}.json"
    return REPORTS / f"{part.kind}_eval_{model}{f'_{part.file or "types"}_{part.split}' if part.types else ''}_{options.tag}.json"


def sides_set(part: Part) -> Path:
    return types_sets.EVAL / f"{part.file}.json" if part.file else SIDES_SETS[part.split]


def answers_name(options) -> str:
    """Начало имени отчёта eval_answers.py: у облака без приставки."""
    return eval_server.file_name(model_of(options) if options.provider == "aitunnel" else f"{options.provider}_{model_of(options)}")


def summary_path(options) -> Path:
    owner = {"aitunnel": "", "ollama": "ollama_"}.get(options.provider, answers_name(options) + "_")
    return REPORTS / f"final_eval_{owner}{options.tag}.md"


def command(part: Part, options) -> list[str]:
    cloud, folder = options.provider == "aitunnel", options.run_dir
    shared = ["--cache", cache_dir(options), "--ledger", folder / "spending.sqlite3", "--max-rub", options.max_rub]
    if part.kind == "meaning":
        source = next(p for p in PARTS if p.name == part.after)
        return line("eval_meaning.py", "--run", report_path(source, options), "--judge", JUDGE, "--workers", 4, *shared)
    shared += ["--index-dir", folder / "e5"] + ([] if cloud else ["--timeout", options.timeout])
    chosen = (["--file", types_sets.EVAL / f"{part.file}.json"] if part.file else ["--set", "types"] if part.types else []) + (["--split", part.split] if part.split else [])
    if part.kind == "answers":
        tag = options.tag if part.types else f"{part.split}_{options.tag}"
        return line("eval_answers.py", "--provider", "dev_cloud" if cloud else options.provider, "--model", model_of(options),
                    "--workers", {"aitunnel": 6, "ollama": 1}.get(options.provider, options.workers), "--tag", tag, *chosen, *shared)
    if part.kind == "sides":
        chosen = ["--file", sides_set(part)] + (["--open-test"] if part.split == "test" else [])
    return line(f"eval_{part.kind}.py", "--model", f"{options.provider}:{model_of(options)}",
                "--workers", {"aitunnel": 4, "ollama": 1}.get(options.provider, options.workers), "--tag", options.tag, *chosen, *shared)


def line(script: str, *args) -> list[str]:
    return [sys.executable, str(ROOT / "scripts" / script), *map(str, args)]


# --- Папка замера: состояние, расход, время ----------------------------------------

def code_version() -> str:
    """Коммит и отпечаток несохранённых правок: другой код, и законченные части считаются заново (через кэш)."""
    if ARCHIVE.is_file():
        return json.loads(ARCHIVE.read_text(encoding="utf-8"))["commit"] + "-архив"
    def git(*args: str) -> bytes:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=False).stdout
    changed = git("diff", "HEAD", "--", "app", "punkt_v2", "scripts", "data")
    return git("rev-parse", "--short", "HEAD").decode().strip() + (
        "+" + hashlib.sha256(changed).hexdigest()[:8] if changed else "")


class State:
    """state.json папки замера: что сделано, за сколько и на каком коде."""

    def __init__(self, folder: Path, version: str):
        self.path = folder / "state.json"
        self.data = json.loads(self.path.read_text(encoding="utf-8")) if self.path.is_file() else {}
        if self.data.get("code") != version:
            self.data = {"code": version, "parts": {}} | {k: v for k, v in self.data.items() if k in ("balance", "server")}
            if self.path.is_file():
                print("Код изменился с прошлого запуска: части посчитаются заново, одинаковые запросы возьмутся из кэша.")

    def part(self, name: str) -> dict:
        return self.data["parts"].setdefault(name, {"status": "pending", "spent": 0.0, "seconds": 0.0})

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")


def ledger_rows(folder: Path, model: str | None = None) -> list[tuple[str, float]]:
    """[(вид записи, ₽)] из учёта замера."""
    path = folder / "spending.sqlite3"
    if not path.is_file():
        return []
    db = sqlite3.connect(path, timeout=10)
    try:
        rows = db.execute("SELECT kind, micro_rub, model FROM calls ORDER BY id").fetchall()
    except sqlite3.OperationalError:  # файл есть, таблицы ещё нет
        return []
    finally:
        db.close()
    return [(kind, micro / 1e6) for kind, micro, name in rows if model in (None, name)]


def spent_rub(folder: Path, model: str | None = None) -> float:
    return sum(rub for _, rub in ledger_rows(folder, model))


def ollama_speed(folder: Path) -> dict | None:
    """Скорость этого компьютера по всем вызовам Ollama: токенов в секунду и самое долгое ожидание первого слова."""
    path = folder / "cache" / types_sets.OLLAMA_TIMES
    if not path.is_file():
        return None
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
    read, write = sum(r["prompt_eval"] for r in rows), sum(r["eval"] for r in rows)
    if not read or not write:
        return None
    return {"calls": len(rows), "read": sum(r["prompt_tokens"] for r in rows) / read,
            "write": sum(r["output_tokens"] for r in rows) / write, "load": max(r["load"] for r in rows),
            "first_word": max(r["load"] + r["prompt_eval"] for r in rows)}


# --- Бюджет: рубли в облаке, часы на своём компьютере и своём сервере ---------------

class Budget:
    """Сколько можно потратить и сколько нужно части по верхней оценке."""

    def __init__(self, options, state: State):
        self.options, self.state = options, state
        self.local, self.started = options.provider != "aitunnel", time.monotonic()  # local: без денег, считаем часы
        self.lanes = options.workers if options.provider == "server" else 1  # сколько вызовов идёт одновременно
        self.speed = {"ollama": lambda: ollama_speed(options.run_dir),
                      "server": lambda: state.data.get("server", {}).get("speed")}.get(options.provider, lambda: None)()
        self.limit = options.max_hours if self.local else options.max_rub
        self.unit = "ч" if self.local else "₽"

    def spent(self) -> float:
        return (time.monotonic() - self.started) / 3600 if self.local else spent_rub(self.options.run_dir)

    def high(self, part: Part) -> float:
        if self.local:
            if not self.speed:  # сервер не дал измерить скорость: останавливает только общий предел часов
                return 0.0
            return (part.tokens[0] / self.speed["read"] + part.tokens[1] / self.speed["write"]) / self.lanes / 3600 * RESERVE
        return part.rub()[1] * self.state.data.get("margin", 1.0)

    def need(self, part: Part) -> float:
        done = self.state.part(part.name)
        return max(0.0, self.high(part) - (done["seconds"] / 3600 if self.local else done["spent"]))

    def missing(self, part: Part, more_important: list[Part]) -> float:
        """Сколько не хватает, чтобы начать часть и не отобрать деньги у более важных. 0: хватает.

        Сверх верхней оценки нужен резерв одного вызова: без него ворота откажут последним вызовам
        части, хотя настоящих денег на них хватило бы."""
        spare = 0.0 if self.local else max(p.call_reserve() for p in [part, *more_important])
        return max(0.0, self.spent() + sum(map(self.need, [part, *more_important])) + spare - self.limit)


# --- Баланс AITunnel ---------------------------------------------------------------

def read_balance() -> float | None:
    """Баланс аккаунта, ₽ (aitunnel.ru/docs/api/balance). Не вызов модели, денег не стоит. Не прочитан: None.
    Ключ уходит только в заголовке запроса; печатается одно число."""
    cloud = CLOUDS["aitunnel"]
    try:
        with httpx.Client(trust_env=False, follow_redirects=False, timeout=15.0) as client:
            response = client.get(cloud.base_url + "/aitunnel/balance",
                                  headers={"Authorization": f"Bearer {read_dotenv_value(cloud.key_variable) or ''}"})
        if response.status_code != 200:
            say(f"баланс не прочитан: HTTP {response.status_code}")
            return None
        return float(response.json()["balance"])
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, KeyError, TypeError) as exc:
        say(f"баланс не прочитан: {type(exc).__name__}")  # без текста ошибки: в нём бывает запрос
        return None


def balance_before(state: State, folder: Path) -> None:
    """Запомнить баланс до первых трат; при продолжении замера точка отсчёта прежняя."""
    if "balance" in state.data or (rub := read_balance()) is None:
        return
    state.data["balance"] = {"rub": rub, "ledger": spent_rub(folder)}
    state.save()
    say(f"баланс до замера: {rub:.2f} ₽")


def balance_after(state: State, folder: Path) -> str:
    """Фраза о том, сколько списано на самом деле. Пустая: сравнить не с чем."""
    start = state.data.get("balance")
    if not start or (rub := read_balance()) is None:
        return ""
    text = (f"По балансу AITunnel списано {start['rub'] - rub:.2f} ₽ (было {start['rub']:.2f}, стало {rub:.2f}), "
            f"в учёте замера {spent_rub(folder) - start['ledger']:.2f} ₽.")
    say(text)
    return text


# --- Запуск ------------------------------------------------------------------------

def child_env(options) -> dict[str, str]:
    """options.choice: что выбрала проба своего сервера (способ ответа по схеме и выключения рассуждений)."""
    return os.environ | {"PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1", "TOKENIZERS_PARALLELISM": "false"} | options.choice


def last_progress(log: Path) -> str:
    found = re.findall(r"^(\S+ \d+/\d+)$", log.read_text(encoding="utf-8", errors="replace"), re.M) if log.is_file() else []
    return found[-1] if found else "готовится"


class Running:
    """Запущенная часть: процесс, журнал, расход её модели до старта."""

    def __init__(self, part: Part, options, attempt: int, port: int):
        self.part, self.options, self.attempt = part, options, attempt
        self.log = options.run_dir / "logs" / f"{part.name}.log"
        self.log.parent.mkdir(parents=True, exist_ok=True)
        self.before, self.started = spent_rub(options.run_dir, part.model), time.monotonic()
        with self.log.open("w", encoding="utf-8") as out:
            self.process = subprocess.Popen(command(part, options), cwd=ROOT, stdin=subprocess.DEVNULL, stdout=out,
                                            stderr=subprocess.STDOUT, env=child_env(options) | {types_sets.CHILD_VARIABLE: str(port)})

    def account(self, entry: dict) -> None:
        """Расход и время части. В каждой очереди одна часть, а модель у очереди своя, поэтому разница точная."""
        entry["spent"] = round(entry["spent"] + spent_rub(self.options.run_dir, self.part.model) - self.before, 4)
        entry["seconds"] = round(entry["seconds"] + time.monotonic() - self.started, 1)

    def tail(self, count: int = 12) -> str:
        return "\n".join("    " + x for x in self.log.read_text(encoding="utf-8", errors="replace").splitlines()[-count:])


def say(text: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {text}", flush=True)


def choose(lane: str, parts: list[Part], state: State, budget: Budget) -> Part | None:
    """Самая важная часть очереди, которую можно начать сейчас.

    Деньги держим для более важных частей, которые ещё могут состояться. Часть, на которую не хватает
    уже сейчас, или та, чья основа сорвалась, не состоится: менее важные она не задерживает."""
    unfinished: list[Part] = []
    for part in parts:
        status = state.part(part.name)["status"]
        base = state.part(part.after)["status"] if part.after else "done"
        if status == "pending":
            if budget.missing(part, []) or base not in ("done", "running", "pending"):
                continue
            mine = (part.kind == "meaning") == (lane == "judge")
            if mine and base == "done" and not budget.missing(part, unfinished):
                return part
        if status in ("pending", "running"):
            unfinished.append(part)
    return None


def run_parts(parts: list[Part], options, state: State, budget: Budget) -> None:
    """Две очереди (e5 и судья) до конца списка, денег или до неустранимого сбоя облака."""
    ledger = types_sets.EvalSpending(options.run_dir / "spending.sqlite3", options.max_rub)
    ledger.recount(("reserved", "unknown"))  # замок наш, частей ещё нет: резервы остались от прерванного замера
    running: dict[str, Running] = {}
    alive = socket.create_server(("127.0.0.1", 0))  # исчезнет вместе с этой программой, и части выйдут сами
    port = alive.getsockname()[1]
    stop, shown = False, time.monotonic()
    try:
        while True:
            for lane in ("e5", "judge"):
                if lane not in running and not stop and (part := choose(lane, parts, state, budget)):
                    state.part(part.name)["status"] = "running"
                    running[lane] = Running(part, options, 1, port)
                    say(f"начато: {part.title}")
            if not running:
                break
            time.sleep(0.5)
            for lane, job in list(running.items()):
                if (code := job.process.poll()) is None:
                    continue
                entry = state.part(job.part.name)
                ledger.recount(("unknown",))
                job.account(entry)
                limited = code == types_sets.FAULT_EXIT and "cloud_limit" in job.tail()
                if code == types_sets.FAULT_EXIT and not limited and job.attempt < ATTEMPTS and not stop:
                    say(f"часть ответов сорвалась из-за сети или облака, повтор через {RETRY_PAUSE:.0f} с: {job.part.title}")
                    time.sleep(RETRY_PAUSE)
                    running[lane] = Running(job.part, options, job.attempt + 1, port)
                    continue
                del running[lane]
                entry["status"] = {0: "done", types_sets.FAULT_EXIT: "limit" if limited else "incomplete"}.get(code, "error")
                say(f"{STATUS[entry['status']]}: {job.part.title}, {entry['seconds'] / 60:.1f} мин"
                    + ("" if budget.local else f", {entry['spent']:.2f} ₽"))
                if code:
                    print(job.tail(), flush=True)
                    stop = stop or code == types_sets.FAULT_EXIT  # облако или деньги кончились: новых частей не начинаем
                state.save()
            if running and time.monotonic() - shown > REPORT_EVERY:
                shown = time.monotonic()
                say("; ".join(f"{j.part.title}: {last_progress(j.log)}" for j in running.values())
                    + f" | {budget.spent():.2f} из {budget.limit:g} {budget.unit}")
    finally:  # Ctrl+C: ответы уже в кэше, часть останется незаконченной
        for job in running.values():
            job.process.terminate()
            job.process.wait()
            entry = state.part(job.part.name)
            job.account(entry)
            entry["status"] = "pending"
        alive.close()
        state.save()


# --- Проба -------------------------------------------------------------------------

def probe(options, state: State) -> bool:
    """Один вопрос dev тем же путём, что в замере. True: можно продолжать. Ответ останется в кэше."""
    folder = options.run_dir
    if options.provider == "server" and not probe_server(options, state):
        return False
    say("проба: один вопрос" + {"ollama": f" {LOCAL_MODEL} на этом компьютере, без видеокарты это минуты",
                                "server": f" {options.server_model}"}.get(options.provider, " модели и судье"))
    source = next(p for p in PARTS if p.name == "answers_old_dev")
    args = command(source, options)
    args[args.index("--tag") + 1] = f"probe_{options.tag}"
    code = subprocess.run([*args, "--ids", PROBE_ID], cwd=ROOT, env=child_env(options)).returncode
    made = [REPORTS / f"answers_eval_{answers_name(options)}_e5_probe_{options.tag}{ext}" for ext in (".json", ".md")]
    for path in made:  # проба не отчёт: в reports ей не место
        if path.is_file():
            shutil.move(path, folder / f"probe{path.suffix}")  # папка замера может быть на другом диске
    if code:
        say("проба не удалась: замер не начинаем.")
        return False
    if options.provider == "ollama":
        return probe_ollama(folder)
    if options.provider == "server":
        run = json.loads((folder / "probe.json").read_text(encoding="utf-8"))["rows"][0]["runs"][0]
        say(f"ответ за {run['seconds']:.1f} с: {run['answer']}" if run["mode"] == "llm" else
            f"ответ модели не показан: {run['final_model_error'] or 'не прошёл проверку кодом'}. Это результат, а не сбой: замер можно запускать")
        return True
    args = line("eval_meaning.py", "--run", folder / "probe.json", "--ids", PROBE_ID, "--judge", JUDGE, "--cache", folder / "cache",
                "--ledger", folder / "spending.sqlite3", "--max-rub", options.max_rub)
    if subprocess.run(args, cwd=ROOT, env=child_env(options)).returncode:
        say("проба судьи не удалась: замер не начинаем.")
        return False
    return probe_prices(folder, state)


def probe_server(options, state: State) -> bool:
    """Что умеет свой сервер (eval_server.probe). Выбор запоминается: продолжение замера идёт тем же способом."""
    say(f"проверяю сервер, модель {options.server_model}")
    try:
        found = eval_server.probe(eval_server.EvalServer.from_env(), options.timeout)
    except eval_server.ServerProblem as exc:
        say(f"замер не начинаем. {exc}")
        return False
    state.data["server"] = found
    state.save()
    options.choice = eval_server.choice_env(found)
    return True


def probe_prices(folder: Path, state: State) -> bool:
    """Что списал провайдер против таблицы цен. Дороже таблицы: стоп, верхние оценки неверны."""
    calls = [json.loads(x) for x in (folder / "cache" / "calls.jsonl").read_text(encoding="utf-8").splitlines()]
    good = True
    for model in (MODEL, JUDGE):
        price = types_sets.price_of("aitunnel", model)
        table = sum(c.get("input_tokens", 0) * price.input_rub + c.get("output_tokens", 0) * price.output_rub
                    for c in calls if c["model"] == model) / 1e6
        rows = [(kind, rub) for kind, rub in ledger_rows(folder, model) if kind in ("billed", "estimated")]
        if not rows or not table:
            say(f"{model}: расход не записан, замер не начинаем.")
            return False
        billed, estimated = all(kind == "billed" for kind, _ in rows), sum(rub for _, rub in rows)
        say(f"{model}: usage.cost_rub {'приходит' if billed else 'НЕ приходит, считаем по токенам с запасом'}; "
            f"записано {estimated:.4f} ₽, по таблице цен {table:.4f} ₽ ({estimated / table:.0%})")
        if not billed:
            state.data["margin"] = 1.5  # cloud_guard.ESTIMATE_MARGIN: столько запишут ворота, верхняя оценка растёт так же
        elif estimated > table * RESERVE:
            say(f"{model}: списано дороже таблицы. Поправьте цену в punkt_v2/settings.py, CLOUD_PRICES, и повторите.")
            good = False
    state.data["probe"] = good
    state.save()
    return good


def probe_ollama(folder: Path) -> bool:
    speed = ollama_speed(folder)
    if not speed:
        say("Ollama не вернула время работы: прогноза нет, замер не начинаем.")
        return False
    limit = float(read_dotenv_value("PUNKT_V2_OLLAMA_TIMEOUT") or DEFAULT_OLLAMA_TIMEOUT)
    longest = speed["load"] + LONGEST_PROMPT / speed["read"]
    say(f"скорость: читает {speed['read']:.1f} токена в секунду, пишет {speed['write']:.1f}, загрузка {speed['load']:.0f} с")
    say(f"до первого слова ушло до {speed['first_word']:.0f} с; самый длинный промпт (риски) ждать около {longest:.0f} с. "
        f"Предел приложения {limit:.0f} с: " + ("хватит" if longest * RESERVE < limit else
                                                f"НЕ хватит, впишите в .env PUNKT_V2_OLLAMA_TIMEOUT={longest * 1.5:.0f}"))
    for name in ("fields_types_dev", "risks_types_dev"):
        part = next(p for p in PARTS if p.name == name)
        minutes = (part.tokens[0] / speed["read"] + part.tokens[1] / speed["write"]) / 12 / 60  # на dev 12 договоров
        say(f"{part.title}: один договор около {minutes:.0f} мин, срок шага в приложении "
            f"{FIELDS_DEADLINE_SECONDS['ollama'] / 60:.0f} мин")
    return True


# --- План и сводка -----------------------------------------------------------------

STATUS = {"done": "готово", "incomplete": "не всё измерено (сеть или облако)", "limit": "остановлено по потолку расходов",
          "error": "ошибка скрипта", "pending": "не запускалось", "running": "идёт"}


def plan_table(parts: list[Part], state: State, budget: Budget) -> list[str]:
    if budget.local:
        lines = ["| часть | имя для --parts | вызовов | часов, до |", "|---|---|---|---|"]
        return lines + [f"| {p.title} | {p.name} | {p.calls} | {f'{budget.high(p):.1f}' if budget.speed else 'после пробы'} |" for p in parts]
    lines = ["| часть | имя для --parts | вызовов | ₽ от | ₽ до | состояние |", "|---|---|---|---|---|---|"]
    for p in parts:
        low, high = p.rub()
        lines.append(f"| {p.title} | {p.name} | {p.calls} | {low:.2f} | {high:.2f} | {STATUS[state.part(p.name)['status']]} |")
    low, high = (sum(p.rub()[n] for p in parts) for n in (0, 1))
    return lines + [f"| **всего** | | {sum(p.calls for p in parts)} | **{low:.2f}** | **{high:.2f}** | |"]


def pair(value, empty: str = "–") -> str:
    good, total = value
    return f"{good}/{total}" if total else empty


def numbers_of(part: Part, report: dict) -> tuple[str, str]:
    """(главные числа со знаменателем, сколько не измерено)."""
    if part.kind == "answers":
        rows = [r for r in report["rows"] if not r.get("fault")]
        yes, no = [r for r in rows if r["answerable"]], [r for r in rows if not r["answerable"]]
        run = lambda r: r["runs"][0]  # noqa: E731
        text = (f"прошли проверки кодом {pair((sum(run(r)['passed'] for r in rows), len(rows)))}; "
                f"процитированы все нужные пункты {pair((sum(run(r)['recall'] == 1 for r in yes), len(yes)))}; "
                f"честный отказ {pair((sum(run(r)['refused'] for r in no), len(no)))}")
        kinds = {kind: [r for r in rows if r.get("kind") == kind] for kind in KIND_TITLES}
        if any(kinds.values()):
            text += "; прошли по видам: " + ", ".join(f"{KIND_TITLES[kind]} {pair((sum(run(r)['passed'] for r in part_rows), len(part_rows)))}"
                                                     for kind, part_rows in kinds.items() if part_rows)
        return text, pair((len(report["not_measured"]), len(report["rows"])))
    if part.kind == "meaning":
        both = report["summary"]["groups"]["all"]
        text = (f"следует из цитат и верно {pair(tuple(both['both'].values()))}; следует из цитат {pair(tuple(both['grounded'].values()))}; "
                f"верно {pair(tuple(both['correct'].values()))}")
        return text, pair((report["summary"]["not_judged"], len(report["rows"])))
    if part.kind == "risks":
        s, rules = report["summary"], report["rules"]["overall"]
        text = (f"найдено рисков {pair(s['recall'])} (правила {pair(rules['recall'])}); верных замечаний {pair(s['precision'])}; "
                f"ложных тревог {pair(s['false_alarms'])}; негодных ответов {pair(s['no_answer'])}")
        return text, pair((report["not_measured"], len(report["rows"])))
    if part.kind == "sides":
        s, sure, f = report["summary"], report["summary_sure"], report["fields_summary"]
        text = (f"верный вердикт за выбранную сторону {pair(s['right'])} (без сомнительных записей {pair(sure['right'])}); найдено "
                f"{pair(s['found'])}; ложных там, где условие выгодно, {pair(s['false_favourable'])}, на ровных условиях {pair(s['false_even'])}; "
                f"сторона названа верно {pair(s['bears'])}; условия: статус {pair(f['status'])}, спорят сами с собой {pair(f['contradicts'])}")
        if missed := sum(report.get("without_topic", {}).values()):
            text += f"; невыгодных условий без темы в программе {missed}, с ними найдено {pair((s['found'][0], s['found'][1] + missed))}"
        return text, pair((report["not_measured"], len(report["rows"]) + len(report["field_rows"])))
    s, rules = report["summary"]["overall"], report["rules"]
    text = (f"«есть или нет» верно {pair(s['found'])} (правила {pair((rules['status_ok'], rules['n']))}); точный статус {pair(s['status4'])}; "
            f"верный пункт {pair(s['clause'])}; негодных ответов {pair((s['no_answer'], s['n']))}")
    return text, pair((report["not_measured"], len(report["rows"])))


def write_summary(parts: list[Part], options, state: State, budget: Budget, balance: str = "") -> Path:
    """reports/final_eval_<метка>.md и .json по отчётам законченных частей."""
    rows = []
    for part in parts:
        entry, path = state.part(part.name), report_path(part, options)
        ready = entry["status"] in ("done", "incomplete", "limit") and path.is_file()
        text, lost = numbers_of(part, json.loads(path.read_text(encoding="utf-8"))) if ready else ("", "")
        rows.append({"part": part.name, "title": part.title, "split": part.split, "status": entry["status"], "numbers": text,
                     "not_measured": lost, "spent_rub": entry["spent"], "minutes": round(entry["seconds"] / 60, 1),
                     "report": path.with_suffix(".md").name if ready else ""})
    model = f"{model_of(options)} ({ {'ollama': 'Ollama', 'server': 'свой сервер'}.get(options.provider, 'AITunnel') })"
    total = sum(r["spent_rub"] for r in rows)
    lines = ["# Итоговый замер", "",
             f"`scripts/final_eval.py`, {time.strftime('%Y-%m-%d %H:%M')}, код `{state.data['code']}`, модель `{model}`, поиск e5"
             + (f", {server_line(state, options)}" if options.provider == "server" else "" if budget.local else f", судья `{JUDGE}`. Записано в учёт {spent_rub(options.run_dir):.2f} ₽ "
                f"(части {total:.2f}, остальное прежние запуски), потолок {options.max_rub:g} ₽") + "." + (" " + balance if balance else ""), "",
             "Части dev и test считаются отдельно. У старых рисков и условий деления нет: по этим наборам настраивали, "
             "поэтому их числа оптимистичны. «Не измерено» значит, что ответ не пришёл из-за сети или облака: в долях слева этих "
             "записей нет. Эталоны писал ИИ, юрист их не проверял; судью сверили с одним человеком на 40 ответах (meaning_judge_vs_people.md).", "",
             "| часть | результат | не измерено | состояние | " + ("" if budget.local else "₽ | ") + "мин | отчёт |",
             "|---|---|---|---|---|---|" + ("" if budget.local else "---|")]
    for r in rows:
        lines.append(f"| {r['title']} | {r['numbers'] or '–'} | {r['not_measured'] or '–'} | {STATUS[r['status']]} | "
                     + ("" if budget.local else f"{r['spent_rub']:.2f} | ")
                     + f"{r['minutes']} | {'[подробно](' + r['report'] + ')' if r['report'] else '–'} |")
    out = summary_path(options)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    out.with_suffix(".json").write_text(json.dumps({"code": state.data["code"], "model": model, "parts": rows}, ensure_ascii=False, indent=1)
                                        + "\n", encoding="utf-8", newline="\n")
    return out


def server_line(state: State, options) -> str:
    found = state.data["server"]
    return (f"ответ по схеме через `{found['method']}`, рассуждения {'выключены' if found['thinking_off'] else 'НЕ выключаются'}, "
            f"одновременно запросов {options.workers}")


def explain_left(parts: list[Part], state: State, budget: Budget) -> None:
    """Почему остались незапущенные части."""
    for part in parts:
        if state.part(part.name)["status"] != "pending":
            continue
        if part.after and state.part(part.after)["status"] != "done":
            say(f"отложено: {part.title}. Сначала нужна часть «{next(p.title for p in PARTS if p.name == part.after)}»")
        elif lack := budget.missing(part, []):
            say(f"отложено: {part.title}. По верхней оценке не хватает {lack:.2f} {budget.unit}")


def select(options) -> list[Part]:
    known = {p.name: p for p in PARTS}
    closed_set = [n for n, p in known.items() if p.file]
    wanted = [n for w in options.parts.split(",") for n in (closed_set if w == HOLDOUT else [w])] if options.parts else [
        n for n in known if n not in closed_set]  # закрытый набор открывают один раз: только по имени
    if unknown := [n for n in wanted if n not in known]:
        sys.exit(f"Нет таких частей: {', '.join(unknown)}. Есть: {', '.join(known)}")
    parts = [p for p in PARTS if p.name in wanted]
    if options.provider != "aitunnel":  # судья облачный: на своём компьютере и своём сервере его нет
        parts = [p for p in parts if p.kind != "meaning"]
    if options.action == "run" and not options.open_test:
        closed = [p for p in parts if p.split == "test" and (p.types or options.provider == "server")]
        if closed:
            print("Без --open-test не запускаются: " + ", ".join(p.name for p in closed)
                  + ". Их смотрят один раз, на готовой версии.")
        parts = [p for p in parts if p not in closed]
    return parts


def main() -> None:
    types_sets.utf8_output()  # до разбора аргументов: в --help тоже есть знак ₽
    parser = argparse.ArgumentParser(description="Итоговый замер: план, проба, прогон.")
    parser.add_argument("action", choices=("plan", "balance", "probe", "run"))
    parser.add_argument("--provider", choices=("aitunnel", "ollama", types_sets.SERVER), default="aitunnel",
                        help="server: чужая модель по адресу из PUNKT_EVAL_BASE_URL (scripts/eval_server.py)")
    parser.add_argument("--max-rub", type=float, default=25.0, help="потолок замера, ₽, вместе с пробой и повторами")
    parser.add_argument("--max-hours", type=float, default=8.0, help="для Ollama и своего сервера: сколько часов можно считать")
    parser.add_argument("--workers", type=int, default=4, help="для своего сервера: не больше стольких запросов одновременно")
    parser.add_argument("--parts", default="", help="только эти части, через запятую; имена в таблице plan; "
                                                    f"{HOLDOUT}: закрытый набор 25.12, без имени он не запускается")
    parser.add_argument("--open-test", action="store_true", help="открыть test новых типов (у своего сервера весь test): один раз, на готовой версии")
    parser.add_argument("--tag", default=None, help=f"метка в именах отчётов; без флага final, у закрытого набора {HOLDOUT}")
    parser.add_argument("--run-dir", type=Path, default=None, help="папка кэша, учёта и журналов; обычно .runtime/final_eval/<провайдер>, "
                                                                 "у закрытого набора ещё и метка: чужие сохранённые ответы не подставятся")
    parser.add_argument("--timeout", type=float, default=None,
                        help=f"Ollama: сколько ждать первого слова, с ({OLLAMA_WAIT:.0f}); свой сервер: весь ответ, с ({eval_server.TIMEOUT:.0f})")
    options = parser.parse_args()
    if options.workers < 1:
        parser.error("--workers должно быть не меньше 1")
    options.timeout = options.timeout or (eval_server.TIMEOUT if options.provider == "server" else OLLAMA_WAIT)
    options.server_model, options.choice = "", {}
    if options.provider == "server":
        try:
            options.server_model = eval_server.EvalServer.from_env().model
        except eval_server.ServerProblem as exc:
            sys.exit(str(exc))
    if options.action == "balance":
        if (rub := read_balance()) is None:
            sys.exit(1)
        print(f"Баланс AITunnel: {rub:.2f} ₽")
        return
    parts = select(options)
    closed_set = any(p.file for p in PARTS if p.name in options.parts.split(",") or HOLDOUT in options.parts.split(","))
    if closed_set and options.tag == "final":
        parser.error("метка final занята обычным замером: его сводка затёрлась бы. Для закрытого набора нужна другая")
    if options.action == "run" and not parts:
        sys.exit("Запускать нечего.")  # до пробы: она платная
    options.tag = options.tag or (HOLDOUT if closed_set else "final")
    options.run_dir = (options.run_dir or ROOT / ".runtime" / "final_eval" / (
        (answers_name(options) if options.provider == "server" else options.provider) + (f"_{options.tag}" if closed_set else ""))).resolve()
    state = State(options.run_dir, code_version())
    if "server" in state.data and options.provider == "server":
        options.choice = eval_server.choice_env(state.data["server"])
    for entry in state.data["parts"].values():  # что не закончено в прошлый раз, пробуем снова
        if entry["status"] != "done":
            entry["status"] = "pending"
    if options.action != "plan":
        try:
            lock = DataDirectoryLock(options.run_dir)  # noqa: F841. Держим до конца программы: второй замер платил бы за то же
        except RuntimeError:
            sys.exit(f"Замер в этой папке уже идёт: {options.run_dir}")
        if options.provider == "aitunnel":
            balance_before(state, options.run_dir)
        checked = {"aitunnel": lambda: state.data.get("probe"), "server": lambda: state.data.get("server"),
                   "ollama": lambda: ollama_speed(options.run_dir)}[options.provider]()
        if (options.action == "probe" or not checked) and not probe(options, state):
            sys.exit(1)
    budget = Budget(options, state)
    if options.action != "run":
        print("\n".join(plan_table(parts, state, budget)))
        if options.action == "plan" and not closed_set and not budget.local:
            low, high = (sum(p.rub()[n] for p in PARTS if p.file) for n in (0, 1))
            print(f"\nЗакрытый набор 25.12 сюда не входит: --parts {HOLDOUT} --open-test, {low:.2f}–{high:.2f} ₽.")
        if not budget.local:
            print(f"\nУже записано {budget.spent():.2f} ₽, потолок {budget.limit:g} ₽. ₽ от: каталог AITunnel 23.12.2026; "
                  "₽ до: цена ворот и запас 20%.\n"
                  f"Чтобы часть началась, сверх её оценки нужен резерв одного вызова: {PARTS[0].call_reserve():.1f} ₽ для {MODEL}, "
                  f"{next(p for p in PARTS if p.kind == 'meaning').call_reserve():.1f} ₽ для судьи.")
        return
    run_parts(parts, options, state, budget)
    explain_left(parts, state, budget)
    balance = "" if budget.local else balance_after(state, options.run_dir)
    print(f"Сводка: reports/{write_summary(parts, options, state, budget, balance).name}")
    if any(state.part(p.name)["status"] != "done" for p in parts):
        print("Не всё закончено. Продолжить: та же команда, готовые ответы второй раз не оплачиваются.")
        sys.exit(types_sets.FAULT_EXIT)


if __name__ == "__main__":
    main()
