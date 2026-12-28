"""Адаптеры модели (punkt_v2/models.py) на настоящих ChatOpenAI и ChatOllama без сети.

Сервер подменён httpx.MockTransport: LangChain и SDK работают по-настоящему
(запрос, разбор ответа, with_structured_output), а отвечает тест.
"""
from __future__ import annotations

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from punkt_v2 import traces
from punkt_v2.api import create_app
from punkt_v2.model_boundary import ModelBoundaryError, OpenDataRegistry, read_allowlist
from punkt_v2.models import make_cloud_model, make_ollama_model, read_dotenv_value
from punkt_v2.qa_graph import PROMPT_VERSION, build_qa_graph
from punkt_v2.qa_schemas import make_answer_schema
from punkt_v2.settings import Settings, default_allowlist_path

SCHEMA = make_answer_schema(["s1", "s2"])
GOOD = {"source_ids": ["s1"], "status": "answered", "needs_calculation": False, "answer": "Предупредить нужно за две недели."}
USAGE = {"prompt_tokens": 120, "completion_tokens": 30, "total_tokens": 150}


def completion(message: dict, finish: str = "stop", usage: dict = USAGE) -> dict:
    return {"id": "c", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": None, **message},
                         "finish_reason": finish}], "usage": usage}


def tool_call(args: dict, name: str = "ContractAnswer", call_id: str = "1") -> dict:
    return {"id": call_id, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


class Server:
    """Очередь ответов сервера; запросы запоминаются для проверки."""

    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        reply = self.replies.pop(0)
        if isinstance(reply, int):
            return httpx.Response(reply, json={"error": {"message": "x"}})
        return httpx.Response(200, json=reply)

    @property
    def bodies(self) -> list[dict]:
        return [json.loads(r.content) for r in self.requests if r.content]


def cloud(server: Server, method="function_calling", **kw):
    sleeps = []
    model = make_cloud_model("aitunnel", "test-model", method=method, key="k",
                             transport=httpx.MockTransport(server), sleep=sleeps.append, **kw)
    return model, sleeps


def ask(model):
    return model.answer(SCHEMA, "system", "prompt")


# --- Облако: метод, приём ответа, токены -----------------------------------------

def test_function_calling_reply_is_parsed_and_usage_kept():
    server = Server(completion({"tool_calls": [tool_call(GOOD)]}, "tool_calls"))
    model, _ = cloud(server)
    assert ask(model).model_dump() == GOOD
    assert model.last_usage == {"input_tokens": 120, "output_tokens": 30}
    body = server.bodies[0]
    # Схема ушла описанием инструмента, вызов этого инструмента обязателен.
    assert body["tool_choice"]["function"]["name"] == "ContractAnswer" and body["model"] == "test-model"
    assert str(server.requests[0].url) == "https://api.aitunnel.ru/v1/chat/completions"


def test_json_schema_reply_is_parsed():
    server = Server(completion({"content": json.dumps(GOOD, ensure_ascii=False)}))
    model, _ = cloud(server, method="json_schema")
    assert ask(model).model_dump() == GOOD
    assert server.bodies[0]["response_format"]["type"] == "json_schema"


@pytest.mark.parametrize("method,message,finish,code", [
    ("function_calling", {"tool_calls": [tool_call(GOOD)]}, "length", "model_output_truncated"),
    ("json_schema", {"content": '{"source_ids": ["s1"'}, "length", "model_output_truncated"),
    ("json_schema", {"content": None, "refusal": "Не могу помочь."}, "stop", "model_refusal"),
    ("json_schema", {"content": json.dumps(GOOD)}, "content_filter", "model_refusal"),
    ("function_calling", {"tool_calls": [tool_call(GOOD), tool_call(GOOD, call_id="2")]}, "tool_calls",
     "model_unexpected_tool_call"),
    ("json_schema", {"content": "", "tool_calls": [tool_call(GOOD, "run")]}, "tool_calls",
     "model_unexpected_tool_call"),
])
def test_bad_replies_become_boundary_codes(method, message, finish, code):
    model, _ = cloud(Server(completion(message, finish)), method=method)
    with pytest.raises(ModelBoundaryError) as error:
        ask(model)
    assert error.value.code == code and not error.value.retryable


def test_reply_outside_schema_is_retryable():
    bad = {"source_ids": ["s9"], "status": "answered", "needs_calculation": False, "answer": "x"}  # s9 не из найденных фрагментов
    model, _ = cloud(Server(completion({"tool_calls": [tool_call(bad)]}, "tool_calls")))
    with pytest.raises(ModelBoundaryError) as error:
        ask(model)
    assert error.value.code == "model_schema_invalid" and error.value.retryable


def test_bad_json_in_json_schema_is_retryable_too():
    """Негодный JSON здесь разбирает SDK и поднимает своё исключение: это ответ модели, а не сбой сервера."""
    for content in (json.dumps({**GOOD, "status": "yes"}), "```json\n" + json.dumps(GOOD) + "\n```", "Оклад 5"):
        model, _ = cloud(Server(completion({"content": content})), method="json_schema")
        with pytest.raises(ModelBoundaryError) as error:
            ask(model)
        assert error.value.code == "model_schema_invalid" and error.value.retryable


# --- Облако: повтор при 429 и 5xx, ошибки без повтора ------------------------------

def test_rate_limit_and_server_error_are_retried():
    server = Server(429, 503, completion({"tool_calls": [tool_call(GOOD)]}, "tool_calls"))
    model, sleeps = cloud(server)
    assert ask(model).model_dump() == GOOD
    assert len(server.requests) == 3 and sleeps == [2.0, 4.0]


@pytest.mark.parametrize("status,code,calls", [(429, "model_rate_limited", 3), (500, "model_server_error", 3),
                                               (401, "model_http_401", 1), (302, "model_redirect_blocked", 1)])
def test_retries_are_bounded_and_codes_have_no_text(status, code, calls):
    server = Server(status, status, status)
    model, _ = cloud(server)
    with pytest.raises(ModelBoundaryError) as error:
        ask(model)
    assert error.value.code == code and len(server.requests) == calls
    assert str(error.value) == code  # в сообщении только код


def test_timeout_is_not_retried():
    calls = []

    def slow(request):
        calls.append(request)
        raise httpx.ReadTimeout("долго")

    model = make_cloud_model("aitunnel", "m", key="k", transport=httpx.MockTransport(slow), sleep=lambda s: None)
    with pytest.raises(ModelBoundaryError) as error:
        ask(model)
    assert error.value.code == "model_timeout" and len(calls) == 1


def test_network_failure_is_a_code():
    def broken(request):
        raise httpx.ConnectError("нет сети")

    model = make_cloud_model("aitunnel", "m", key="k", transport=httpx.MockTransport(broken),
                             sleep=lambda s: None)
    with pytest.raises(ModelBoundaryError) as error:
        ask(model)
    assert error.value.code == "model_connection_error"


def test_cloud_needs_key(monkeypatch, tmp_path):
    monkeypatch.delenv("AITUNNEL_KEY", raising=False)
    monkeypatch.setattr("punkt_v2.models.ROOT", tmp_path)
    with pytest.raises(ValueError, match="AITUNNEL_KEY"):
        make_cloud_model("aitunnel", "m", key=None)


def test_dotenv_value_with_spaces(monkeypatch, tmp_path):
    monkeypatch.delenv("AITUNNEL_KEY", raising=False)
    (tmp_path / ".env").write_text("# ключ\nAITUNNEL_KEY = sk-test \n", encoding="utf-8")
    assert read_dotenv_value("AITUNNEL_KEY", tmp_path / ".env") == "sk-test"


def test_cloud_health_checks_catalog_without_generation():
    server = Server({"data": [{"id": "test-model"}]}, {"data": [{"id": "other"}]}, 401)
    model, _ = cloud(server)
    assert model.check() == {"available": True, "error": None}
    assert model.check() == {"available": False, "error": "model_not_in_catalog"}
    assert model.check() == {"available": False, "error": "model_http_401"}
    assert all(r.url.path.endswith("/models") for r in server.requests)


# --- Ollama -------------------------------------------------------------------

def ollama_reply(content: str, done: str = "stop") -> dict:
    return {"model": "qwen3.5:9b", "created_at": "2026-12-12T00:00:00Z", "done": True, "done_reason": done,
            "message": {"role": "assistant", "content": content}, "prompt_eval_count": 90, "eval_count": 12}


def ollama(server, available=True):
    health = lambda: {"available": available, "error": None if available else "cloud_model_blocked"}  # noqa: E731
    return make_ollama_model("http://127.0.0.1:11434", "qwen3.5:9b", transport=httpx.MockTransport(server),
                             health=health, sleep=lambda s: None)


def test_ollama_uses_schema_format_and_no_thinking():
    server = Server(ollama_reply(json.dumps(GOOD, ensure_ascii=False)))
    model = ollama(server)
    assert ask(model).model_dump() == GOOD and model.method == "json_schema"
    body = server.bodies[0]
    assert body["think"] is False and body["format"]["title"] == "ContractAnswer"
    assert str(server.requests[0].url).startswith("http://127.0.0.1:11434/api/chat")
    assert model.last_usage == {"input_tokens": 90, "output_tokens": 12}


def test_ollama_truncated_reply_is_rejected():
    with pytest.raises(ModelBoundaryError) as error:
        ask(ollama(Server(ollama_reply('{"source_ids": [', "length"))))
    assert error.value.code == "model_output_truncated"


def test_ollama_guard_runs_before_each_call():
    server = Server()
    with pytest.raises(ModelBoundaryError) as error:
        ask(ollama(server, available=False))
    assert error.value.code == "cloud_model_blocked" and server.requests == []


# --- Граф и трассы с настоящим адаптером ------------------------------------------

def test_graph_with_adapter_writes_tokens_to_trace(document):
    class Log:
        def __init__(self):
            self.lines = []

        def info(self, line):
            self.lines.append(json.loads(line))

    model, _ = cloud(Server(completion({"tool_calls": [tool_call({**GOOD, "source_ids": ["s1"]})]}, "tool_calls")))
    log = Log()
    handler = traces.TraceHandler(log, document_id=document["id"], prompt_version=PROMPT_VERSION,
                                  provider=model.provider, model=model.name)
    graph = build_qa_graph(model, OpenDataRegistry(frozenset({"0" * 64})))
    state = graph.invoke({"question": "За сколько предупредить о расторжении?", "document": document},
                         config={"callbacks": [handler]})
    assert state["answer"]["mode"] == "llm" and state["answer"]["provider"] == "dev_cloud"
    span = next(r for r in log.lines if r["name"] == "qa.ask_model")
    assert span["input_tokens"] == 120 and span["output_tokens"] == 30 and span["model"] == "test-model"
    assert "Предупредить" not in json.dumps(log.lines, ensure_ascii=False)  # текст ответа не в журнале


# --- Список документов, разрешённых облаку владельцем ------------------------------

OWNER = "ab" * 32


def test_allowlisted_document_passes_gate_others_do_not(tmp_path, document):
    allow = tmp_path / "cloud_allowlist.txt"
    allow.write_text(f"# комментарий\n\n{OWNER.upper()}  разрешено владельцем 12.12.2026, обезличен\n",
                     encoding="utf-8")
    registry = OpenDataRegistry.from_dirs([], allowlist=allow)
    assert registry.allowlisted == 1 and OWNER in registry.hashes

    class Counting:
        provider, name, calls = "dev_cloud", "m", 0

        def answer(self, schema, system, prompt):
            Counting.calls += 1
            return schema.model_validate(GOOD)

    graph = build_qa_graph(Counting(), registry)
    question = {"question": "За сколько предупредить о расторжении?"}
    graph.invoke({**question, "document": {**document, "files": [{**document["files"][0], "sha256": OWNER}]}})
    assert Counting.calls == 1
    refused = graph.invoke({**question, "document": document})  # хэш 000…: нет ни в наборах, ни в списке
    assert Counting.calls == 1 and refused["model_error"] == "cloud_not_allowed"


def test_missing_allowlist_means_open_datasets_only(tmp_path):
    assert read_allowlist(tmp_path / "нет.txt") == frozenset()
    assert read_allowlist(None) == frozenset()
    registry = OpenDataRegistry.from_dirs(allowlist=tmp_path / "нет.txt")
    assert registry.allowlisted == 0 and registry.hashes  # открытые наборы на месте


def test_broken_allowlist_line_is_an_error(tmp_path):
    allow = tmp_path / "list.txt"
    allow.write_text("не хэш\n", encoding="utf-8")
    with pytest.raises(ValueError, match="строка 1"):
        read_allowlist(allow)


def test_allowlist_path_default_and_override(tmp_path):
    assert default_allowlist_path({"LOCALAPPDATA": "C:/L"}, "win32").as_posix() == "C:/L/punkt-private/cloud_allowlist.txt"
    assert default_allowlist_path({"PUNKT_V2_CLOUD_ALLOWLIST": str(tmp_path / "a.txt"), "LOCALAPPDATA": "C:/L"}) \
        == tmp_path / "a.txt"


# --- Настройки и /api/health ----------------------------------------------------

@pytest.mark.parametrize("env", [{"PUNKT_V2_PROVIDER": "dev_cloud"},  # без явной модели
                                 {"PUNKT_V2_PROVIDER": "dev_cloud", "PUNKT_V2_MODEL": "m", "PUNKT_V2_CLOUD": "x"},
                                 {"PUNKT_V2_MODEL_METHOD": "json_mode"}])
def test_settings_reject_bad_model_values(env):
    with pytest.raises(ValueError):
        Settings.from_env(env)


def test_settings_cloud_open_data_only():
    assert Settings.from_env({}).cloud_open_data_only is False  # по умолчанию облаку любой документ
    assert Settings.from_env({"PUNKT_V2_CLOUD_OPEN_DATA_ONLY": "1"}).cloud_open_data_only is True
    with pytest.raises(ValueError):
        Settings.from_env({"PUNKT_V2_CLOUD_OPEN_DATA_ONLY": "yes"})


def test_settings_dev_cloud():
    s = Settings.from_env({"PUNKT_V2_PROVIDER": "dev_cloud", "PUNKT_V2_MODEL": "qwen3.5-9b",
                           "PUNKT_V2_CLOUD": "neuraldeep", "PUNKT_V2_MODEL_METHOD": "json_schema"})
    assert (s.provider, s.model, s.cloud, s.model_method) == ("dev_cloud", "qwen3.5-9b", "neuraldeep", "json_schema")


def test_health_reports_model_check(tmp_path):
    server = Server({"data": [{"id": "test-model"}]})
    model, _ = cloud(server)
    settings = Settings(provider="dev_cloud", model="test-model", retriever="legacy", data_dir=tmp_path,
                        cloud_allowlist=tmp_path / "нет.txt")
    client = TestClient(create_app(settings, model=model), base_url="http://127.0.0.1")
    health = client.get("/api/health").json()
    assert (health["mode"], health["model"], health["model_available"], health["model_check"]) == \
        ("llm", "test-model", True, "ok")
    assert health["provider"] == "dev_cloud" and health["local_only"] is False and health["cloud_allowlisted"] == 0
    assert health["cloud_any_document"] is True
    client.get("/api/health")
    assert len(server.requests) == 1  # повторный health в течение минуты берёт проверку из кэша


def test_health_without_model_is_not_checked(tmp_path):
    health = TestClient(create_app(Settings(retriever="legacy", data_dir=tmp_path)), base_url="http://127.0.0.1").get("/api/health").json()
    assert (health["mode"], health["model_available"], health["model_check"]) == ("rules", False, "not_checked")


# --- Рассуждения облачной модели и схема в промпте ---------------------------------

@pytest.mark.parametrize("cloud_name,name,off", [
    ("aitunnel", "qwen3.5-9b", True),       # рассуждает по умолчанию: ответ обрезался, вызов инструмента терялся
    ("aitunnel", "gpt-5.4-mini", False),    # остальным параметр не посылаем
    ("aitunnel", "gpt-oss-20b", False),
    ("neuraldeep", "qwen3.5-9b", False),    # параметр AITunnel, у другого сервера его нет
])
def test_reasoning_is_turned_off_only_where_checked(cloud_name, name, off):
    server = Server(completion({"tool_calls": [tool_call(GOOD)]}, "tool_calls"))
    model = make_cloud_model(cloud_name, name, method="function_calling", key="k", transport=httpx.MockTransport(server))
    assert ask(model).model_dump() == GOOD
    assert server.bodies[0].get("reasoning") == ({"effort": "none"} if off else None)
    assert "extra_body" not in server.bodies[0]


def test_json_schema_shows_field_descriptions_to_the_model():
    server = Server(completion({"content": json.dumps(GOOD)}), completion({"tool_calls": [tool_call(GOOD)]}, "tool_calls"))
    ask(cloud(server, method="json_schema")[0])
    system = server.bodies[0]["messages"][0]["content"]
    assert system.startswith("system\n") and "answered: ответ есть в фрагментах" in system and '"s2"' in system
    ask(cloud(server)[0])  # function_calling: схему показывает провайдер, промпт прежний
    assert server.bodies[1]["messages"][0]["content"] == "system"


@pytest.mark.parametrize("name", ["kimi-k2:cloud", "gpt-oss:120b-cloud", "Qwen:CLOUD"])
def test_cloud_name_in_ollama_is_blocked_before_any_request(name):
    """Ollama сама отправила бы такой запрос в своё облако."""
    server = Server()
    model = make_ollama_model("http://127.0.0.1:9", name, transport=httpx.MockTransport(server))
    assert model.check() == {"available": False, "error": "cloud_model_blocked"}
    with pytest.raises(ModelBoundaryError, match="cloud_model_blocked"):
        ask(model)
    assert server.requests == []
