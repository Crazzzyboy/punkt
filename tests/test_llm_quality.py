"""Memory-bounded grounded profiles at the public inference wire seam."""
import pytest

from app.llm import LocalLLM, request_profile


def test_profile_classes_preserve_legacy_and_bound_grounded():
    assert request_profile(False) == {"enable_thinking": False, "max_tokens": 2048, "applies_to": "fresh_requests"}
    assert request_profile(True) == {"enable_thinking": True, "max_tokens": 8192, "reasoning_effort": "low", "temperature": 1.0, "top_p": .95, "top_k": 20, "applies_to": "fresh_requests"}
    for effort in ("low", "medium", "xhigh"):
        profile = request_profile(True, quality_profile="grounded-v1", reasoning_effort=effort)
        assert profile["max_tokens"] == 6144
        assert profile["reasoning_effort"] == effort
        assert profile["quality_profile"] == "grounded-v1"
    assert request_profile(False, quality_profile="grounded-v1")["max_tokens"] == 2048


@pytest.fixture(autouse=True)
def isolated_runtime(monkeypatch):
    monkeypatch.delenv("PUNKT_LLM_API_KEY", raising=False)
    monkeypatch.setenv("PUNKT_LLM_JSON_MODE", "prompt")


SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"], "additionalProperties": False}


def client(**kwargs):
    return LocalLLM("http://127.0.0.1:8089", "qwen-local", provider="openai", quality_profile="grounded-v1", **kwargs)


def wire(monkeypatch, respond=None):
    import httpx
    import app.llm as module
    import json
    seen = []
    original = httpx.Client
    def handler(request):
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "qwen-local"}]})
        seen.append(json.loads(request.content))
        if respond:
            return respond(request)
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"answer":"ok"}'}, "finish_reason": "stop"}], "usage": {"completion_tokens": 12}})
    monkeypatch.setattr(module.httpx, "Client", lambda **kw: original(transport=httpx.MockTransport(handler), **kw))
    return seen


@pytest.mark.parametrize("thinking,effort", [(True,"low"), (True,"medium"), (True,"xhigh"), (False,"low")])
def test_grounded_primary_and_critic_wire_are_separate_without_mutation(monkeypatch, thinking, effort):
    seen = wire(monkeypatch)
    llm = client(enable_thinking=thinking, reasoning_effort=effort)
    assert llm.generate_json("system", "question", SCHEMA) == {"answer": "ok"}
    assert seen[-1]["max_tokens"] == (6144 if thinking else 2048)
    assert seen[-1]["chat_template_kwargs"] == {"enable_thinking": thinking}
    if thinking:
        assert seen[-1]["reasoning_effort"] == effort
    assert llm.last_usage["phase"] == "primary"
    assert llm.last_usage["attempt_count"] == 1
    assert llm.generate_json_for_phase("system", "question", SCHEMA) == {"answer": "ok"}
    critic = seen[-1]
    assert critic["max_tokens"] == 1536
    assert critic["enable_thinking"] is False
    assert critic["chat_template_kwargs"] == {"enable_thinking": False}
    assert critic["messages"][-1]["content"].endswith("/no_think")
    assert (critic["temperature"], critic["top_p"], critic["top_k"]) == (.7, .8, 20)
    assert "reasoning_effort" not in critic
    assert all("applies_to" not in item and "quality_profile" not in item and "phase" not in item for item in seen)
    assert llm.enable_thinking is thinking
    assert llm.reasoning_effort == effort
    assert llm.last_usage["phase"] == "quality_critic"
    assert llm.last_usage["quality_profile"] == "grounded-v1"
    assert llm.last_usage["max_tokens"] == 1536
    assert llm.phase_profile("quality_critic")["max_tokens"] == 1536


@pytest.mark.parametrize("kwargs", [{"enable_thinking":1}, {"quality_profile":None}, {"quality_profile": []}, {"quality_profile":"unknown"}, {"reasoning_effort":True}, {"reasoning_effort":"high"}, {"reasoning_effort":"medium"}, {"quality_profile":"grounded-v1", "reasoning_effort":"xhigh"}])
def test_invalid_profile_classes_reject_before_http(monkeypatch, kwargs):
    seen = wire(monkeypatch)
    with pytest.raises(ValueError):
        request_profile(**kwargs)
    with pytest.raises(ValueError):
        LocalLLM("http://127.0.0.1:8089", "qwen-local", provider="openai", **kwargs)
    assert seen == []


@pytest.mark.parametrize("phase", ["unknown", None, [], "PRIMARY"])
def test_unknown_phase_rejects_before_http(monkeypatch, phase):
    seen = wire(monkeypatch)
    with pytest.raises(ValueError):
        client().generate_json_for_phase("system", "question", SCHEMA, phase=phase)
    assert seen == []


def test_critic_legacy_is_closed(monkeypatch):
    seen = wire(monkeypatch)
    llm = LocalLLM("http://127.0.0.1:8089", "qwen-local", provider="openai")
    with pytest.raises(ValueError):
        llm.generate_json_for_phase("system", "question", SCHEMA)
    assert seen == []


@pytest.mark.parametrize("mode", ["native", "sgr"])
def test_grounded_requires_qwen_openai_prompt(monkeypatch, mode):
    monkeypatch.setenv("PUNKT_LLM_JSON_MODE", mode)
    with pytest.raises(ValueError, match="local_reasoning_profile_unsupported"):
        client()


@pytest.mark.parametrize("model,provider", [("other", "openai"), ("qwen-local", "ollama")])
def test_grounded_rejects_other_model_or_provider(monkeypatch, model, provider):
    with pytest.raises(ValueError):
        LocalLLM("http://127.0.0.1:8089", model, provider=provider, quality_profile="grounded-v1")


@pytest.mark.parametrize("phase", ["primary", "quality_critic"])
@pytest.mark.parametrize("failure", ["http", "timeout", "connection"])
def test_grounded_transport_failures_never_retry_or_leak(monkeypatch, phase, failure):
    import httpx
    from app.llm import LLMUnavailable
    def respond(request):
        if failure == "http":
            return httpx.Response(500, json={"error": "private-secret-document"})
        if failure == "timeout":
            raise httpx.ReadTimeout("private-secret-document", request=request)
        raise httpx.ConnectError("private-secret-document", request=request)
    seen = wire(monkeypatch, respond)
    llm = client(enable_thinking=True)
    with pytest.raises(LLMUnavailable) as error:
        llm.generate_json_for_phase("system", "question", SCHEMA, phase=phase)
    assert str(error.value) == {"http":"local_http_500", "timeout":"local_timeout", "connection":"local_connection_error"}[failure]
    assert len(seen) == 1
    assert llm.last_usage["attempt_count"] == 1
    assert "private" not in str(llm.last_usage)


@pytest.mark.parametrize("phase", ["primary", "quality_critic"])
def test_grounded_invalid_schema_has_exactly_two_wire_attempts(monkeypatch, phase):
    import httpx
    from app.llm import LLMValidationError
    seen = wire(monkeypatch, lambda request: httpx.Response(200, json={"choices": [{"message": {"content": '{"unexpected":"private"}'}, "finish_reason":"stop"}]}))
    llm = client(enable_thinking=True)
    with pytest.raises(LLMValidationError, match="^local_output_validation_failed$"):
        llm.generate_json_for_phase("system", "question", SCHEMA, phase=phase)
    assert len(seen) == 2
    assert llm.last_usage["attempt_count"] == 2
    assert "private" not in str(llm.last_usage)


@pytest.mark.parametrize("phase", ["primary", "quality_critic"])
def test_grounded_truncated_output_remains_honest(monkeypatch, phase):
    import httpx
    from app.llm import LLMValidationError
    seen = wire(monkeypatch, lambda request: httpx.Response(200, json={"choices": [{"message": {"content": '{"answer":"ok"}'}, "finish_reason":"length"}]}))
    llm = client(enable_thinking=True)
    with pytest.raises(LLMValidationError, match="local_output_truncated"):
        llm.generate_json_for_phase("system", "question", SCHEMA, phase=phase)
    assert len(seen) == 1
    assert llm.last_usage["attempt_count"] == 1


def test_both_phases_share_global_serial_generation_slot(monkeypatch):
    import httpx
    import threading
    import time
    from concurrent.futures import ThreadPoolExecutor
    active = 0
    maximum = 0
    state_lock = threading.Lock()
    def respond(request):
        nonlocal active, maximum
        with state_lock:
            active += 1
            maximum = max(maximum, active)
        time.sleep(.02)
        with state_lock:
            active -= 1
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"answer":"ok"}'}, "finish_reason":"stop"}]} )
    seen = wire(monkeypatch, respond)
    primary, critic = client(enable_thinking=True), client()
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(primary.generate_json, "system", "question", SCHEMA),
                   pool.submit(critic.generate_json_for_phase, "system", "question", SCHEMA)]
        assert [future.result(timeout=3) for future in futures] == [{"answer":"ok"}, {"answer":"ok"}]
    assert maximum == 1
    assert len(seen) == 2


def test_reasoning_trace_is_stripped_and_never_telemetry(monkeypatch):
    import httpx
    wire(monkeypatch, lambda request: httpx.Response(200, json={"choices": [{"message": {"content": '<think>private reasoning</think>{"answer":"ok"}'}, "finish_reason":"stop"}]}))
    llm = client(enable_thinking=True)
    assert llm.generate_json("system", "question", SCHEMA) == {"answer":"ok"}
    assert "private" not in str(llm.last_usage)


@pytest.mark.parametrize("thinking", [False, True])
def test_legacy_wire_is_exact_and_completion_three_args_stays_compatible(monkeypatch, thinking):
    import json
    seen = wire(monkeypatch)
    llm = LocalLLM("http://127.0.0.1:8089", "qwen-local", provider="openai", enable_thinking=thinking)
    assert llm.generate_json("system", "question", SCHEMA) == {"answer":"ok"}
    prompt = "question\nВерни один JSON-объект по схеме, без Markdown:\n" + json.dumps(SCHEMA, ensure_ascii=False, separators=(",", ":"))
    expected = {"model":"qwen-local", "messages":[{"role":"system", "content":"system"}, {"role":"user", "content":prompt + ("" if thinking else "\n/no_think")}], "stream":False, "temperature":1.0 if thinking else 0, "max_tokens":8192 if thinking else 2048, "chat_template_kwargs":{"enable_thinking":thinking}, "enable_thinking":thinking}
    if thinking:
        expected.update(reasoning_effort="low", top_p=.95, top_k=20)
    assert seen == [expected]
    monkeypatch.setattr(llm, "_completion", lambda system, prompt, schema: '{"answer":"patched"}')
    assert llm.generate_json("system", "question", SCHEMA) == {"answer":"patched"}


def test_returned_profiles_cannot_mutate_subsequent_requests(monkeypatch):
    profile = request_profile(True, quality_profile="grounded-v1")
    profile["max_tokens"] = 999999
    llm = client(enable_thinking=True)
    critic = llm.phase_profile("quality_critic")
    critic["enable_thinking"] = True
    critic["max_tokens"] = 999999
    seen = wire(monkeypatch)
    llm.generate_json("system", "question", SCHEMA)
    llm.generate_json_for_phase("system", "question", SCHEMA)
    assert [item["max_tokens"] for item in seen] == [6144, 1536]
    assert seen[-1]["enable_thinking"] is False


@pytest.mark.parametrize("phase", ["primary", "quality_critic"])
@pytest.mark.parametrize("failure,expected", [("invalid_wire_json", "local_invalid_response_json"), ("tool_call", "local_unexpected_tool_call_or_refusal"), ("oversized_content", "local_empty_or_oversized_content")])
def test_grounded_response_safety_failures_propagate_without_retry(monkeypatch, phase, failure, expected):
    import httpx
    from app.llm import LLMValidationError
    def respond(request):
        if failure == "invalid_wire_json":
            return httpx.Response(200, content=b"not wire json")
        message = {"content": '{"answer":"ok"}'}
        if failure == "tool_call":
            message["tool_calls"] = [{"id":"unexpected"}]
        else:
            message["content"] = "x" * 100001
        return httpx.Response(200, json={"choices":[{"message":message, "finish_reason":"stop"}]})
    seen = wire(monkeypatch, respond)
    llm = client(enable_thinking=True)
    with pytest.raises(LLMValidationError, match="^" + expected + "$"):
        llm.generate_json_for_phase("system", "question", SCHEMA, phase=phase)
    assert len(seen) == 1
    assert llm.last_usage["attempt_count"] == 1


@pytest.mark.parametrize("phase", ["primary", "quality_critic"])
@pytest.mark.parametrize("content,schema", [("not generated json", SCHEMA), ('{"answer":42}', SCHEMA), ("[]", {})])
def test_grounded_generated_structure_failures_retain_two_attempts(monkeypatch, phase, content, schema):
    import httpx
    from app.llm import LLMValidationError
    seen = wire(monkeypatch, lambda request: httpx.Response(200, json={"choices":[{"message":{"content":content}, "finish_reason":"stop"}]}))
    llm = client(enable_thinking=True)
    with pytest.raises(LLMValidationError, match="^local_output_validation_failed$"):
        llm.generate_json_for_phase("system", "question", schema, phase=phase)
    assert len(seen) == 2
    assert llm.last_usage["attempt_count"] == 2


@pytest.mark.parametrize("failure", ["invalid_wire_json", "tool_call", "oversized_content"])
def test_legacy_response_failure_retry_behavior_is_preserved(monkeypatch, failure):
    import httpx
    from app.llm import LLMValidationError
    def respond(request):
        if failure == "invalid_wire_json":
            return httpx.Response(200, content=b"not wire json")
        message = {"content": '{"answer":"ok"}'}
        if failure == "tool_call":
            message["tool_calls"] = [{"id":"unexpected"}]
        else:
            message["content"] = "x" * 100001
        return httpx.Response(200, json={"choices":[{"message":message, "finish_reason":"stop"}]})
    seen = wire(monkeypatch, respond)
    llm = LocalLLM("http://127.0.0.1:8089", "qwen-local", provider="openai")
    with pytest.raises(LLMValidationError, match="^local_output_validation_failed$"):
        llm.generate_json("system", "question", SCHEMA)
    assert len(seen) == 2


@pytest.mark.parametrize("failure", ["minItems", "required"])
@pytest.mark.parametrize("repair_success", [True, False])
def test_grounded_schema_repair_class_has_safe_actionable_nested_diagnostics(monkeypatch, failure, repair_success):
    import json
    import httpx
    from copy import deepcopy
    schema = {"type": "object", "properties": {"result": {"type": "object"},
        "checks": {"type": "object", "properties": {"uncertainty": {"type": "object",
            "properties": {"norms": {"type": "array", "minItems": 1}}, "required": ["norms"]}},
            "required": ["uncertainty"]}}, "required": ["result", "checks"]}
    good = {"result": {"id": "C1", "assessment": {"status": "possible_conflict",
        "explanation": "Условие сопоставлено с нормой.", "contract_quote_id": "C1",
        "norms": [{"article": "21", "paragraph_ids": ["P12"]}]},
        "grounding": {"support_fact_ids": [], "applicability": {"state": "supported", "fact_ids": [], "conditions": []},
            "exceptions": [], "counterevidence": [], "application": "Условие сопоставлено с нормой.", "fact_explanation": "Только предоставленные факты."}}, "checks": {
        kind: {"outcome": "supported", "explanation": "ok", "norms": [{"article": "21", "paragraph_ids": ["P12"]}], "fact_ids": []}
        for kind in ("uncertainty",)}}
    bad = deepcopy(good)
    if failure == "minItems":
        bad["checks"]["uncertainty"].update(norms=[], explanation="DO_NOT_ECHO_PRIVATE_OUTPUT")
    else: bad = {}
    def respond(request):
        prompt = json.loads(request.content)["messages"][-1]["content"]
        expected = ('"path":"/checks/uncertainty/norms"' in prompt and '"keyword":"minItems"' in prompt and '"bound":1' in prompt) if failure == "minItems" else ('"path":"/"' in prompt and '"keyword":"required"' in prompt and '"required":["result","checks"]' in prompt)
        value = good if expected and repair_success else bad
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(value)}, "finish_reason": "stop"}]})
    seen = wire(monkeypatch, respond); llm = client()
    if repair_success:
        assert llm.generate_json_for_phase("system", "question", schema) == good
    else:
        from app.llm import LLMValidationError
        with pytest.raises(LLMValidationError, match="^local_output_validation_failed$"):
            llm.generate_json_for_phase("system", "question", schema)
    assert len(seen) == 2 and llm.last_usage["attempt_count"] == 2
    repair = seen[1]["messages"][-1]["content"]
    diagnostic = repair.split("SCHEMA_REPAIR: ", 1)[1].split("\n", 1)[0]
    assert "DO_NOT_ECHO_PRIVATE_OUTPUT" not in diagnostic
    assert "UNTRUSTED_DRAFT_JSON" in repair
    assert seen[1]["max_tokens"] == 1536 and seen[1]["enable_thinking"] is False


def test_grounded_schema_diagnostics_class_never_echoes_instance_keys_or_values(monkeypatch):
    import json
    import httpx
    from app.llm import LLMValidationError
    schema = {"type": "object", "additionalProperties": {"type": "integer", "minimum": 1}}
    secret = "PRIVATE_UNTRUSTED_KEY"
    seen = wire(monkeypatch, lambda request: httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({secret: 0})}, "finish_reason": "stop"}]}))
    llm = client()
    with pytest.raises(LLMValidationError, match="^local_output_validation_failed$"):
        llm.generate_json_for_phase("system", "question", schema)
    assert len(seen) == 2
    repair = seen[1]["messages"][-1]["content"]
    diagnostic = repair.split("SCHEMA_REPAIR: ", 1)[1].split("\n", 1)[0]
    assert secret not in diagnostic and '"keyword":"minimum"' in diagnostic
    assert "UNTRUSTED_DRAFT_JSON" in repair
    assert "PRIVATE" not in str(llm.last_usage)


@pytest.mark.parametrize("failure", ["enum", "required"])
def test_binary_critic_schema_feedback_class_repairs_only_from_safe_decision_hint(monkeypatch, failure):
    import json
    import httpx
    schema = {"type": "object", "properties": {"decision": {"enum": ["accept", "correct"]},
        "result": {"type": ["object", "null"]}}, "required": ["decision", "result"], "additionalProperties": False}
    bad = {"decision": "invalid", "result": None} if failure == "enum" else {"result": None}
    good = {"decision": "accept", "result": None}
    def respond(request):
        prompt = json.loads(request.content)["messages"][-1]["content"]
        exact = ('"path":"/decision"' in prompt and '"keyword":"enum"' in prompt) if failure == "enum" else ('"keyword":"required"' in prompt and '"required":["decision","result"]' in prompt)
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(good if exact else bad)}, "finish_reason": "stop"}]})
    seen = wire(monkeypatch, respond); llm = client()
    assert llm.generate_json_for_phase("system", "question", schema) == good
    assert len(seen) == 2 and llm.last_usage["attempt_count"] == 2
    assert seen[-1]["max_tokens"] == 1536 and seen[-1]["enable_thinking"] is False
