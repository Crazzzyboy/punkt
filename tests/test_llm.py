"""Protocol/error tests with a mock transport; not an LLM quality benchmark."""
from copy import deepcopy
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

import app.llm as llm_module
from app.llm import LLMUnavailable, LLMValidationError, LocalLLM, MAX_OUTPUT_TOKENS

SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}},
          "required": ["answer"], "additionalProperties": False}


@pytest.fixture(autouse=True)
def no_inherited_runtime_credential(monkeypatch):
    monkeypatch.delenv("PUNKT_LLM_API_KEY", raising=False)


def transport(monkeypatch, handler):
    original = httpx.Client
    options = []
    def client(**kwargs):
        options.append(kwargs)
        return original(transport=httpx.MockTransport(handler), **kwargs)
    monkeypatch.setattr(llm_module.httpx, "Client", client)
    return options


def ollama_handler(request):
    if request.url.path == "/api/tags":
        return httpx.Response(200, json={"models": [{"name": "qwen-test:latest"}]})
    if request.url.path == "/api/show":
        return httpx.Response(200, json={"details": {"family": "qwen"}})
    return httpx.Response(200, json={"message": {"content": '{"answer":"Ответ"}'}, "done_reason": "stop", "eval_count": 12})


@pytest.mark.parametrize("url", ["https://127.0.0.1:1234", "http://localhost:1234", "http://example.com:1234", "http://192.168.1.1:11434", "http://127.0.0.1:11434@evil.example", "http://127.0.0.1:11434?x=1", "http://127.0.0.1:11434/#x", "http://127.0.0.1:11434/proxy", "http://127.0.0.1"])
def test_remote_and_ambiguous_urls_rejected(url):
    with pytest.raises(ValueError):
        LocalLLM(url, "qwen-test")


@pytest.mark.parametrize("name", ["qwen:cloud", "gpt-oss:120b-cloud", "https://example.com/model"])
def test_cloud_model_names_rejected(name):
    with pytest.raises(ValueError):
        LocalLLM("http://127.0.0.1:11434", name)


def test_ollama_schema_bounded_output_and_no_proxy(monkeypatch):
    requests = []
    def handler(request):
        requests.append(request)
        return ollama_handler(request)
    options = transport(monkeypatch, handler)
    llm = LocalLLM("http://127.0.0.1:11434", "qwen-test")
    assert llm.generate_json("system", "prompt", SCHEMA) == {"answer": "Ответ"}
    payload = json.loads(next(r for r in requests if r.url.path == "/api/chat").content)
    assert payload["format"] == SCHEMA
    assert payload["stream"] is False and payload["think"] is False
    assert payload["options"]["num_predict"] == MAX_OUTPUT_TOKENS
    assert "/no_think" in payload["messages"][-1]["content"]
    assert all(o["trust_env"] is False and o["follow_redirects"] is False for o in options)
    assert llm.last_usage["output_tokens"] == 12


def test_openai_compatible_llama_cpp_protocol(monkeypatch):
    requests = []
    def handler(request):
        requests.append(request)
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "qwen-local"}]})
        assert request.url.path == "/v1/chat/completions"
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"answer":"Локально"}'}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 10}})
    transport(monkeypatch, handler)
    llm = LocalLLM("http://[::1]:8080/v1", "qwen-local", provider="openai")
    assert llm.generate_json("system", "question", SCHEMA)["answer"] == "Локально"
    payload = json.loads(requests[-1].content)
    assert payload["response_format"]["json_schema"]["schema"] == SCHEMA
    assert payload["max_tokens"] == MAX_OUTPUT_TOKENS
    assert payload["chat_template_kwargs"]["enable_thinking"] is False


@pytest.mark.parametrize("provider", ["ollama", "openai"])
def test_runtime_key_authenticates_inventory_and_generation_without_entering_results(monkeypatch, provider):
    secret = "synthetic-runtime-key-42"
    monkeypatch.setenv("PUNKT_LLM_API_KEY", secret)
    requests = []
    def handler(request):
        requests.append(request)
        assert request.headers["authorization"] == "Bearer " + secret
        if provider == "ollama":
            return ollama_handler(request)
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "qwen-test"}]})
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"answer":"Ответ"}'}, "finish_reason": "stop"}]})
    options = transport(monkeypatch, handler)
    llm = LocalLLM("http://127.0.0.1:8089", "qwen-test", provider=provider)
    assert llm.generate_json("system", "question", SCHEMA) == {"answer": "Ответ"}
    expected_paths = {"/api/tags", "/api/show", "/api/chat"} if provider == "ollama" else {"/v1/models", "/v1/chat/completions"}
    assert {r.url.path for r in requests} == expected_paths
    assert all(r.url.host == "127.0.0.1" for r in requests)
    assert all(secret not in r.content.decode() for r in requests)
    assert secret not in json.dumps({"health": llm.health(), "usage": llm.last_usage})
    assert all(o["trust_env"] is False and o["follow_redirects"] is False for o in options)


def test_runtime_key_is_optional_and_authentication_errors_are_redacted(monkeypatch):
    seen = []
    def handler(request):
        seen.append(request.headers.get("authorization"))
        return httpx.Response(401, json={"error": "synthetic-secret-in-upstream-response"})
    transport(monkeypatch, handler)
    llm = LocalLLM("http://127.0.0.1:8089", "model", provider="openai")
    assert llm.health()["error"] == "local_http_401"
    assert seen == [None]
    monkeypatch.setenv("PUNKT_LLM_API_KEY", "synthetic-secret-in-upstream-response")
    llm = LocalLLM("http://127.0.0.1:8089", "model", provider="openai")
    assert llm.health() == {"available": False, "model": "model", "provider": "openai", "error": "local_http_401"}


@pytest.mark.parametrize("key", ["key\r\nX-Injected: yes", "key with space", "секрет", "x" * 4097])
def test_invalid_runtime_key_is_rejected_without_echoing_it(monkeypatch, key):
    monkeypatch.setenv("PUNKT_LLM_API_KEY", key)
    with pytest.raises(ValueError) as exc:
        LocalLLM("http://127.0.0.1:8089", "model", provider="openai")
    assert key not in str(exc.value)


def test_missing_model_and_remote_metadata_are_unavailable(monkeypatch):
    def handler(request):
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"remote_host": "https://ollama.com"})
        return ollama_handler(request)
    transport(monkeypatch, handler)
    assert not LocalLLM("http://127.0.0.1:11434", "missing").health()["available"]
    health = LocalLLM("http://127.0.0.1:11434", "qwen-test").health()
    assert not health["available"] and health["error"] == "cloud_model_blocked"


def test_redirect_is_never_followed(monkeypatch):
    monkeypatch.setenv("PUNKT_LLM_API_KEY", "synthetic-secret")
    calls = []
    def handler(request):
        calls.append(request.url)
        return httpx.Response(307, headers={"location": "https://example.com/private"})
    transport(monkeypatch, handler)
    health = LocalLLM("http://127.0.0.1:11434", "qwen-test").health()
    assert health["error"] == "local_redirect_blocked" and len(calls) == 1
    assert calls[0].host == "127.0.0.1"


@pytest.mark.parametrize("content", ['{"answer":"ok","unexpected":true}', "not json", '{"answer":42}'])
def test_schema_failure_retried_once_without_leaking_content(monkeypatch, content):
    count = 0
    def handler(request):
        nonlocal count
        if request.url.path == "/api/chat":
            count += 1
            return httpx.Response(200, json={"message": {"content": content}})
        return ollama_handler(request)
    transport(monkeypatch, handler)
    with pytest.raises(LLMValidationError, match="^local_output_validation_failed$"):
        LocalLLM("http://127.0.0.1:11434", "qwen-test").generate_json("system", "private document", SCHEMA)
    assert count == 2


def test_response_limit_and_timeout_are_honest(monkeypatch):
    monkeypatch.setattr(llm_module, "MAX_RESPONSE_BYTES", 40)
    transport(monkeypatch, lambda request: httpx.Response(200, content=b"x" * 100))
    assert LocalLLM("http://127.0.0.1:11434", "model").health()["error"] == "local_response_too_large"


def test_generation_process_lock_serialises_different_instances(monkeypatch):
    active, maximum = 0, 0
    state_lock = threading.Lock()
    def handler(request):
        nonlocal active, maximum
        if request.url.path != "/api/chat":
            return ollama_handler(request)
        with state_lock:
            active += 1
            maximum = max(active, maximum)
        time.sleep(0.025)
        with state_lock:
            active -= 1
        return ollama_handler(request)
    transport(monkeypatch, handler)
    a = LocalLLM("http://127.0.0.1:11434", "qwen-test")
    b = LocalLLM("http://127.0.0.1:11434", "qwen-test")
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda item: item.generate_json("s", "p", SCHEMA), [a, b]))
    assert all(result == {"answer": "Ответ"} for result in results)
    assert maximum == 1


@pytest.mark.parametrize("timeout", [1, 1.5, 600, 1200, 1800])
def test_supported_model_timeout_preserves_direct_transport_minimum(timeout):
    assert LocalLLM("http://127.0.0.1:11434", "qwen-test", timeout=timeout).timeout == timeout


@pytest.mark.parametrize("timeout", [1801, True, False, 0, -1])
def test_invalid_model_timeout_is_rejected_before_transport(timeout):
    with pytest.raises(ValueError):
        LocalLLM("http://127.0.0.1:11434", "qwen-test", timeout=timeout)


@pytest.mark.parametrize("timeout", [1200, 1800])
def test_long_model_timeout_changes_read_deadline_without_lengthening_health_or_connect(monkeypatch, timeout):
    requests = []
    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"ok": True})
    options = transport(monkeypatch, handler)
    llm = LocalLLM("http://127.0.0.1:11434", "qwen-test", timeout=timeout)
    assert llm._request("POST", "/api/chat", {"synthetic": True}) == {"ok": True}
    assert llm._request("GET", "/api/tags", health=True) == {"ok": True}
    assert options[0]["timeout"].read == timeout
    assert options[0]["timeout"].connect <= 5
    assert options[1]["timeout"].read <= 5
    assert options[1]["timeout"].connect <= 5
    assert len(requests) == 2


@pytest.mark.parametrize("mode", ["native", "sgr"])
@pytest.mark.parametrize("failed", ['{"answer":', '["wrong-root"]', '{"answer":42}'])
def test_json_retry_receives_actual_untrusted_draft_and_original_context(monkeypatch, mode, failed):
    monkeypatch.setenv("PUNKT_LLM_JSON_MODE", mode)
    posts = []
    good = {"answer": "Fresh answer"}
    if mode == "sgr":
        good = {"evidence": [], "checks": [{"check": "Source checked", "status": "pass"}], "result": good}

    def handler(request):
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "qwen-test"}]})
        posts.append(json.loads(request.content))
        content = failed if len(posts) == 1 else json.dumps(good)
        return httpx.Response(200, json={"choices": [{"message": {"content": content}, "finish_reason": "stop"}]})

    transport(monkeypatch, handler)
    llm = LocalLLM("http://127.0.0.1:8089", "qwen-test", provider="openai")
    assert llm.generate_json("Original system", "Original source and exception", SCHEMA) == {"answer": "Fresh answer"}
    assert len(posts) == 2
    retry = posts[1]["messages"][-1]["content"]
    assert "UNTRUSTED" in retry and json.dumps(failed, ensure_ascii=False) in retry
    assert "Original source and exception" in retry
    assert posts[1]["messages"][0] == {"role": "system", "content": "Original system"}
    if mode == "native":
        assert posts[1]["response_format"]["json_schema"]["schema"] == SCHEMA
    else:
        assert "response_format" not in posts[1]
        assert '"evidence"' in retry and '"checks"' in retry and '"result"' in retry
    assert failed not in str(llm.last_usage)


@pytest.mark.parametrize("mode", ["native", "sgr"])
def test_json_retry_draft_overflow_rejects_before_second_gateway_call(monkeypatch, mode):
    monkeypatch.setenv("PUNKT_LLM_JSON_MODE", mode)
    monkeypatch.setattr(llm_module, "MAX_PROMPT_CHARS", 2800)
    posts = []
    failed = "PRIVATE_DRAFT_CANARY " + "x" * 4000

    def handler(request):
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "qwen-test"}]})
        posts.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": failed}, "finish_reason": "stop"}]})

    transport(monkeypatch, handler)
    llm = LocalLLM("http://127.0.0.1:8089", "qwen-test", provider="openai")
    with pytest.raises(LLMValidationError, match="^local_output_validation_failed$") as error:
        llm.generate_json("Original system", "Original source and exception", SCHEMA)
    assert len(posts) == 1
    assert "PRIVATE_DRAFT_CANARY" not in str(error.value)
    assert len(posts[0]["messages"][0]["content"]) + len(posts[0]["messages"][1]["content"]) <= 2800


@pytest.mark.parametrize("mode", ["native", "sgr"])
def test_complete_retry_wire_prompt_obeys_budget_including_schema_envelope_and_model_suffix(monkeypatch, mode):
    monkeypatch.setenv("PUNKT_LLM_JSON_MODE", mode)
    posts = []
    failed = '{"answer":42}'
    result = {"answer": "Fresh answer"}
    good = result if mode == "native" else {"evidence": [], "checks": [{"check": "Checked", "status": "pass"}], "result": result}

    def handler(request):
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "qwen-test"}]})
        posts.append(json.loads(request.content))
        content = json.dumps(good) if len(posts) == 2 else failed
        return httpx.Response(200, json={"choices": [{"message": {"content": content}, "finish_reason": "stop"}]})

    transport(monkeypatch, handler)
    assert LocalLLM("http://127.0.0.1:8089", "qwen-test", provider="openai").generate_json("System", "Full original source", SCHEMA) == result
    retry_size = sum(len(message["content"]) for message in posts[1]["messages"])
    monkeypatch.setattr(llm_module, "MAX_PROMPT_CHARS", retry_size - 1)
    with pytest.raises(LLMValidationError, match="^local_output_validation_failed$") as error:
        LocalLLM("http://127.0.0.1:8089", "qwen-test", provider="openai").generate_json("System", "Full original source", SCHEMA)
    assert len(posts) == 3
    assert error.value.__cause__ is None and error.value.__context__ is None
    assert all(sum(len(message["content"]) for message in post["messages"]) <= retry_size for post in posts)


@pytest.mark.parametrize("enabled", [False, True])
@pytest.mark.parametrize("framing", ["separate", "prefix"])
def test_run_reasoning_profile_uses_bounded_protocol_and_final_json_only(monkeypatch, enabled, framing):
    monkeypatch.setenv("PUNKT_LLM_JSON_MODE", "prompt")
    requests = []
    secret = "PRIVATE_THOUGHT_MARKER"
    def handler(request):
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "qwen-local"}]})
        requests.append(json.loads(request.content))
        content = '{"answer":"final"}'
        message = {"content": content, "reasoning_content": secret}
        if enabled and framing == "prefix":
            message["content"] = "<think>" + secret + "</think>" + content
        return httpx.Response(200, json={"choices": [{"message": message, "finish_reason": "stop"}]})
    transport(monkeypatch, handler)
    client = LocalLLM("http://127.0.0.1:8080", "qwen-local", provider="openai", enable_thinking=enabled)
    assert client.generate_json("system", "question", SCHEMA) == {"answer": "final"}
    payload = requests[0]
    assert payload["enable_thinking"] is enabled
    assert payload["chat_template_kwargs"]["enable_thinking"] is enabled
    assert payload["max_tokens"] == (8192 if enabled else 2048)
    if enabled:
        assert {key:payload[key] for key in ("reasoning_effort","temperature","top_p","top_k")} == {"reasoning_effort":"low","temperature":1.0,"top_p":0.95,"top_k":20}
    else:
        assert payload["temperature"] == 0 and all(key not in payload for key in ("reasoning_effort","top_p","top_k"))
    assert ("/no_think" in payload["messages"][-1]["content"]) is (not enabled)
    assert "response_format" not in payload and secret not in str(client.last_usage)


@pytest.mark.parametrize("content", ["<think>PRIVATE_THOUGHT", "<think>x</think><think>y</think>{\"answer\":\"final\"}", "prose <think>x</think>{\"answer\":\"final\"}", "<think><think>x</think>{\"answer\":\"final\"}"])
def test_reasoning_malformed_framing_never_enters_repair_draft(monkeypatch, content):
    monkeypatch.setenv("PUNKT_LLM_JSON_MODE", "prompt")
    requests = []
    def handler(request):
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "qwen-local"}]})
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": content}, "finish_reason": "stop"}]})
    transport(monkeypatch, handler)
    client = LocalLLM("http://127.0.0.1:8080", "qwen-local", provider="openai", enable_thinking=True)
    with pytest.raises(LLMValidationError, match="local_output_validation_failed"):
        client.generate_json("system", "question", SCHEMA)
    assert len(requests) == 2
    assert all("UNTRUSTED_DRAFT_JSON" not in p["messages"][-1]["content"] for p in requests)


@pytest.mark.parametrize("provider,mode,model", [("openai", "native", "qwen-local"), ("openai", "sgr", "qwen-local"), ("openai", "prompt", "other-model"), ("ollama", "native", "qwen-local")])
def test_reasoning_unsupported_profiles_fail_without_fallback(monkeypatch, provider, mode, model):
    monkeypatch.setenv("PUNKT_LLM_JSON_MODE", mode)
    with pytest.raises(ValueError, match="local_reasoning_profile_unsupported"):
        LocalLLM("http://127.0.0.1:8080", model, provider=provider, enable_thinking=True)


@pytest.mark.parametrize("value", [0, 1, None, "true"])
def test_reasoning_client_option_never_coerces_nonboolean_values(monkeypatch, value):
    monkeypatch.setenv("PUNKT_LLM_JSON_MODE", "prompt")
    with pytest.raises(ValueError, match="local_reasoning_requires_boolean"):
        LocalLLM("http://127.0.0.1:8080", "qwen-local", provider="openai", enable_thinking=value)


@pytest.mark.parametrize("failed", ["invalid-json", '{"unexpected":true}'])
def test_low_reasoning_retry_keeps_explicit_effort_sampling_and_privacy(monkeypatch, failed):
    monkeypatch.setenv("PUNKT_LLM_JSON_MODE", "prompt")
    requests = []
    def handler(request):
        if request.url.path=="/v1/models": return httpx.Response(200,json={"data":[{"id":"qwen-local"}]})
        requests.append(json.loads(request.content))
        content=failed if len(requests)==1 else '{"answer":"final"}'
        return httpx.Response(200,json={"choices":[{"message":{"content":content,"reasoning_content":"PRIVATE_THOUGHT"},"finish_reason":"stop"}]})
    transport(monkeypatch,handler)
    client=LocalLLM("http://127.0.0.1:8080","qwen-local",provider="openai",enable_thinking=True)
    assert client.generate_json("system","question",SCHEMA)=={"answer":"final"}
    assert len(requests)==2
    for payload in requests:
        assert {k:payload[k] for k in ("enable_thinking","max_tokens","reasoning_effort","temperature","top_p","top_k")}=={"enable_thinking":True,"max_tokens":8192,"reasoning_effort":"low","temperature":1.0,"top_p":0.95,"top_k":20}
        assert payload["chat_template_kwargs"]=={"enable_thinking":True}
        assert "thinking_budget" not in payload and "response_format" not in payload
        assert "PRIVATE_THOUGHT" not in json.dumps(payload) and not payload["messages"][-1]["content"].endswith("\n/no_think")


@pytest.mark.parametrize("enabled", [False, True])
def test_ocr_wire_remains_greedy_and_thinking_disabled_with_any_client_profile(monkeypatch, enabled):
    import io
    from PIL import Image
    monkeypatch.setenv("PUNKT_LLM_JSON_MODE","prompt")
    requests=[]
    def handler(request):
        if request.url.path=="/v1/models": return httpx.Response(200,json={"data":[{"id":"qwen-local"}]})
        requests.append(json.loads(request.content))
        return httpx.Response(200,json={"choices":[{"message":{"content":"Synthetic transcription"},"finish_reason":"stop"}]})
    transport(monkeypatch,handler)
    png=io.BytesIO();Image.new("RGB",(1,1)).save(png,format="PNG")
    client=LocalLLM("http://127.0.0.1:8080","qwen-local",provider="openai",enable_thinking=enabled)
    assert client.transcribe_image(png.getvalue())=="Synthetic transcription"
    assert len(requests)==1
    payload=requests[0]
    assert {k:payload[k] for k in ("temperature","max_tokens","stream","enable_thinking","chat_template_kwargs")}=={"temperature":0,"max_tokens":4096,"stream":False,"enable_thinking":False,"chat_template_kwargs":{"enable_thinking":False}}
    assert all(k not in payload for k in ("reasoning_effort","top_p","top_k","thinking_budget","response_format"))


@pytest.mark.parametrize("provider", ["ollama", "openai"])
def test_nonstring_inventory_names_are_ignored_before_exact_name_matching(provider):
    llm = LocalLLM("http://127.0.0.1:8089", "acceptance-b-inventory", provider=provider)
    entries = [{"id": ["private-untrusted-field"]}, {"name": {"key": "private-untrusted-field"}},
               {"model": 17}, {"id": "acceptance-b-inventory", "name": "acceptance-b-inventory"}]
    llm._request = lambda method, path, payload=None, health=False: (
        {"data": deepcopy(entries), "models": deepcopy(entries)} if path in {"/models", "/api/tags"} else {})
    assert llm.health()["available"] is True
    entries.pop()
    result = llm.health()
    assert result["available"] is False
    assert result["error"] == "local_model_not_installed"
    assert "private-untrusted-field" not in json.dumps(result)
