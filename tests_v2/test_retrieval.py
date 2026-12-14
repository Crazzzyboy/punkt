"""Поиск за переключателем PUNKT_V2_RETRIEVER (punkt_v2/retrieval.py).

Большинство тестов идут на поддельной модели (векторы по словам), им нужен только
numpy. Тест с настоящими весами e5 пропускается, если пакетов или весов нет.
"""
from __future__ import annotations

import re
import sys
import threading
import time
import zlib
from pathlib import Path

import pytest

from app.retrieval import retrieve_spans
from punkt_v2.qa_graph import build_qa_graph
from punkt_v2.retrieval import (E5_MODEL, PASSAGE_PREFIX, QUERY_PREFIX, E5Encoder, E5Search, Unavailable,
                                legacy_search, load_from_cache, retriever_from_env)
from punkt_v2.settings import Settings

np = pytest.importorskip("numpy")

QUESTION = "Какой оклад у работника?"


class FakeModel:
    """Модель без весов: вектор = мешок первых пяти букв слов. Запоминает вызовы."""

    def __init__(self):
        self.calls: list[tuple[str, int]] = []

    def encode(self, texts, prompt=None, normalize_embeddings=False, **kwargs):
        self.calls.append((prompt, len(texts)))
        out = np.zeros((len(texts), 64), dtype="float32")
        for row, text in enumerate(texts):
            for word in re.findall(r"\w+", text.lower()):
                out[row, zlib.crc32(word[:5].encode()) % 64] += 1
        if normalize_embeddings:
            out /= np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)
        return out


def fake_encoder(model=None, revision="rev-1") -> E5Encoder:
    model = model or FakeModel()
    return E5Encoder(load=lambda: (model, revision)).load_now()


def passages(model: FakeModel) -> int:
    return sum(n for prompt, n in model.calls if prompt == PASSAGE_PREFIX)


def ask(document, retriever, question=QUESTION):
    return build_qa_graph(None, retriever=retriever).invoke({"question": question, "document": document})


# --- Переключатель ------------------------------------------------------------------


def test_switch_defaults_to_e5():
    assert retriever_from_env({}) == "e5" and Settings().retriever == "e5"
    assert Settings.from_env({}).retriever == "e5"
    assert Settings.from_env({"PUNKT_V2_RETRIEVER": "legacy"}).retriever == "legacy"
    with pytest.raises(ValueError):
        Settings.from_env({"PUNKT_V2_RETRIEVER": "bm25"})


def test_legacy_behaviour_unchanged(document):
    """Граф без retriever ищет тем же retrieve_spans с теми же параметрами, что раньше."""
    state = ask(document, None)
    expected = retrieve_spans(document["spans"], QUESTION, limit=6, max_chars=18000)
    assert [s["id"] for s in state["candidates"]] == [s["id"] for s in expected]
    assert state["retriever"] == "legacy" and state["answer"]["retriever"] == "legacy"
    assert not any("e5" in x for x in state["answer"]["limitations"])
    assert legacy_search(QUESTION, document["spans"], 6).spans == expected


# --- e5 на поддельной модели ----------------------------------------------------------


def test_e5_uses_saved_vectors_and_prefixes(document, tmp_path):
    model = FakeModel()
    search = E5Search(fake_encoder(model), tmp_path)
    stats = search.build_index(document)
    assert stats == {"retriever": "e5", "embedded_count": 4, "reused_count": 0}
    assert (tmp_path / document["id"] / "e5_index.npz").is_file()
    assert model.calls == [(PASSAGE_PREFIX, 4)]

    for question in (QUESTION, "Когда можно расторгнуть договор?"):
        state = ask(document, search, question)
        assert state["retriever"] == "e5" and state["answer"]["retriever"] == "e5"
    # Вопросы не пересчитали ни одного фрагмента: только векторы вопросов с префиксом query.
    assert passages(model) == 4
    assert [c for c in model.calls if c[0] == QUERY_PREFIX] == [(QUERY_PREFIX, 1)] * 2
    assert {s["id"] for s in state["candidates"]} <= {s["id"] for s in document["spans"]}


def test_rebuild_reuses_unchanged_vectors(document, tmp_path):
    model = FakeModel()
    search = E5Search(fake_encoder(model), tmp_path)
    search.build_index(document)
    document["spans"][1]["text"] += " Оклад пересматривается ежегодно."
    assert search.build_index(document) == {"retriever": "e5", "embedded_count": 1, "reused_count": 3}
    assert passages(model) == 5


def test_e5_respects_limit(document, tmp_path):
    search = E5Search(fake_encoder(), tmp_path)
    search.build_index(document)
    assert len(search(QUESTION, document["spans"], 2, document).spans) == 2


# --- Откат на legacy --------------------------------------------------------------------


def unavailable(code):
    def load():
        raise Unavailable(code, "нет")
    return load


@pytest.mark.parametrize("code", ["packages_missing", "weights_missing"])
def test_without_packages_or_weights_falls_back(document, tmp_path, code):
    encoder = E5Encoder(load=unavailable(code)).load_now()
    assert encoder.state == "unavailable" and encoder.reason == code
    search = E5Search(encoder, tmp_path)
    assert search.build_index(document) == {"retriever": "legacy_fallback", "fallback": code}
    state = ask(document, search)
    assert state["retriever"] == "legacy_fallback" and state["retriever_fallback"] == code
    assert state["answer"]["retriever"] == "legacy_fallback"
    assert any("Поиск по смыслу (e5) сейчас недоступен" in x for x in state["answer"]["limitations"])
    # Найдено ровно то же, что нашёл бы legacy.
    assert state["candidates"] == ask(document, None)["candidates"]


def test_model_still_loading_falls_back(document, tmp_path):
    release = threading.Event()
    encoder = E5Encoder(load=lambda: (release.wait(10), (FakeModel(), "r"))[1])
    encoder.start()
    try:
        found = E5Search(encoder, tmp_path)(QUESTION, document["spans"], 6, document)
        assert (found.retriever, found.fallback) == ("legacy_fallback", "loading")
    finally:
        release.set()
    assert encoder.wait(10) and encoder.state == "ready"


def test_missing_or_stale_index_falls_back_without_encoding_passages(document, tmp_path):
    model = FakeModel()
    search = E5Search(fake_encoder(model), tmp_path)
    assert search(QUESTION, document["spans"], 6, document).fallback == "index_missing"
    search.build_index(document)
    original = document["spans"][0]["text"]
    document["spans"][0]["text"] = "Текст изменён после разбора."
    assert search(QUESTION, document["spans"], 6, document).fallback == "index_stale"
    document["spans"][0]["text"] = original
    assert search(QUESTION, document["spans"], 6, document).retriever == "e5"
    # Новая ревизия модели (или версия нарезки): индекс прежней не годится.
    newer = E5Search(fake_encoder(FakeModel(), revision="rev-2"), tmp_path)
    assert newer(QUESTION, document["spans"], 6, document).fallback == "index_stale"
    assert passages(model) == 4  # при вопросах фрагменты не пересчитывались


def test_packages_missing_is_reported(monkeypatch):
    monkeypatch.setitem(sys.modules, "sentence_transformers", None)  # import упадёт ImportError
    with pytest.raises(Unavailable) as exc:
        load_from_cache()
    assert exc.value.code == "packages_missing" and "requirements-v2-e5.txt" in exc.value.message


def test_weights_missing_names_download_command():
    pytest.importorskip("sentence_transformers")
    with pytest.raises(Unavailable) as exc:
        load_from_cache("intfloat/no-such-model-in-cache")  # только кэш: в сеть не идёт
    assert exc.value.code == "weights_missing" and "snapshot_download" in exc.value.message


# --- Через API и трассу -------------------------------------------------------------------


def test_api_with_e5_indexes_on_parse_and_traces_search(tmp_path):
    from fastapi.testclient import TestClient

    from punkt_v2.api import create_app
    from punkt_v2.traces import read_spans
    sample = Path(__file__).resolve().parents[1] / "data" / "samples" / "employment.txt"
    model = FakeModel()
    app = create_app(Settings(data_dir=tmp_path, retriever="e5"), encoder=E5Encoder(load=lambda: (model, "rev-1")))
    with TestClient(app, base_url="http://127.0.0.1") as client:
        health = client.get("/api/health").json()
        client.headers["X-CSRF-Token"] = health["csrf_token"]
        assert health["retriever"]["requested"] == "e5"
        doc = client.post("/api/documents", files=[("files", (sample.name, sample.read_bytes(), "text/plain"))],
                          data={"profile": "employment", "party": "employee"}).json()
        deadline = time.monotonic() + 60
        while client.get(f"/api/documents/{doc['id']}").json()["status"] in {"queued", "parsing", "analyzing"}:
            assert time.monotonic() < deadline
            time.sleep(0.1)
        embedded = passages(model)
        assert embedded > 0 and (tmp_path / "documents" / doc["id"] / "e5_index.npz").is_file()
        answer = client.post(f"/api/documents/{doc['id']}/ask", json={"question": "Какой испытательный срок?"}).json()
        assert answer["retriever"] == "e5"
        assert passages(model) == embedded
        assert client.get("/api/health").json()["retriever"]["state"] == "ready"
    spans = read_spans(tmp_path / "logs")
    assert any(s["name"] == "jobs.embed" and s.get("retriever") == "e5" and s.get("embedded_count") == embedded
               for s in spans)
    assert any(s["name"] == "qa.retrieve" and s.get("retriever") == "e5" for s in spans)


def test_api_default_e5_falls_back_when_weights_missing(tmp_path):
    """Умолчание e5, а модели нет: сервер работает, разбор идёт, вопрос уходит на legacy с оговоркой."""
    from fastapi.testclient import TestClient

    from punkt_v2.api import create_app
    sample = Path(__file__).resolve().parents[1] / "data" / "samples" / "employment.txt"
    app = create_app(Settings(data_dir=tmp_path), encoder=E5Encoder(load=unavailable("weights_missing")))
    with TestClient(app, base_url="http://127.0.0.1") as client:
        health = client.get("/api/health").json()
        client.headers["X-CSRF-Token"] = health["csrf_token"]
        assert health["retriever"]["requested"] == "e5"
        doc = client.post("/api/documents", files=[("files", (sample.name, sample.read_bytes(), "text/plain"))],
                          data={"profile": "employment", "party": "employee"}).json()
        deadline = time.monotonic() + 60
        while client.get(f"/api/documents/{doc['id']}").json()["status"] in {"queued", "parsing", "analyzing"}:
            assert time.monotonic() < deadline
            time.sleep(0.1)
        answer = client.post(f"/api/documents/{doc['id']}/ask", json={"question": "Какой испытательный срок?"}).json()
        assert answer["retriever"] == "legacy_fallback"
        assert client.get("/api/health").json()["retriever"]["state"] == "unavailable"


def test_api_legacy_is_explicit_choice(tmp_path):
    from fastapi.testclient import TestClient

    from punkt_v2.api import create_app
    app = create_app(Settings(data_dir=tmp_path, retriever="legacy"))
    assert app.state.semantic is None
    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert client.get("/api/health").json()["retriever"] == {"requested": "legacy", "state": "ready"}


# --- Настоящие веса (пропуск, если их нет) ---------------------------------------------------


@pytest.fixture(scope="module")
def real_encoder():
    encoder = E5Encoder().load_now()
    if encoder.state != "ready":
        pytest.skip(f"e5 недоступен: {encoder.message}")
    return encoder


def test_real_e5_finds_meaning_not_words(document, tmp_path, real_encoder):
    """Слов «получать», «уйти» в тексте договора нет, а нужный пункт находится по смыслу."""
    assert real_encoder.name == E5_MODEL
    search = E5Search(real_encoder, tmp_path)
    search.build_index(document)
    found = search("Сколько я буду получать в месяц?", document["spans"], 1, document)
    assert found.retriever == "e5" and found.spans[0]["clause"] == "3.1"
    found = search("Как уйти с работы по своему желанию?", document["spans"], 1, document)
    assert found.spans[0]["clause"] == "5.2"


def test_trace_shows_fallback(document, tmp_path):
    """Трасса вопроса: retrieve несёт retriever=legacy_fallback и код причины."""
    import json

    from punkt_v2 import traces

    lines: list[str] = []
    logger = type("L", (), {"info": lambda self, m: lines.append(m)})()
    handler = traces.TraceHandler(logger, document_id=document["id"], prompt_version="p", provider=None, model=None)
    search = E5Search(E5Encoder(load=unavailable("weights_missing")).load_now(), tmp_path)
    build_qa_graph(None, retriever=search).invoke({"question": QUESTION, "document": document},
                                                  config={"callbacks": [handler]})
    row = next(r for r in map(json.loads, lines) if r["name"] == "qa.retrieve")
    assert (row["retriever"], row["fallback"]) == ("legacy_fallback", "weights_missing")
    assert "retriever=legacy_fallback" in traces.render_tree([json.loads(x) for x in lines])
