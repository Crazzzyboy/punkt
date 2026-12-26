"""Наборы аренды, поставки и подряда (data/eval/*_types.json) для скриптов оценки.

Каждый договор целиком лежит в dev или в test (поле split). Скрипты по умолчанию берут dev:
test смотрят один раз, на готовой версии, и только с явным --split test (data/eval/README.md).

Здесь же общее для платных прогонов:
- кэш ответов модели (--cache): тот же промпт с той же схемой второй раз не оплачивается, поэтому
  прерванный прогон продолжают той же командой; каждый настоящий вызов дописывается в calls.jsonl;
- ворота в облако (cloud_model): те же, что в приложении (punkt_v2/cloud_guard.py), но со своим
  учётом (--ledger) и потолком (--max-rub), расходы пользователя приложения сюда не входят;
- cloud_fault: чем сбой сети или облака отличается от негодного ответа модели.
"""
from __future__ import annotations

import hashlib
import json
import os
import socket
import sys
import threading
import time
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from punkt_v2.cloud_guard import ESTIMATE_MARGIN, CloudPermit, CloudStopped, GuardedTransport, Spending  # noqa: E402
from punkt_v2.model_boundary import CLOUD_LIMIT, ModelBoundaryError  # noqa: E402
from punkt_v2.models import MAX_OUTPUT_TOKENS, make_cloud_model, make_ollama_model  # noqa: E402
from punkt_v2.settings import CLOUD_PRICES, CloudPrice, Settings  # noqa: E402

EVAL = ROOT / "data" / "eval"
TYPES = ("lease", "supply", "works")
SPLITS = ("dev", "test", "all")
LEDGER = ROOT / ".runtime" / "eval" / "eval_spending.sqlite3"  # в git не попадает
MAX_RUB = 5.0  # потолок учёта, если его не задали: на пробу хватает, на забытый цикл нет
CHILD_VARIABLE = "PUNKT_EVAL_PORT"  # порт замера: final_eval.py передаёт его своим частям
OLLAMA_TIMES = "ollama_times.jsonl"
SERVER = "server"  # OpenAI-совместимый сервер из PUNKT_EVAL_*: денег не стоит, учёта расходов нет
FAULT_EXIT = 3  # код выхода: отчёт записан, но часть ответов не получена из-за сети или облака
# Модель ответила, но ответ негоден: это результат замера. Всё остальное (сеть, тайм-аут, 429, 5xx,
# потолок расходов, модель не найдена) говорит об окружении, а не о модели: такие записи не измерены.
REPLY_ERRORS = frozenset({"model_output_truncated", "model_refusal", "model_schema_invalid",
                          "model_unexpected_tool_call", "model_no_raw_message", "model_calls_limit"})
PARTY = {"customer": "client"}  # в эталоне подряда сторона названа customer, в приложении client


def add_arguments(parser) -> None:
    parser.add_argument("--set", choices=("v2", "types"), default="v2", dest="set_name",
                        help="v2: трудовые и услуги; types: аренда, поставка, подряд")
    parser.add_argument("--split", choices=SPLITS, default=None,
                        help="часть набора types (без флага dev); test запускают один раз на готовой версии")
    parser.add_argument("--docs", nargs="*", default=[], help="только договоры с этими именами (без пути и расширения)")
    add_run_arguments(parser)


def add_run_arguments(parser) -> None:
    """Общее для всех платных прогонов: возобновление, ворота в облако, предел ожидания Ollama."""
    parser.add_argument("--cache", type=Path, default=None, help="папка с ответами модели: повтор того же промпта бесплатный")
    parser.add_argument("--index-dir", type=Path, default=None,
                        help="постоянный каталог векторов e5: следующий прогон не считает их заново")
    parser.add_argument("--ledger", type=Path, default=LEDGER, help="файл учёта расходов на облако")
    parser.add_argument("--max-rub", type=float, default=MAX_RUB,
                        help="потолок расходов, ₽, на всё, что записано в --ledger, а не на один запуск")
    parser.add_argument("--timeout", type=float, default=None,
                        help="Ollama: сколько секунд ждать первого слова ответа, без флага PUNKT_V2_OLLAMA_TIMEOUT или 120; "
                             "свой сервер: сколько ждать весь ответ, без флага 300")


def add_file_argument(parser) -> None:
    parser.add_argument("--file", type=Path, default=None,
                        help="файл набора вместо --set, например data/eval/holdout_questions.json; часть выбирает --split, без него dev")


def source_name(path: Path) -> str:
    """Имя набора для отчёта: путь от корня репозитория, у чужого файла только имя."""
    path = path.resolve()
    return path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else path.name


def pick(items: list[dict], split: str | None, docs: list[str] = ()) -> list[dict]:
    split = split or "dev"
    chosen = [i for i in items if split == "all" or i["split"] == split]
    chosen = [i for i in chosen if not docs or Path(i["doc"]).stem in docs]
    if not chosen:
        raise SystemExit(f"В части {split} нет таких договоров: {', '.join(docs) or 'набор пуст'}")
    return chosen


def load(name: str | Path, split: str | None, docs: list[str] = ()):
    """fields_types, risks_types (объект с docs), questions_types (список) или путь к файлу такого же вида."""
    path = name if isinstance(name, Path) else EVAL / f"{name}.json"
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(data, list):
        return pick(data, split, docs)
    parties = data.get("parties", {})
    data["docs"] = [{**d, "party": PARTY.get(parties.get(d["type"]), parties.get(d["type"], "neutral"))}
                    for d in pick(data["docs"], split, docs)]
    return data


def utf8_output() -> None:
    """Вывод в файл или конвейер на Windows идёт в cp1251, где нет знака ₽: печать падала бы после прогона."""
    for stream in (sys.stdout, sys.stderr):
        if not stream.isatty() and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def start_script() -> None:
    """Начало скрипта оценки: вывод в UTF-8 и, если запустил final_eval.py, выход вместе с ним.

    Закрыли окно замера, а часть живёт дальше: повторный запуск платил бы за те же вопросы второй раз.
    Часть держит соединение с замером на этом компьютере: замер исчез, соединение рвётся, часть выходит.
    (Через stdin нельзя: на Windows его чтение в потоке подвешивает загрузку библиотек.)"""
    utf8_output()
    if port := os.environ.get(CHILD_VARIABLE):
        link = socket.create_connection(("127.0.0.1", int(port)))

        def leave_with_parent() -> None:
            try:
                link.recv(1)
            except OSError:
                pass
            os._exit(1)
        threading.Thread(target=leave_with_parent, daemon=True).start()


class Progress:
    """Ход прогона строкой «вопросы 12/60»: её показывает final_eval.py."""

    def __init__(self, what: str, total: int):
        self.what, self.total, self.done, self._lock = what, total, 0, threading.Lock()

    def step(self) -> None:
        with self._lock:
            self.done += 1
            print(f"{self.what} {self.done}/{self.total}", flush=True)


# --- Облако: ворота, цены, сбои ---------------------------------------------------

def cloud_fault(code: str | None) -> bool:
    """Код ошибки говорит о сети или облаке, а не о качестве ответа."""
    return bool(code) and code not in REPLY_ERRORS


def fault_of(reason: str | None) -> str | None:
    """Код сбоя облака из причины записи условий и рисков («model_error:model_timeout»), иначе None."""
    kind, _, code = str(reason or "").partition(":")
    if kind == "cloud_not_allowed":
        return kind
    return code if kind == "model_error" and cloud_fault(code) else None


def price_of(cloud: str, model: str) -> CloudPrice | None:
    """Цена из таблицы приложения. У Neural Deep рублёвой цены нет: там предел по числу вызовов."""
    return CloudPrice(0, 0, "", "neuraldeep") if cloud == "neuraldeep" else CLOUD_PRICES.get((cloud, model))


def finish(faults, total: int, what: str) -> None:
    """Конец прогона: если часть ответов сорвали сеть или облако, сказать об этом и выйти с FAULT_EXIT."""
    faults = [code for code in faults if code]
    if faults:
        print(f"НЕ ИЗМЕРЕНО {len(faults)} из {total} ({what}): {', '.join(sorted(set(faults)))}", flush=True)
        sys.exit(FAULT_EXIT)


class EvalSpending(Spending):
    """Учёт оценки. Если потолок занят резервами соседних вызовов, ждём их расчёта, а не отказываем:
    резерв (токен на каждый байт) в 5–20 раз больше настоящей цены, и рядом с потолком отказ был бы ложным."""

    wait_seconds, pause = 300.0, 0.5

    def _others_in_flight(self) -> bool:
        # Резерв старше двух минут остался от прерванной программы: он уже не рассчитается.
        since = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat(timespec="seconds")
        with self._db() as db:
            return bool(db.execute("SELECT 1 FROM calls WHERE kind='reserved' AND at > ? LIMIT 1", (since,)).fetchone())

    def recount(self, kinds: tuple[str, ...]) -> None:
        """Вызовы без ответа (обрыв, тайм-аут) держат весь резерв, и десяток таких съел бы полпотолка.
        Ставим им цену самого дорогого рассчитанного вызова той же модели с запасом, но не больше резерва.
        Настоящую сумму показывает баланс (final_eval.py)."""
        if not self.path.is_file():
            return
        with self._db() as db:
            for model, top in db.execute("SELECT model, MAX(micro_rub) FROM calls WHERE kind IN ('billed', 'estimated') "
                                         "GROUP BY model").fetchall():
                db.execute(f"UPDATE calls SET micro_rub = MIN(micro_rub, ?), kind = 'recounted' "
                           f"WHERE model = ? AND kind IN ({', '.join('?' * len(kinds))})",
                           (int(top * ESTIMATE_MARGIN) + 1, model, *kinds))

    def reserve(self, model: str, rub: float) -> int:
        deadline = time.monotonic() + self.wait_seconds
        while True:
            busy = self._others_in_flight()  # до попытки: сосед мог рассчитаться сразу после отказа
            try:
                return super().reserve(model, rub)
            except CloudStopped as exc:
                if exc.code != CLOUD_LIMIT or time.monotonic() > deadline or not (busy or self._others_in_flight()):
                    raise
            time.sleep(self.pause)


def cloud_model(cloud: str, name: str, *, method: str | None = None, ledger: Path = LEDGER, max_rub: float = MAX_RUB,
                max_tokens: int = MAX_OUTPUT_TOKENS, **adapter):
    """Облачная модель за воротами приложения, со своим учётом и потолком. Без известной цены не вызывается."""
    price = price_of(cloud, name)
    if price is None:
        raise ValueError(f"Цена {cloud}:{name} неизвестна: добавьте её в punkt_v2/settings.py, CLOUD_PRICES.")
    spending = EvalSpending(ledger, max_rub)
    return make_cloud_model(cloud, name, method=method, max_tokens=max_tokens, **adapter,
                            guard=lambda inner: GuardedTransport(inner, permit=CloudPermit(), spending=spending, price=price,
                                                                 model=name, max_output_tokens=max_tokens))


def ollama_model(name: str, *, timeout: float | None = None, times: Path | None = None):
    """Ollama с этого компьютера. times: файл, куда по строке на вызов пишется время загрузки, чтения
    промпта и ответа: по нему видно, хватает ли приложению предела ожидания (PUNKT_V2_OLLAMA_TIMEOUT)."""
    from langchain_core.callbacks import BaseCallbackHandler

    class Times(BaseCallbackHandler):
        def on_llm_end(self, response, **_):
            info = response.generations[0][0].generation_info or {}
            seconds = {key: round((info.get(key + "_duration") or 0) / 1e9, 2) for key in ("load", "prompt_eval", "eval")}
            with times.open("a", encoding="utf-8") as log:
                log.write(json.dumps({"prompt_tokens": info.get("prompt_eval_count") or 0,
                                      "output_tokens": info.get("eval_count") or 0, **seconds}) + "\n")

    settings = Settings.from_env()
    model = make_ollama_model(settings.ollama_url, name, timeout=timeout or settings.ollama_timeout)
    if times:
        times.parent.mkdir(parents=True, exist_ok=True)
        model.chat.callbacks = [Times()]
    return model


def run_options(options) -> dict:
    """Параметры add_run_arguments для connect."""
    return {key: getattr(options, key) for key in ("ledger", "max_rub", "timeout", "cache")}


def connect(kind: str, name: str, *, method: str | None = None, ledger: Path = LEDGER, max_rub: float = MAX_RUB,
            timeout: float | None = None, cache: Path | None = None):
    """Модель скрипта оценки: ollama, свой сервер (eval_server.py) или облако за воротами; с кэшем ответов, если задана папка."""
    if kind == "ollama":
        model = ollama_model(name, timeout=timeout, times=cache / OLLAMA_TIMES if cache else None)
    elif kind == SERVER:
        from eval_server import EvalServer, make_server_model
        model = make_server_model(replace(EvalServer.from_env(), model=name), method=method, timeout=timeout)
    else:
        model = cloud_model(kind, name, method=method, ledger=ledger, max_rub=max_rub)
    return cached(model, cache)


# --- Кэш ответов -------------------------------------------------------------------

class CachedModel:
    """Модель с кэшем ответов на диске. Интерфейс StructuredModel плюс last_usage.

    Негодный ответ (обрезание, лишний вызов) тоже запоминается: он оплачен, и повторный подсчёт
    показывает то, что было в первый раз, а не ждёт удачной попытки. Сбой сети или облака не
    запоминается: при продолжении прогона такой вызов делается заново."""

    def __init__(self, inner, folder: Path):
        self.inner, self.folder = inner, folder
        self.provider, self.name, self.method = inner.provider, inner.name, getattr(inner, "method", None)
        self._usage, self._lock = threading.local(), threading.Lock()
        folder.mkdir(parents=True, exist_ok=True)

    @property
    def last_usage(self) -> dict:
        return getattr(self._usage, "value", {})

    def _log(self, usage: dict, error: str | None) -> None:
        with self._lock, (self.folder / "calls.jsonl").open("a", encoding="utf-8") as log:
            log.write(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "model": self.name, **usage, "error": error}) + "\n")

    @staticmethod
    def _read(path: Path) -> dict | None:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):  # нет файла или он не дописан
            return None

    @staticmethod
    def _write(path: Path, value: dict) -> None:
        """Через временный файл: обрыв посреди записи не оставит половину оплаченного ответа."""
        tmp = path.with_suffix(f".{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)

    def answer(self, schema, system, prompt):
        shape = json.dumps(schema.model_json_schema(), ensure_ascii=False, sort_keys=True)
        key = hashlib.sha256("\0".join((self.name, str(self.method), shape, system, prompt)).encode()).hexdigest()
        path = self.folder / f"{key}.json"
        saved = self._read(path)
        if saved:
            self._usage.value = saved["usage"]
            if saved.get("error"):
                raise ModelBoundaryError(saved["error"], retryable=saved["retryable"])
            return schema.model_validate(saved["reply"])
        self._usage.value = {}
        try:
            reply = self.inner.answer(schema, system, prompt)
        except Exception as exc:
            self._usage.value = dict(getattr(self.inner, "last_usage", None) or {})
            self._log(self._usage.value, getattr(exc, "code", type(exc).__name__))
            if isinstance(exc, ModelBoundaryError) and not cloud_fault(exc.code):
                self._write(path, {"usage": self._usage.value, "error": exc.code, "retryable": exc.retryable})
            raise
        self._usage.value = dict(getattr(self.inner, "last_usage", None) or {})
        self._log(self._usage.value, None)
        self._write(path, {"usage": self._usage.value, "reply": reply.model_dump()})
        return reply


def cached(model, folder: Path | None):
    return CachedModel(model, folder) if folder and model is not None and model.provider != "stub" else model
