"""Чужая модель для замера: любой OpenAI-совместимый сервер (vLLM, SGLang, llama.cpp, LM Studio). Только для
скриптов оценки: приложение произвольных адресов не принимает (punkt_v2/models.py, CLOUDS).

Адрес, модель и ключ берутся из окружения или из .env проекта:
    PUNKT_EVAL_BASE_URL=http://10.0.0.5:8000/v1
    PUNKT_EVAL_MODEL=Qwen/Qwen3.5-35B-A3B     имя, как его отдаёт сервер (GET /models)
    PUNKT_EVAL_API_KEY=...                    если сервер без ключа, не задавать
По желанию, если выбор пробы не подходит:
    PUNKT_EVAL_METHOD=function_calling | json_schema
    PUNKT_EVAL_THINKING=template | effort | reasoning | plain      как выключать рассуждения, см. THINKING

Договоры на сервер уходят только из открытых наборов: провайдер у модели dev_cloud, и граф, условия и риски
проходят те же ворота open_data_gate, что и облако. Адрес и ключ в отчёты не попадают.

probe() выясняет, чего не узнать заранее: отвечает ли сервер, как у него выключить рассуждения, какой способ
ответа по схеме работает и с какой скоростью модель читает и пишет.
"""
from __future__ import annotations

import ipaddress
import json
import re
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import httpx  # noqa: E402

from punkt_v2.model_boundary import ModelBoundaryError  # noqa: E402
from punkt_v2.models import MAX_OUTPUT_TOKENS, ChatStructuredModel, _Chat, _NoAsyncTransport, read_dotenv_value  # noqa: E402
from punkt_v2.qa_schemas import make_answer_schema  # noqa: E402

BASE_URL, MODEL, KEY = "PUNKT_EVAL_BASE_URL", "PUNKT_EVAL_MODEL", "PUNKT_EVAL_API_KEY"
METHOD, THINKING_NAME = "PUNKT_EVAL_METHOD", "PUNKT_EVAL_THINKING"
METHODS = ("function_calling", "json_schema")  # при равном счёте первый: им мерили qwen3.5-9b
# Чем выключают рассуждения. Сервер, который параметр не знает, его пропускает или отвечает 400: проба видит и то и то.
THINKING = {"template": {"chat_template_kwargs": {"enable_thinking": False}},  # vLLM, SGLang, llama.cpp: Qwen и похожие
            "effort": {"reasoning_effort": "none"},                            # Ollama, часть шлюзов
            "reasoning": {"reasoning": {"effort": "none"}},                    # AITunnel, OpenRouter
            "plain": {}}                                                       # модель без рассуждений
TIMEOUT = 300.0   # ответ идёт не потоком, поэтому это предел на весь ответ
RETRIES = 4       # при 429, 5xx и обрыве: паузы 2, 4, 8, 16 с
TRIES = 3         # сколько ответов по схеме просить каждым способом
CONTEXT = 6600 + MAX_OUTPUT_TOKENS  # самый длинный промпт (риски, final_eval.LONGEST_PROMPT) и ответ


class ServerProblem(RuntimeError):
    """Замер начинать нельзя: понятная причина для человека, без ключа и адреса."""


@dataclass(frozen=True)
class EvalServer:
    base_url: str
    model: str
    key: str = field(default="", repr=False)
    method: str = METHODS[0]
    thinking: str = "template"

    @classmethod
    def from_env(cls) -> "EvalServer":
        values = {name: read_dotenv_value(name) or "" for name in (BASE_URL, MODEL, KEY, METHOD, THINKING_NAME)}
        if missing := [name for name in (BASE_URL, MODEL) if not values[name]]:
            raise ServerProblem(f"Не задано: {', '.join(missing)} (переменные окружения или .env).")
        for name, known in ((METHOD, METHODS), (THINKING_NAME, tuple(THINKING))):
            if values[name] and values[name] not in known:
                raise ServerProblem(f"{name}: нужно одно из {', '.join(known)}.")
        return cls(clean_url(values[BASE_URL]), values[MODEL], values[KEY], values[METHOD] or METHODS[0],
                   values[THINKING_NAME] or "template")

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.key}"} if self.key else {}

    def extra_body(self) -> dict:
        # langchain-openai шлёт max_completion_tokens; серверы, которые знают только max_tokens, без него не остановились бы.
        return {"max_tokens": MAX_OUTPUT_TOKENS, **THINKING[self.thinking]}


def clean_url(value: str) -> str:
    """Адрес до /v1 включительно. Логин и пароль в адресе не принимаем: они попали бы в сообщения об ошибках."""
    parts = urlsplit(value.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.query or parts.fragment:
        raise ServerProblem(f"{BASE_URL}: нужен адрес вида http://сервер:8000/v1, без пароля и параметров.")
    path = parts.path.rstrip("/").removesuffix("/chat/completions") or "/v1"
    return f"{parts.scheme}://{parts.netloc}{path}"


def open_channel(server: EvalServer) -> bool:
    """Ключ уйдёт по http на адрес в интернете: его увидит любой по дороге."""
    parts = urlsplit(server.base_url)
    if parts.scheme == "https" or not server.key or parts.hostname == "localhost":
        return False
    try:
        return ipaddress.ip_address(parts.hostname).is_global
    except ValueError:
        return True


def make_server_model(server: EvalServer, *, method: str | None = None, timeout: float | None = None,
                      transport: httpx.BaseTransport | None = None, **adapter) -> ChatStructuredModel:
    """Тот же адаптер, что у облака (граница, повторы, приём ответа), с другим адресом и без учёта денег."""
    from langchain_openai import ChatOpenAI
    limit = timeout or TIMEOUT
    limits = (10.0, limit, 30.0, limit)
    client = httpx.Client(trust_env=False, follow_redirects=False, transport=transport, timeout=limits)
    chat = ChatOpenAI(model=server.model, base_url=server.base_url, api_key=server.key or "none", http_client=client,
                      http_async_client=httpx.AsyncClient(transport=_NoAsyncTransport()), openai_proxy=None,
                      timeout=limits, max_retries=0, temperature=0.0, max_tokens=MAX_OUTPUT_TOKENS,
                      use_responses_api=False, extra_body=server.extra_body())
    return ChatStructuredModel(_Chat(chat), provider="dev_cloud", name=server.model, method=method or server.method,
                               **{"retries": RETRIES, **adapter})


# --- Проба ---------------------------------------------------------------------------

FRAGMENTS = ("[s1] 3.1. Работнику устанавливается должностной оклад 80 000 рублей в месяц.\n"
             "[s2] 5.2. Работник предупреждает работодателя о расторжении договора за две недели.\n"
             "[s3] 6.1. Пятидневная рабочая неделя с двумя выходными днями.\n")
QUESTIONS = ("Какой оклад?", "За сколько предупреждать об увольнении?", "Какой штраф за опоздание?")
LONG_TEXT = ROOT / "data" / "labor" / "txt" / "rostrud_td_bessrochnyj.txt"  # открытая форма: на ней меряется скорость
SYSTEM = "Ответь на вопрос о договоре только по фрагментам. Если ответа в них нет, статус not_found."


def _client(server: EvalServer, timeout: float) -> httpx.Client:
    return httpx.Client(trust_env=False, follow_redirects=False, timeout=timeout, headers=server.headers)


def _post(client: httpx.Client, url: str, body: dict, sleep: Callable[[float], None]) -> httpx.Response:
    """Один запрос пробы с теми же повторами, что у адаптера: занятый сервер не должен решать за нас."""
    for attempt in range(RETRIES + 1):
        try:
            response = client.post(url, json=body)
        except httpx.TimeoutException:
            raise ServerProblem("Сервер не ответил за отведённое время: увеличьте --timeout.") from None
        except httpx.HTTPError as exc:
            if attempt == RETRIES:
                raise ServerProblem(f"Связь с сервером рвётся ({type(exc).__name__}).") from None
        else:
            if response.status_code != 429 and response.status_code < 500:
                return response
            if attempt == RETRIES:
                raise ServerProblem(f"Сервер не принимает запросы: HTTP {response.status_code} "
                                    f"{RETRIES + 1} раз подряд. Попробуйте позже.")
        sleep(2.0 * 2 ** attempt)
    raise AssertionError("цикл выше либо вернул ответ, либо поднял ошибку")


def read_catalog(server: EvalServer, client: httpx.Client) -> int | None:
    """Сервер отвечает, ключ принят, модель есть. Возвращает длину контекста, если сервер её сообщает."""
    try:
        response = client.get(server.base_url + "/models")
    except httpx.HTTPError as exc:
        raise ServerProblem(f"Сервер не отвечает ({type(exc).__name__}): проверьте адрес, порт и VPN.") from None
    if response.status_code in (401, 403):
        raise ServerProblem(f"Ключ не принят (HTTP {response.status_code}): проверьте {KEY}.")
    try:
        models = {m["id"]: m for m in response.json()["data"]} if response.status_code == 200 else {}
    except (ValueError, KeyError, TypeError):
        models = {}
    if not models:
        print("  списка моделей сервер не дал, имя модели проверит первый вопрос")
        return None
    if server.model not in models:
        raise ServerProblem(f"Модели {server.model} на сервере нет. Есть: {', '.join(sorted(models)[:10])}.")
    found = models[server.model]
    length = found.get("max_model_len") or (found.get("meta") or {}).get("n_ctx")  # vLLM; llama-server (на один слот)
    return length if isinstance(length, int) else None


def reasons(reply: dict) -> bool:
    """Модель рассуждала: отдельным полем, тегами в тексте или так долго, что не уложилась в предел."""
    choice, usage = reply["choices"][0], reply.get("usage") or {}
    message = choice["message"]
    return bool(message.get("reasoning_content") or message.get("reasoning") or "think>" in (message.get("content") or "")
                or (usage.get("completion_tokens_details") or {}).get("reasoning_tokens") or choice.get("finish_reason") == "length")


def choose_thinking(server: EvalServer, client: httpx.Client, sleep) -> tuple[str, bool]:
    """(способ, выключены ли рассуждения). Не выключаются никак: первый способ, который сервер принял."""
    body = {"model": server.model, "temperature": 0, "max_tokens": 512, "messages": [{"role": "user", "content":
            "Оклад 80 000 рублей, премия 15% оклада, вычет 13% со всей суммы. Сколько на руки? Ответь одним числом."}]}
    forced, accepted, status = read_dotenv_value(THINKING_NAME), [], 0
    for name in (forced,) if forced else THINKING:
        response = _post(client, server.base_url + "/chat/completions", body | THINKING[name], sleep)
        status = response.status_code
        if status != 200:
            continue
        try:
            if not reasons(response.json()):
                return name, True
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise ServerProblem("Ответ сервера не похож на OpenAI-совместимый: проверьте адрес (обычно он кончается на /v1).") from None
        accepted.append(name)
    if not accepted:
        raise ServerProblem(f"Сервер отклонил простой вопрос: HTTP {status}. Проверьте адрес, модель и ключ.")
    return accepted[-1], False


def try_method(server: EvalServer, method: str, timeout: float, sleep) -> dict:
    """Сколько ответов по схеме вопроса принято границей из TRIES и коды остальных."""
    model = make_server_model(server, method=method, timeout=timeout, sleep=sleep)
    schema, good, errors = make_answer_schema(["s1", "s2", "s3"]), 0, []
    for question in QUESTIONS[:TRIES]:
        try:
            model.answer(schema, SYSTEM, f"Фрагменты:\n{FRAGMENTS}\nВопрос: {question}")
            good += 1
        except ModelBoundaryError as exc:
            errors.append(exc.code)
    return {"accepted": good, "of": TRIES, "errors": errors}


def measure_speed(server: EvalServer, client: httpx.Client) -> dict | None:
    """Один ответ потоком на длинный промпт: токенов в секунду на чтении и письме, секунд до первого слова."""
    # Время в начале: иначе повторная проба прочла бы промпт из кэша сервера, и скорость чтения вышла бы сказочной.
    text = f"Проба {time.time()}\n" + LONG_TEXT.read_text(encoding="utf-8-sig")[:9000]
    body = {"model": server.model, "temperature": 0, "max_tokens": 200, "stream": True, "stream_options": {"include_usage": True},
            "messages": [{"role": "user", "content": f"{text}\n\nПерескажи этот договор в пяти предложениях."}], **THINKING[server.thinking]}
    started, first, pieces, usage = time.monotonic(), None, 0, {}
    try:
        with client.stream("POST", server.base_url + "/chat/completions", json=body) as response:
            if response.status_code != 200:
                return None
            for line in response.iter_lines():
                if not line.startswith("data:") or line.endswith("[DONE]"):
                    continue
                part = json.loads(line[5:])
                usage = part.get("usage") or usage
                delta = (part.get("choices") or [{}])[0].get("delta") or {}
                if any(delta.get(k) for k in ("content", "reasoning_content", "reasoning")):
                    first, pieces = first or time.monotonic(), pieces + 1
    except (httpx.HTTPError, ValueError, AttributeError, TypeError, IndexError):
        return None  # скорость нужна только для прогноза времени
    if first is None or pieces < 2:
        return None
    wrote, waited = max(time.monotonic() - first, 1e-3), max(first - started, 1e-3)
    return {"read": round((usage.get("prompt_tokens") or len(text) * 0.29) / waited, 1),
            "write": round((usage.get("completion_tokens") or pieces) / wrote, 1), "load": 0.0, "first_word": round(waited, 2)}


def probe(server: EvalServer, timeout: float | None = None, sleep: Callable[[float], None] = time.sleep) -> dict:
    """Всё, что нужно знать до замера. ServerProblem: начинать нельзя. Ход печатается по строке на шаг."""
    limit = timeout or TIMEOUT
    if open_channel(server):
        print("  ВНИМАНИЕ: ключ идёт по http без шифрования, лучше https, VPN или туннель ssh")
    with _client(server, limit) as client:
        context = read_catalog(server, client)
        if context:
            print(f"  сервер отвечает, контекст {context} токенов" + ("" if context >= CONTEXT else f": мало, нужно {CONTEXT}"))
        if context and context < CONTEXT:
            raise ServerProblem(f"Контекст {context} токенов, а замеру нужно не меньше {CONTEXT}. "
                                "llama-server с -np N делит -c на N: задайте -c не меньше N × 10240.")
        thinking, quiet = choose_thinking(server, client, sleep)
        print(f"  рассуждения {'выключены' if quiet else 'НЕ ВЫКЛЮЧАЮТСЯ: ответы будут медленными и могут обрезаться'} (способ {thinking})")
        server = EvalServer(server.base_url, server.model, server.key, server.method, thinking)
        forced = read_dotenv_value(METHOD)
        tried = {m: try_method(server, m, limit, sleep) for m in ((forced,) if forced else METHODS)}
        for method, result in tried.items():
            print(f"  {method}: принято {result['accepted']} из {result['of']}"
                  + (f" ({', '.join(sorted(set(result['errors'])))})" if result["errors"] else ""))
        method = max(tried, key=lambda m: tried[m]["accepted"])  # при равенстве первый из METHODS
        if not tried[method]["accepted"]:
            raise ServerProblem("Ни одного ответа по схеме: этой модели или серверу замер не подходит. "
                                "vLLM для function_calling запускают с --enable-auto-tool-choice и --tool-call-parser; "
                                "старый llama-server не принимает длинные строки в схеме (maxLength), его надо обновить.")
        speed = measure_speed(server, client)
    print(f"  выбран способ {method}; " + (f"читает {speed['read']:.0f} токенов в секунду, пишет {speed['write']:.0f}, до первого слова "
                                           f"{speed['first_word']:.1f} с" if speed else "скорость не измерена"))
    return {"model": server.model, "context": context, "thinking": thinking, "thinking_off": quiet, "method": method,
            "tried": tried, "speed": speed}


def choice_env(found: dict) -> dict[str, str]:
    """Выбор пробы для скриптов оценки: они читают его через EvalServer.from_env."""
    return {METHOD: found["method"], THINKING_NAME: found["thinking"]}


def file_name(model: str) -> str:
    """Имя модели для имён файлов: у чужих серверов в нём бывают «/» и «:»."""
    return re.sub(r"[^\w.-]+", "-", model)
