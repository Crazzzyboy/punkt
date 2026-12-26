"""Платный замер: ворота и кэш скриптов оценки, учёт сбоев облака, порядок частей (scripts/final_eval.py). Без сети."""
from __future__ import annotations

import http.server
import json
import socket
import subprocess
import sys
import threading
import time
from argparse import Namespace
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import eval_answers as ea  # noqa: E402
import eval_fields as ef  # noqa: E402
import eval_meaning as em  # noqa: E402
import eval_risks as er  # noqa: E402
import final_eval as fe  # noqa: E402
import types_sets as ts  # noqa: E402

from punkt_v2 import models  # noqa: E402
from punkt_v2.cloud_guard import ESTIMATE_MARGIN, CloudPermit, GuardedTransport  # noqa: E402
from punkt_v2.model_boundary import ModelBoundaryError, StubModel  # noqa: E402
from punkt_v2.risks import StubRisksModel  # noqa: E402
from punkt_v2.settings import CLOUD_PRICES, Settings  # noqa: E402

from test_eval_answers import ITEMS, REFERENCES, load  # noqa: E402
from test_models import GOOD, SCHEMA, Server, completion, tool_call  # noqa: E402

MODEL = "qwen3.5-9b"


def paid(server, tmp_path, max_rub=5.0, name=MODEL, **kw):
    """Модель оценки с воротами и кэшем, вместо сервера server."""
    model = ts.cloud_model("aitunnel", name, ledger=tmp_path / "s.sqlite3", max_rub=max_rub, key="k",
                           transport=httpx.MockTransport(server), sleep=lambda s: None, **kw)
    return ts.cached(model, tmp_path / "cache")


def good(**usage):
    return completion({"tool_calls": [tool_call(GOOD)]}, "tool_calls",
                      {"prompt_tokens": 1000, "completion_tokens": 100, "total_tokens": 1100, **usage})


# --- Цены и ворота ------------------------------------------------------------------

def test_prices_are_the_ones_the_gates_use():
    assert ea.PRICES_RUB["gpt-5.4-mini"] == (150, 900) and ea.PRICES_RUB[MODEL] == (34, 50)
    assert set(ea.PRICES_RUB) == {m for cloud, m in CLOUD_PRICES if cloud == "aitunnel"}
    # Прогон судьи 23.12: 64 137 и 3 175 токенов. По старой цене ввода (15) выходило 3,82 ₽.
    assert ea.cost_rub("gpt-5.4-mini", {"input_tokens": 64137, "output_tokens": 3175}) == 12.48


def test_eval_spends_through_the_gates_with_its_own_limit(tmp_path):
    server = Server(good(cost_rub=0.02), good(cost_rub=0.02))
    paid(server, tmp_path).answer(SCHEMA, "s", "первый")
    assert ts.EvalSpending(tmp_path / "s.sqlite3", 5).state()["spent_rub"] == 0.02
    with pytest.raises(ModelBoundaryError) as error:
        paid(server, tmp_path, max_rub=0.03).answer(SCHEMA, "s", "второй")
    assert error.value.code == "cloud_limit" and len(server.requests) == 1


def test_model_without_price_is_not_called():
    with pytest.raises(ValueError, match="CLOUD_PRICES"):
        ts.cloud_model("aitunnel", "неизвестная", key="k")
    assert ts.price_of("neuraldeep", "любая").input_rub == 0  # там предел по числу вызовов, а не рубли


def test_reserve_of_a_neighbour_is_waited_for(tmp_path):
    """Рядом с потолком чужой резерв временный: вызов ждёт расчёта, а не отказывает."""
    spending = ts.EvalSpending(tmp_path / "s.sqlite3", 1.0)
    spending.pause = 0.01
    first = spending.reserve("m", 0.9)
    threading.Timer(0.1, lambda: spending.settle(first, 0.1, "billed")).start()
    spending.settle(spending.reserve("m", 0.5), 0.5, "billed")
    started = time.monotonic()
    with pytest.raises(ModelBoundaryError):  # соседей нет: отказ сразу
        spending.reserve("m", 0.5)
    assert time.monotonic() - started < 5


def test_neighbour_settled_right_after_the_refusal(tmp_path, monkeypatch):
    """Сосед рассчитался между отказом и проверкой соседей: место уже есть, отказ был бы ложным."""
    spending = ts.EvalSpending(tmp_path / "s.sqlite3", 1.0)
    spending.pause = 0
    first, reserve = spending.reserve("m", 0.9), ts.Spending.reserve

    def refuse_then_settle(self, model, rub):
        try:
            return reserve(self, model, rub)
        except ts.CloudStopped:
            self.settle(first, 0.1, "billed")
            raise
    monkeypatch.setattr(ts.Spending, "reserve", refuse_then_settle)
    assert spending.reserve("m", 0.5)


def test_judge_reserves_little(tmp_path):
    """Предел ответа судьи уходит и в запрос, и в резерв ворот."""
    held, bodies = [], []

    def server(request):
        held.extend(rub for kind, rub in fe.ledger_rows(tmp_path) if kind == "reserved")
        bodies.append(request.content)
        reply = completion({"tool_calls": [tool_call({"reason": "да", "verdict": "yes"}, "Verdict")]}, "tool_calls")
        return httpx.Response(200, json=reply)
    model = ts.cloud_model("aitunnel", fe.JUDGE, ledger=tmp_path / "spending.sqlite3", max_rub=5, key="k",
                           transport=httpx.MockTransport(server), max_tokens=em.JUDGE_MAX_TOKENS)
    assert model.answer(em.Verdict, "s", "p").verdict == "yes"
    body, price = json.loads(bodies[0]), ts.price_of("aitunnel", fe.JUDGE)
    assert em.JUDGE_MAX_TOKENS in (body.get("max_tokens"), body.get("max_completion_tokens"))
    expected = (len(bodies[0]) * price.input_rub + em.JUDGE_MAX_TOKENS * price.output_rub) / 1e6 * ESTIMATE_MARGIN
    assert held == [pytest.approx(expected, abs=1e-5)]


@pytest.mark.parametrize("name", ["risks_types_dev", "meaning_types_dev"])
def test_call_reserve_is_what_the_gates_hold(name):
    part = next(p for p in fe.PARTS if p.name == name)
    size, output = fe.LARGEST_CALL[part.model]
    gates = GuardedTransport(httpx.MockTransport(lambda r: None), permit=CloudPermit(), spending=None,
                             price=ts.price_of("aitunnel", part.model), model=part.model, max_output_tokens=output)
    assert part.call_reserve() == pytest.approx(gates.worst_case_rub(b"x" * size))


def test_lost_calls_do_not_eat_the_limit(tmp_path):
    """Прерванный замер и тайм-ауты оставляют резервы: им ставится цена вызова, а не десятикратный запас."""
    spending = ts.EvalSpending(tmp_path / "s.sqlite3", 100)
    spending.recount(("reserved",))  # файла ещё нет
    assert not spending.path.exists()
    spending.reserve(MODEL, 1.4)
    spending.recount(("reserved",))
    assert spending.state()["spent_rub"] == 1.4  # сравнить не с чем: резерв остаётся
    spending.settle(spending.reserve(MODEL, 1.4), 0.04, "billed")
    spending.settle(spending.reserve(MODEL, 1.4), None, "unknown")
    spending.settle(spending.reserve(fe.JUDGE, 3.0), None, "unknown")  # у другой модели своих цен ещё нет
    spending.recount(("reserved", "unknown"))
    assert spending.state()["spent_rub"] == pytest.approx(0.04 + 2 * 0.06 + 3.0, abs=0.01)


# --- Кэш и продолжение ----------------------------------------------------------------

def test_resume_pays_only_for_what_is_missing(tmp_path):
    server = Server(good(), 401, good())
    model = paid(server, tmp_path)
    model.answer(SCHEMA, "s", "первый")
    with pytest.raises(ModelBoundaryError):  # сбой облака не запоминается
        model.answer(SCHEMA, "s", "второй")
    again = paid(server, tmp_path)  # новая программа с той же папкой
    again.answer(SCHEMA, "s", "первый")
    again.answer(SCHEMA, "s", "второй")
    assert len(server.requests) == 3


def test_bad_reply_is_paid_once_and_stays_bad(tmp_path):
    server = Server(completion({"tool_calls": [tool_call(GOOD)]}, "length"))
    for _ in range(2):
        with pytest.raises(ModelBoundaryError) as error:
            paid(server, tmp_path).answer(SCHEMA, "s", "p")
        assert error.value.code == "model_output_truncated"
    assert len(server.requests) == 1


def test_half_written_cache_file_is_ignored(tmp_path):
    paid(Server(good()), tmp_path).answer(SCHEMA, "s", "p")
    (path,) = (tmp_path / "cache").glob("*.json")
    path.write_text(path.read_text(encoding="utf-8")[:20], encoding="utf-8")
    server = Server(good())
    paid(server, tmp_path).answer(SCHEMA, "s", "p")
    assert len(server.requests) == 1 and json.loads(path.read_text(encoding="utf-8"))["reply"] == GOOD


# --- Сбой облака не ошибка модели --------------------------------------------------------

@pytest.mark.parametrize("reason,fault", [
    ("model_error:model_timeout", "model_timeout"), ("model_error:cloud_limit", "cloud_limit"),
    ("model_error:model_http_402", "model_http_402"), ("cloud_not_allowed", "cloud_not_allowed"),
    ("model_error:model_output_truncated", None), ("model_error:model_calls_limit", None),
    ("value_unsupported", None), (None, None)])
def test_fault_codes(reason, fault):
    assert ts.fault_of(reason) == fault


def test_answers_report_separates_cloud_faults(tmp_path):
    model = StubModel([ModelBoundaryError("model_timeout"), ModelBoundaryError("model_output_truncated")])
    rows = ea.evaluate(ITEMS[:2], REFERENCES, model, 1, load=load)
    assert [r["fault"] for r in rows] == ["model_timeout", None]
    report = ea.build_report(rows, MODEL, 1, 1.0)
    assert report["not_measured"] == {"notice": "model_timeout"} and len(report["rows"]) == 2
    assert report["summary"]["all"]["questions"] == 1  # знаменатель только из измеренных
    ea.write_md(report, tmp_path / "r.md")
    assert "Не измерено 1 из 2 вопросов" in (tmp_path / "r.md").read_text(encoding="utf-8")


def test_risks_and_fields_drop_cloud_faults_from_shares():
    risk = {"gold": "risk", "doubt": False, "official": False, "verdict": None, "repaired": False, "clause_ok": None}
    rows = [risk | {"shown": True, "verdict": "risk", "clause_ok": True, "reason": None, "fault": None},
            risk | {"shown": False, "reason": "model_error:model_timeout", "fault": "model_timeout"},
            risk | {"shown": False, "reason": "model_error:model_schema_invalid", "fault": None}]
    summary = er.summarize(rows)
    assert summary["recall"] == [1, 2] and summary["no_answer"] == [1, 2]
    field = {"type": "lease", "key": "price", "gold_status": "present", "mode": "llm", "status": "present", "reason": None,
             "status_ok": True, "found_ok": True, "clause_ok": True, "clause_precise": True, "value_ok": True, "candidate_ok": True}
    fields = ef.summarize_model([field, field | {"found_ok": False, "fault": "model_rate_limited"}])
    assert fields["overall"]["found"] == (1, 1)


def test_finish_tells_about_faults(capsys):
    ts.finish([None, None], 2, "темы")
    with pytest.raises(SystemExit) as stop:
        ts.finish(["cloud_limit", None], 2, "темы")
    assert stop.value.code == ts.FAULT_EXIT and "НЕ ИЗМЕРЕНО 1 из 2 (темы): cloud_limit" in capsys.readouterr().out


def test_judge_silence_is_not_a_bad_answer():
    row = {"id": "q1", "set": "labor", "split": "dev", "answerable": True, "question": "?",
           "runs": [{"mode": "llm", "refused": False, "passed": True, "answer": "а", "quotes": []}]}
    lost = {"rows": [row, row | {"id": "q2", "fault": "model_timeout"}]}
    judged = [{**case, "grounded": {"verdict": True}, "correct": {"verdict": None, "error": "cloud_limit"}}
              for case in em.cases_from_run({"rows": [row]})]
    summary = em.summarize(lost, judged)
    assert summary["answerable"] == {"not_judged": 1} and summary["not_judged"] == 1
    assert summary["passed_code_but_bad"] == 0


def test_judge_finds_references_of_the_new_types():
    dev = ts.load("questions_types", "dev")[0]
    assert em.load_references({dev["id"]})[dev["id"]]["reference_answer"]
    with pytest.raises(SystemExit):
        em.load_references({"нет такого"})


def test_judge_finds_references_of_the_closed_set(tmp_path, monkeypatch):
    for name, item in (("questions_types", {"id": "a", "split": "dev"}), ("holdout_questions", {"id": "b", "split": "test"})):
        (tmp_path / f"{name}.json").write_text(json.dumps([item]), encoding="utf-8")
    monkeypatch.setattr(ts, "EVAL", tmp_path)
    assert em.load_references({"b"})["b"]["split"] == "test"


# --- Скрипты запускаются целиком ------------------------------------------------------------

@pytest.mark.parametrize("script", ["eval_answers.py", "eval_risks.py", "eval_fields.py", "eval_meaning.py", "final_eval.py",
                                    "probe_models.py"])
def test_scripts_start(script):
    # Кодировка канала Windows, а не UTF-8 из окружения разработчика: на ней и падала печать «₽».
    done = subprocess.run([sys.executable, str(ROOT / "scripts" / script), "--help"], capture_output=True, timeout=120,
                          env=fe.os.environ | {"PYTHONUTF8": "0", "PYTHONIOENCODING": "cp1251"})
    assert done.returncode == 0, done.stderr.decode("utf-8", "replace")[-500:]


@pytest.mark.parametrize("script,args", [("eval_answers.py", ["--repeats", "3"]), ("eval_risks.py", ["--k", "3"])])
def test_repeats_and_cache_do_not_mix(script, args, tmp_path):
    """Повтор из кэша вернул бы тот же ответ, и стабильность вышла бы стопроцентной."""
    done = subprocess.run([sys.executable, str(ROOT / "scripts" / script), "--model", "stub", "--cache", str(tmp_path), *args],
                          capture_output=True, timeout=120)
    assert done.returncode == 2


def test_output_with_the_ruble_sign_survives_a_pipe():
    code = "import sys; sys.path.insert(0, 'scripts'); import types_sets; types_sets.utf8_output(); print('5 ₽')"
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, timeout=120,
                          env=fe.os.environ | {"PYTHONUTF8": "0", "PYTHONIOENCODING": "cp1251"})
    assert done.stdout.decode("utf-8").strip() == "5 ₽"


# --- Порядок частей и деньги ---------------------------------------------------------------

def options(tmp_path, **kw) -> Namespace:
    return Namespace(**{"provider": "aitunnel", "max_rub": 25.0, "max_hours": 8.0, "parts": "", "open_test": True, "tag": "t",
                        "run_dir": tmp_path, "timeout": 1800.0, "action": "run", "workers": 4, "server_model": "", "choice": {}} | kw)


def spend(folder: Path, rub: float, model: str = MODEL) -> None:
    ledger = ts.EvalSpending(folder / "spending.sqlite3", 1000)
    ledger.settle(ledger.reserve(model, rub), rub, "billed")


def test_test_split_needs_the_flag(tmp_path):
    closed = fe.select(options(tmp_path, open_test=False))
    assert not [p for p in closed if p.types and p.split == "test"]
    assert {p.name for p in fe.PARTS if not p.file} == {p.name for p in fe.select(options(tmp_path))}
    with pytest.raises(SystemExit):
        fe.select(options(tmp_path, parts="answers_typo"))


def test_test_part_waits_for_its_dev_part():
    names = [p.name for p in fe.PARTS]
    for part in fe.PARTS:
        assert not part.after or names.index(part.after) < names.index(part.name)
        if part.types and part.split == "test" and part.kind != "meaning" and not part.file:
            assert part.after == part.name.replace("test", "dev")


def test_closed_set_opens_only_by_name_and_flag(tmp_path):
    named = fe.select(options(tmp_path, parts=fe.HOLDOUT))
    assert [p.kind for p in named] == ["answers", "sides", "fields", "meaning"] and all(p.file for p in named)
    assert fe.select(options(tmp_path, parts=fe.HOLDOUT, open_test=False)) == []
    assert all(sum(p.rub()) > 0 for p in named)


def test_closed_set_has_its_own_files_and_reports(tmp_path):
    chosen = options(tmp_path, tag="t")
    parts = {p.name: p for p in fe.PARTS}
    others = {fe.report_path(p, chosen) for p in fe.PARTS if not p.file}
    assert not others & {fe.report_path(p, chosen) for p in fe.PARTS if p.file}
    answers, sides = (fe.command(parts[n], chosen) for n in ("holdout_answers", "holdout_sides"))
    assert "--set" not in answers and answers[answers.index("--file") + 1].endswith("holdout_questions.json")
    assert answers[answers.index("--split") + 1] == "test" and "--open-test" in sides
    judged = fe.command(parts["holdout_meaning"], chosen)
    assert judged[judged.index("--run") + 1] == str(fe.report_path(parts["holdout_answers"], chosen))


@pytest.mark.parametrize("args", [["--parts", "holdout"], ["--parts", "holdout", "--open-test", "--tag", "final"]])
def test_closed_set_stops_before_the_paid_probe(args, tmp_path, monkeypatch):
    monkeypatch.setattr(fe, "probe", lambda *a: pytest.fail("проба платная"))
    monkeypatch.setattr(fe, "read_balance", lambda: pytest.fail("до облака дойти не должно"))
    monkeypatch.setattr(sys, "argv", ["final_eval.py", "run", "--run-dir", str(tmp_path), *args])
    with pytest.raises(SystemExit):
        fe.main()


def test_part_starts_only_if_everything_more_important_fits(tmp_path):
    state = fe.State(tmp_path, "v")
    parts = [p for p in fe.PARTS if p.name in ("answers_types_dev", "risks_old", "meaning_types_dev")]
    state.part("answers_types_dev")["status"] = "done"
    need = {p.name: p.rub()[1] for p in parts}
    # Сверх верхних оценок нужен резерв одного вызова, иначе ворота откажут последним.
    enough = need["risks_old"] + need["meaning_types_dev"] + parts[-1].call_reserve() + 0.1
    tight = fe.Budget(options(tmp_path, max_rub=enough - 0.2), state)
    assert fe.choose("judge", parts, state, tight) is None
    assert fe.choose("judge", parts, state, fe.Budget(options(tmp_path, max_rub=enough), state)).name == "meaning_types_dev"
    # На обе не хватает: судья ждёт, пока риски (они важнее) не закончат и не покажут настоящий расход.
    budget = fe.Budget(options(tmp_path, max_rub=enough - 1), state)
    assert fe.choose("judge", parts, state, budget) is None
    assert fe.choose("e5", parts, state, budget).name == "risks_old"
    state.part("risks_old")["status"] = "done"
    spend(tmp_path, 1.5)
    assert fe.choose("judge", parts, state, budget).name == "meaning_types_dev"


def test_unaffordable_part_does_not_hold_the_cheaper_ones(tmp_path):
    state = fe.State(tmp_path, "v")
    parts = [p for p in fe.PARTS if p.name in ("meaning_old_dev", "fields_old")]
    state.part("answers_old_dev")["status"] = "done"
    budget = fe.Budget(options(tmp_path, max_rub=parts[-1].rub()[1] + parts[-1].call_reserve() + 0.1), state)  # на условия хватает, на судью нет
    assert fe.choose("judge", parts, state, budget) is None
    assert fe.choose("e5", parts, state, budget).name == "fields_old"


def test_state_survives_a_restart_but_not_new_code(tmp_path):
    state = fe.State(tmp_path, "v1")
    state.part("risks_old").update(status="done", spent=1.0)
    state.save()
    assert fe.State(tmp_path, "v1").part("risks_old")["status"] == "done"
    assert fe.State(tmp_path, "v2").part("risks_old")["status"] == "pending"


def fake_run(tmp_path, monkeypatch, script: str, **kw):
    """run_parts с подменой команд: вместо скриптов оценки короткая программа."""
    monkeypatch.setattr(fe, "command", lambda part, options: [sys.executable, "-c", script, part.name, str(tmp_path)])
    monkeypatch.setattr(fe, "RETRY_PAUSE", 0.0)
    state, opts = fe.State(tmp_path, "v"), options(tmp_path, **kw)
    parts = [p for p in fe.PARTS if p.name in ("answers_types_dev", "answers_types_test", "meaning_types_dev")]
    fe.run_parts(parts, opts, state, fe.Budget(opts, state))
    return {p.name: state.part(p.name)["status"] for p in parts}


FLAKY = """
import sys, pathlib
seen = pathlib.Path(sys.argv[2]) / ("seen_" + sys.argv[1])
first = not seen.exists(); seen.write_text("x")
if first: print("НЕ ИЗМЕРЕНО 1 из 5 (вопросы): model_timeout"); sys.exit(3)
"""


def test_cloud_fault_is_retried(tmp_path, monkeypatch):
    assert set(fake_run(tmp_path, monkeypatch, FLAKY).values()) == {"done"}


@pytest.mark.parametrize("code,status", [("model_connection_error", "incomplete"), ("cloud_limit", "limit")])
def test_lasting_fault_and_spent_limit_stop_new_parts(tmp_path, monkeypatch, code, status):
    script = f"import sys; print('НЕ ИЗМЕРЕНО 5 из 5: {code}'); sys.exit(3)"
    assert fake_run(tmp_path, monkeypatch, script) == {"answers_types_dev": status, "answers_types_test": "pending",
                                                       "meaning_types_dev": "pending"}


def test_broken_script_does_not_open_the_test_part(tmp_path, monkeypatch):
    assert fake_run(tmp_path, monkeypatch, "import sys; sys.exit(1)") == {
        "answers_types_dev": "error", "answers_types_test": "pending", "meaning_types_dev": "pending"}


def test_part_leaves_with_the_run(tmp_path):
    """Закрыли замер: часть не должна дальше тратить деньги."""
    code = "import sys, time; sys.path.insert(0, 'scripts'); import types_sets; types_sets.start_script(); print('иду', flush=True); time.sleep(60)"
    alive = socket.create_server(("127.0.0.1", 0))
    child = subprocess.Popen([sys.executable, "-c", code], cwd=ROOT, stdout=subprocess.PIPE,
                             env=fe.os.environ | {ts.CHILD_VARIABLE: str(alive.getsockname()[1])})
    child.stdout.readline()
    assert child.poll() is None
    alive.close()
    assert child.wait(timeout=20) == 1
    child.stdout.close()


def test_balance_is_read_without_showing_the_key(tmp_path, monkeypatch, capsys):
    replies, seen = [httpx.Response(200, json={"balance": 500.0, "budget": 1}), httpx.Response(200, json={"balance": 480.5}),
                     httpx.Response(401, text="ключ sk-secret"), httpx.Response(200, text="не json")], []

    def handle(self, request):
        seen.append((request.method, str(request.url), request.headers["Authorization"]))
        return replies.pop(0)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", handle)
    monkeypatch.setenv("AITUNNEL_KEY", "sk-secret")
    state = fe.State(tmp_path, "v1")
    fe.balance_before(state, tmp_path)
    fe.balance_before(state, tmp_path)  # продолжение: точка отсчёта прежняя, второго запроса нет
    spend(tmp_path, 19.0)
    text = fe.balance_after(fe.State(tmp_path, "v2"), tmp_path)  # и новый код её не сбрасывает
    assert "списано 19.50 ₽" in text and "в учёте замера 19.00 ₽" in text
    assert fe.read_balance() is None and fe.read_balance() is None
    assert set(seen) == {("GET", "https://api.aitunnel.ru/v1/aitunnel/balance", "Bearer sk-secret")} and len(seen) == 4
    assert "sk-secret" not in capsys.readouterr().out


def probe_files(tmp_path, kind: str, rub: float) -> fe.State:
    (tmp_path / "cache").mkdir()
    with (tmp_path / "cache" / "calls.jsonl").open("w", encoding="utf-8") as log:
        for model in (fe.MODEL, fe.JUDGE):
            price = ts.price_of("aitunnel", model)
            log.write(json.dumps({"model": model, "input_tokens": 1000, "output_tokens": 0}) + "\n")
            ledger = ts.EvalSpending(tmp_path / "spending.sqlite3", 100)
            ledger.settle(ledger.reserve(model, 1), price.input_rub / 1000 * rub, kind)
    return fe.State(tmp_path, "v")


@pytest.mark.parametrize("kind,rub,good,margin", [("billed", 0.5, True, None), ("billed", 1.5, False, None),
                                                  ("estimated", 1.5, True, 1.5)])
def test_probe_compares_the_bill_with_the_price_table(tmp_path, kind, rub, good, margin):
    state = probe_files(tmp_path, kind, rub)
    assert fe.probe_prices(tmp_path, state) is good and state.data.get("margin") == margin


# --- Ollama: сколько ждать -----------------------------------------------------------------

class SlowOllama(http.server.BaseHTTPRequestHandler):
    """Поток Ollama: первое слово через first секунд, затем слова через step."""

    first, step = 0.0, 0.0

    def log_message(self, *_):
        pass

    def do_POST(self):  # noqa: N802
        self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()
        text = json.dumps(GOOD, ensure_ascii=False)
        pieces = [text[i:i + 20] for i in range(0, len(text), 20)]
        try:
            time.sleep(self.first)
            for piece in pieces:
                self._send({"message": {"role": "assistant", "content": piece}, "done": False})
                time.sleep(self.step)
            self._send({"message": {"role": "assistant", "content": ""}, "done": True, "done_reason": "stop",
                        "load_duration": 2 * 10 ** 9, "prompt_eval_count": 1000, "prompt_eval_duration": 50 * 10 ** 9,
                        "eval_count": 40, "eval_duration": 10 * 10 ** 9})
        except OSError:  # клиент устал ждать
            pass

    def _send(self, value: dict) -> None:
        self.wfile.write((json.dumps({"model": "m", "created_at": "2026-12-23T00:00:00Z", **value}) + "\n").encode())
        self.wfile.flush()


@pytest.fixture
def ollama(monkeypatch):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), SlowOllama)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("PUNKT_V2_OLLAMA_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setattr(models, "_ollama_guard", lambda url, model: lambda: {"available": True, "error": None})
    yield SlowOllama
    server.shutdown()
    server.server_close()


def test_ollama_limit_is_the_wait_for_the_first_word(ollama, monkeypatch, tmp_path):
    """Предел действует на каждый кусок потока: долгий ответ проходит, долгое чтение промпта нет."""
    monkeypatch.setattr(ollama, "first", 0.0)
    monkeypatch.setattr(ollama, "step", 0.4)
    started = time.monotonic()
    model = ts.connect("ollama", "m", timeout=1.0, cache=tmp_path / "cache")
    assert model.answer(SCHEMA, "s", "p").model_dump() == GOOD and time.monotonic() - started > 1.2
    speed = fe.ollama_speed(tmp_path)
    assert (speed["read"], speed["write"], speed["first_word"]) == (20.0, 4.0, 52.0)
    monkeypatch.setattr(ollama, "first", 2.0)
    with pytest.raises(ModelBoundaryError) as error:
        ts.connect("ollama", "m", timeout=1.0).answer(SCHEMA, "s", "другой")
    assert error.value.code == "model_timeout"


def test_ollama_timeout_setting_reaches_only_the_local_model():
    assert Settings.from_env({}).ollama_timeout == 120.0
    settings = Settings.from_env({"PUNKT_V2_OLLAMA_TIMEOUT": "600"})
    assert models.ModelFactory().local(settings).chat.client_kwargs["timeout"] == 600.0
    assert models.make_ollama_model("http://127.0.0.1:11434", "m").chat.client_kwargs["timeout"] == 120.0
    cloud = models.make_cloud_model("aitunnel", MODEL, key="k")
    assert 600.0 not in cloud.chat.request_timeout and models.CLOUD_TIMEOUT_SECONDS in cloud.chat.request_timeout
    for bad in ("0", "-5", "nan", "inf", "долго"):
        with pytest.raises(ValueError, match="PUNKT_V2_OLLAMA_TIMEOUT"):
            Settings.from_env({"PUNKT_V2_OLLAMA_TIMEOUT": bad})
