"""Граница модели: облако только для открытых данных, приём ответа, настройки."""
from __future__ import annotations

import pytest
from langchain_core.messages import AIMessage
from pydantic import BaseModel

from punkt_v2.model_boundary import (OPEN_DATA_DIRS, CloudNotAllowed, ModelBoundaryError, OpenDataRegistry,
                                     accept_structured_reply, open_data_gate, sha256_file)
from punkt_v2.settings import REMOTE_TRACING_VARIABLES, Settings, disable_remote_tracing


class Reply(BaseModel):
    answer: str


def test_registry_hashes_content_not_names(tmp_path):
    (tmp_path / "open.txt").write_bytes("Типовой договор".encode())
    registry = OpenDataRegistry.from_dirs([tmp_path])
    renamed = tmp_path / "other"
    renamed.mkdir()
    (renamed / "open.txt").write_bytes("Договор пользователя".encode())
    assert sha256_file(tmp_path / "open.txt") in registry.hashes
    assert sha256_file(renamed / "open.txt") not in registry.hashes


def test_real_open_datasets_are_registered():
    sample = next(p for p in OPEN_DATA_DIRS[0].rglob("*") if p.is_file())
    assert sha256_file(sample) in OpenDataRegistry.from_dirs().hashes


@pytest.mark.parametrize("hashes", [[], ["unknown"], ["known", "unknown"]])
def test_cloud_refuses_documents_outside_open_data(hashes):
    with pytest.raises(CloudNotAllowed):
        open_data_gate("dev_cloud", hashes, OpenDataRegistry(frozenset({"known"})))


def test_cloud_accepts_open_document_and_ollama_accepts_any():
    registry = OpenDataRegistry(frozenset({"known"}))
    open_data_gate("dev_cloud", ["known"], registry)
    open_data_gate("ollama", ["private"], registry)


@pytest.mark.parametrize("hashes", [[], ["unknown"], ["known", "unknown"]])
def test_cloud_any_document_mode_lets_everything_through(hashes):
    open_data_gate("dev_cloud", hashes, OpenDataRegistry(frozenset({"known"}), any_document=True))
    with pytest.raises(CloudNotAllowed):  # неизвестный провайдер не пропускается и в этом режиме
        open_data_gate("other", hashes, OpenDataRegistry(frozenset(), any_document=True))


def reply(raw, parsed=Reply(answer="ok"), error=None):
    return {"raw": raw, "parsed": parsed, "parsing_error": error}


@pytest.mark.parametrize("raw,code", [
    (AIMessage("{}", response_metadata={"done_reason": "length"}), "model_output_truncated"),
    (AIMessage("{}", response_metadata={"finish_reason": "length"}), "model_output_truncated"),
    (AIMessage("", additional_kwargs={"refusal": "нет"}), "model_refusal"),
    (AIMessage("", tool_calls=[{"name": "run", "args": {}, "id": "1"}]), "model_unexpected_tool_call"),
])
def test_bad_replies_are_rejected(raw, code):
    with pytest.raises(ModelBoundaryError) as error:
        accept_structured_reply(reply(raw), method="json_schema")
    assert error.value.code == code and not error.value.retryable


def test_schema_error_is_retryable():
    with pytest.raises(ModelBoundaryError) as error:
        accept_structured_reply(reply(AIMessage("{"), None, ValueError("bad json")), method="json_schema")
    assert error.value.retryable


def test_good_replies_pass_in_both_methods():
    parsed = Reply(answer="ok")
    assert accept_structured_reply(reply(AIMessage("{}", response_metadata={"done_reason": "stop"}), parsed),
                                   method="json_schema") is parsed
    tool_call = AIMessage("", tool_calls=[{"name": "Reply", "args": {"answer": "ok"}, "id": "1"}])
    assert accept_structured_reply(reply(tool_call, parsed), method="function_calling") is parsed


def test_settings_default_is_local_ollama():
    settings = Settings.from_env({})
    assert settings.provider == "ollama" and settings.host == "127.0.0.1"


@pytest.mark.parametrize("env", [
    {"PUNKT_V2_PROVIDER": "openai"},
    {"PUNKT_V2_PROVIDER": "dev_cloud"},  # облако без адреса и модели
    {"PUNKT_V2_OLLAMA_URL": "http://10.0.0.5:11434"},  # Ollama не на этом компьютере
    {"PUNKT_V2_HOST": "0.0.0.0"},
])
def test_settings_reject_unsafe_values(env):
    with pytest.raises(ValueError):
        Settings.from_env(env)


def test_remote_tracing_is_forced_off():
    env = {"LANGSMITH_TRACING": "true", "LANGCHAIN_TRACING_V2": "true"}
    disable_remote_tracing(env)
    assert all(env[name] == "false" for name in REMOTE_TRACING_VARIABLES)
