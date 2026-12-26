"""Проверка модели на компьютере сокомандника: всё нужное собирается в один файл, его и присылают.

    python scripts/team_check.py                      # локальная модель: скорость и ответ на один вопрос
    python scripts/team_check.py --long               # ещё настроечные вопросы и риски, на ночь
    python scripts/team_check.py --provider server --long --workers 4   # своя модель, адрес в PUNKT_EVAL_* (eval_server.py)

Сам ничего не меряет: запускает final_eval.py и складывает его итоги в Результат_проверки_ollama.json или
Результат_проверки_server_<модель>.json.
Прервали: та же команда продолжит, готовые ответы лежат в .runtime. В файл не попадают имя пользователя, имя
компьютера, пути, адрес сервера и ключи: clean() вычищает их из каждой строки. Договоры в наборах открытые.
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import eval_server  # noqa: E402
import types_sets  # noqa: E402

from punkt_v2.models import CLOUDS, read_dotenv_value  # noqa: E402
from punkt_v2.settings import DEFAULT_LOCAL_MODEL, Settings  # noqa: E402

TAG = "team"
NIGHT = "answers_types_dev,answers_old_dev,risks_types_dev"  # настроечные вопросы и риски; серверу идут все настроечные части


# --- Что нельзя присылать ------------------------------------------------------------

def private_words() -> dict[str, str]:
    """{что спрятать: чем заменить}. Длинное раньше: путь к проекту содержит имя пользователя."""
    keys = {c.key_variable for c in CLOUDS.values()} | {eval_server.KEY}
    found = {str(ROOT): "<папка>", str(Path.home()): "<дом>", getpass.getuser(): "<имя>", Path.home().name: "<имя>",
             socket.gethostname(): "<компьютер>", socket.gethostname().partition(".")[0]: "<компьютер>"}
    found |= {value: "<ключ>" for name in keys if (value := read_dotenv_value(name))}
    if address := read_dotenv_value(eval_server.BASE_URL):
        found |= {address: "<адрес>", urlsplit(address).netloc: "<адрес>", urlsplit(address).hostname or "": "<адрес>"}
    return {k: found[k] for k in sorted(found, key=len, reverse=True) if len(k) > 1}


def clean(value, words: dict[str, str]):
    """То же значение без личного: в строках на любой глубине."""
    if isinstance(value, dict):
        return {k: clean(v, words) for k, v in value.items()}
    if isinstance(value, list):
        return [clean(v, words) for v in value]
    if not isinstance(value, str):
        return value
    for word, instead in words.items():
        for form in {word, word.replace("\\", "\\\\"), word.replace("\\", "/")}:
            # «_» тоже граница: у llama-server без --alias имя модели это путь, и в имени отчёта он выглядит как _Users_имя_.
            value = re.sub(rf"(?<![^\W_]){re.escape(form)}(?![^\W_])", lambda _: instead, value, flags=re.I)
    return re.sub(r"(?i)([a-z]:[\\/]+users|/users|/home)[\\/]+[^\\/\s\"']+", r"<дом>", value)


# --- Компьютер и модель --------------------------------------------------------------

def output_of(*command: str) -> str:
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=20).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def computer() -> dict:
    info = {"system": platform.platform(), "python": platform.python_version(), "chip": platform.processor(), "memory_gb": None}
    if sys.platform == "darwin":
        info |= {"system": f"macOS {platform.mac_ver()[0]}", "chip": output_of("sysctl", "-n", "machdep.cpu.brand_string"),
                 "model": output_of("sysctl", "-n", "hw.model")}
        memory = output_of("sysctl", "-n", "hw.memsize")
        info["memory_gb"] = round(int(memory) / 1024 ** 3) if memory.isdigit() else None
    info["programs"] = {name: bool(shutil.which(name)) for name in ("tesseract", "node", "soffice", "brew")}
    return info


def ollama_info() -> dict | None:
    """Версия Ollama, скачанная модель и сколько её легло в память видеокарты. None: Ollama не отвечает."""
    address, opener = Settings.from_env().ollama_url, urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def read(path: str) -> dict:
        with opener.open(address.rstrip("/") + path, timeout=10) as response:
            return json.load(response)
    try:
        version, models, loaded = read("/api/version"), read("/api/tags")["models"], read("/api/ps")["models"]
    except (OSError, ValueError, KeyError):
        return None
    mine = next((m for m in models if m.get("name") == DEFAULT_LOCAL_MODEL), None)
    running = next((m for m in loaded if m.get("name") == DEFAULT_LOCAL_MODEL), {})
    return {"version": version.get("version"), "model": mine and {"name": mine["name"], "digest": mine.get("digest"), **mine.get("details", {})},
            "loaded_bytes": running.get("size"), "on_gpu_bytes": running.get("size_vram"), "context": running.get("context_length")}


# --- Прогон --------------------------------------------------------------------------

def run_eval(options, action: str, *args: str) -> tuple[int, list[str]]:
    """final_eval.py с выводом на экран; (код, строки). На Mac под caffeinate: заснувший компьютер сорвал бы прогон."""
    command = [sys.executable, str(ROOT / "scripts" / "final_eval.py"), action, "--provider", options.provider, "--tag", TAG,
               "--run-dir", str(folder_of(options)), "--workers", str(options.workers), *args]
    if sys.platform == "darwin" and shutil.which("caffeinate"):
        command = ["caffeinate", "-i", *command]
    lines, env = [], os.environ | {"PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}
    with subprocess.Popen(command, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                          errors="replace") as process:
        for line in process.stdout:
            print(line, end="", flush=True)
            lines.append(line.rstrip())
    return process.returncode, lines


def label_of(options) -> str:
    """Имя папки замера и файла результата: у каждой модели сервера свои, иначе вторая сочла бы части готовыми."""
    if options.provider != types_sets.SERVER:
        return options.provider
    return eval_server.file_name(f"{options.provider}_{clean(eval_server.EvalServer.from_env().model, private_words())}")


def folder_of(options) -> Path:
    return ROOT / ".runtime" / "team" / label_of(options)


def read_json(path: Path) -> dict | None:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def first_answer(folder: Path) -> dict | None:
    """Ответ на вопрос пробы: что показал бы «Пункт»."""
    if not (report := read_json(folder / "probe.json")):
        return None
    row = report["rows"][0]
    run = row["runs"][0]
    return {"question": row["question"], **{k: run[k] for k in ("mode", "answer", "cited_clauses", "passed", "final_model_error", "seconds",
                                                                "input_tokens", "output_tokens")}}


def summary_file(lines: list[str]) -> Path | None:
    found = [m[1] for x in lines if (m := re.match(r"Сводка: reports/(\S+)\.md$", x))]
    return ROOT / "reports" / f"{found[-1]}.json" if found else None


def collect(options, code: int, lines: list[str]) -> dict:
    from final_eval import code_version, ollama_speed
    folder, summary = folder_of(options), None
    if path := summary_file(lines):
        summary = read_json(path)
    reports = {p["part"]: read_json((ROOT / "reports" / p["report"]).with_suffix(".json")) for p in (summary or {}).get("parts", []) if p["report"]}
    state = read_json(folder / "state.json") or {}
    return {"about": "Проверка «Пункта» у сокомандника (scripts/team_check.py)", "when": time.strftime("%Y-%m-%d %H:%M"), "code": code_version(),
            "provider": options.provider, "finished": code == 0, "computer": computer(),
            "ollama": ollama_info() if options.provider == "ollama" else None, "server": state.get("server"),
            "speed": ollama_speed(folder) if options.provider == "ollama" else (state.get("server") or {}).get("speed"),
            "first_answer": first_answer(folder), "summary": summary, "reports": reports, "output": lines[-400:]}


def main() -> None:
    types_sets.utf8_output()
    parser = argparse.ArgumentParser(description="Проверка модели у сокомандника, итог одним файлом.")
    parser.add_argument("--provider", choices=("ollama", types_sets.SERVER), default="ollama")
    parser.add_argument("--long", action="store_true", help="после пробы настроечные наборы: на ноутбуке это часы")
    parser.add_argument("--ask-long", action="store_true", help="спросить о длинной проверке, когда закончится короткая")
    parser.add_argument("--max-hours", type=float, default=10.0, help="предел длинной проверки, часов")
    parser.add_argument("--workers", type=int, default=4, help="для своего сервера: запросов одновременно, не больше")
    options = parser.parse_args()
    if options.provider == types_sets.SERVER:
        try:
            eval_server.EvalServer.from_env()
        except eval_server.ServerProblem as exc:
            sys.exit(str(exc))
    if options.provider == "ollama" and not (ollama_info() or {}).get("model"):
        sys.exit(f"Модель {DEFAULT_LOCAL_MODEL} не найдена: Ollama не запущена или модель не скачана.\n"
                 "Откройте Ollama или нажмите кнопку «0 Установить Пункт (один раз)» и согласитесь на локальную модель.")
    code, lines = run_eval(options, "probe")
    out = save(options, code, lines)
    if code:
        print(f"\nПроба не удалась, причина выше. Всё равно пришлите файл: {out.name}")
        sys.exit(code)
    if options.ask_long and not options.long:
        options.long = ask("Запустить длинную проверку на ночь? Подключите зарядку и не закрывайте крышку")
    if options.long:
        parts = ("--parts", NIGHT) if options.provider == "ollama" else ()
        code, more = run_eval(options, "run", "--max-hours", str(options.max_hours), *parts)
        out = save(options, code, lines + more)
    print(f"\nГотово. Пришлите один файл из папки «Пункта»: {out.name}")
    sys.exit(code)


def ask(question: str) -> bool:
    try:
        return input(f"\n{question} [д/Н]: ").strip().lower().startswith(("д", "y"))
    except EOFError:
        return False


def save(options, code: int, lines: list[str]) -> Path:
    out = ROOT / f"Результат_проверки_{label_of(options)}.json"
    result = clean(collect(options, code, lines), private_words())
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return out


if __name__ == "__main__":
    main()
