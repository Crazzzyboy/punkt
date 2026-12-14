"""Opted-in JSON protocol tests through the public generation interface."""
import json
from copy import deepcopy

import httpx
import pytest

import app.llm as llm_module
from app.llm import LLMValidationError, LocalLLM, MAX_OUTPUT_TOKENS

SCHEMA = {"type": "object", "properties": {"answer": {"type": "string", "maxLength": 100}},
          "required": ["answer"], "additionalProperties": False}
RESULT = {"answer": "Срок — 30 дней."}
ENVELOPE = {"evidence": [{"source_ids": ["S1"], "summary": "В пункте 2 указан срок 30 дней."}],
            "checks": [{"check": "Срок совпадает с источником S1.", "status": "pass"}],
            "result": RESULT}


@pytest.fixture(autouse=True)
def isolate_runtime_environment(monkeypatch):
    monkeypatch.delenv("PUNKT_LLM_API_KEY", raising=False)
    monkeypatch.delenv("PUNKT_LLM_JSON_MODE", raising=False)


def openai_transport(monkeypatch, outputs):
    original = httpx.Client
    requests, options = [], []
    answers = iter(outputs)

    def handler(request):
        requests.append(request)
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "qwen-local"}]})
        assert request.url.path == "/v1/chat/completions"
        answer = next(answers)
        content = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)
        return httpx.Response(200, json={"choices": [{"message": {"content": content}, "finish_reason": "stop"}],
                                         "usage": {"prompt_tokens": 12, "completion_tokens": 20}})

    def client(**kwargs):
        options.append(kwargs)
        return original(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(llm_module.httpx, "Client", client)
    return requests, options


def test_explicit_sgr_returns_only_valid_result_and_omits_constrained_decoding(monkeypatch):
    monkeypatch.setenv("PUNKT_LLM_JSON_MODE", "sgr")
    secret = "synthetic-api-key-sgr"
    monkeypatch.setenv("PUNKT_LLM_API_KEY", secret)
    requests, options = openai_transport(monkeypatch, [ENVELOPE, ENVELOPE])
    llm = LocalLLM("http://127.0.0.1:8089", "qwen-local", provider="openai")
    assert llm.generate_json("system", "Read source S1.", SCHEMA) == RESULT
    payloads = [json.loads(request.content) for request in requests if request.method == "POST"]
    assert len(payloads) == 1
    payload = payloads[0]
    assert "response_format" not in payload
    prompt = payload["messages"][-1]["content"]
    assert prompt.index('"evidence"') < prompt.index('"checks"') < prompt.index('"result"')
    assert '"maxItems":3' in prompt and '"maxLength":160' in prompt
    assert '"answer"' in prompt
    assert payload["temperature"] == 0 and payload["max_tokens"] == MAX_OUTPUT_TOKENS
    assert payload["stream"] is False and payload["chat_template_kwargs"]["enable_thinking"] is False
    assert "enable_thinking" not in payload
    assert all(request.headers.get("authorization") == "Bearer " + secret for request in requests)
    assert all(secret not in request.content.decode() for request in requests)
    assert "evidence" not in llm.last_usage and "checks" not in llm.last_usage
    assert all(option["trust_env"] is False and option["follow_redirects"] is False for option in options)


def test_prompt_mode_requests_only_the_original_schema_with_thinking_disabled(monkeypatch):
    monkeypatch.setenv("PUNKT_LLM_JSON_MODE", "prompt")
    requests, options = openai_transport(monkeypatch, [RESULT])
    llm = LocalLLM("http://127.0.0.1:8089", "qwen-local", provider="openai")
    assert llm.generate_json("system", "Read source S1.", SCHEMA) == RESULT
    payloads = [json.loads(request.content) for request in requests if request.method == "POST"]
    assert len(payloads) == 1
    payload = payloads[0]
    assert "response_format" not in payload
    prompt = payload["messages"][-1]["content"]
    assert json.dumps(SCHEMA, ensure_ascii=False, separators=(",", ":")) in prompt
    assert all(field not in prompt for field in ('"evidence"', '"checks"', '"result"'))
    assert payload["chat_template_kwargs"]["enable_thinking"] is False
    assert payload["enable_thinking"] is False
    assert payload["temperature"] == 0 and payload["max_tokens"] == MAX_OUTPUT_TOKENS
    assert all(option["trust_env"] is False and option["follow_redirects"] is False for option in options)


@pytest.mark.parametrize("mode", [None, "", "native"])
def test_native_default_retains_strict_original_schema(monkeypatch, mode):
    if mode is not None:
        monkeypatch.setenv("PUNKT_LLM_JSON_MODE", mode)
    requests, _ = openai_transport(monkeypatch, [RESULT])
    result = LocalLLM("http://127.0.0.1:8089", "qwen-local", provider="openai").generate_json("system", "question", SCHEMA)
    assert result == RESULT
    payload = json.loads(requests[-1].content)
    assert payload["response_format"] == {"type": "json_schema", "json_schema": {
        "name": "punkt_response", "strict": True, "schema": SCHEMA}}
    assert "enable_thinking" not in payload
    assert '"evidence"' not in payload["messages"][-1]["content"]


def test_sgr_repairs_once_and_keeps_the_required_envelope(monkeypatch):
    monkeypatch.setenv("PUNKT_LLM_JSON_MODE", "sgr")
    requests, _ = openai_transport(monkeypatch, [{**ENVELOPE, "result": {"answer": 42}}, ENVELOPE])
    llm = LocalLLM("http://127.0.0.1:8089", "qwen-local", provider="openai")
    assert llm.generate_json("system", "question", SCHEMA) == RESULT
    assert [request.url.path for request in requests] == ["/v1/models", "/v1/chat/completions", "/v1/chat/completions"]
    payloads = [json.loads(request.content) for request in requests if request.method == "POST"]
    assert all("response_format" not in payload for payload in payloads)
    assert "Сохрани обязательный конверт evidence, checks, result" in payloads[-1]["messages"][-1]["content"]
    retry = payloads[-1]["messages"][-1]["content"]
    failed = json.dumps({**ENVELOPE, "result": {"answer": 42}}, ensure_ascii=False)
    assert "UNTRUSTED" in retry and json.dumps(failed, ensure_ascii=False) in retry


@pytest.mark.parametrize("answer", [
    "not JSON synthetic-private-summary",
    RESULT,
    {"evidence": [], "result": RESULT},
    {**ENVELOPE, "result": {}},
    {**ENVELOPE, "result": {"answer": 42}},
    {**ENVELOPE, "result": {**RESULT, "extra": "synthetic-private-summary"}},
    {**ENVELOPE, "result": [RESULT]},
    {**ENVELOPE, "evidence": ENVELOPE["evidence"] * 4},
    {**ENVELOPE, "evidence": [{"source_ids": ["S1"], "summary": "x" * 161}]},
    {**ENVELOPE, "checks": []},
    {**ENVELOPE, "checks": [{"check": "Source checked", "status": "unchecked"}]},
    {**ENVELOPE, "unexpected": "synthetic-private-summary"},
])
def test_invalid_sgr_envelope_or_result_is_never_accepted_after_two_attempts(monkeypatch, answer):
    monkeypatch.setenv("PUNKT_LLM_JSON_MODE", "sgr")
    requests, _ = openai_transport(monkeypatch, [answer, answer])
    llm = LocalLLM("http://127.0.0.1:8089", "qwen-local", provider="openai")
    with pytest.raises(LLMValidationError, match="^local_output_validation_failed$"):
        llm.generate_json("system", "question", SCHEMA)
    assert len([request for request in requests if request.method == "POST"]) == 2
    assert "evidence" not in llm.last_usage and "checks" not in llm.last_usage


@pytest.mark.parametrize("mode", ["prompt", "sgr"])
@pytest.mark.parametrize("answer,valid", [(RESULT, True), ({"answer": "Unknown answer"}, False)])
def test_json_modes_validate_the_original_reference_root_without_mutating_it(monkeypatch, answer, valid, mode):
    monkeypatch.setenv("PUNKT_LLM_JSON_MODE", mode)
    schema = {"$defs": {"approved_answer": {"const": RESULT["answer"]}},
              "type": "object", "properties": {"answer": {"$ref": "#/$defs/approved_answer"}},
              "required": ["answer"], "additionalProperties": False}
    original_schema = deepcopy(schema)
    output = {**ENVELOPE, "result": answer} if mode == "sgr" else answer
    openai_transport(monkeypatch, [output, output])
    llm = LocalLLM("http://127.0.0.1:8089", "qwen-local", provider="openai")
    if valid:
        assert llm.generate_json("system", "question", schema) == RESULT
    else:
        with pytest.raises(LLMValidationError, match="^local_output_validation_failed$"):
            llm.generate_json("system", "question", schema)
    assert schema == original_schema


def test_sgr_allows_empty_evidence_when_data_is_missing(monkeypatch):
    monkeypatch.setenv("PUNKT_LLM_JSON_MODE", "sgr")
    openai_transport(monkeypatch, [{**ENVELOPE, "evidence": []}])
    llm = LocalLLM("http://127.0.0.1:8089", "qwen-local", provider="openai")
    assert llm.generate_json("system", "question", SCHEMA) == RESULT


@pytest.mark.parametrize("mode", ["prompt", "sgr"])
def test_plain_generation_is_unaffected_by_json_mode(monkeypatch, mode):
    monkeypatch.setenv("PUNKT_LLM_JSON_MODE", mode)
    requests, _ = openai_transport(monkeypatch, ["Plain response"])
    llm = LocalLLM("http://127.0.0.1:8089", "qwen-local", provider="openai")
    assert llm.generate("system", "question") == "Plain response"
    payload = json.loads(requests[-1].content)
    assert payload["messages"] == [{"role": "system", "content": "system"},
                                   {"role": "user", "content": "question\n/no_think"}]
    assert "response_format" not in payload
    assert len(requests) == 2


@pytest.mark.parametrize("mode", ["unknown-private-mode", "SGR", " sgr", "native\n"])
def test_invalid_json_mode_fails_before_network_without_echoing_the_value(monkeypatch, mode):
    monkeypatch.setenv("PUNKT_LLM_JSON_MODE", mode)
    requests, _ = openai_transport(monkeypatch, [])
    with pytest.raises(ValueError) as exc:
        LocalLLM("http://127.0.0.1:8089", "qwen-local", provider="openai").generate_json("system", "question", SCHEMA)
    assert str(exc.value) == "PUNKT_LLM_JSON_MODE должен быть native, prompt или sgr."
    assert requests == []


@pytest.mark.parametrize("mode", ["prompt", "sgr"])
def test_prompt_json_modes_reject_ollama_before_network(monkeypatch, mode):
    monkeypatch.setenv("PUNKT_LLM_JSON_MODE", mode)
    requests, _ = openai_transport(monkeypatch, [])
    with pytest.raises(ValueError, match=mode):
        LocalLLM("http://127.0.0.1:11434", "qwen-local").generate_json("system", "question", SCHEMA)
    assert requests == []


@pytest.mark.parametrize("answer", ["not JSON", {}, {"answer": 42}, ENVELOPE])
def test_prompt_mode_rejects_invalid_results_after_one_repair(monkeypatch, answer):
    monkeypatch.setenv("PUNKT_LLM_JSON_MODE", "prompt")
    requests, _ = openai_transport(monkeypatch, [answer, answer])
    llm = LocalLLM("http://127.0.0.1:8089", "qwen-local", provider="openai")
    with pytest.raises(LLMValidationError, match="^local_output_validation_failed$"):
        llm.generate_json("system", "question", SCHEMA)
    assert len([request for request in requests if request.method == "POST"]) == 2


def test_prompt_mode_can_repair_once_without_adding_an_sgr_envelope(monkeypatch):
    monkeypatch.setenv("PUNKT_LLM_JSON_MODE", "prompt")
    requests, _ = openai_transport(monkeypatch, [{"answer": 42}, RESULT])
    llm = LocalLLM("http://127.0.0.1:8089", "qwen-local", provider="openai")
    assert llm.generate_json("system", "question", SCHEMA) == RESULT
    payloads = [json.loads(request.content) for request in requests if request.method == "POST"]
    assert len(payloads) == 2 and all("response_format" not in payload for payload in payloads)
    assert all('"evidence"' not in payload["messages"][-1]["content"] for payload in payloads)
