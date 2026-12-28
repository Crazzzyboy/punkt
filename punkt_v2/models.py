"""Адаптеры модели за StructuredModel: облако и Ollama на этом компьютере.

Граф (qa_graph.py) видит только answer(schema, system, prompt). Здесь:

- ChatOpenAI для облака (dev_cloud): AITunnel или Neural Deep, OpenAI-совместимый API;
- ChatOllama для ollama: модель на этом компьютере, только loopback;
- ChatOpenAI для своего сервера модели (model_server: vLLM, SGLang), только в демо;
- with_structured_output(..., include_raw=True) и accept_structured_reply: обрезанный
  ответ, отказ и лишний вызов инструмента не принимаются (model_boundary.py);
- любая ошибка становится ModelBoundaryError с кодом без текста договора;
- тайм-аут и ограниченный повтор при 429, 5xx и обрыве связи (тайм-аут не повторяется).

Какой метод структурированного ответа брать (function_calling или json_schema),
решено проверкой на каждой модели: scripts/probe_models.py, отчёт reports/model_probe.md.
"""
from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import httpx
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, ValidationError

from .cloud_guard import CloudPermit, GuardedTransport, Spending
from .model_boundary import ModelBoundaryError, accept_structured_reply
from .settings import DEFAULT_OLLAMA_TIMEOUT, ModelServer, Settings

ROOT = Path(__file__).resolve().parents[1]
Method = Literal["function_calling", "json_schema"]
Cloud = Literal["aitunnel", "neuraldeep"]


@dataclass(frozen=True)
class CloudPreset:
    """Облачный сервер: адрес и имя переменной с ключом."""

    base_url: str
    key_variable: str


# Адреса зашиты: dev_cloud не ходит на произвольный URL из окружения.
CLOUDS: dict[str, CloudPreset] = {
    "aitunnel": CloudPreset("https://api.aitunnel.ru/v1", "AITUNNEL_KEY"),
    "neuraldeep": CloudPreset("https://api.neuraldeep.tech/v1", "NEURAL_DEEP_API_KEY"),
}

# Метод по факту проверки 12.12.2026 (reports/model_probe.md). Модели нет в списке:
# function_calling, как в ДЗ 2 и 3 (Neural Deep в json_schema не показывает модели описания полей).
CLOUD_METHODS: dict[str, Method] = {
    "qwen3.5-9b": "function_calling",      # схема 5/5, verify 4/4; json_schema: verify 2/4
    "gpt-oss-20b": "function_calling",     # оба метода 5/5 по схеме, function_calling вдвое быстрее
    "mistral-nemo": "json_schema",         # verify 3/5 против 1/5
    "llama-3.2-3b-instruct": "json_schema",  # вызов инструментов у провайдера недоступен (HTTP 404)
    "qwen3.7-plus": "json_schema",         # рассуждающая: обрезается и зовёт лишние инструменты в обоих
    "gpt-5.4-mini": "function_calling",    # оба метода 5/5
}
DEFAULT_CLOUD_METHOD: Method = "function_calling"

# Модели, которые у AITunnel по умолчанию рассуждают перед ответом: рассуждения идут в счёт
# MAX_OUTPUT_TOKENS, ответ обрезается, а вместо одного вызова инструмента приходит ни одного
# или два (замер 23.12.2026: 11 ошибок на 51 вызов). Для них рассуждения выключены, как
# reasoning=False у Ollama. Остальным параметр не посылается: модели с обязательными
# рассуждениями отвечают на none ошибкой (aitunnel.ru/docs/reasoning).
AITUNNEL_REASONING_OFF = frozenset({"qwen3.5-9b"})

CLOUD_TIMEOUT_SECONDS = 60.0
CLOUD_WRITE_SECONDS = 10.0  # запись одного куска запроса: столько в худшем случае ждёт переключение на компьютер
MAX_OUTPUT_TOKENS = 2048  # как в app/llm.py: ответ до 2500 знаков с запасом
RETRIES = 2  # повторы после первой попытки при 429, 5xx и обрыве связи (не при тайм-ауте)
BACKOFF_SECONDS = 2.0

NO_PRICE = "Цена облачной модели {model} неизвестна. Задайте её в PUNKT_V2_CLOUD_PRICE_RUB (ввод/вывод, ₽ за 1 млн токенов)."

# Одна генерация за раз на ноутбуке: как _GENERATION_LOCK в app/llm.py.
_OLLAMA_LOCK = threading.Lock()


def read_dotenv_value(name: str, path: Path | None = None) -> str | None:
    """Значение из .env проекта. Строка вида `ИМЯ = значение` (пробелы вокруг = допустимы).

    Ключ берётся сначала из окружения, потом из .env; в лог и ошибки не попадает.
    """
    if os.environ.get(name):
        return os.environ[name].strip()
    try:
        lines = (path or ROOT / ".env").read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return None
    for line in lines:
        key, sep, value = line.partition("=")
        if sep and key.strip() == name:
            return value.strip().strip("'\"") or None
    return None


def _error_code(exc: BaseException) -> tuple[str, bool]:
    """Код ошибки вызова и можно ли повторить. Текст исключения не используется:
    в нём бывает кусок ответа модели или запроса."""
    import openai

    from langchain_openai.chat_models.base import OpenAIRefusalError

    # Отказ ворот облака (cloud_guard.CloudStopped) мог дойти завёрнутым в APIConnectionError.
    if isinstance(exc.__cause__, ModelBoundaryError):
        return exc.__cause__.code, False
    if isinstance(exc, openai.LengthFinishReasonError):
        return "model_output_truncated", False
    if isinstance(exc, (openai.ContentFilterFinishReasonError, OpenAIRefusalError)):
        return "model_refusal", False
    if isinstance(exc, (openai.APITimeoutError, httpx.TimeoutException)):
        # Без повтора: тайм-аут уже стоил минуту-две ожидания, пользователь получит извлечение.
        return "model_timeout", False
    if isinstance(exc, (openai.APIConnectionError, httpx.TransportError)):
        return "model_connection_error", True
    status = getattr(exc, "status_code", None)
    if isinstance(status, int) and status > 0:
        if status == 429:
            return "model_rate_limited", True
        if status >= 500:
            return "model_server_error", True
        if 300 <= status < 400:
            return "model_redirect_blocked", False
        return f"model_http_{status}", False
    return "model_failed", False


def with_schema_text(system: str, schema: type[BaseModel]) -> str:
    """Системный промпт и текст схемы ответа для метода json_schema.

    В json_schema сервер (Ollama, облако) только ограничивает генерацию схемой: пояснений к
    полям модель не видит. Без них qwen3.5-9b помечала partial 45 ответов из 46 и писала в
    тексте «источник s1» (reports/metrics_baseline.md). Дублировать схему в промпте советует
    и документация Ollama. В function_calling схему модели показывает сам провайдер.
    """
    text = json.dumps(schema.model_json_schema(), ensure_ascii=False, separators=(",", ":"))
    return f"{system}\nВерни JSON по этой схеме:\n{text}"


class _Chat:
    """ChatOpenAI, у которого негодный JSON остаётся ответом модели.

    В json_schema текст ответа разбирает сам SDK и на негодном поднимает ValidationError. Адаптер счёл бы это сбоем
    сервера и не повторил бы вопрос, а это результат модели: отдаём его границе как ошибку схемы."""

    def __init__(self, chat):
        self.chat = chat

    def with_structured_output(self, schema, **options):
        runnable = self.chat.with_structured_output(schema, **options)

        class Safe:
            @staticmethod
            def invoke(messages):
                try:
                    return runnable.invoke(messages)
                except ValidationError as exc:
                    return {"raw": AIMessage(""), "parsed": None, "parsing_error": exc}
        return Safe


class ChatStructuredModel:
    """Модель LangChain за интерфейсом StructuredModel.

    chat: ChatOpenAI или ChatOllama. before_call: проверка перед каждым вызовом
    (у Ollama: модель установлена и не облачная), поднимает ModelBoundaryError.
    last_usage: токены последнего вызова в этом потоке (для трасс и оценки). Модель одна
    на сервер, вопросы и уточнение условий зовут её из разных потоков: у каждого свой счётчик.
    """

    def __init__(self, chat: Any, *, provider: str, name: str, method: Method,
                 retries: int = RETRIES, backoff: float = BACKOFF_SECONDS,
                 sleep: Callable[[float], None] = time.sleep,
                 before_call: Callable[[], None] | None = None,
                 lock: threading.Lock | threading.Semaphore | None = None,
                 health: Callable[[], dict] | None = None):
        self.chat, self.provider, self.name, self.method = chat, provider, name, method
        self.retries, self.backoff, self.sleep = retries, backoff, sleep
        self.before_call, self.lock, self._health = before_call, lock, health
        self._usage = threading.local()

    @property
    def last_usage(self) -> dict[str, int]:
        return getattr(self._usage, "value", {})

    def with_limit(self, max_tokens: int) -> ChatStructuredModel:
        """Та же модель с другим пределом ответа: сеть, замок, проверки и учёт расходов общие."""
        wrapped = isinstance(self.chat, _Chat)
        chat = (self.chat.chat if wrapped else self.chat).model_copy(
            update={"num_predict" if self.provider == "ollama" else "max_tokens": max_tokens})
        return ChatStructuredModel(_Chat(chat) if wrapped else chat, provider=self.provider, name=self.name, method=self.method,
                                   retries=self.retries, backoff=self.backoff, sleep=self.sleep, before_call=self.before_call,
                                   lock=self.lock, health=self._health)

    def answer(self, schema: type[BaseModel], system: str, prompt: str) -> BaseModel:
        if self.before_call:
            self.before_call()
        if self.method == "json_schema":
            system = with_schema_text(system, schema)
        runnable = self.chat.with_structured_output(schema, method=self.method, include_raw=True)
        messages = [SystemMessage(system), HumanMessage(prompt)]
        self._usage.value = {}
        for attempt in range(self.retries + 1):
            try:
                if self.lock is None:
                    result = runnable.invoke(messages)
                else:
                    with self.lock:
                        result = runnable.invoke(messages)
            except ModelBoundaryError:
                raise
            except Exception as exc:  # noqa: BLE001. Любой сбой модели → код границы
                code, transient = _error_code(exc)
                if transient and attempt < self.retries:
                    self.sleep(self.backoff * (2 ** attempt))  # 2 с, 4 с: короткая пауза, не очередь
                    continue
                raise ModelBoundaryError(code) from None
            usage = getattr(result.get("raw"), "usage_metadata", None) or {}
            self._usage.value = {k: int(usage.get(k) or 0) for k in ("input_tokens", "output_tokens")}
            return accept_structured_reply(result, method=self.method)
        raise ModelBoundaryError("model_failed")  # недостижимо: цикл либо вернул, либо поднял

    def check(self) -> dict:
        """Проверка модели для /api/health без генерации: {available, error}."""
        if self._health is None:
            return {"available": False, "error": "not_checked"}
        try:
            return self._health()
        except Exception as exc:  # noqa: BLE001
            return {"available": False, "error": _error_code(exc)[0]}


# --- Облако --------------------------------------------------------------------

def _cloud_health(base_url: str, key: str, model: str,
                  transport: httpx.BaseTransport | None) -> Callable[[], dict]:
    """GET /models: ключ принят и модель есть в каталоге. Генерации нет, денег не стоит."""

    def check() -> dict:
        with httpx.Client(trust_env=False, follow_redirects=False, timeout=10.0, transport=transport) as client:
            response = client.get(base_url + "/models", headers={"Authorization": f"Bearer {key}"})
        if response.status_code != 200:
            return {"available": False, "error": f"model_http_{response.status_code}"}
        ids = {item.get("id") for item in response.json().get("data", []) if isinstance(item, dict)}
        return {"available": model in ids, "error": None if model in ids else "model_not_in_catalog"}

    return check


class _NoAsyncTransport(httpx.AsyncBaseTransport):
    """Асинхронных вызовов облака у Пункта нет. Без этого LangChain сам создал бы асинхронный
    клиент, и запрос через него прошёл бы мимо ворот (cloud_guard.py) и учёта расходов."""

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        raise RuntimeError("async_cloud_call_blocked")


def make_cloud_model(cloud: Cloud, model: str, *, method: Method | None = None,
                     temperature: float = 0.0, transport: httpx.BaseTransport | None = None,
                     key: str | None = None,
                     guard: Callable[[httpx.BaseTransport], httpx.BaseTransport] | None = None,
                     max_tokens: int = MAX_OUTPUT_TOKENS,
                     **adapter: Any) -> ChatStructuredModel:
    """Облачная модель для сервера и скриптов оценки. По умолчанию получает любой договор, в строгом
    режиме (PUNKT_V2_CLOUD_OPEN_DATA_ONLY=1) только открытые и разрешённые: это проверяет open_data_gate.

    transport подменяют тесты (httpx.MockTransport); ключ берётся из окружения или .env.
    guard оборачивает транспорт запросов с договором (cloud_guard.GuardedTransport): сервер
    передаёт его всегда (ModelFactory), скрипты оценки тоже, со своим потолком (scripts/types_sets.py).
    """
    from langchain_openai import ChatOpenAI

    preset = CLOUDS[cloud]
    key = key or read_dotenv_value(preset.key_variable)
    if not key:
        raise ValueError(f"Нет ключа {preset.key_variable} (окружение или .env проекта).")
    # Без прокси из окружения и без редиректов, свой тайм-аут; повторы делает адаптер сам.
    # Кортеж (соединение, чтение, запись, пул): SDK внутри на httpx2 и чужой httpx.Timeout не принимает.
    timeout = (10.0, CLOUD_TIMEOUT_SECONDS, CLOUD_WRITE_SECONDS, CLOUD_TIMEOUT_SECONDS)
    chat_transport = guard(transport or httpx.HTTPTransport(trust_env=False)) if guard else transport
    client = httpx.Client(trust_env=False, follow_redirects=False, transport=chat_transport, timeout=timeout)
    quiet = cloud == "aitunnel" and model in AITUNNEL_REASONING_OFF
    chat = ChatOpenAI(model=model, base_url=preset.base_url, api_key=key, http_client=client,
                      http_async_client=httpx.AsyncClient(transport=_NoAsyncTransport()),
                      openai_proxy=None,  # иначе взял бы OPENAI_PROXY из окружения и не собрался
                      timeout=timeout, max_retries=0, temperature=temperature,
                      max_tokens=max_tokens, use_responses_api=False,
                      extra_body={"reasoning": {"effort": "none"}} if quiet else None)
    method = method or CLOUD_METHODS.get(model, DEFAULT_CLOUD_METHOD)
    # function_calling (им работает qwen3.5-9b) в обёртке не нуждается: негодный ответ там и так ошибка схемы.
    return ChatStructuredModel(_Chat(chat) if method == "json_schema" else chat, provider="dev_cloud", name=model,
                               method=method,
                               health=_cloud_health(preset.base_url, key, model, transport), **adapter)


# --- Свой сервер модели: демо на сервере ---------------------------------------

# Рассуждения идут в счёт MAX_OUTPUT_TOKENS и обрезают ответ, поэтому их выключают (Settings.ModelServer).
THINKING_OFF: dict[str | None, dict | None] = {
    None: None,
    "template": {"chat_template_kwargs": {"enable_thinking": False}},
    "effort": {"reasoning_effort": "none"},
}


def make_server_model(server: ModelServer, model: str, *, method: Method | None = None, temperature: float = 0.0,
                      transport: httpx.BaseTransport | None = None, max_tokens: int = MAX_OUTPUT_TOKENS,
                      **adapter: Any) -> ChatStructuredModel:
    """Модель на своём OpenAI-совместимом сервере (vLLM, SGLang, Ollama через /v1) за той же границей.

    Денег не стоит, поэтому без учёта расходов; одновременных вызовов не больше server.parallel.
    Метод по умолчанию json_schema: function_calling у vLLM работает, только если сервер запущен с
    --enable-auto-tool-choice и --tool-call-parser, иначе ответ 400.
    """
    from langchain_openai import ChatOpenAI

    key = server.key or "none"  # клиенту нужен непустой ключ, сервер без ключа его не проверяет
    timeout = (10.0, server.timeout, CLOUD_WRITE_SECONDS, server.timeout)
    chat = ChatOpenAI(model=model, base_url=server.url, api_key=key, openai_proxy=None,
                      http_client=httpx.Client(trust_env=False, follow_redirects=False, transport=transport,
                                               timeout=timeout),
                      http_async_client=httpx.AsyncClient(transport=_NoAsyncTransport()),
                      timeout=timeout, max_retries=0, temperature=temperature, max_tokens=max_tokens,
                      use_responses_api=False, extra_body=THINKING_OFF[server.thinking_off])
    adapter.setdefault("lock", threading.BoundedSemaphore(server.parallel))
    return ChatStructuredModel(_Chat(chat), provider="model_server", name=model, method=method or "json_schema",
                               health=_cloud_health(server.url, key, model, transport), **adapter)


# --- Ollama: продукт, модель на этом компьютере --------------------------------

def _ollama_guard(base_url: str, model: str) -> Callable[[], dict]:
    """Старая проверка app/llm.py:LocalLLM.health: модель установлена и не облачная."""
    from app.config import remote_model_name
    from app.llm import LocalLLM

    def check() -> dict:
        if remote_model_name(model):
            return {"available": False, "error": "cloud_model_blocked"}
        result = LocalLLM(base_url, model, provider="ollama").health()
        return {"available": bool(result.get("available")), "error": result.get("error")}

    return check


def make_ollama_model(base_url: str, model: str, *, transport: httpx.BaseTransport | None = None,
                      health: Callable[[], dict] | None = None, timeout: float = DEFAULT_OLLAMA_TIMEOUT,
                      **adapter: Any) -> ChatStructuredModel:
    """ChatOllama за той же границей. base_url уже проверен validate_local_url (loopback).

    timeout: сколько ждать следующего куска ответа. Ответ идёт потоком, поэтому на деле это предел
    ожидания первого слова: загрузка модели в память и чтение промпта, а не весь ответ. Приложение
    берёт его из PUNKT_V2_OLLAMA_TIMEOUT.

    json_schema: Ollama ограничивает генерацию схемой (format). reasoning=False
    передаёт think=False: у Qwen «размышления» выключены, как в app/llm.py.
    """
    from langchain_ollama import ChatOllama

    health = health or _ollama_guard(base_url, model)

    def before_call() -> None:
        state = health()
        if not state.get("available"):
            raise ModelBoundaryError(state.get("error") or "local_model_unavailable")

    client_kwargs: dict[str, Any] = {"trust_env": False, "follow_redirects": False, "timeout": timeout}
    if transport is not None:
        client_kwargs["transport"] = transport
    # base_url передаётся всегда: без него клиент взял бы OLLAMA_HOST из окружения.
    chat = ChatOllama(model=model, base_url=base_url, reasoning=False, temperature=0,
                      num_predict=MAX_OUTPUT_TOKENS, num_ctx=16384, client_kwargs=client_kwargs)
    adapter.setdefault("lock", _OLLAMA_LOCK)
    return ChatStructuredModel(chat, provider="ollama", name=model, method="json_schema",
                               before_call=before_call, health=health, **adapter)


class ModelFactory:
    """Модели сервера для переключателя (modes.py): на этом компьютере и в облаке. Тесты подменяют целиком."""

    def local(self, settings: Settings) -> ChatStructuredModel:
        if settings.model_server:
            return make_server_model(settings.model_server, settings.model, method=settings.model_method)
        return make_ollama_model(settings.ollama_url, settings.local_model, timeout=settings.ollama_timeout)

    def cloud(self, settings: Settings, permit: CloudPermit, spending: Spending) -> ChatStructuredModel:
        price = settings.cloud_price
        if price is None:
            raise ValueError(NO_PRICE.format(model=settings.cloud_model))

        def guard(inner: httpx.BaseTransport) -> httpx.BaseTransport:
            return GuardedTransport(inner, permit=permit, spending=spending, price=price,
                                    model=settings.cloud_model, max_output_tokens=MAX_OUTPUT_TOKENS)
        return make_cloud_model(settings.cloud, settings.cloud_model, method=settings.model_method, guard=guard)

    def has_key(self, settings: Settings) -> bool:
        """Ключ читается каждый раз: вписали в .env, и перезапуск не нужен."""
        return bool(read_dotenv_value(CLOUDS[settings.cloud].key_variable))
