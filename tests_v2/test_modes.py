"""Переключатель «Без модели / На этом компьютере / В облаке» (punkt_v2/modes.py) через API.

Главное: договор не уходит в облако после переключения на компьютер и не уходит туда, если
разбор или вопрос начали на компьютере. Облачная модель: настоящий адаптер с подменённым сервером.
"""
from __future__ import annotations

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi.testclient import TestClient

import punkt_v2.models as models
from punkt_v2.api import create_app
from punkt_v2.fields import StubConditionsModel
from punkt_v2.models import ModelFactory, make_cloud_model
from punkt_v2.settings import Settings

from test_documents_api import upload, wait
from test_models import completion, tool_call

QUESTION = {"question": "Какой оклад у работника?"}


class LocalStub(StubConditionsModel):
    """Локальная модель: считает вызовы, по желанию ждёт."""

    provider, name = "ollama", "qwen3.5:9b"

    def __init__(self):
        super().__init__()
        self.calls, self.hold, self.started = 0, None, threading.Event()

    def check(self):
        return {"available": True, "error": None}

    def answer(self, schema, system, prompt):
        self.calls += 1
        self.started.set()
        if self.hold:
            assert self.hold.wait(20)
        if schema.__name__ == "ContractAnswer":
            return schema.model_validate({"source_ids": ["s1"], "status": "not_found", "answer": "Нет ответа."})
        return super().answer(schema, system, prompt)


class CloudServer:
    """Подменённое облако: помнит тела запросов, отвечает не по схеме (граф и шаги разбора тогда
    повторяют вызов), по желанию ждёт перед ответом."""

    def __init__(self):
        self.bodies, self.hold, self.started, self.cost = [], None, threading.Event(), 0.1

    def __call__(self, request):
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "qwen3.5-9b"}]})
        self.bodies.append(json.loads(request.content))
        self.started.set()
        if self.hold:
            assert self.hold.wait(20)
        call = tool_call({}, self.bodies[-1]["tool_choice"]["function"]["name"])
        return httpx.Response(200, json=completion({"tool_calls": [call]}, "tool_calls", {
            "prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110, "cost_rub": self.cost}))


class Factory(ModelFactory):
    def __init__(self):
        self.stub, self.server, self.key, self.cloud_stub = LocalStub(), CloudServer(), True, None

    def local(self, settings):
        return self.stub

    def cloud(self, settings, permit, spending):
        if self.cloud_stub:
            return self.cloud_stub
        # Настоящая сборка с воротами (ModelFactory.cloud), подменён только сервер.
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(models, "make_cloud_model", lambda *args, **kw: make_cloud_model(
                *args, **kw, key="k", transport=httpx.MockTransport(self.server), sleep=lambda s: None))
            return super().cloud(settings, permit, spending)

    def has_key(self, settings):
        return self.key


@pytest.fixture
def start(tmp_path):
    opened = []

    def run(**settings):
        factory = Factory()
        app = create_app(Settings(data_dir=tmp_path, retriever="legacy", **settings), models=factory)
        client = TestClient(app, base_url="http://127.0.0.1")
        client.__enter__()
        health = client.get("/api/health").json()
        client.headers.update({"X-CSRF-Token": health["csrf_token"], "X-Punkt-Place": health["place"]})
        opened.append((client, factory))
        return client, factory
    yield run
    for client, factory in opened:
        for hold in (factory.stub.hold, factory.server.hold):
            if hold:
                hold.set()
        client.__exit__(None, None, None)


def switch(client, place, consent=True):
    """Переключить и дальше слать то, что показывает страница, как simple.js."""
    response = client.patch("/api/settings", json={"place": place, "cloud_consent": consent})
    if response.status_code == 200:
        client.headers["X-Punkt-Place"] = response.json()["place"]
    return response


def settled(client, identifier):
    wait(client, identifier)
    assert client.app.state.runtime.jobs.wait_idle(30)
    return client.get(f"/api/documents/{identifier}").json()


# --- Согласие, ключ, защита -------------------------------------------------------------

def test_starts_on_this_computer_and_switches_without_restart(start):
    client, factory = start()
    health = client.get("/api/health").json()
    assert (health["place"], health["provider"], health["local_only"]) == ("local", "ollama", True)
    assert health["cloud"]["block"] is None and health["cloud"]["spent_rub"] == 0 and health["cloud"]["limit_rub"] == 30
    cloud = switch(client, "cloud").json()
    assert (cloud["place"], cloud["provider"], cloud["model"], cloud["local_only"], cloud["cloud_any_document"]) == \
        ("cloud", "dev_cloud", "qwen3.5-9b", False, True)
    assert client.get("/api/settings").json()["place"] == "cloud"
    assert switch(client, "local").json()["model"] == "qwen3.5:9b"
    assert client.get("/api/settings").json()["place"] == "local"


def test_cloud_needs_consent_key_price_and_csrf(start):
    client, factory = start()
    for body in ({"place": "cloud"}, {"place": "cloud", "cloud_consent": False}):
        refused = client.patch("/api/settings", json=body)
        assert refused.status_code == 409 and refused.json()["detail"]["code"] == "cloud_consent_required"
    for body in ({"place": "cloud", "cloud_consent": "true"}, {"place": "moon"}, {"cloud_consent": True}):
        assert client.patch("/api/settings", json=body).status_code == 422
    token = client.headers.pop("X-CSRF-Token")
    assert switch(client, "cloud").json()["code"] == "csrf"
    client.headers["X-CSRF-Token"] = token
    foreign = client.patch("/api/settings", json={"place": "cloud", "cloud_consent": True},
                           headers={"origin": "http://evil.example"})
    assert foreign.status_code == 403
    factory.key = False
    refused = switch(client, "cloud")
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "cloud_no_key"
    assert client.get("/api/health").json()["cloud"]["block"]["code"] == "cloud_no_key"
    assert client.get("/api/health").json()["place"] == "local"


def test_cloud_with_unknown_price_is_refused(start):
    client, _ = start(cloud="neuraldeep")
    refused = switch(client, "cloud")
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "cloud_no_price"


def test_cloud_button_start_is_an_explicit_choice(start):
    client, _ = start(provider="dev_cloud", model="qwen3.5-9b")
    assert client.get("/api/health").json()["place"] == "cloud"
    assert switch(client, "local").json()["model"] == "qwen3.5:9b"


def test_repeated_choice_checks_the_model_again(start):
    """Модель поставили кнопкой 0, пока Пункт открыт: щелчок по тому же выбору её увидит."""
    client, factory = start()
    factory.stub.check = lambda: {"available": False, "error": "local_model_not_installed"}
    assert client.get("/api/health").json()["model_available"] is True  # проверка ещё в кэше
    assert switch(client, "local").json()["model_error"] == "local_model_not_installed"


# --- Приватность: что уходит в облако ------------------------------------------------------

def test_local_mode_never_calls_the_cloud(start):
    client, factory = start()
    doc = settled(client, upload(client)["id"])
    assert client.post(f"/api/documents/{doc['id']}/ask", json=QUESTION).status_code == 200
    assert factory.stub.calls > 0 and factory.server.bodies == []
    assert doc["analysis"]["fields_model"]["provider"] == "ollama"


def test_running_cloud_analysis_stops_after_switch(start):
    client, factory = start(provider="dev_cloud", model="qwen3.5-9b")
    factory.server.hold = threading.Event()
    doc = wait(client, upload(client)["id"])
    assert factory.server.started.wait(10)  # первый запрос уже в облаке, ответа ещё нет
    assert switch(client, "local").json()["place"] == "local"
    sent = len(factory.server.bodies)
    factory.server.hold.set()
    final = settled(client, doc["id"])
    assert len(factory.server.bodies) == sent == 1  # после ответа «переключено» новых запросов нет
    for key in ("fields_model", "risks_model"):
        step = final["analysis"][key]
        assert (step["state"], step["reason"], step["provider"]) == ("interrupted", "mode_changed", "dev_cloud")
        assert step["message"].startswith("Модель переключили")
    assert final["status"] == "partial" and final["fields"]  # результат правил на месте
    assert factory.stub.calls == 0  # и сам на другую модель разбор не перескочил


def test_what_cloud_checked_before_the_switch_is_kept_and_labelled(start):
    """Первая группа условий проверена, на второй переключили: проверенное остаётся с именем модели."""
    client, factory = start(risks_model=False)

    class Cloud(LocalStub):
        provider, name = "dev_cloud", "qwen3.5-9b"

        def answer(self, schema, system, prompt):
            if self.calls == 1:
                switch(client, "local")
            return super().answer(schema, system, prompt)
    factory.cloud_stub = Cloud()
    switch(client, "cloud")
    doc = settled(client, upload(client)["id"])
    step = doc["analysis"]["fields_model"]
    assert factory.cloud_stub.calls == 2 and factory.stub.calls == 0
    assert (step["state"], step["reason"], step["model"], step["provider"]) == \
        ("done", "mode_changed", "qwen3.5-9b", "dev_cloud")
    assert step["llm_count"] > 0 and step["rules_count"] > 0


def test_cloud_analysis_waiting_in_queue_does_not_reach_the_cloud(start, monkeypatch):
    """Загрузили при включённом облаке, переключили, пока файл читался."""
    import punkt_v2.jobs as jobs
    client, factory = start(provider="dev_cloud", model="qwen3.5-9b")
    gate, original = threading.Event(), jobs.analyse_document

    def slow(*args, **kwargs):
        assert gate.wait(20)
        return original(*args, **kwargs)
    monkeypatch.setattr(jobs, "analyse_document", slow)
    doc = upload(client)
    switch(client, "local")
    gate.set()
    final = settled(client, doc["id"])
    assert factory.server.bodies == [] and final["analysis"]["fields_model"]["reason"] == "mode_changed"


def test_analysis_started_here_stays_here_when_cloud_is_turned_on(start):
    client, factory = start()
    factory.stub.hold = threading.Event()
    doc = wait(client, upload(client)["id"])
    assert factory.stub.started.wait(10)
    assert switch(client, "cloud").json()["place"] == "cloud"
    factory.stub.hold.set()
    final = settled(client, doc["id"])
    assert factory.server.bodies == [] and final["analysis"]["fields_model"]["provider"] == "ollama"
    # Разобрать заново уже при включённом облаке: это новый запрос человека, он идёт в облако.
    client.post(f"/api/documents/{doc['id']}/analyse")
    assert settled(client, doc["id"])["analysis"]["fields_model"]["provider"] == "dev_cloud"
    assert factory.server.bodies


def test_turning_cloud_on_again_does_not_revive_stopped_analysis(start):
    client, factory = start(provider="dev_cloud", model="qwen3.5-9b")
    factory.server.hold = threading.Event()
    doc = wait(client, upload(client)["id"])
    assert factory.server.started.wait(10)
    switch(client, "local")
    switch(client, "cloud")
    factory.server.hold.set()
    final = settled(client, doc["id"])
    assert len(factory.server.bodies) == 1 and final["analysis"]["fields_model"]["reason"] == "mode_changed"


def test_question_in_flight_makes_no_second_request_after_switch(start):
    """Ответ не по схеме граф повторяет. Переключили между попытками: повтора в облако нет."""
    client, factory = start(provider="dev_cloud", model="qwen3.5-9b", fields_model=False, risks_model=False)
    doc = settled(client, upload(client)["id"])
    factory.server.hold = threading.Event()
    with ThreadPoolExecutor(1) as pool:
        asked = pool.submit(client.post, f"/api/documents/{doc['id']}/ask", json=QUESTION)
        assert factory.server.started.wait(10)
        switch(client, "local")
        factory.server.hold.set()
        answer = asked.result(20).json()
    assert len(factory.server.bodies) == 1 and answer["mode"] != "llm" and answer["citations"]
    assert any(text.startswith("Модель переключили") for text in answer["limitations"])


def test_switch_race_no_request_after_the_answer(start):
    """Много вопросов из разных потоков и переключение посередине: позже ответа сервера ни одного запроса."""
    client, factory = start(provider="dev_cloud", model="qwen3.5-9b", fields_model=False, risks_model=False)
    doc = settled(client, upload(client)["id"])
    factory.server.cost = 0.0001  # чтобы раньше не сработал потолок расходов
    stop = threading.Event()

    def spam():
        while not stop.is_set():
            client.post(f"/api/documents/{doc['id']}/ask", json=QUESTION)
    with ThreadPoolExecutor(6) as pool:
        for _ in range(6):
            pool.submit(spam)
        for _ in range(5):
            factory.server.started.clear()
            assert switch(client, "cloud").status_code == 200
            assert factory.server.started.wait(10)
            assert switch(client, "local").status_code == 200
            sent = len(factory.server.bodies)
            time.sleep(0.15)
            assert len(factory.server.bodies) == sent
        stop.set()


def test_no_model_mode_uses_neither_model(start):
    """Модель установлена, но человек выбрал «Без модели»: ни память, ни сеть не тратятся."""
    client, factory = start()
    health = switch(client, "none").json()
    assert (health["place"], health["mode"], health["model_available"], health["local_only"]) == ("none", "rules", False, True)
    doc = settled(client, upload(client)["id"])
    answer = client.post(f"/api/documents/{doc['id']}/ask", json=QUESTION).json()
    assert factory.stub.calls == 0 and factory.server.bodies == []
    assert doc["fields"] and "fields_model" not in doc["analysis"] and answer["citations"]
    assert switch(client, "local").json()["mode"] == "llm"  # и обратно, без перезапуска


def test_no_model_mode_stops_local_analysis(start):
    client, factory = start()
    factory.stub.hold = threading.Event()
    doc = wait(client, upload(client)["id"])
    assert factory.stub.started.wait(10)
    assert switch(client, "none").json()["place"] == "none"
    factory.stub.hold.set()
    final = settled(client, doc["id"])
    assert factory.stub.calls == 1  # начатый вызов закончился, следующих нет
    assert final["analysis"]["fields_model"]["reason"] == final["analysis"]["risks_model"]["reason"] == "mode_changed"


def test_no_model_mode_closes_the_cloud_too(start):
    client, factory = start(provider="dev_cloud", model="qwen3.5-9b")
    factory.server.hold = threading.Event()
    doc = wait(client, upload(client)["id"])
    assert factory.server.started.wait(10)
    assert switch(client, "none").json()["place"] == "none"
    factory.server.hold.set()
    settled(client, doc["id"])
    assert len(factory.server.bodies) == 1 and factory.stub.calls == 0


@pytest.mark.parametrize("seen", ["none", "local"])
@pytest.mark.parametrize("path,body", [("/api/samples/employment", None), ("/api/documents/{id}/ask", QUESTION),
                                       ("/api/documents/{id}/analyse", None)])
def test_stale_tab_does_not_send_a_contract_to_the_cloud(start, path, body, seen):
    """Вкладка показывает «Без модели» или «На этом компьютере», а в другой уже включили облако."""
    client, factory = start(fields_model=False, risks_model=False)
    doc = settled(client, upload(client)["id"])
    switch(client, "cloud")
    refused = client.post(path.format(id=doc["id"]), json=body, headers={"X-Punkt-Place": seen})
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "mode_changed"
    # Заметка и название остаются на этом компьютере: их сохраняет и вкладка, которая не знает об облаке.
    note = client.patch(f"/api/documents/{doc['id']}", json={"notes": "моя", "title": "Работа"}, headers={"X-Punkt-Place": seen})
    assert note.status_code == 200 and note.json()["notes"] == "моя" and note.json()["status"] == doc["status"]
    patched = client.patch(f"/api/documents/{doc['id']}", json={"party": "employer"}, headers={"X-Punkt-Place": seen})
    assert patched.status_code == 409 and factory.server.bodies == []
    assert client.get(f"/api/documents/{doc['id']}").json()["party"] == doc["party"]  # отказ ничего не записал


# --- Потолок расходов в работе ----------------------------------------------------------------

def test_limit_stops_cloud_but_not_the_program(start):
    client, factory = start(provider="dev_cloud", model="qwen3.5-9b", cloud_limit_rub=1.0)
    factory.server.cost = 0.9  # после первого вызова на второй уже не хватает
    doc = settled(client, upload(client)["id"])
    assert len(factory.server.bodies) == 1
    assert doc["analysis"]["fields_model"]["reason"] == "cloud_limit" and doc["status"] == "partial" and doc["fields"]
    answer = client.post(f"/api/documents/{doc['id']}/ask", json=QUESTION).json()
    assert len(factory.server.bodies) == 1 and answer["citations"]
    assert any(text.startswith("Потолок расходов") for text in answer["limitations"])
    cloud = client.get("/api/health").json()["cloud"]
    assert cloud["exhausted"] and cloud["block"]["code"] == "cloud_limit" and cloud["spent_rub"] == 0.9
    # Локальная модель работает дальше, а обратно в облако уже нельзя.
    assert switch(client, "local").status_code == 200
    client.post(f"/api/documents/{doc['id']}/analyse")
    assert settled(client, doc["id"])["analysis"]["fields_model"]["provider"] == "ollama"
    assert switch(client, "cloud").json()["detail"]["code"] == "cloud_limit"


def test_health_in_local_mode_does_not_touch_the_ledger(start, tmp_path):
    client, _ = start()
    client.get("/api/health")
    assert not (tmp_path / "cloud_spending.sqlite3").exists()


# --- Независимая проверка: обходы согласия и остановки ------------------------------------------

@pytest.mark.parametrize("seen", [None, "", "Cloud", "moon"])
@pytest.mark.parametrize("path,body", [("/api/samples/employment", None), ("/api/documents/{id}/ask", QUESTION),
                                       ("/api/documents/{id}/analyse", None)])
def test_request_that_does_not_know_about_the_cloud_is_refused(start, path, body, seen):
    """Прямой вызов API или страница прежней версии: места модели в запросе нет, значит человек про облако не знает."""
    client, factory = start(fields_model=False, risks_model=False)
    doc = settled(client, upload(client)["id"])
    switch(client, "cloud")
    client.headers.pop("X-Punkt-Place")
    refused = client.post(path.format(id=doc["id"]), json=body, headers={} if seen is None else {"X-Punkt-Place": seen})
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "mode_changed"
    assert factory.server.bodies == []


def test_no_model_mode_stops_local_analysis_even_after_a_visit_to_the_cloud(start):
    """Компьютер → облако → «Без модели»: разбор, начатый на компьютере, тоже останавливается."""
    client, factory = start()
    factory.stub.hold = threading.Event()
    doc = wait(client, upload(client)["id"])
    assert factory.stub.started.wait(10)
    switch(client, "cloud")
    switch(client, "none")
    factory.stub.hold.set()
    final = settled(client, doc["id"])
    assert factory.stub.calls == 1 and factory.server.bodies == []
    assert final["analysis"]["fields_model"]["reason"] == "mode_changed"


def test_cloud_that_cannot_start_explains_why_and_stays_off(start, tmp_path):
    """Ошибка в списке разрешённых договоров: облако не включается, человек видит причину, а не сбой сервера."""
    allowlist = tmp_path / "allow.txt"
    allowlist.write_text("это не хэш\n", encoding="utf-8")
    client, factory = start(cloud_allowlist=allowlist, cloud_open_data_only=True)
    client = TestClient(client.app, base_url="http://127.0.0.1", raise_server_exceptions=False, headers=client.headers)
    refused = switch(client, "cloud")
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "cloud_not_ready"
    assert "список" in refused.json()["detail"]["message"]
    assert client.get("/api/health").json()["place"] == "local"


def test_strict_mode_keeps_a_private_contract_here(start, tmp_path):
    """PUNKT_V2_CLOUD_OPEN_DATA_ONLY=1: облако включено, но чужой договор не уходит ни разбором, ни вопросом."""
    client, factory = start(cloud_open_data_only=True, cloud_allowlist=tmp_path / "нет.txt")
    assert switch(client, "cloud").json()["cloud"]["any_document"] is False
    doc = settled(client, upload(client, data="1.1. Оклад Иванова 80 000 рублей в месяц.".encode())["id"])
    assert doc["analysis"]["fields_model"] == {"state": "skipped", "reason": "cloud_not_allowed"}
    client.patch(f"/api/documents/{doc['id']}", json={"party": "employer"})
    settled(client, doc["id"])
    answer = client.post(f"/api/documents/{doc['id']}/ask", json=QUESTION).json()
    assert answer["mode"] != "llm" and any("не из открытого набора" in text for text in answer["limitations"])
    assert factory.server.bodies == []


def test_unreadable_ledger_is_named_as_the_reason(start, tmp_path):
    """Учёт не читается: совет «увеличьте потолок» тут не поможет, причина должна быть настоящей."""
    client, factory = start()
    (tmp_path / "cloud_spending.sqlite3").write_bytes(b"not a database, " * 100)
    refused = switch(client, "cloud").json()["detail"]
    assert refused["code"] == "cloud_ledger_error" and "cloud_spending.sqlite3" in refused["message"]


def test_key_and_contract_text_stay_out_of_logs_and_answers(start, tmp_path, monkeypatch):
    monkeypatch.setattr(models, "read_dotenv_value", lambda name, path=None: "sk-very-secret")
    client, factory = start(provider="dev_cloud", model="qwen3.5-9b")
    doc = settled(client, upload(client)["id"])
    client.post(f"/api/documents/{doc['id']}/ask", json=QUESTION)
    assert factory.server.bodies
    log = "".join(p.read_text(encoding="utf-8") for p in (tmp_path / "logs").iterdir())
    pages = client.get("/api/health").text + client.get("/api/settings").text
    assert log and "sk-very-secret" not in log + pages and "оклад" not in log.lower()
