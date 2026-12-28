"""Кнопка 0: установка локальной модели (запуск/служебное/local_model.py).

Настоящую Ollama, winget, переменные среды и диск тесты не трогают: сервер поддельный, команды подменены.
"""
from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import threading
from collections import namedtuple
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
BUTTONS = ROOT / "запуск"


@pytest.fixture
def setup(monkeypatch, tmp_path):
    """Модуль, у которого всё внешнее подменено: ничего не запускается и не меняется."""
    spec = importlib.util.spec_from_file_location("local_model_under_test", BUTTONS / "служебное" / "local_model.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    def forbidden(*args, **kwargs):
        raise AssertionError(f"тест не должен запускать {args}")
    monkeypatch.setattr(module.subprocess, "run", forbidden)
    monkeypatch.setattr(module.subprocess, "Popen", forbidden)
    monkeypatch.setattr(module, "URL", "")  # Ollama не отвечает (отказ порта Windows сообщает только через 2 с)
    monkeypatch.setattr(module, "saved_variable", lambda name: None)
    monkeypatch.setattr(module, "find_ollama", lambda: None)
    monkeypatch.setattr(module, "free_memory_gb", lambda: 4.0)
    monkeypatch.setattr(module.shutil, "which", lambda *a, **kw: None)
    monkeypatch.setattr(module.time, "sleep", lambda s: None)
    monkeypatch.setattr(module.Path, "home", lambda: tmp_path)
    monkeypatch.delenv("OLLAMA_MODELS", raising=False)
    disk(monkeypatch, module, 100)
    return module


def disk(monkeypatch, module, free):
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(module.shutil, "disk_usage", lambda path: usage(0, 0, int(free * module.GB)))


def answers(monkeypatch, *lines):
    """Ответы человека по порядку; кончились: окно без терминала (EOFError)."""
    queue, asked = list(lines), []

    def reply(question=""):
        asked.append(question)
        if not queue:
            raise EOFError
        return queue.pop(0)
    monkeypatch.setattr("builtins.input", reply)
    return asked


class FakeOllama:
    """Поддельный сервер Ollama: /api/tags и /api/pull; pull может оборваться."""

    def __init__(self, module, monkeypatch, present=(), pulls=()):
        self.present, self.pulls, self.asked = list(present), list(pulls), []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self._send([{"models": [{"name": name} for name in fake.present]}])

            def do_POST(self):
                fake.asked.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                lines, installed = fake.pulls.pop(0)
                if installed:
                    fake.present.append(module.MODEL)
                self._send(lines)

            def _send(self, lines):
                self.send_response(200)
                self.end_headers()
                self.wfile.write("".join(json.dumps(line) + "\n" for line in lines).encode())

            def log_message(self, *args):
                pass
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()
        monkeypatch.setattr(module, "URL", f"http://127.0.0.1:{self.server.server_port}")

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def ollama(setup, monkeypatch):
    opened = []

    def run(**kwargs):
        opened.append(FakeOllama(setup, monkeypatch, **kwargs))
        return opened[-1]
    yield run
    for server in opened:
        server.close()


PART = 6_500_000_000
HALF = ([{"status": "pulling manifest"}, {"status": "pulling", "total": PART, "completed": PART // 2}], False)
FULL = ([{"status": "pulling", "total": PART, "completed": PART}, {"status": "verifying sha256 digest"},
         {"status": "success"}], True)


def test_present_model_is_not_downloaded_again(setup, ollama, monkeypatch, capsys):
    server, asked = ollama(present=[setup.MODEL]), answers(monkeypatch)
    assert setup.offer() is True
    assert asked == [] and server.asked == [] and "уже скачана" in capsys.readouterr().out


@pytest.mark.parametrize("reply", [["н"], [""], []])  # отказ, просто Enter, нет терминала
def test_refusal_changes_nothing_and_is_offered_again(setup, ollama, monkeypatch, capsys, reply):
    server = ollama()
    answers(monkeypatch, *reply)
    assert setup.offer() is False
    text = capsys.readouterr().out
    assert server.asked == [] and "6.6 ГБ" in text and "8 ГБ" in text and "свободно 4 ГБ" in text
    assert "снова предложит" in text and "работает и без модели" in text
    asked = answers(monkeypatch, "н")
    assert setup.offer() is False and len(asked) == 1  # повторный запуск спрашивает опять


def test_download_shows_progress_and_checks_result(setup, ollama, monkeypatch, capsys):
    server = ollama(pulls=[FULL])
    answers(monkeypatch, "д", "")
    assert setup.offer() is True
    text = capsys.readouterr().out
    assert server.asked == [{"model": "qwen3.5:9b"}] and "(100%)" in text and "готова" in text


def test_broken_download_is_explained_and_continues(setup, ollama, monkeypatch, capsys):
    server = ollama(pulls=[HALF, FULL])
    answers(monkeypatch, "д", "")
    assert setup.offer() is False
    assert "продолжится с того же места" in capsys.readouterr().out
    answers(monkeypatch, "д", "")
    assert setup.offer() is True and len(server.asked) == 2


def test_error_from_ollama_is_shown(setup, ollama, monkeypatch, capsys):
    ollama(pulls=[([{"error": "no space left on device"}], False)])
    answers(monkeypatch, "д", "")
    assert setup.offer() is False and "no space left on device" in capsys.readouterr().out


def test_success_without_the_model_is_not_believed(setup, ollama, monkeypatch):
    ollama(pulls=[([{"status": "success"}], False)])
    answers(monkeypatch, "д", "")
    assert setup.offer() is False


def test_given_models_folder_is_respected(setup, ollama, monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("OLLAMA_MODELS", str(tmp_path / "мои модели"))
    ollama(pulls=[FULL])
    asked = answers(monkeypatch, "д")
    assert setup.offer() is True
    assert len(asked) == 1 and "мои модели" in capsys.readouterr().out  # о папке не спрашиваем


def test_little_space(setup, ollama, monkeypatch, tmp_path, capsys):
    server = ollama(pulls=[FULL])
    disk(monkeypatch, setup, 3)
    answers(monkeypatch, "д", "")  # папка по умолчанию мала, другую не назвали
    assert setup.offer() is False and server.asked == [] and "нужно около 7.5 ГБ" in capsys.readouterr().out
    # Скачанная раньше часть места не требует: файл -partial полного размера, верим отметкам частей.
    blobs = tmp_path / ".ollama" / "models" / "blobs"
    blobs.mkdir(parents=True)
    (blobs / "sha256-ab-partial-0").write_text(json.dumps({"Completed": 5 * setup.GB}))
    (blobs / "sha256-ab-partial-1").write_text("")
    answers(monkeypatch, "д", "")
    assert setup.offer() is True


def test_other_folder_is_saved_after_ollama_is_closed(setup, monkeypatch, tmp_path):
    """Работающая Ollama новую папку не увидит: ждём, пока человек её закроет, и запускаем с новой."""
    running, saved = [True], []
    monkeypatch.setattr(setup, "models", lambda: [] if running[0] else None)
    monkeypatch.setattr(setup.subprocess, "run",
                        lambda command, **kw: saved.append(command) or subprocess.CompletedProcess(command, 0))
    target = tmp_path / "другой диск"
    replies = [str(target), ""]

    def reply(question=""):
        if "Закройте Ollama" in question:
            assert saved == []
            running[0] = False
        return replies.pop(0)
    monkeypatch.setattr("builtins.input", reply)
    monkeypatch.setitem(setup.os.environ, "OLLAMA_MODELS", "")
    assert setup.choose_folder() == target and target.is_dir()
    assert saved[0][-2:] == ["OLLAMA_MODELS", str(target)] and setup.os.environ["OLLAMA_MODELS"] == str(target)


def test_other_folder_warns_about_models_already_there(setup, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(setup, "models", lambda: ["llama3:8b"])
    answers(monkeypatch, str(tmp_path / "new"), "н")
    assert setup.choose_folder() is None and "llama3:8b" in capsys.readouterr().out


def test_relative_folder_is_refused(setup, monkeypatch, capsys):
    answers(monkeypatch, "models")
    assert setup.choose_folder() is None and "полный путь" in capsys.readouterr().out


@pytest.mark.parametrize("tool,code", [(False, 0), (True, 1)])  # нет winget или brew; установка сорвалась
def test_no_ollama_gives_instructions(setup, monkeypatch, capsys, tool, code):
    monkeypatch.setattr(setup.shutil, "which", lambda *a, **kw: "winget" if tool else None)
    monkeypatch.setattr(setup.subprocess, "run", lambda command, **kw: subprocess.CompletedProcess(command, code))
    answers(monkeypatch, "д", "", "д")
    assert setup.offer() is False
    text = capsys.readouterr().out
    assert "https://ollama.com/download" in text and "работает и без модели" in text


def test_ollama_is_installed_only_with_consent(setup, ollama, monkeypatch):
    """Согласие на модель ещё не согласие на установку программы: спрашиваем отдельно."""
    commands, server = [], []
    monkeypatch.setattr(setup.shutil, "which", lambda *a, **kw: "tool")

    def install(command, **kw):
        commands.append(command)
        server.append(ollama(pulls=[FULL]))
        monkeypatch.setattr(setup, "find_ollama", lambda: "ollama")
        return subprocess.CompletedProcess(command, 0)
    monkeypatch.setattr(setup.subprocess, "run", install)
    answers(monkeypatch, "д", "", "н")
    assert setup.offer() is False and commands == []
    answers(monkeypatch, "д", "", "д")
    assert setup.offer() is True and len(commands) == 1 and "install" in commands[0]


def test_stopped_ollama_is_started(setup, ollama, monkeypatch):
    started = []
    monkeypatch.setattr(setup, "find_ollama", lambda: str(ROOT / "ollama"))

    def popen(command, **kw):
        started.append(command)
        ollama(present=[setup.MODEL])
    monkeypatch.setattr(setup.subprocess, "Popen", popen)
    assert setup.offer() is True and started == [[str(ROOT / "ollama"), "serve"]]


def test_model_name_matches_the_server():
    from punkt_v2.settings import DEFAULT_LOCAL_MODEL
    source = (BUTTONS / "служебное" / "local_model.py").read_text(encoding="utf-8")
    assert f'MODEL = "{DEFAULT_LOCAL_MODEL}"' in source


def test_button_names_in_texts_are_real():
    """Кнопку переименовали: старое имя не должно остаться в подсказках."""
    names = {p.stem for p in BUTTONS.glob("*.cmd")}
    texts = [BUTTONS / "служебное" / "helper.py", ROOT / "README.md", ROOT / "docs" / "SETUP.md", BUTTONS / "Что попробовать.md", *BUTTONS.glob("*.cmd")]
    for path in texts:
        text = path.read_text(encoding="utf-8").replace("^", "")
        for name in re.findall(r"[«`]([0-4] [А-Я][^»`]*\))[»`]", text):
            assert name in names, (path.name, name)


def test_button_files_keep_their_format():
    """.cmd: CRLF и chcp 65001 (кириллица); .command: LF и bash. Иначе кнопка не запустится."""
    windows, mac = sorted(BUTTONS.glob("*.cmd")), sorted(BUTTONS.glob("*.command"))
    buttons = 5 if (ROOT / "notebooks").is_dir() else 4  # кнопка 4 открывает ноутбук, он есть только в репозитории команды
    assert [p.stem for p in windows] == [p.stem for p in mac] and len(windows) == buttons
    for path in windows:
        data = path.read_bytes()
        assert data.count(b"\n") == data.count(b"\r\n") and data.startswith(b"@echo off\r\nchcp 65001 >nul")
        data.decode("utf-8")
    for path in mac:
        data = path.read_bytes()
        assert b"\r" not in data and data.startswith(b"#!/bin/bash\n")
