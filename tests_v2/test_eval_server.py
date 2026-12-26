"""Замер чужой модели (scripts/eval_server.py, final_eval.py --provider server) на поддельном OpenAI-совместимом сервере."""
from __future__ import annotations

import http.server
import json
import subprocess
import sys
import threading
import time
from argparse import Namespace
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import compare_models as cm  # noqa: E402
import eval_server as es  # noqa: E402
import final_eval as fe  # noqa: E402
import team_check as tc  # noqa: E402
import types_sets as ts  # noqa: E402

from punkt_v2.model_boundary import CloudNotAllowed, ModelBoundaryError, OpenDataRegistry, open_data_gate  # noqa: E402

from test_models import GOOD, SCHEMA, completion, tool_call  # noqa: E402

NAME, KEY = "Qwen/Qwen3.5-35B", "team-secret-key-123"
THINK = "Сначала подумаю. " * 5


class Fake(http.server.BaseHTTPRequestHandler):
    """vLLM с одной моделью. Поведение меняют поля класса, запросы копятся в seen."""

    tools, schemas, context, faults, quiet_by, think_as = True, True, 32768, [], "template", "reasoning"
    seen: list = []
    llama_cpp = False  # llama-server сообщает контекст одного слота в meta.n_ctx
    active, most, delay, lock = 0, 0, 0.0, threading.Lock()

    def log_message(self, *_):
        pass

    def _json(self, value: dict, status: int = 200) -> None:
        data = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):  # noqa: N802
        if self.headers.get("Authorization") != f"Bearer {KEY}":
            return self._json({"error": "нет"}, 401)
        self._json({"data": [{"id": NAME, **({"meta": {"n_ctx": self.context, "n_ctx_train": 262144}} if self.llama_cpp
                                             else {"max_model_len": self.context})}]})

    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        cls = type(self)
        with self.lock:
            cls.seen.append(body)
            cls.active += 1
            cls.most = max(cls.most, cls.active)
            fault = cls.faults.pop(0) if cls.faults else None
        try:
            time.sleep(self.delay)
            self._answer(body, fault)
        finally:
            with self.lock:
                cls.active -= 1

    def _answer(self, body: dict, fault) -> None:
        if fault == "drop":  # обрыв: соединение закрыто без ответа
            self.close_connection = True
            return self.connection.close()
        if fault:
            return self._json({"error": {"message": "занят"}}, fault)
        if body.get("tools") and not self.tools:
            return self._json({"error": {"message": '"auto" tool choice requires --enable-auto-tool-choice'}}, 400)
        if body.get("stream"):
            return self._stream()
        off = {"template": (body.get("chat_template_kwargs") or {}).get("enable_thinking") is False,
               "effort": body.get("reasoning_effort") == "none", "never": False}[self.quiet_by]
        extra = {} if off or not self.think_as else {self.think_as: THINK} if self.think_as != "content" else {}
        tag = f"<think>{THINK}</think>" if not off and self.think_as == "content" else ""
        properties = ((body.get("tools") or [{}])[0].get("function", {}).get("parameters")
                      or (body.get("response_format") or {}).get("json_schema", {}).get("schema") or {}).get("properties", {})
        text = json.dumps(GOOD if "source_ids" in properties else {}, ensure_ascii=False)
        if body.get("tools"):
            name = body["tools"][0]["function"]["name"]
            return self._json(completion({"tool_calls": [tool_call(json.loads(text), name)], **extra}))  # vLLM: finish_reason stop
        if body.get("response_format"):
            return self._json(completion({"content": tag + (text if self.schemas else "Две недели."), **extra}))
        self._json(completion({"content": tag + "80 040", **extra}))

    def _stream(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        time.sleep(0.05)
        for piece in ("Это ", "договор ", "о работе."):
            self.wfile.write(f"data: {json.dumps({'choices': [{'delta': {'content': piece}}]})}\n\n".encode())
            self.wfile.flush()
            time.sleep(0.02)
        self.wfile.write(f"data: {json.dumps({'choices': [], 'usage': {'prompt_tokens': 2000, 'completion_tokens': 150}})}\n\ndata: [DONE]\n\n".encode())


@pytest.fixture
def fake(monkeypatch):
    handler = type("Handler", (Fake,), {"seen": [], "faults": []})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    for name, value in ((es.BASE_URL, f"http://127.0.0.1:{server.server_port}"), (es.MODEL, NAME), (es.KEY, KEY)):
        monkeypatch.setenv(name, value)
    for name in (es.METHOD, es.THINKING_NAME):
        monkeypatch.delenv(name, raising=False)
    yield handler
    server.shutdown()
    server.server_close()


def probe(pauses: list | None = None) -> dict:
    return es.probe(es.EvalServer.from_env(), 20, sleep=(pauses if pauses is not None else []).append)


# --- Проба -----------------------------------------------------------------------------

def test_vllm_with_everything(fake, capsys):
    found = probe()
    assert (found["method"], found["thinking"], found["thinking_off"], found["context"]) == ("function_calling", "template", True, 32768)
    assert found["speed"]["read"] > 0 and found["speed"]["write"] > 0 and found["speed"]["first_word"] >= 0.05
    # Рассуждения выключены в каждом запросе, предел ответа понятен и старым серверам, случайности нет.
    assert all(b["chat_template_kwargs"] == {"enable_thinking": False} and b["max_tokens"] and b["temperature"] == 0 for b in fake.seen)
    assert KEY not in capsys.readouterr().out and KEY not in json.dumps(found) and "127.0.0.1" not in json.dumps(found)


def test_server_without_function_calling(fake):
    fake.tools = False
    found = probe()
    assert found["method"] == "json_schema" and found["tried"]["function_calling"] == {"accepted": 0, "of": 3, "errors": ["model_http_400"] * 3}


@pytest.mark.parametrize("how", ["reasoning", "reasoning_content", "content"])
def test_thinking_is_noticed_wherever_it_is(fake, how):
    fake.think_as, fake.quiet_by = how, "effort"
    assert (probe()["thinking"], fake.seen[-1]["reasoning_effort"]) == ("effort", "none")


def test_thinking_that_cannot_be_switched_off_is_said(fake, capsys):
    fake.think_as, fake.quiet_by = "content", "never"
    found = probe()
    assert found["thinking_off"] is False and "НЕ ВЫКЛЮЧАЮТСЯ" in capsys.readouterr().out
    # Текст рассуждений ломает JSON, а вызову инструмента не мешает.
    assert found["method"] == "function_calling" and found["tried"]["json_schema"]["errors"] == ["model_schema_invalid"] * 3


def test_busy_and_broken_server_is_asked_again(fake):
    fake.faults, pauses = [429, "drop", 503, None], []
    assert probe(pauses)["method"] == "function_calling" and pauses == [2.0, 4.0, 8.0]


@pytest.mark.parametrize("change,words", [
    ({"faults": [429] * 9}, "HTTP 429"), ({"context": 4096}, "Контекст 4096"),
    ({"context": 8192, "llama_cpp": True}, "Контекст 8192"),
    ({"tools": False, "schemas": False}, "Ни одного ответа по схеме")])
def test_probe_stops_with_a_reason(fake, change, words):
    for name, value in change.items():
        setattr(fake, name, value)
    with pytest.raises(es.ServerProblem, match=words):
        probe()


def test_wrong_key_name_and_address(fake, monkeypatch):
    monkeypatch.setenv(es.MODEL, "другая")
    with pytest.raises(es.ServerProblem, match="Есть: Qwen/Qwen3.5-35B"):
        probe()
    monkeypatch.setenv(es.KEY, "чужой".encode().hex())
    with pytest.raises(es.ServerProblem, match="Ключ не принят") as error:
        probe()
    assert "чужой".encode().hex() not in str(error.value)
    monkeypatch.setenv(es.BASE_URL, "http://127.0.0.1:9/v1")
    with pytest.raises(es.ServerProblem, match="не отвечает"):
        probe()


@pytest.mark.parametrize("given,clean", [("http://h:8000", "http://h:8000/v1"), ("https://h/api/v1/", "https://h/api/v1"),
                                         ("https://h/v1/chat/completions", "https://h/v1")])
def test_address_forms(given, clean):
    assert es.clean_url(given) == clean


@pytest.mark.parametrize("bad", ["h:8000", "ftp://h", "https://user:pass@h/v1", "https://h/v1?key=1"])
def test_bad_address(bad):
    with pytest.raises(es.ServerProblem) as error:
        es.clean_url(bad)
    assert "pass" not in str(error.value).replace("парол", "")


def test_key_over_open_http_is_warned_about():
    ask = lambda url, key="k": es.open_channel(es.EvalServer(url, "m", key))  # noqa: E731
    assert ask("http://8.8.8.8/v1") and ask("http://models.example.ru/v1")
    assert not any((ask("https://models.example.ru/v1"), ask("http://10.0.0.5:8000/v1"), ask("http://localhost:8000/v1"), ask("http://8.8.8.8/v1", "")))


# --- Модель в скриптах оценки ------------------------------------------------------------

def test_model_goes_through_the_open_data_gate_and_boundary(fake, tmp_path):
    model = ts.connect("server", NAME, cache=tmp_path)
    assert model.provider == "dev_cloud" and model.answer(SCHEMA, "s", "p").model_dump() == GOOD
    with pytest.raises(CloudNotAllowed):
        open_data_gate(model.provider, ["0" * 64], OpenDataRegistry.from_dirs([]))
    assert ts.price_of("server", NAME) is None
    fake.faults = [400]
    with pytest.raises(ModelBoundaryError, match="model_http_400"):
        model.answer(SCHEMA, "s", "другой")


def options(tmp_path, **kw) -> Namespace:
    return Namespace(**{"provider": "server", "max_rub": 25.0, "max_hours": 8.0, "parts": "", "open_test": False, "tag": "t", "run_dir": tmp_path,
                        "timeout": 20.0, "action": "run", "workers": 3, "server_model": NAME, "choice": {es.THINKING_NAME: "effort"}} | kw)


def test_only_tuning_contracts_without_the_flag(tmp_path):
    names = {p.name for p in fe.select(options(tmp_path))}
    assert names == {"answers_types_dev", "risks_types_dev", "sides_dev", "fields_types_dev", "risks_old", "answers_old_dev", "fields_old"}
    opened = {p.name for p in fe.select(options(tmp_path, open_test=True))}
    assert opened - names == {"answers_types_test", "risks_types_test", "sides_test", "fields_types_test", "answers_old_test"}


def test_reports_and_cache_have_their_own_names(tmp_path):
    opts, taken = options(tmp_path), {p.name for p in fe.REPORTS.glob("*")}
    names = {fe.report_path(p, opts).name for p in fe.select(opts)} | {fe.summary_path(opts).name}
    assert not names & taken and all("server" in n and "/" not in n for n in names)
    command = fe.command(fe.PARTS[0], opts)
    assert command[command.index("--cache") + 1] == str(tmp_path / "cache_effort") and command[command.index("--workers") + 1] == "3"


def test_scripts_measure_the_server(fake, tmp_path, monkeypatch):
    """Настоящие скрипты, поиск по словам (e5 здесь не грузим). 429 и обрыв переживаются, запросов не больше разрешённого."""
    fake.delay, fake.faults = 0.05, [429, "drop"]
    monkeypatch.setenv(es.METHOD, "json_schema")
    before = {p: p.stat().st_mtime_ns for p in fe.REPORTS.glob("*")}
    shared = ["--set", "types", "--docs", "lease_risky_a", "--retriever", "legacy", "--workers", "2", "--tag", "pytest", "--cache", str(tmp_path)]
    jobs = [subprocess.Popen([sys.executable, str(ROOT / "scripts" / script), *args, *shared], cwd=ROOT, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, env=fe.os.environ | {"PYTHONUTF8": "1"})
            for script, args in (("eval_answers.py", ["--provider", "server", "--model", NAME]), ("eval_fields.py", ["--model", f"server:{NAME}"]))]
    try:
        for job in jobs:
            out = job.communicate(timeout=120)[0].decode("utf-8", "replace")
            assert job.returncode == 0, out[-1500:]
            assert KEY not in out
        made = {p.name: p for p in fe.REPORTS.glob("*") if p not in before}
        assert {n for n in made if n.endswith(".json")} == {"answers_eval_server_Qwen-Qwen3.5-35B_types_dev_pytest.json",
                                                            "fields_eval_server_Qwen_Qwen3.5-35B_types_dev_pytest.json"}
        report = json.loads(made["answers_eval_server_Qwen-Qwen3.5-35B_types_dev_pytest.json"].read_text(encoding="utf-8"))
        assert report["not_measured"] == {} and report["method"] == "json_schema" and report["cost_rub"] is None
        assert before == {p: p.stat().st_mtime_ns for p in before} and fake.most <= 4  # два скрипта по два запроса
    finally:
        for job in jobs:
            job.kill()
        for path in [p for p in fe.REPORTS.glob("*") if p not in before]:
            path.unlink()


# --- Сравнение и файл сокомандника ---------------------------------------------------------

def test_comparison_counts_only_what_both_measured():
    row = {"id": "a", "answerable": True, "runs": [{"passed": True, "recall": 1, "refused": False, "final_model_error": None}]}
    bad = {**row, "runs": [{**row["runs"][0], "passed": False}]}
    side = lambda rows: {"titles": {"answers_types_dev": "Вопросы"}, "reports": {"answers_types_dev": {"rows": rows}}}  # noqa: E731
    table = cm.compare(side([row, {**row, "id": "b"}]), side([bad, {**bad, "id": "b", "fault": "model_timeout"}]))
    assert table[0] == {"part": "Вопросы", "metric": "прошли проверки кодом", "n": 1, "one": 1, "two": 0, "only_one": 1, "only_two": 0}


def test_two_models_of_one_server_are_kept_apart(fake, monkeypatch):
    options = Namespace(provider="server")
    first = tc.label_of(options)
    monkeypatch.setenv(es.MODEL, "/Users/someone/models/big.gguf")  # llama-server без --alias
    second = tc.label_of(options)
    assert first == "server_Qwen-Qwen3.5-35B" and second.endswith("models-big.gguf") and "someone" not in second


def test_result_file_has_nothing_private(monkeypatch):
    monkeypatch.setattr(tc.getpass, "getuser", lambda: "ivanov")
    monkeypatch.setattr(tc.socket, "gethostname", lambda: "Ivanovs-Mac.local")
    monkeypatch.setattr(tc.Path, "home", classmethod(lambda cls: Path("/Users/ivanov")))
    monkeypatch.setenv(es.KEY, KEY)
    monkeypatch.setenv(es.BASE_URL, "https://models.example.ru:8443/v1")
    dirty = {"a": [f"{ROOT}/x.py", f"{ROOT}\\x.py".replace("/", "\\"), "/Users/ivanov/Пункт", "/Users/other/y", r"C:\Users\Петров П\y", "server__Users_ivanov_m.gguf"],
             "b": f"Bearer {KEY} на https://models.example.ru:8443/v1/models, хост Ivanovs-Mac", "c": 5, "d": "оклад 80 000, ivanovo"}
    text = json.dumps(tc.clean(dirty, tc.private_words()), ensure_ascii=False)
    for secret in ("ivanov/", "_ivanov_", "Ivanovs", "other", "Петров", KEY, "example.ru", str(ROOT)):
        assert secret not in text, secret
    assert "оклад 80 000, ivanovo" in text
