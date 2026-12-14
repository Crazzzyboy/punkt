"""Адаптеры модели за StructuredModel: облако для разработки и Ollama для продукта.

Граф (qa_graph.py) видит только answer(schema, system, prompt). Здесь:

- ChatOpenAI для dev_cloud: AITunnel или Neural Deep, OpenAI-совместимый API;
- ChatOllama для ollama: модель на этом компьютере, только loopback;
- with_structured_output(..., include_raw=True) и accept_structured_reply: обрезанный
  ответ, отказ и лишний вызов инструмента не принимаются (model_boundary.py);
- любая ошибка становится ModelBoundaryError с кодом без текста договора;
- тайм-аут и ограниченный повтор при 429, 5xx и обрыве связи (тайм-аут не повторяется).

Какой метод структурированного ответа брать (function_calling или json_schema),
решено проверкой на каждой модели: scripts/probe_models.py, отчёт reports/model_probe.md.
"""
from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import httpx
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel

from .model_boundary import ModelBoundaryError, accept_structured_reply

ROOT = Path(__file__).resolve().parents[1]
Method = Literal["function_calling", "json_schema"]
Cloud = Literal["aitunnel", "neuraldeep"]


@dataclass(frozen=True)
class CloudPreset:
    """Облачный сервер для разработки: адрес и имя переменной с ключом."""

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

TIMEOUT_SECONDS = 120.0  # Ollama на ноутбуке: первая загрузка модели в память бывает долгой
CLOUD_TIMEOUT_SECONDS = 60.0
MAX_OUTPUT_TOKENS = 2048  # как в app/llm.py: ответ до 2500 знаков с запасом
RETRIES = 2  # повторы после первой попытки при 429, 5xx и обрыве связи (не при тайм-ауте)
BACKOFF_SECONDS = 2.0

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
                 lock: threading.Lock | None = None,
                 health: Callable[[], dict] | None = None):
        self.chat, self.provider, self.name, self.method = chat, provider, name, method
        self.retries, self.backoff, self.sleep = retries, backoff, sleep
        self.before_call, self.lock, self._health = before_call, lock, health
        self._usage = threading.local()

    @property
    def last_usage(self) -> dict[str, int]:
        return getattr(self._usage, "value", {})

    def answer(self, schema: type[BaseModel], system: str, prompt: str) -> BaseModel:
        if self.before_call:
            self.before_call()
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


# --- Облако для разработки ----------------------------------------------------

def _cloud_health(preset: CloudPreset, key: str, model: str,
                  transport: httpx.BaseTransport | None) -> Callable[[], dict]:
    """GET /models: ключ принят и модель есть в каталоге. Генерации нет, денег не стоит."""

    def check() -> dict:
        with httpx.Client(trust_env=False, follow_redirects=False, timeout=10.0, transport=transport) as client:
            response = client.get(preset.base_url + "/models", headers={"Authorization": f"Bearer {key}"})
        if response.status_code != 200:
            return {"available": False, "error": f"model_http_{response.status_code}"}
        ids = {item.get("id") for item in response.json().get("data", []) if isinstance(item, dict)}
        return {"available": model in ids, "error": None if model in ids else "model_not_in_catalog"}

    return check


def make_cloud_model(cloud: Cloud, model: str, *, method: Method | None = None,
                     temperature: float = 0.0, transport: httpx.BaseTransport | None = None,
                     key: str | None = None, **adapter: Any) -> ChatStructuredModel:
    """Облачная модель для разработки и оценки (только документы из открытых наборов
    и разрешённого списка: это проверяет граф, open_data_gate).

    transport подменяют тесты (httpx.MockTransport); ключ берётся из окружения или .env.
    """
    from langchain_openai import ChatOpenAI

    preset = CLOUDS[cloud]
    key = key or read_dotenv_value(preset.key_variable)
    if not key:
        raise ValueError(f"Нет ключа {preset.key_variable} (окружение или .env проекта).")
    # Без прокси из окружения и без редиректов, свой тайм-аут; повторы делает адаптер сам.
    client = httpx.Client(trust_env=False, follow_redirects=False, transport=transport,
                          timeout=httpx.Timeout(CLOUD_TIMEOUT_SECONDS, connect=10.0))
    chat = ChatOpenAI(model=model, base_url=preset.base_url, api_key=key, http_client=client,
                      timeout=CLOUD_TIMEOUT_SECONDS, max_retries=0, temperature=temperature,
                      max_tokens=MAX_OUTPUT_TOKENS, use_responses_api=False)
    return ChatStructuredModel(chat, provider="dev_cloud", name=model,
                               method=method or CLOUD_METHODS.get(model, DEFAULT_CLOUD_METHOD),
                               health=_cloud_health(preset, key, model, transport), **adapter)


# --- Ollama: продукт, модель на этом компьютере --------------------------------

def _ollama_guard(base_url: str, model: str) -> Callable[[], dict]:
    """Старая проверка app/llm.py:LocalLLM.health: модель установлена и не облачная."""
    from app.llm import LocalLLM

    def check() -> dict:
        result = LocalLLM(base_url, model, provider="ollama").health()
        return {"available": bool(result.get("available")), "error": result.get("error")}

    return check


def make_ollama_model(base_url: str, model: str, *, transport: httpx.BaseTransport | None = None,
                      health: Callable[[], dict] | None = None, **adapter: Any) -> ChatStructuredModel:
    """ChatOllama за той же границей. base_url уже проверен validate_local_url (loopback).

    json_schema: Ollama ограничивает генерацию схемой (format). reasoning=False
    передаёт think=False: у Qwen «размышления» выключены, как в app/llm.py.
    """
    from langchain_ollama import ChatOllama

    health = health or _ollama_guard(base_url, model)

    def before_call() -> None:
        state = health()
        if not state.get("available"):
            raise ModelBoundaryError(state.get("error") or "local_model_unavailable")

    client_kwargs: dict[str, Any] = {"trust_env": False, "follow_redirects": False, "timeout": TIMEOUT_SECONDS}
    if transport is not None:
        client_kwargs["transport"] = transport
    # base_url передаётся всегда: без него клиент взял бы OLLAMA_HOST из окружения.
    chat = ChatOllama(model=model, base_url=base_url, reasoning=False, temperature=0,
                      num_predict=MAX_OUTPUT_TOKENS, num_ctx=16384, client_kwargs=client_kwargs)
    adapter.setdefault("lock", _OLLAMA_LOCK)
    return ChatStructuredModel(chat, provider="ollama", name=model, method="json_schema",
                               before_call=before_call, health=health, **adapter)


def build_model(settings: Any) -> ChatStructuredModel:
    """Модель по настройкам запуска (settings.Settings): PUNKT_V2_PROVIDER и PUNKT_V2_MODEL."""
    if settings.provider == "dev_cloud":
        return make_cloud_model(settings.cloud, settings.model, method=settings.model_method)
    return make_ollama_model(settings.ollama_url, settings.model)
