"""Помощник для кнопок из папки «запуск» (.cmd на Windows, .command на macOS).
Запускается окружением проекта (.venv), а install — системным Python 3.12 или 3.13, пока .venv нет.

    helper.py install       установка: окружение .venv, пакеты, по желанию поиск по смыслу e5 и локальная модель
    helper.py serve local   Пункт на этом компьютере: с локальной моделью, если она установлена, или без неё
    helper.py serve cloud   Пункт с облачной моделью qwen (текст договора уходит в облако AITunnel)
    helper.py tests         тесты Пункта и интерфейса, итог одной строкой

Ключ облака сюда не пишется и на экран не выводится: сервер сам берёт его из .env проекта.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# Python окружения проекта: на Windows .venv\Scripts\python.exe, на macOS и Linux .venv/bin/python.
PYTHON = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
# Тот же порт, что у сервера (settings.py: PUNKT_V2_PORT, по умолчанию 8790).
PORT = int(os.environ.get("PUNKT_V2_PORT") or 8790)
URL = f"http://127.0.0.1:{PORT}/"
CLOUD_ENV = {"PUNKT_V2_PROVIDER": "dev_cloud", "PUNKT_V2_MODEL": "qwen3.5-9b", "PUNKT_V2_CLOUD": "aitunnel"}
LOCAL_ENV = {"PUNKT_V2_PROVIDER": "ollama", "PUNKT_V2_MODEL": "qwen3.5:9b"}
NOT_INSTALLED = ("Не найдено окружение .venv в папке punkt. Пункт не установлен на этом компьютере.\n"
                 "Сначала нажмите кнопку «0 Установить Пункт (один раз)».")
E5_MODEL = "intfloat/multilingual-e5-small"  # тот же, что в docs/SETUP.md, шаг «Поиск по смыслу (e5)»
E5_SKIP = ["onnx/*", "openvino/*", "pytorch_model.bin"]  # как в punkt_v2/retrieval.py
# Проверки интерфейса, тот же набор, что в package.json (test:ux).
UI_TESTS = ("test-simple-ui.cjs",)


def health(timeout: float = 15.0) -> dict | None:
    try:
        with urllib.request.urlopen(URL + "api/health", timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except Exception:  # noqa: BLE001 - любой сбой значит «не отвечает»
        return None


def port_busy() -> bool:
    import socket
    with socket.socket() as sock:
        sock.settimeout(1)
        return sock.connect_ex(("127.0.0.1", PORT)) == 0


def pause() -> None:
    """Не закрывать окно, пока человек не прочтёт итог."""
    if os.name == "nt":
        os.system("pause")
        return
    try:
        input("Нажмите Enter, чтобы закрыть окно...")
    except EOFError:  # запуск без терминала: ждать некого
        pass


def stop_with_pause(text: str, code: int = 1) -> None:
    print("\n" + text)
    pause()
    raise SystemExit(code)


def cloud_key_present() -> bool:
    if os.environ.get("AITUNNEL_KEY"):
        return True
    env_file = ROOT / ".env"
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "AITUNNEL_KEY" and value.strip().strip("\"'"):
                return True
    return False


def allowlist_path() -> str:
    """Путь списка разрешённых облаку документов, как его найдёт сервер (settings.py)."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from punkt_v2.settings import default_allowlist_path
    return str(default_allowlist_path() or "PUNKT_V2_CLOUD_ALLOWLIST")


def describe_model(info: dict, cloud: bool) -> None:
    if info.get("model_available") and not cloud:
        print(f"Локальная модель {info.get('model')} найдена. Она загрузится при первом разборе или вопросе "
              "и займёт около 8 ГБ памяти.")
        print("Не хватает памяти или слишком медленно: выберите «Без модели» вверху страницы.")
        return
    if info.get("model_available"):
        print("Модель отвечает: ответы на вопросы пишет она, а цитаты и номера пунктов проверяет программа.")
        return
    if cloud:
        print("Модель сейчас недоступна (облако не ответило, ключ не принят или модели нет в списке).")
        print("Пункт всё равно работает, но как без модели: на вопросы он покажет найденные куски договора.")
        print(f"Техническая причина для разработчика: {info.get('model_error') or 'не указана'}.")
    else:
        print("Локальной модели нет: на вопросы Пункт показывает найденные места договора.")
        print("Поставить модель можно кнопкой «0 Установить Пункт».")


def serve(mode: str) -> None:
    cloud = mode == "cloud"
    if cloud and not cloud_key_present():
        stop_with_pause("Не найден ключ облака. Он должен лежать в файле .env в папке punkt, строка AITUNNEL_KEY=...\n"
                        "Без него модель работать не будет. Кнопка «1 Открыть Пункт (на этом компьютере)» работает и без ключа.")
    if port_busy():
        info = health(5)
        if info and info.get("engine") == "v2":
            now = "модель в облаке, текст договоров уходит с компьютера" if info.get("provider") == "dev_cloud" \
                else "на этом компьютере"
            print(f"Пункт уже запущен ({now}). Открываю его в браузере.")
            print("Сменить режим можно вверху страницы: «Без модели», «На этом компьютере» или «В облаке».")
            webbrowser.open(URL)
            time.sleep(4)
            return
        stop_with_pause(f"Порт {PORT} занят другой программой, это не Пункт. Закройте её или перезагрузите компьютер.")
    if not PYTHON.is_file():
        stop_with_pause(NOT_INSTALLED)
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", **(CLOUD_ENV if cloud else LOCAL_ENV)}
    if cloud:
        print("Режим: с облачной моделью qwen (платит копейки за вопрос).")
        if os.environ.get("PUNKT_V2_CLOUD_OPEN_DATA_ONLY") == "1":
            print("В облако уходят только открытые договоры и разрешённые вами "
                  f"(список в {allowlist_path()}).")
        else:
            print("В облако (AITunnel) уходят вопросы и фрагменты любого загруженного договора, у короткого почти весь текст.")
    else:
        print("Режим: на этом компьютере. Договор никуда не отправляется, пока вы сами не включите облако на странице.")
    print("Запускаю Пункт, подождите несколько секунд...\n")
    server = subprocess.Popen([str(PYTHON), "-m", "punkt_v2"], cwd=ROOT, env=env)

    def open_when_ready() -> None:
        for _ in range(120):
            if server.poll() is not None:
                return
            info = health(20)
            if info:
                print("\n" + "=" * 60)
                print(f"Пункт запущен: {URL}  (браузер открывается сам)")
                describe_model(info, cloud)
                print("Чтобы остановить Пункт, закройте это окно.")
                print("=" * 60 + "\n")
                webbrowser.open(URL)
                return
            time.sleep(1)
        print("\nПункт не ответил за две минуты. Закройте окно и попробуйте ещё раз.")

    threading.Thread(target=open_when_ready, daemon=True).start()
    try:
        code = server.wait()
    except KeyboardInterrupt:
        server.terminate()
        code = 0
    if code:
        stop_with_pause("Пункт остановился с ошибкой (причина написана выше).")


def tests() -> None:
    """То же, что docs/SETUP.md, «Тесты»: tests_v2 и tests, затем проверки интерфейса (package.json, test:ux)."""
    if not PYTHON.is_file():
        stop_with_pause(NOT_INSTALLED)
    problems: list[str] = []
    passed = 0
    note = ""
    print("1/2. Проверяю Пункт, это несколько минут...")
    sys.path.insert(0, str(ROOT))
    from punkt_v2.settings import ensure_reading_font
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    ensure_reading_font(env)  # тестам чтения из tests нужен шрифт с кириллицей (docs/SETUP.md, «Тесты»)
    run = subprocess.run([str(PYTHON), "-m", "pytest", "tests_v2", "tests", "-q"], cwd=ROOT, capture_output=True,
                         text=True, encoding="utf-8", errors="replace", env=env)
    tail = run.stdout.strip().splitlines()[-1] if run.stdout.strip() else ""
    match = re.search(r"(\d+) passed", tail)
    if run.returncode == 0 and match:
        passed += int(match.group(1))
        print("   " + tail)
    else:
        problems.append("тесты Пункта: " + (tail or run.stderr.strip()[-200:] or "нет результата"))
        print(run.stdout[-3000:])
    print("2/2. Проверяю интерфейс...")
    node = shutil.which("node")
    if not node:
        note = " Интерфейс не проверен: нет Node.js (нужен только для этой проверки, версия 22 или новее)."
        print("   пропущено: не установлен Node.js")
    else:
        checked, failed = 0, []
        for script in UI_TESTS:
            run = subprocess.run([node, f"scripts/{script}"], cwd=ROOT, capture_output=True,
                                 text=True, encoding="utf-8", errors="replace")
            ok = re.search(r"ℹ pass (\d+)", run.stdout)
            if run.returncode == 0 and ok:
                checked += int(ok.group(1))
            else:
                failed.append(script)
                print((run.stdout or run.stderr)[-3000:])
        passed += checked
        if failed:
            problems.append("интерфейс: не прошли " + ", ".join(failed))
        else:
            print(f"   интерфейс: {checked} проверок прошли")
    print("\n" + "=" * 60)
    if problems:
        print("Есть ошибки: " + "; ".join(problems))
    else:
        print(f"Всё в порядке: {passed} тестов прошли.{note}")
    print("=" * 60)
    pause()


def ask(question: str) -> bool:
    """Вопрос да/нет: «нет» только при явном «н» или «n», Enter и всё остальное значат «да»."""
    try:
        answer = input(f"{question} [Д/н]: ").strip().lower()
    except EOFError:  # запуск без терминала: берём ответ по умолчанию
        return True
    return not answer.startswith(("н", "n"))


def pip_install(*args: str) -> None:
    run = subprocess.run([str(PYTHON), "-m", "pip", "install", "--disable-pip-version-check", *args], cwd=ROOT)
    if run.returncode:
        stop_with_pause("Пакеты не установились (причина написана выше). Проверьте интернет и нажмите кнопку 0 снова.")


def install() -> None:
    """Шаги 1–2 из docs/SETUP.md («Windows»); повторный запуск доустанавливает недостающее."""
    if sys.version_info[:2] not in ((3, 12), (3, 13)):
        stop_with_pause(f"Нужен Python 3.12 или 3.13, а запущен {sys.version.split()[0]}.")
    print(f"Устанавливаю Пункт в папку {ROOT}\n")
    if PYTHON.is_file():
        print("1/4. Окружение .venv уже есть.")
    else:
        print("1/4. Создаю окружение .venv...")
        if subprocess.run([sys.executable, "-m", "venv", str(ROOT / ".venv")], cwd=ROOT).returncode:
            stop_with_pause("Окружение .venv не создалось (причина написана выше).")
    print("2/4. Ставлю пакеты, это несколько минут...")
    # requirements.lock рассчитан на установку с хэшами, но pytest на Windows нужен colorama, которого в нём нет,
    # поэтому версии берутся из lock без хэшей (как в docs/SETUP.md).
    lock = (ROOT / "requirements.lock").read_text(encoding="utf-8").splitlines()
    pins = [line.split()[0] for line in lock if re.match(r"[A-Za-z0-9_.\-]+==", line)]
    if os.name == "nt":
        pins.append("colorama==0.4.6")
    pip_install(*pins)
    pip_install("-r", "requirements-v2.txt")
    print("\n3/4. Поиск по смыслу (e5) находит нужный пункт, даже если в вопросе другие слова.")
    if ask("Поставить его? Это около 1,5 ГБ; без него работает поиск по словам"):
        pip_install("-r", "requirements-v2-e5.txt")
        print(f"Скачиваю веса {E5_MODEL} (около 470 МБ)...")
        # Без этих двух переменных Windows-пользователь видит английские предупреждения про токен и симлинки.
        quiet = {**os.environ, "HF_HUB_VERBOSITY": "error", "HF_HUB_DISABLE_SYMLINKS_WARNING": "1"}
        code = subprocess.run([str(PYTHON), "-c", f"from huggingface_hub import snapshot_download; "
                               f"snapshot_download({E5_MODEL!r}, ignore_patterns={E5_SKIP!r})"],
                              cwd=ROOT, env=quiet).returncode
        if code:
            stop_with_pause("Веса e5 не скачались (причина написана выше). Нажмите кнопку 0 снова.")
    print("\n4/4. Локальная модель. Пункт уже установлен, этот шаг можно пропустить.")
    import local_model
    try:
        ready = local_model.offer()
    except (Exception, KeyboardInterrupt) as exc:  # noqa: BLE001. Пункт уже стоит: сбой здесь его не отменяет
        ready = False
        print(f"\nУстановка модели прервана ({type(exc).__name__}). Нажмите кнопку 0 снова, чтобы продолжить.")
    print("\n" + "=" * 60)
    print("Пункт установлен. Теперь нажмите кнопку «1 Открыть Пункт (на этом компьютере)»"
          + (": локальная модель подключится сама." if ready else "."))
    if not shutil.which("tesseract"):
        print("Сканы и фото без Tesseract не прочитаются, остальное работает. Как поставить: docs/SETUP.md, шаг про Tesseract.")
    if not (ROOT / ".env").is_file():
        print("Для кнопки 2 (модель в облаке) нужен ключ: скопируйте .env.example в .env и впишите AITUNNEL_KEY.")
    print("=" * 60)
    pause()


if __name__ == "__main__":
    if sys.argv[1:2] == ["install"]:
        install()
    elif sys.argv[1:2] == ["serve"] and sys.argv[2:3] in (["local"], ["cloud"]):
        serve(sys.argv[2])
    elif sys.argv[1:2] == ["tests"]:
        tests()
    else:
        raise SystemExit(__doc__)
