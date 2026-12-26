"""Локальная модель для «Пункта»: спросить, поставить Ollama, выбрать папку, скачать qwen3.5:9b.

Вызывается кнопкой 0 (helper.py install) после обычной установки. Только стандартная библиотека:
работает системным Python. Отказ и любой сбой не мешают «Пункту»: он работает и без модели.
Уже запущенную Ollama отсюда не останавливаем и скачанные модели не трогаем.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

MODEL = "qwen3.5:9b"  # то же имя, что в settings.py: DEFAULT_LOCAL_MODEL
URL = "http://127.0.0.1:11434"
GB = 1024 ** 3
DOWNLOAD_GB = 6.6
DISK_GB = 7.5  # модель и запас на служебные файлы
MEMORY_GB = 8
SITE = "https://ollama.com/download"
AGAIN = "Нажмите кнопку 0 ещё раз, когда будет удобно: она снова предложит модель."
WITHOUT = "Пункт работает и без модели."

_open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open  # без прокси: адрес этого компьютера


def yes(question: str) -> bool:
    """Согласие только явное: Enter и запуск без терминала значат «нет» (скачивание большое)."""
    try:
        return input(f"{question} [д/Н]: ").strip().lower().startswith(("д", "y"))
    except EOFError:
        return False


def models() -> list[str] | None:
    """Имена скачанных моделей. None: Ollama не отвечает."""
    try:
        with _open(URL + "/api/tags", timeout=5) as response:
            return [str(item.get("name")) for item in json.load(response).get("models", [])]
    except (OSError, ValueError, AttributeError):
        return None


def saved_variable(name: str) -> str | None:
    """Переменная из настроек Windows или macOS: в это окно новые значения могли ещё не попасть."""
    if os.name == "nt":
        import winreg
        for root, key in ((winreg.HKEY_CURRENT_USER, "Environment"),
                          (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")):
            try:
                with winreg.OpenKey(root, key) as handle:
                    value = os.path.expandvars(winreg.QueryValueEx(handle, name)[0])
            except OSError:
                continue
            if value:
                return value
    elif sys.platform == "darwin":
        run = subprocess.run(["launchctl", "getenv", name], capture_output=True, text=True)
        return run.stdout.strip() or None
    return None


def find_ollama() -> str | None:
    """Программа Ollama: в PATH (и в PATH из настроек: туда её пишет установщик) или в обычной папке."""
    places = [Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Ollama/ollama.exe"] if os.name == "nt" else [
        Path("/opt/homebrew/bin/ollama"), Path("/usr/local/bin/ollama"),
        Path("/Applications/Ollama.app/Contents/Resources/ollama")]
    return (shutil.which("ollama") or shutil.which("ollama", path=saved_variable("Path") or os.defpath)
            or next((str(path) for path in places if path.is_file()), None))


def saved_models_dir() -> str | None:
    return os.environ.get("OLLAMA_MODELS") or saved_variable("OLLAMA_MODELS")


def downloaded_part(folder: Path) -> int:
    """Сколько байт прерванной загрузки уже на диске. Сам файл «-partial» сразу полного размера,
    поэтому считаем по отметкам Ollama в файлах частей («…-partial-0», поле Completed)."""
    total = 0
    for part in (folder / "blobs").glob("sha256-*-partial-*"):
        try:
            total += int(json.loads(part.read_text(encoding="utf-8"))["Completed"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return total


def save_models_dir(folder: Path) -> bool:
    """Запомнить папку для этого пользователя и для Ollama, которую запустим отсюда."""
    command = ["setx", "OLLAMA_MODELS", str(folder)] if os.name == "nt" else [
        "launchctl", "setenv", "OLLAMA_MODELS", str(folder)]  # на Mac действует до перезагрузки
    try:
        if subprocess.run(command, capture_output=True).returncode:
            return False
    except OSError:
        return False
    os.environ["OLLAMA_MODELS"] = str(folder)
    return True


def free_gb(folder: Path) -> float:
    """Свободное место на диске папки, вместе с уже скачанной частью модели: её не качать заново."""
    existing = next(path for path in (folder, *folder.parents) if path.exists())
    return (shutil.disk_usage(existing).free + downloaded_part(folder)) / GB


def free_memory_gb() -> float | None:
    """Свободная память сейчас (Windows); на других системах None."""
    if os.name != "nt":
        return None
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
            (name, ctypes.c_ulonglong) for name in ("total", "free", "page_total", "page_free", "virtual_total",
                                                    "virtual_free", "extended")]
    status = Status(length=ctypes.sizeof(Status))
    return status.free / GB if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)) else None


def install_ollama() -> bool:
    """Поставить Ollama с согласия: winget на Windows, brew на Mac. Иначе инструкция."""
    tool, command = ("winget", ["winget", "install", "--id", "Ollama.Ollama", "-e", "--accept-package-agreements",
                                "--accept-source-agreements"]) if os.name == "nt" else (
        "brew", ["brew", "install", "ollama"])
    print("\nМодель запускает бесплатная программа Ollama, на этом компьютере её нет.")
    if shutil.which(tool) and yes(f"Установить Ollama через {tool}?"):
        if subprocess.run(command).returncode == 0 and find_ollama():
            return True
        print("Ollama не установилась (причина написана выше).")
    print(f"Поставьте Ollama сами: скачайте её с {SITE}, установите и откройте. Затем нажмите кнопку 0 снова.")
    return False


def start_ollama(wait_seconds: float = 40) -> bool:
    """Запустить Ollama, если она не отвечает. Она остаётся работать после закрытия этого окна."""
    if models() is not None:
        return True
    exe = find_ollama()
    if not exe:
        return False
    tray = Path(exe).with_name("ollama app.exe")  # на Windows: значок у часов, через него Ollama закрывают
    options = {"creationflags": subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP} \
        if os.name == "nt" else {"start_new_session": True}
    print("Запускаю Ollama...")
    try:
        subprocess.Popen([str(tray)] if tray.is_file() else [exe, "serve"], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **options)
    except OSError:
        return False
    deadline = time.monotonic() + wait_seconds
    while time.monotonic() < deadline:
        if models() is not None:
            return True
        time.sleep(1)
    return False


def choose_folder() -> Path | None:
    """Папка для модели с достаточным местом. None: человек передумал или места нет."""
    fixed = saved_models_dir()
    folder = Path(fixed) if fixed else Path.home() / ".ollama" / "models"
    if fixed:
        print(f"Папка моделей уже задана (OLLAMA_MODELS): {folder}, свободно {free_gb(folder):.0f} ГБ.")
        if free_gb(folder) >= DISK_GB:
            return folder
        print(f"Места мало: нужно около {DISK_GB:g} ГБ. Освободите место или смените OLLAMA_MODELS.")
        return None
    default = folder
    while True:
        print(f"Папка для модели: {default}, свободно {free_gb(default):.0f} ГБ.")
        try:
            answer = input("Enter: оставить её, или напишите другую, например D:\\ollama-models: "
                           if os.name == "nt" else "Enter: оставить её, или напишите другую: ").strip().strip('"')
        except EOFError:
            return None
        folder = Path(answer).expanduser() if answer else default
        if not folder.is_absolute() or not Path(folder.anchor).exists():
            print("Нужен полный путь на существующем диске.")
        elif free_gb(folder) < DISK_GB:
            print(f"Там свободно {free_gb(folder):.0f} ГБ, а нужно около {DISK_GB:g} ГБ. Выберите другую папку "
                  "или закройте окно: Пункт уже установлен.")
        elif folder == default:
            return folder
        else:
            return folder if apply_folder(folder) else None


def apply_folder(folder: Path) -> bool:
    """Новая папка начинает действовать только после перезапуска Ollama: просим закрыть её саму."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        print("Папка не создалась. Проверьте путь и нажмите кнопку 0 снова.")
        return False
    present = models()
    if present:
        print(f"В Ollama уже есть модели: {', '.join(present)}. Они останутся в прежней папке, "
              "и Ollama перестанет их видеть.")
        if not yes("Всё равно сменить папку?"):
            print(AGAIN)
            return False
    while models() is not None:
        try:
            input("Закройте Ollama (значок у часов, пункт Quit) и нажмите Enter. Новая папка заработает после этого... ")
        except EOFError:
            return False
    if not save_models_dir(folder):
        print("Не удалось запомнить папку (переменная OLLAMA_MODELS). " + AGAIN)
        return False
    return True


def download(show: Callable[[str], None]) -> bool:
    """Скачать модель через работающую Ollama. Повтор продолжает с того же места (docs/api.md: pull)."""
    request = urllib.request.Request(URL + "/api/pull", json.dumps({"model": MODEL}).encode(),
                                     {"Content-Type": "application/json"})
    try:
        with _open(request, timeout=600) as response:  # проверка скачанного идёт минуты без единой строки
            for line in response:
                step = json.loads(line)
                if step.get("error"):
                    show(f"\nOllama сообщила об ошибке: {step['error']}\n")
                    return False
                if step.get("status") == "success":
                    show("\n")
                    return True
                total, done = step.get("total") or 0, step.get("completed") or 0
                if total > GB / 10:  # мелкие служебные части не показываем
                    show(f"\rСкачано {done / GB:.1f} из {total / GB:.1f} ГБ ({done * 100 // total}%)   ")
    except (OSError, ValueError, KeyboardInterrupt):
        pass
    show("\n")
    return False


def offer() -> bool:
    """Весь разговор о локальной модели. True: модель готова к работе."""
    present = models()
    if present is None and find_ollama():
        start_ollama()
        present = models()
    if present and MODEL in present:
        print(f"Локальная модель {MODEL} уже скачана.")
        return True
    memory = free_memory_gb()
    print(f"Локальная модель {MODEL} отвечает на вопросы своими словами, договор остаётся на этом компьютере.")
    print(f"Скачать нужно около {DOWNLOAD_GB:g} ГБ. Для работы нужно около {MEMORY_GB} ГБ свободной памяти"
          + (f", сейчас свободно {memory:.0f} ГБ." if memory is not None else "."))
    if memory is not None and memory < MEMORY_GB:
        print("Памяти сейчас мало: перед работой с моделью закройте лишние программы, иначе она будет очень медленной.")
    if not yes("Поставить локальную модель?"):
        print(f"Хорошо, без неё. {WITHOUT} {AGAIN}")
        return False
    if choose_folder() is None:  # до установки Ollama: она сама запускается и сразу берёт нужную папку
        print(f"Модель не скачана. {WITHOUT}")
        return False
    if models() is None and not find_ollama() and not install_ollama():
        print(WITHOUT)
        return False
    if not start_ollama():
        print(f"Ollama не запустилась. Откройте её сами и нажмите кнопку 0 снова. {WITHOUT}")
        return False
    if MODEL in (models() or []):  # в выбранной папке модель уже лежит
        print(f"Локальная модель {MODEL} уже скачана.")
        return True
    print("Скачиваю модель, это надолго. Окно можно закрыть: скачанное не пропадёт.")
    if not download(lambda text: print(text, end="", flush=True)) or MODEL not in (models() or []):
        print("Модель не скачалась до конца. Проверьте интернет и место на диске и нажмите кнопку 0 снова: "
              f"скачивание продолжится с того же места. {WITHOUT}")
        return False
    print(f"Локальная модель {MODEL} готова.")
    return True
