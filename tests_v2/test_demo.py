"""Демо на сервере (settings.Demo, punkt_v2/demo.py, deploy/): вход, учебные договоры, очистка, своя модель.

Обычный режим от демо не зависит: без двух переменных PUNKT_V2_DEMO_* сервер ведёт себя как прежде.
"""
from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

import punkt_v2.demo as demo_module
from punkt_v2.api import create_app
from punkt_v2.demo import PROXY_HEADER, SAMPLES, next_clean
from punkt_v2.fields import StubConditionsModel
from punkt_v2.model_boundary import ModelBoundaryError
from punkt_v2.models import ModelFactory, make_server_model
from punkt_v2.qa_graph import build_qa_graph
from punkt_v2.qa_schemas import make_answer_schema
from punkt_v2.settings import DEFAULT_DEMO_LIMIT_RUB, ModelServer, Settings

from test_documents_api import SAMPLE, ask, upload, wait
from test_models import Server, completion, tool_call

ROOT = Path(__file__).resolve().parents[1]
HASH = "$2a$14$" + "a" * 53
URL = "https://punkt.example.ru"
DEMO = {"PUNKT_V2_DEMO_URL": URL, "PUNKT_V2_DEMO_PASSWORD_HASH": HASH}


def demo_settings(folder, **env) -> Settings:
    return Settings.from_env({**DEMO, "PUNKT_V2_DATA_DIR": str(folder), "PUNKT_V2_RETRIEVER": "legacy", **env})


def open_demo(folder, model=None, **env) -> TestClient:
    return TestClient(create_app(demo_settings(folder, **env), model), base_url=URL, headers={PROXY_HEADER: HASH})


def ready(client):
    """Дождаться, пока учебные договоры разобраны и запомнены."""
    samples = client.app.state.samples
    deadline = time.monotonic() + 90
    while not samples.docs:
        assert time.monotonic() < deadline, "учебные договоры не разобрались"
        time.sleep(0.1)
    client.headers["X-CSRF-Token"] = client.get("/api/health").json()["csrf_token"]
    return samples


# --- Настройки ---------------------------------------------------------------

def test_without_demo_nothing_changes(tmp_path):
    settings = Settings.from_env({"PUNKT_V2_DATA_DIR": str(tmp_path), "PUNKT_V2_RETRIEVER": "legacy"})
    assert (settings.demo, settings.model_server, settings.provider, settings.cloud_limit_rub) == (None, None, "ollama", 30)
    for host in ("0.0.0.0", "192.168.0.5"):
        with pytest.raises(ValueError):
            Settings.from_env({"PUNKT_V2_HOST": host})
    for provider in ("model_server", "none"):  # свой сервер модели и его адрес только в демо
        with pytest.raises(ValueError, match="ollama или dev_cloud"):
            Settings.from_env({"PUNKT_V2_PROVIDER": provider, "PUNKT_V2_MODEL_URL": "http://10.0.0.5:8000/v1"})
    with pytest.raises(ValueError):
        Settings.from_env({"PUNKT_V2_OLLAMA_URL": "http://10.0.0.5:11434"})
    with TestClient(create_app(settings), base_url="http://127.0.0.1") as client:
        assert client.get("/api/health", headers={"Host": "punkt.example.ru", PROXY_HEADER: HASH}).status_code == 403
        health = client.get("/api/health").json()
        assert "demo" not in health and health["local_only"] is True
        assert client.get("/api/documents").json() == {"documents": []}
        page = client.get("/").text
        assert "<body>" in page and "на вашем компьютере" in page and 'id="demo-note" role="status" hidden' in page


@pytest.mark.parametrize("env, says", [
    ({"PUNKT_V2_DEMO": "1"}, "PUNKT_V2_DEMO_URL"),  # так запустится образ без настроек
    ({"PUNKT_V2_DEMO_PASSWORD_HASH": HASH}, "PUNKT_V2_DEMO_URL"),
    ({"PUNKT_V2_DEMO_URL": URL}, "PASSWORD_HASH"),
    ({"PUNKT_V2_DEMO_URL": URL, "PUNKT_V2_DEMO_PASSWORD_HASH": "секрет"}, "PASSWORD_HASH"),
    ({"PUNKT_V2_DEMO_URL": URL, "PUNKT_V2_DEMO_PASSWORD_HASH": "$2a$14$" + "a" * 20}, "одинарных кавычках"),
    ({**DEMO, "PUNKT_V2_DEMO_URL": "http://punkt.example.ru"}, "https"),
    ({**DEMO, "PUNKT_V2_DEMO_URL": "https://user:pass@punkt.example.ru"}, "https"),
    ({**DEMO, "PUNKT_V2_DEMO_URL": "https://punkt.example.ru/demo"}, "https"),
    ({**DEMO, "PUNKT_V2_DEMO_URL": "https://пункт.рф"}, "xn--"),
    ({**DEMO, "PUNKT_V2_PROVIDER": "ollama"}, "model_server"),
    ({**DEMO, "PUNKT_V2_PROVIDER": "model_server", "PUNKT_V2_MODEL": "m"}, "PUNKT_V2_MODEL_URL"),
    ({**DEMO, "PUNKT_V2_PROVIDER": "model_server", "PUNKT_V2_MODEL_URL": "http://gpu:8000/v1"}, "PUNKT_V2_MODEL"),
    ({**DEMO, "PUNKT_V2_HOST": "все"}, "IP"),
])
def test_demo_does_not_start_without_address_or_password(env, says):
    with pytest.raises(ValueError, match=re.escape(says)):
        Settings.from_env(env)


def test_demo_settings():
    settings = Settings.from_env({**DEMO, "PUNKT_V2_HOST": "0.0.0.0", "PUNKT_V2_MODEL": "", "PUNKT_V2_CLOUD_LIMIT_RUB": ""})
    assert (settings.host, settings.provider, settings.cloud_limit_rub) == ("0.0.0.0", "none", DEFAULT_DEMO_LIMIT_RUB)
    assert (settings.demo.origin, settings.demo.host) == (URL, "punkt.example.ru")
    cloud = Settings.from_env({**DEMO, "PUNKT_V2_DEMO_URL": "https://localhost:8443/", "PUNKT_V2_PROVIDER": "dev_cloud"})
    assert (cloud.demo.origin, cloud.model) == ("https://localhost:8443", "qwen3.5-9b")
    assert Settings.from_env({**DEMO, "PUNKT_V2_DEMO_URL": "https://punkt.example.ru:443"}).demo.origin == URL
    server = Settings.from_env({**DEMO, "PUNKT_V2_PROVIDER": "model_server", "PUNKT_V2_MODEL": "m",
                                "PUNKT_V2_MODEL_URL": "http://10.0.0.5:8000/v1/", "PUNKT_V2_MODEL_KEY": "secret-key"})
    assert server.model_server.url == "http://10.0.0.5:8000/v1"
    assert "secret-key" not in repr(server) and HASH not in repr(server)


# --- Вход --------------------------------------------------------------------

def test_every_address_is_closed_without_the_proxy_key(tmp_path):
    """Запрос мимо прокси с паролем: отказ на любом адресе, какой есть у приложения."""
    with open_demo(tmp_path) as client:
        ready(client)
        paths = [(route.path, getattr(route, "methods", None) or {"GET"}) for route in client.app.routes]
        assert len(paths) > 20
        for key in ("", "x", HASH[:-1], HASH + "a"):
            for path, methods in paths:
                url = re.sub(r"\{[^}]*\}", "a" * 32, path) + ("/simple.js" if path == "/ui" else "")
                for method in methods:
                    response = client.request(method, url, headers={PROXY_HEADER: key})
                    assert (response.status_code, response.json()["code"]) == (403, "demo_password"), (method, url)


def test_foreign_host_and_origin_are_refused(tmp_path):
    with open_demo(tmp_path) as client:
        ready(client)
        for host in ("127.0.0.1", "localhost", "evil.example", "punkt.example.ru:8443", "punkt.example.ru.evil.example"):
            forged = {"Host": host, "X-Forwarded-Host": "punkt.example.ru"}
            assert client.get("/api/health", headers=forged).json()["code"] == "invalid_host", host
        kept = client.app.state.csrf
        for headers, code in (({"Origin": "https://evil.example"}, "origin"), ({"Origin": "null"}, "origin"),
                              ({"Origin": "http://punkt.example.ru"}, "origin"),
                              ({"Sec-Fetch-Site": "cross-site"}, "origin"), ({"X-CSRF-Token": "x"}, "csrf")):
            response = client.patch("/api/settings", json={"place": "none"}, headers={"X-CSRF-Token": kept, **headers})
            assert (response.status_code, response.json()["code"]) == (403, code), headers
        response = client.get("/", headers={"Origin": URL})
        assert response.status_code == 200 and response.headers["X-Frame-Options"] == "DENY"
        assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]


# --- Работа ------------------------------------------------------------------

def test_demo_day(tmp_path):
    """Учебные договоры на месте, загрузка и вопросы работают, модель не переключить, очистка всё возвращает."""
    marker = "Кодовое слово очистки ЖУРАВЛЬ-7316."
    with open_demo(tmp_path) as client:
        samples = ready(client)
        health = client.get("/api/health").json()
        assert health["demo"].keys() == {"converts"} and (health["local_only"], health["place"]) == (False, "none")
        page = client.get("/").text
        assert '<body class="demo">' in page and "на вашем компьютере" not in page
        listed = client.get("/api/documents").json()["documents"]
        assert {d["title"] for d in listed} == {s.title for s in SAMPLES} and all(d["status"] == "partial" for d in listed)

        refused = client.patch("/api/settings", json={"place": "cloud", "cloud_consent": True})
        assert (refused.status_code, refused.json()["detail"]["code"]) == (403, "demo_closed")
        first = listed[0]["id"]
        refused = client.delete(f"/api/documents/{first}")
        assert (refused.status_code, refused.json()["detail"]["code"]) == (403, "demo_sample")

        text = SAMPLE.read_text(encoding="utf-8") + "\n9.9. " + marker
        mine = wait(client, upload(client, data=text.encode())["id"])
        assert mine["status"] == "partial" and any("ЖУРАВЛЬ-7316" in s["text"] for s in mine["spans"])
        assert ask(client, first, "Кто стороны договора?").status_code == 200
        assert client.patch(f"/api/documents/{first}", json={"notes": marker, "title": "Другое"}).status_code == 200

        samples.clean()
        assert client.get(f"/api/documents/{mine['id']}").status_code == 404
        assert {d["title"] for d in client.get("/api/documents").json()["documents"]} == {s.title for s in SAMPLES}
        doc = client.get(f"/api/documents/{first}").json()
        assert doc["messages"] == [] and doc["notes"] == ""
        page = f"/api/documents/{first}/files/{doc['files'][0]['id']}/pages/1.png"
        assert client.get(page).status_code == 200 and client.get(f"/api/documents/{first}/export").status_code == 200
        assert {p.name for p in (tmp_path / "documents").iterdir()} == samples.ids
        for path in tmp_path.rglob("*"):  # ни в базе, ни в её журнале, ни в файлах
            if path.is_file() and path.name != ".runtime.lock":
                assert "ЖУРАВЛЬ-7316".encode() not in path.read_bytes(), path


def test_visitor_during_first_analysis_leaves_nothing(tmp_path, monkeypatch):
    """Посетитель зашёл, пока учебные договоры разбираются: после разбора и после очистки они в исходном виде."""
    monkeypatch.setattr(demo_module, "SAMPLES", SAMPLES[:3])
    monkeypatch.setattr(demo_module, "_complete", lambda doc, model: _steps_ran(doc, model))
    monkeypatch.setattr(demo_module.DemoSamples, "_watch", lambda self: None)  # когда запоминать, решает тест
    mark = "ЖУРАВЛЬ-7316"

    def settled(client, identifier):
        deadline = time.monotonic() + 60
        while not demo_module._analysed(client.app.state.runtime.store.get(identifier)):
            assert time.monotonic() < deadline
            time.sleep(0.05)
        return client.get(f"/api/documents/{identifier}").json()

    def leave_traces(client, identifier):
        doc = settled(client, identifier)
        url = f"/api/documents/{identifier}"
        line = doc["spans"][0]
        assert client.patch(url, json={"title": mark, "questions": [mark], "notes": mark}).status_code == 200
        for finding in doc["findings"]:
            assert client.patch(f"{url}/findings/{finding['id']}", json={"status": "discuss", "note": mark}).status_code == 200
        assert client.post(f"{url}/spans/{line['id']}/confirm", json={
            "source_revision": doc["source_revision"], "expected_revision": line["revision"]}).status_code == 200
        assert ask(client, identifier, f"Кто стороны договора, {mark}?").status_code == 200

    def assert_original(client):
        docs = [client.get(f"/api/documents/{identifier}").json() for identifier in client.app.state.samples.ids]
        assert any(doc["findings"] for doc in docs)
        assert {(d["title"], d["profile"], d["party"]) for d in docs} == {(s.title, s.profile, s.party) for s in SAMPLES[:3]}
        for doc in docs:
            assert doc["status"] == "partial" and doc["analysis"]["fields_model"]["state"] == "done"
            assert (doc["questions"], doc["notes"], doc["messages"]) == ([], "", [])
            assert all((f["status"], f["note"]) == ("open", "") for f in doc["findings"])
            assert not any(s["text_reviewed"] for s in doc["spans"])
        for path in tmp_path.rglob("*"):
            assert not path.is_file() or path.name == ".runtime.lock" or mark.encode() not in path.read_bytes(), path

    with open_demo(tmp_path, CountingModel()) as client:
        client.headers["X-CSRF-Token"] = client.get("/api/health").json()["csrf_token"]
        samples, store = client.app.state.samples, client.app.state.runtime.store
        named, turned, stopped = samples.added
        for identifier in samples.added:
            leave_traces(client, identifier)
        assert client.patch(f"/api/documents/{turned}", json={"party": "neutral"}).status_code == 200  # решения ушли в историю
        for identifier in samples.added:
            settled(client, identifier)
        store.update(stopped, lambda d: d.update(status="cancelled"))
        assert samples._capture() is False  # другая сторона и остановленный разбор: разбираются заново
        deadline = time.monotonic() + 60
        while not samples._capture():
            assert time.monotonic() < deadline
            time.sleep(0.05)
        assert_original(client)
        leave_traces(client, named)
        samples.clean()
        assert_original(client)
    again = CountingModel()
    with open_demo(tmp_path, again) as client:
        assert_original(client)
        assert again.calls == 0


class CountingModel(StubConditionsModel):
    """Своя модель, считает вызовы; good=False: ни одного ответа."""

    provider, name = "model_server", "demo-model"

    def __init__(self, good=True):
        super().__init__()
        self.good, self.calls, self.lock = good, 0, threading.Lock()

    def check(self):
        return {"available": True, "error": None}

    def answer(self, schema, system, prompt):
        with self.lock:
            self.calls += 1
        if not self.good:
            raise ModelBoundaryError("model_timeout")
        return super().answer(schema, system, prompt)


def test_restart_does_not_pay_for_samples_again(tmp_path, monkeypatch):
    monkeypatch.setattr(demo_module, "SAMPLES", SAMPLES[:2])
    monkeypatch.setattr(demo_module, "_complete", lambda doc, model: _steps_ran(doc, model))
    first = CountingModel()
    with open_demo(tmp_path, first) as client:
        ids = ready(client).ids
        assert first.calls > 0
        stray = wait(client, upload(client)["id"])["id"]
    second = CountingModel()
    with open_demo(tmp_path, second) as client:
        assert ready(client).ids == ids and second.calls == 0
        assert client.get(f"/api/documents/{stray}").status_code == 404  # перезапуск тоже очищает
    with open_demo(tmp_path) as client:  # модель выключили: разбор ею остаётся
        assert ready(client).ids == ids
        doc = client.get(f"/api/documents/{next(iter(ids))}").json()
        assert doc["analysis"]["fields_model"]["model"] == "demo-model"
    monkeypatch.setattr(demo_module, "RISKS_CHECK_VERSION", 0)  # правила показа замечаний сменились
    third = CountingModel()
    with open_demo(tmp_path, third) as client:
        assert ready(client).ids and third.calls > 0


def _steps_ran(doc, model):
    # Заглушка модели не умеет темы рисков: шаг рисков у неё заканчивается ошибкой, условий для проверки хватает.
    step = doc["analysis"].get("fields_model") or {}
    return model is None or (step.get("state") == "done" and step.get("model") == model)


def test_failed_analysis_is_shown_but_not_kept(tmp_path, monkeypatch):
    """Модель не ответила: договоры разобраны правилами, а следующий запуск попробует снова."""
    monkeypatch.setattr(demo_module, "SAMPLES", SAMPLES[:1])
    with open_demo(tmp_path, CountingModel(good=False)) as client:
        samples = ready(client)
        assert not samples.path.exists()
        samples.clean()
        assert len(client.get("/api/documents").json()["documents"]) == 1


def test_night_cleaning_time():
    def at(text):
        return next_clean(datetime.fromisoformat(text)).astimezone(timezone.utc).isoformat()
    assert at("2026-12-24T00:30:00+00:00") == "2026-12-24T01:00:00+00:00"  # 03:30 по Москве
    assert at("2026-12-24T01:00:00+00:00") == "2026-12-25T01:00:00+00:00"
    assert at("2026-12-31T20:00:00+00:00") == "2027-01-01T01:00:00+00:00"


# --- Модель ------------------------------------------------------------------

def test_cloud_demo_without_key_works_without_model(tmp_path, monkeypatch):
    class NoKey(ModelFactory):
        def has_key(self, settings):
            return False
    monkeypatch.setattr(demo_module, "SAMPLES", SAMPLES[:1])
    app = create_app(demo_settings(tmp_path, PUNKT_V2_PROVIDER="dev_cloud"), models=NoKey())
    with TestClient(app, base_url=URL, headers={PROXY_HEADER: HASH}) as client:
        ready(client)
        assert client.get("/api/health").json()["place"] == "none"


class FakeServer:
    """Поддельный vLLM: каталог моделей и ответ по схеме; помнит запросы и сколько их шло сразу."""

    def __init__(self):
        self.requests, self.now, self.most, self.lock = [], 0, 0, threading.Lock()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "Qwen/Qwen3.5-9B"}]})
        with self.lock:
            self.requests.append(request)
            self.now += 1
            self.most = max(self.most, self.now)
        time.sleep(0.05)
        with self.lock:
            self.now -= 1
        reply = {"source_ids": ["s1"], "status": "answered", "needs_calculation": False, "answer": "Ответ."}
        body = json.loads(request.content)
        message = {"tool_calls": [tool_call(reply)]} if body.get("tools") else {"content": json.dumps(reply)}
        return httpx.Response(200, json=completion(message, "tool_calls" if body.get("tools") else "stop"))


@pytest.mark.parametrize("method, thinking, sent", [
    (None, "template", {"chat_template_kwargs": {"enable_thinking": False}}),
    ("function_calling", "effort", {"reasoning_effort": "none"}), ("json_schema", None, {})])
def test_model_server(method, thinking, sent):
    schema = make_answer_schema(["s1"])
    fake = FakeServer()
    model = make_server_model(ModelServer("http://10.0.0.5:8000/v1", "secret-key", thinking, parallel=2),
                              "Qwen/Qwen3.5-9B", method=method, transport=httpx.MockTransport(fake))
    assert model.check() == {"available": True, "error": None}
    threads = [threading.Thread(target=model.answer, args=(schema, "s", "p")) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(20)
    assert len(fake.requests) == 6 and fake.most == 2
    request, body = fake.requests[0], json.loads(fake.requests[0].content)
    assert str(request.url) == "http://10.0.0.5:8000/v1/chat/completions"
    assert request.headers["Authorization"] == "Bearer secret-key"
    assert body["model"] == "Qwen/Qwen3.5-9B" and ("tools" in body) == (method == "function_calling")
    assert {k: body[k] for k in ("chat_template_kwargs", "reasoning_effort") if k in body} == sent


def test_model_server_bad_json_is_asked_again(document):
    """Негодный JSON своего сервера: ошибка схемы и один повтор, а не отказ от модели."""
    good = {"source_ids": ["s1"], "status": "answered", "needs_calculation": False, "answer": "Предупредить нужно за две недели."}
    fake = Server(completion({"content": json.dumps({**good, "status": "yes"})}), completion({"content": json.dumps(good)}))
    model = make_server_model(ModelServer("http://10.0.0.5:8000/v1"), "m", transport=httpx.MockTransport(fake))
    state = build_qa_graph(model).invoke({"question": "За сколько предупредить о расторжении?", "document": document})
    assert len(fake.requests) == 2 and state["model_attempts"] == 2 and state["answer"]["mode"] == "llm"


def test_model_server_in_the_app(tmp_path, monkeypatch):
    """Вопрос идёт на заданный сервер; когда он молчит, ответ строится местами из договора."""
    monkeypatch.setattr(demo_module, "SAMPLES", SAMPLES[:1])
    fake = FakeServer()

    class Factory(ModelFactory):
        def local(self, settings):
            return make_server_model(settings.model_server, settings.model, transport=httpx.MockTransport(fake),
                                     sleep=lambda _: None)
    settings = demo_settings(tmp_path, PUNKT_V2_PROVIDER="model_server", PUNKT_V2_MODEL="Qwen/Qwen3.5-9B",
                             PUNKT_V2_MODEL_URL="http://10.0.0.5:8000/v1", PUNKT_V2_FIELDS_MODEL="0", PUNKT_V2_RISKS_MODEL="0")
    with TestClient(create_app(settings, models=Factory()), base_url=URL, headers={PROXY_HEADER: HASH}) as client:
        identifier = next(iter(ready(client).ids))
        assert client.get("/api/health").json()["model_available"] is True
        answer = ask(client, identifier, "Кто стороны договора?").json()
        assert fake.requests and answer["provider"] == "model_server"


# --- Файлы для сервера ---------------------------------------------------------

def test_image_takes_only_listed_files():
    """В образ попадает только перечисленное: ни .env, ни data/eval, ни reports, ни ноутбуков."""
    lines = [line for line in (ROOT / "deploy" / "Dockerfile.dockerignore").read_text(encoding="utf-8").splitlines()
             if line and not line.startswith("#")]
    assert lines[0] == "*"
    opened = {line[1:] for line in lines if line.startswith("!")}
    assert opened == {"app/**", "punkt_v2/**", "requirements.lock", "requirements-v2.txt", "requirements-v2-e5.txt",
                      *("data/samples/" + sample.file for sample in SAMPLES)}


def test_key_and_password_are_empty_in_the_example():
    text = (ROOT / "deploy" / ".env.example").read_text(encoding="utf-8")
    values = dict(re.findall(r"^([A-Z0-9_]+)=(.*)$", text, re.M))
    assert (values["AITUNNEL_KEY"], values["PUNKT_V2_DEMO_PASSWORD_HASH"], values["PUNKT_V2_DEMO_URL"]) == ("", "''", "")
