"""Приложение v2 стартует (в том числе настоящим uvicorn) и отвечает на /api/health."""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from punkt_v2.api import create_app
from punkt_v2.settings import Settings

ROOT = Path(__file__).resolve().parents[1]


def client():
    return TestClient(create_app(Settings(retriever="legacy")), base_url="http://127.0.0.1")


def test_health_has_fields_the_ui_reads():
    response = client().get("/api/health")
    assert response.status_code == 200
    body = response.json()
    for key in ("csrf_token", "limits", "mode", "model", "model_available", "model_check", "model_error", "preview"):
        assert key in body
    assert body["qa_graph"] == "punkt_qa" and body["mode"] == "rules"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_foreign_host_and_missing_csrf_are_refused():
    assert TestClient(create_app(Settings(retriever="legacy")), base_url="http://evil.example").get("/api/health").status_code == 403
    assert client().post("/api/health").json()["code"] == "csrf"


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def test_uvicorn_starts_natively(tmp_path):
    port = free_port()
    # Свой каталог данных: запущенный рядом сервер v2 держит замок на каталоге по умолчанию.
    env = {**os.environ, "PUNKT_V2_PORT": str(port), "PYTHONIOENCODING": "utf-8", "PUNKT_V2_DATA_DIR": str(tmp_path)}
    process = subprocess.Popen([sys.executable, "-m", "punkt_v2"], cwd=ROOT, env=env,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        deadline = time.monotonic() + 30
        while True:
            try:
                # trust_env=False: системный прокси не должен перехватывать loopback.
                with httpx.Client(trust_env=False) as http:
                    response = http.get(f"http://127.0.0.1:{port}/api/health", timeout=2)
                break
            except httpx.TransportError:
                assert process.poll() is None, process.stdout.read().decode("utf-8", "replace")
                assert time.monotonic() < deadline, "сервер не поднялся за 30 секунд"
                time.sleep(0.3)
        assert response.status_code == 200 and response.json()["engine"] == "v2"
    finally:
        process.terminate()
        process.wait(timeout=10)


def test_health_reports_real_ocr_status(monkeypatch):
    """ocr в /api/health — ответ app.parsing.ocr_status (Tesseract и языки), с кэшем на минуту."""
    import punkt_v2.api as api
    calls = []
    status = {"available": True, "languages": ["eng", "osd", "rus"]}
    monkeypatch.setattr(api, "ocr_status", lambda: calls.append(1) or status)
    app = client()
    assert app.get("/api/health").json()["ocr"] == status
    assert app.get("/api/health").json()["ocr"] == status and len(calls) == 1
    missing = {"available": False, "languages": [], "error": "Tesseract не установлен"}
    monkeypatch.setattr(api, "ocr_status", lambda: missing)
    assert client().get("/api/health").json()["ocr"] == missing
