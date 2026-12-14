"""Подтверждение распознанного текста через API v2 (задача 36).

Скан имитируется: после разбора текстового договора часть фрагментов помечается
quality=needs_review прямо в хранилище, как это делает OCR (app/parsing.py).
Модель: заглушка StubModel, сеть не нужна.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from punkt_v2.api import create_app
from punkt_v2.model_boundary import StubModel
from punkt_v2.settings import Settings

from test_documents_api import SAMPLE, ask, upload, wait

QUESTION = "Какой испытательный срок?"


@pytest.fixture
def model():
    return StubModel()


@pytest.fixture
def server(tmp_path, model):
    # Условия и риски моделью выключены: тест про вопросы, заглушка вопросов не знает их схем.
    with TestClient(create_app(Settings(data_dir=tmp_path, retriever="legacy", fields_model=False, risks_model=False),
                               model=model),
                    base_url="http://127.0.0.1") as client:
        client.headers["X-CSRF-Token"] = client.get("/api/health").json()["csrf_token"]
        yield client


def as_scan(client, identifier: str) -> dict:
    """Все фрагменты договора как неуверенное распознавание, затем повторный анализ по ним."""
    def mark(d):
        for span in d["spans"]:
            span["quality"] = "needs_review"
    client.app.state.runtime.store.update(identifier, mark)
    assert client.post(f"/api/documents/{identifier}/analyse").status_code == 202
    return wait(client, identifier)


@pytest.fixture
def scan(server):
    return as_scan(server, wait(server, upload(server)["id"])["id"])


def review(client, doc, **body):
    return client.post(f"/api/documents/{doc['id']}/ocr-review",
                       json={"source_revision": doc["source_revision"], **body})


def test_whole_document_confirmation_lets_model_answer(server, scan, model):
    assert any(f["rule_id"] == "ocr_review" for f in scan["findings"])
    before = ask(server, scan["id"], QUESTION).json()
    assert before["mode"] == "extractive" and model.calls == []

    response = review(server, scan)
    assert response.status_code == 200
    doc = response.json()
    assert all(s["text_reviewed"] for s in doc["spans"])
    # Замечание «Нужно подтвердить распознанный текст» больше не показывается.
    assert not any(f["rule_id"] == "ocr_review" for f in doc["findings"])
    # Повтор ничего не ломает.
    assert review(server, doc).status_code == 200

    after = ask(server, scan["id"], QUESTION).json()
    assert after["mode"] == "llm" and len(model.calls) == 1


def test_one_file_or_one_fragment(server, scan):
    file_id = scan["files"][0]["id"]
    assert review(server, scan, file_id="0" * 32).status_code == 404
    doc = review(server, scan, file_id=file_id).json()
    assert all(s["text_reviewed"] for s in doc["spans"] if s["file_id"] == file_id)

    other = as_scan(server, wait(server, upload(server)["id"])["id"])
    span = other["spans"][0]
    url = f"/api/documents/{other['id']}/spans/{span['id']}/confirm"
    stale = server.post(url, json={"expected_revision": span["revision"] + 1, "source_revision": other["source_revision"]})
    assert stale.status_code == 409
    doc = server.post(url, json={"expected_revision": span["revision"], "source_revision": other["source_revision"]}).json()
    assert [s["text_reviewed"] for s in doc["spans"]] == [True] + [False] * (len(doc["spans"]) - 1)


def test_protections(server, scan):
    # Без токена CSRF и с чужого сайта: отказ, как у остальных изменяющих запросов.
    assert server.post(f"/api/documents/{scan['id']}/ocr-review", json={"source_revision": 1},
                       headers={"X-CSRF-Token": "wrong"}).status_code == 403
    assert server.post(f"/api/documents/{scan['id']}/ocr-review", json={"source_revision": 1},
                       headers={"Origin": "http://evil.example"}).status_code == 403
    # Устаревшая версия источников и лишние поля.
    assert review(server, {**scan, "source_revision": scan["source_revision"] + 1}).status_code == 409
    assert review(server, scan, text="подмена").status_code == 422
    assert server.post("/api/documents/" + "a" * 32 + "/ocr-review", json={"source_revision": 1}).status_code == 404
    assert not any(s["text_reviewed"] for s in server.get(f"/api/documents/{scan['id']}").json()["spans"])


def test_confirmation_is_dropped_on_new_reading(server, scan):
    doc = review(server, scan).json()
    assert all(s["text_reviewed"] for s in doc["spans"])

    # Тот же файл загружен заново: новый документ, его текст не подтверждён.
    again = as_scan(server, wait(server, upload(server, SAMPLE)["id"])["id"])
    assert not any(s["text_reviewed"] for s in again["spans"])

    # Файл прочитан заново (новый разбор): прежние отметки не переносятся.
    def reread(d):
        for file in d["files"]:
            file["parsed"] = False
    server.app.state.runtime.store.update(scan["id"], reread)
    assert server.post(f"/api/documents/{scan['id']}/analyse").status_code == 202
    assert not any(s["text_reviewed"] for s in wait(server, scan["id"])["spans"])
