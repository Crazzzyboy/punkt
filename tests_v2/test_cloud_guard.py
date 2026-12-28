"""Ворота в облако (punkt_v2/cloud_guard.py): потолок расходов и запрет отправки после переключения.

Сеть не нужна: сервер подменён, LangChain и SDK настоящие, как в test_models.py.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import pytest
from pydantic import ConfigDict, create_model

from punkt_v2.cloud_guard import (CHUNK_BYTES, ESTIMATE_MARGIN, CloudPermit, CloudStopped, GuardedTransport, Spending,
                                  call_cost)
from punkt_v2.model_boundary import ModelBoundaryError
from punkt_v2.models import make_cloud_model
from punkt_v2.settings import CLOUD_PRICES, CloudPrice, Settings

from test_models import GOOD, SCHEMA, Server, completion, tool_call

PRICE = CloudPrice(17, 25, "2026-12-12", "тест")
ROOT = Path(__file__).resolve().parents[1]


def reply(**usage) -> dict:
    return completion({"tool_calls": [tool_call(GOOD)]}, "tool_calls",
                      {"prompt_tokens": 1000, "completion_tokens": 200, "total_tokens": 1200, **usage})


def guarded(server, spending, permit=None):
    permit = permit or CloudPermit()
    inner = server if isinstance(server, httpx.BaseTransport) else httpx.MockTransport(server)
    return make_cloud_model("aitunnel", "test-model", method="function_calling", key="k", transport=inner,
                            sleep=lambda s: None,
                            guard=lambda t: GuardedTransport(t, permit=permit, spending=spending, price=PRICE,
                                                             model="test-model", max_output_tokens=2048))


def ask(model, prompt="prompt"):
    return model.answer(SCHEMA, "system", prompt)


def rows(spending):
    db = sqlite3.connect(spending.path)
    try:
        return db.execute("SELECT kind, micro_rub FROM calls ORDER BY id").fetchall()
    finally:
        db.close()


@pytest.fixture
def spending(tmp_path):
    return Spending(tmp_path / "s.sqlite3", 30)


def test_request_and_cost_of_the_measured_model_are_the_same(spending):
    """qwen3.5-9b в облаке: запрос байт в байт тот, которым сделан замер 23–24.12.2026, негодный ответ и расход прежние."""
    # Схема того замера: без поля needs_calculation, которое появилось 27.12.2026.
    schema = create_model("ContractAnswer", __config__=ConfigDict(extra="forbid"),
                          **{k: (f.annotation, f) for k, f in SCHEMA.model_fields.items() if k != "needs_calculation"})
    server = Server(completion({"tool_calls": [tool_call({**GOOD, "source_ids": ["s9"]})]}, "tool_calls"))
    model = make_cloud_model("aitunnel", "qwen3.5-9b", key="k", transport=httpx.MockTransport(server),
                             guard=lambda t: GuardedTransport(t, permit=CloudPermit(), spending=spending, price=PRICE,
                                                              model="qwen3.5-9b", max_output_tokens=2048))
    with pytest.raises(ModelBoundaryError, match="model_schema_invalid"):
        model.answer(schema, "система", "вопрос")
    assert len(server.requests) == 1 and hashlib.sha256(server.requests[0].content).hexdigest() == (
        "11cd5ba63c3462a9bf571fe466a2a20bf7e12a88e565475e3cc5347085f6da69"), server.bodies
    assert rows(spending) == [("estimated", 4185)]


# --- Сколько стоил вызов ----------------------------------------------------------

@pytest.mark.parametrize("usage,rub,kind", [
    ({"cost_rub": 0.42, "prompt_tokens": 10, "completion_tokens": 5}, 0.42, "billed"),
    ({"prompt_tokens": 1000, "completion_tokens": 200}, (17000 + 5000) / 1e6 * ESTIMATE_MARGIN, "estimated"),
    ({"cost_rub": 0, "prompt_tokens": 1000, "completion_tokens": 200}, 0.022 * ESTIMATE_MARGIN, "estimated"),
    ({"cost_rub": 0, "prompt_tokens": 0, "completion_tokens": 0}, 0, "billed"),  # пустой ответ, так пишет документация
    ({"cost_rub": -5, "prompt_tokens": 1000, "completion_tokens": 200}, 0.022 * ESTIMATE_MARGIN, "estimated"),
    ({"cost_rub": 0}, None, "unknown"),  # ноль без токенов: ответ есть, а сколько он стоил, неизвестно
    ({"cost_rub": "бесплатно"}, None, "unknown"),
    ({"cost_rub": True}, None, "unknown"),
    ({}, None, "unknown"),
])
def test_call_cost(usage, rub, kind):
    got, source = call_cost(json.dumps({"usage": usage}).encode(), PRICE)
    assert source == kind and got == (pytest.approx(rub) if rub is not None else None)


@pytest.mark.parametrize("payload", [b"", b"<html>", b"[]", b'{"usage": null}', b'{"usage": {"cost_rub": NaN}}'])
def test_unreadable_cost_is_never_free(payload):
    assert call_cost(payload, PRICE) == (None, "unknown")


def test_billed_sum_replaces_reserve(spending):
    ask(guarded(Server(reply(cost_rub=0.31)), spending))
    assert rows(spending) == [("billed", 310_000)]
    assert spending.state() == {"spent_rub": 0.31, "limit_rub": 30, "exhausted": False}


def test_every_attempt_is_counted(spending):
    """429 не списывается, 5xx мог списаться (остаётся резерв), удачный повтор по факту."""
    server = Server(429, 503, reply(cost_rub=0.2))
    ask(guarded(server, spending))
    kinds = rows(spending)
    assert [k for k, _ in kinds] == ["refused", "unknown", "billed"] and kinds[0][1] == 0 and kinds[1][1] > 0


def test_rejected_reply_is_counted_too(spending):
    """Обрезанный ответ граница не приняла, но деньги за него списали."""
    model = guarded(Server(completion({"tool_calls": [tool_call(GOOD)]}, "length", {"cost_rub": 0.5})), spending)
    with pytest.raises(ModelBoundaryError, match="model_output_truncated"):
        ask(model)
    assert rows(spending) == [("billed", 500_000)]


@pytest.mark.parametrize("error,kind,free", [(httpx.ReadTimeout("x"), "unknown", False),
                                             (httpx.ConnectError("x"), "not_sent", True)])
def test_timeout_keeps_reserve_and_no_connection_does_not(spending, error, kind, free):
    def broken(request):
        raise error
    with pytest.raises(ModelBoundaryError):
        ask(guarded(broken, spending))
    found = rows(spending)
    assert {k for k, _ in found} == {kind} and all((rub == 0) is free for _, rub in found)


# --- Потолок ------------------------------------------------------------------------

def test_limit_is_checked_before_the_call(tmp_path):
    server = Server()
    spending = Spending(tmp_path / "s.sqlite3", 0.01)
    with pytest.raises(ModelBoundaryError) as error:
        ask(guarded(server, spending))
    assert error.value.code == "cloud_limit" and not error.value.retryable
    assert server.requests == [] and rows(spending) == [] and spending.state()["exhausted"]


def test_zero_limit_means_no_cloud(tmp_path):
    spending = Spending(tmp_path / "s.sqlite3", 0)
    assert spending.state()["exhausted"] and not spending.path.exists()
    with pytest.raises(CloudStopped):
        spending.reserve("m", 0.0001)


def test_limit_survives_restart_and_unfinished_call(tmp_path):
    path = tmp_path / "s.sqlite3"
    first = Spending(path, 1)
    first.reserve("m", 0.7)  # программа упала посреди вызова: резерв так и лежит
    again = Spending(path, 1)
    assert again.state()["spent_rub"] == 0.7
    with pytest.raises(CloudStopped):
        again.reserve("m", 0.4)
    assert Spending(path, 2).reserve("m", 0.4)  # владелец поднял потолок


def test_parallel_calls_do_not_exceed_limit_together(tmp_path):
    spending = Spending(tmp_path / "s.sqlite3", 1)
    start = threading.Barrier(16)

    def one(_):
        start.wait()
        try:
            return spending.reserve("m", 0.3)
        except CloudStopped as stopped:
            return stopped.code
    with ThreadPoolExecutor(16) as pool:
        got = list(pool.map(one, range(16)))
    assert sum(isinstance(g, int) for g in got) == 3 and got.count("cloud_limit") == 13
    assert spending.state()["spent_rub"] == 0.9


def test_parallel_processes_share_the_limit(tmp_path):
    code = ("import sys; from pathlib import Path; from punkt_v2.cloud_guard import Spending, CloudStopped\n"
            "s, ok = Spending(Path(sys.argv[1]), 1), 0\n"
            "for _ in range(5):\n"
            "    try: s.reserve('m', 0.1); ok += 1\n"
            "    except CloudStopped: pass\n"
            "print(ok)")
    runs = [subprocess.Popen([sys.executable, "-c", code, str(tmp_path / "s.sqlite3")], cwd=ROOT,
                             stdout=subprocess.PIPE, text=True) for _ in range(3)]
    assert sum(int(run.communicate(timeout=60)[0]) for run in runs) == 10


def test_refusal_heals_when_other_calls_cost_less(tmp_path):
    """Отказ из-за чужих резервов не навсегда: рассчитались дешевле, и место снова есть."""
    spending = Spending(tmp_path / "s.sqlite3", 1)
    call = spending.reserve("m", 0.8)
    with pytest.raises(CloudStopped):
        spending.reserve("m", 0.5)
    assert spending.state()["exhausted"]
    spending.settle(call, 0.1, "billed")
    assert not spending.state()["exhausted"] and spending.reserve("m", 0.5)


def test_broken_ledger_stops_the_cloud(tmp_path):
    path = tmp_path / "s.sqlite3"
    path.write_bytes(b"not a database, " * 100)
    server = Server()
    with pytest.raises(ModelBoundaryError, match="cloud_ledger_error"):
        ask(guarded(server, Spending(path, 30)))
    assert server.requests == [] and Spending(path, 30).state()["exhausted"]


def test_reserve_covers_text_where_every_byte_is_a_token(tmp_path):
    """Цифры и знаки: токен на каждый байт. Потолок держится, даже если сервер списал за них по полной."""
    server_cost = {}

    def server(request):
        server_cost["rub"] = (len(request.content) * PRICE.input_rub + 2048 * PRICE.output_rub) / 1e6
        return httpx.Response(200, json=reply(cost_rub=server_cost["rub"]))
    spending = Spending(tmp_path / "s.sqlite3", 2)
    model = guarded(server, spending)
    with pytest.raises(ModelBoundaryError, match="cloud_limit"):
        for _ in range(100):
            ask(model, "1234567,89 " * 5000)
    assert 0 < spending.state()["spent_rub"] <= 2


def test_deleted_ledger_does_not_reset_the_limit_while_running(tmp_path):
    spending = Spending(tmp_path / "s.sqlite3", 1)
    spending.settle(spending.reserve("m", 0.9), 0.9, "billed")
    spending.path.unlink()
    assert spending.state() == {"spent_rub": None, "limit_rub": 1, "exhausted": True}
    for _ in range(2):  # и вторая попытка не заводит учёт с нуля
        with pytest.raises(CloudStopped, match="cloud_ledger_error"):
            spending.reserve("m", 0.9)


def test_replaced_ledger_is_noticed_too(tmp_path):
    """Вместо файла подложили старую копию."""
    spending = Spending(tmp_path / "s.sqlite3", 1)
    spending.reserve("m", 0.1)
    old = spending.path.read_bytes()
    spending.reserve("m", 0.8)
    spending.path.write_bytes(old)
    assert spending.state()["exhausted"]
    with pytest.raises(CloudStopped, match="cloud_ledger_error"):
        spending.reserve("m", 0.5)


def test_absurd_billed_sum_does_not_break_the_call(spending):
    """Сумма, которой нет в SQLite: ответ принят, повторов (и новых трат) нет, остаётся резерв."""
    server = Server(reply(cost_rub=1e300), reply(cost_rub=0.1), reply(cost_rub=0.1))
    assert ask(guarded(server, spending)).model_dump() == GOOD
    assert len(server.requests) == 1 and rows(spending)[0][1] > 0


def test_clock_does_not_matter(tmp_path, monkeypatch):
    import punkt_v2.cloud_guard as guard
    from datetime import datetime, timezone

    class Clock(datetime):
        year_now = 2040

        @classmethod
        def now(cls, tz=None):
            return datetime(cls.year_now, 1, 1, tzinfo=timezone.utc)
    monkeypatch.setattr(guard, "datetime", Clock)
    spending = Spending(tmp_path / "s.sqlite3", 1)
    spending.reserve("m", 0.6)
    Clock.year_now = 2020
    with pytest.raises(CloudStopped):
        spending.reserve("m", 0.6)


def test_program_killed_in_the_middle_of_a_call_keeps_the_reserve(tmp_path):
    code = ("import os, sys; from pathlib import Path; from punkt_v2.cloud_guard import *\n"
            "from punkt_v2.settings import CloudPrice\n"
            "class Die(httpx.BaseTransport):\n"
            "    def handle_request(self, request): list(request.stream); os._exit(3)\n"
            "t = GuardedTransport(Die(), permit=CloudPermit(), spending=Spending(Path(sys.argv[1]), 30),\n"
            "                     price=CloudPrice(17, 25, '', ''), model='m', max_output_tokens=2048)\n"
            "t.handle_request(httpx.Request('POST', 'https://x.example/', content=b'x' * 1000))")
    done = subprocess.run([sys.executable, "-c", code, str(tmp_path / "s.sqlite3")], cwd=ROOT, timeout=60)
    assert done.returncode == 3 and Spending(tmp_path / "s.sqlite3", 30).state()["spent_rub"] > 0


# --- Обходы ворот ----------------------------------------------------------------------

def test_async_client_of_the_guarded_model_has_no_way_out(spending):
    """LangChain рядом с нашим клиентом создаёт свой асинхронный, мимо ворот. Он не должен никуда ходить."""
    import asyncio
    model = guarded(Server(), spending)
    reached = []

    async def handler(reader, writer):
        reached.append(1)
        writer.close()

    async def call():
        listener = await asyncio.start_server(handler, "127.0.0.1", 0)
        port = listener.sockets[0].getsockname()[1]
        model.chat.root_async_client.base_url = f"http://127.0.0.1:{port}/v1"
        try:
            await model.chat.ainvoke("текст договора")
        except Exception:  # noqa: BLE001
            pass
        finally:
            listener.close()
    asyncio.run(call())
    assert reached == []


def test_proxy_from_environment_is_ignored(spending, monkeypatch):
    for name in ("OPENAI_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://other.example/v1")
    monkeypatch.setenv("LANGSMITH_GATEWAY", "true")
    monkeypatch.setenv("LANGSMITH_API_KEY", "x")
    server = Server(reply(cost_rub=0.1))
    assert ask(guarded(server, spending)).model_dump() == GOOD
    assert server.requests[0].url.host == "api.aitunnel.ru"


def test_redirect_does_not_carry_the_contract_further(spending):
    seen = []

    def server(request):
        seen.append(request.url.host)
        return httpx.Response(307, headers={"location": "https://other.example/v1/chat/completions"})
    with pytest.raises(ModelBoundaryError, match="model_redirect_blocked"):
        ask(guarded(server, spending))
    assert seen == ["api.aitunnel.ru"]


def test_langsmith_tracing_is_off_after_start():
    """Трассы LangChain со всем текстом запроса включаются переменной окружения: старт их выключает."""
    code = ("from punkt_v2 import __main__ as m; from langsmith.utils import tracing_is_enabled\n"
            "m.create_app = lambda *a, **k: (_ for _ in ()).throw(ValueError(str(tracing_is_enabled())))\n"
            "m.main()")
    env = {**os.environ, "LANGSMITH_TRACING": "true", "LANGCHAIN_TRACING_V2": "true", "LANGSMITH_API_KEY": "x"}
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
    assert done.stderr.strip().endswith("False")


# --- Разрешение: после отзыва договор не уходит --------------------------------------

def test_revoked_permit_sends_nothing(spending):
    permit, server = CloudPermit(), Server()
    assert permit.revoke()
    with pytest.raises(ModelBoundaryError, match="mode_changed"):
        ask(guarded(server, spending, permit))
    assert server.requests == [] and not spending.path.exists()


def test_revoke_during_retry_pause_stops_the_retry(spending):
    permit, server = CloudPermit(), Server(503, reply())
    model = guarded(server, spending, permit)
    model.sleep = lambda seconds: permit.revoke()
    with pytest.raises(ModelBoundaryError, match="mode_changed"):
        ask(model)
    assert len(server.requests) == 1


class Slow(httpx.BaseTransport):
    """Отправляет тело по куску и на первом куске ждёт: видно, что происходит при отзыве посередине."""

    def __init__(self):
        self.sent, self.first, self.go_on = b"", threading.Event(), threading.Event()

    def handle_request(self, request):
        for chunk in request.stream:
            self.first.set()
            assert self.go_on.wait(10)
            self.sent += chunk
        return httpx.Response(200, json=reply(cost_rub=0.1))


def test_revoke_waits_for_the_chunk_being_sent_and_stops_the_rest(spending):
    permit, slow = CloudPermit(), Slow()
    model = guarded(slow, spending, permit)
    with ThreadPoolExecutor(2) as pool:
        call = pool.submit(ask, model, "договор " * 20_000)
        assert slow.first.wait(10)
        revoke = pool.submit(permit.revoke)
        while not permit.revoked:
            pass
        assert not revoke.done()  # кусок ещё пишется: «готово» говорить рано
        slow.go_on.set()
        assert revoke.result(10) is True
        size_at_answer = len(slow.sent)
        with pytest.raises(ModelBoundaryError, match="mode_changed"):
            call.result(10)
    assert size_at_answer <= CHUNK_BYTES and len(slow.sent) == CHUNK_BYTES
    assert rows(spending) == [("not_sent", 0)]


def test_revoke_reports_a_stuck_send(spending):
    permit = CloudPermit()
    permit.enter()
    assert permit.revoke(timeout=0.05) is False
    with pytest.raises(CloudStopped):
        permit.enter()


def test_failed_send_does_not_block_revoke(spending):
    class Broken(httpx.BaseTransport):
        def handle_request(self, request):
            next(iter(request.stream))
            raise httpx.ReadError("обрыв")
    permit = CloudPermit()
    with pytest.raises(ModelBoundaryError):
        ask(guarded(Broken(), spending, permit))
    assert permit.revoke(timeout=0.05)


def test_large_body_arrives_whole_through_a_real_socket(spending):
    """Настоящий HTTP-сервер на этом компьютере: куски складываются в тот же запрос."""
    from http.server import BaseHTTPRequestHandler, HTTPServer
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append(self.rfile.read(int(self.headers["Content-Length"])))
            body = json.dumps(reply(cost_rub=0.1)).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    class Redirected(httpx.HTTPTransport):
        def handle_request(self, request):
            url = request.url.copy_with(scheme="http", host="127.0.0.1", port=server.server_port)
            return super().handle_request(httpx.Request(request.method, url, headers=request.headers,
                                                        stream=request.stream, extensions=request.extensions))
    try:
        text = "пункт " * 10_000
        assert ask(guarded(Redirected(trust_env=False), spending), text).model_dump() == GOOD
        assert json.loads(seen[0])["messages"][1]["content"] == text and len(seen[0]) > 3 * CHUNK_BYTES
    finally:
        server.shutdown()
        server.server_close()


# --- Настройки ------------------------------------------------------------------------

def test_settings_limit_and_price():
    default = Settings.from_env({})
    assert default.cloud_limit_rub == 30 and default.cloud_model == "qwen3.5-9b" and default.local_model == "qwen3.5:9b"
    assert default.cloud_price == CLOUD_PRICES["aitunnel", "qwen3.5-9b"]
    own = Settings.from_env({"PUNKT_V2_CLOUD_LIMIT_RUB": "12,5", "PUNKT_V2_CLOUD_PRICE_RUB": "10/20,5"})
    assert own.cloud_limit_rub == 12.5 and (own.cloud_price.input_rub, own.cloud_price.output_rub) == (10, 20.5)
    for price in CLOUD_PRICES.values():
        assert price.input_rub > 0 and price.output_rub > 0 and price.checked and price.source


@pytest.mark.parametrize("env", [{"PUNKT_V2_CLOUD_LIMIT_RUB": v} for v in ("nan", "inf", "-1", "много")]
                         + [{"PUNKT_V2_CLOUD_PRICE_RUB": v} for v in ("0/0", "17", "17/x", "17/25/3")])
def test_settings_reject_bad_money(env):
    with pytest.raises(ValueError):
        Settings.from_env(env)


def test_unknown_price_is_not_free():
    settings = Settings.from_env({"PUNKT_V2_PROVIDER": "dev_cloud", "PUNKT_V2_MODEL": "new-model"})
    assert settings.cloud_price is None
