"""Настройки v2 из переменных окружения: что запускать и с какой моделью.

Настройки только описывают выбор, проверки живут в model_boundary.py.
"""
from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from app.config import validate_bind_host, validate_local_url

from .retrieval import RetrieverName, retriever_from_env

Provider = Literal["ollama", "dev_cloud"]
CloudName = Literal["aitunnel", "neuraldeep"]

# Переменные, которыми LangChain включает отправку трасс в облако LangSmith.
# v2 всегда выключает их при старте: трассы пишутся только в локальный JSONL.
REMOTE_TRACING_VARIABLES = ("LANGSMITH_TRACING", "LANGCHAIN_TRACING",
                            "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING_V2")


@dataclass(frozen=True)
class Settings:
    """Выбор провайдера модели и адреса сервера.

    provider:
      ollama     по умолчанию; продукт, модель только на этом компьютере (loopback);
      dev_cloud  на время разработки вместо локальной модели: OpenAI-совместимый облачный
                 сервер (AITunnel или Neural Deep, PUNKT_V2_CLOUD); получает любой документ,
                 а с PUNKT_V2_CLOUD_OPEN_DATA_ONLY=1 только открытые наборы и список владельца.
    model: имя модели у провайдера (PUNKT_V2_MODEL); для dev_cloud обязательно.
    model_method: метод структурированного ответа; None = по проверке (models.CLOUD_METHODS).
    """

    provider: Provider = "ollama"
    host: str = "127.0.0.1"
    port: int = 8790
    ollama_url: str = "http://127.0.0.1:11434"
    model: str = "qwen3.5:9b"
    cloud: CloudName = "aitunnel"
    model_method: Literal["function_calling", "json_schema"] | None = None
    # Список хэшей, разрешённых облаку владельцем (model_boundary.read_allowlist).
    cloud_allowlist: Path | None = None
    # Решение 14.12.2026: пока облако заменяет локальную модель, в него уходит любой документ.
    # PUNKT_V2_CLOUD_OPEN_DATA_ONLY=1 возвращает строгий режим: только открытые наборы и cloud_allowlist.
    cloud_open_data_only: bool = False
    # Каталог данных v2 (база, исходные файлы, журнал). None: каталог по умолчанию,
    # см. default_data_dir().
    data_dir: Path | None = None
    # Поиск фрагментов под вопрос (punkt_v2/retrieval.py): e5 по умолчанию (нужны
    # requirements-v2-e5.txt и веса, иначе откат на legacy); legacy: PUNKT_V2_RETRIEVER=legacy.
    retriever: RetrieverName = "e5"
    # Ключевые условия моделью после разбора (punkt_v2/jobs.py), когда модель настроена;
    # PUNKT_V2_FIELDS_MODEL=0 выключает: условия только правилами.
    fields_model: bool = True
    # Риски и замечания моделью по темам punkt_v2/risks.py; PUNKT_V2_RISKS_MODEL=0 выключает.
    risks_model: bool = True

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        env = os.environ if env is None else env
        provider = env.get("PUNKT_V2_PROVIDER", "ollama")
        if provider not in ("ollama", "dev_cloud"):
            raise ValueError("PUNKT_V2_PROVIDER должен быть ollama или dev_cloud.")
        port = int(env.get("PUNKT_V2_PORT", "8790"))
        if not 1 <= port <= 65535:
            raise ValueError("PUNKT_V2_PORT вне диапазона 1–65535.")
        cloud = env.get("PUNKT_V2_CLOUD", "aitunnel")
        if cloud not in ("aitunnel", "neuraldeep"):
            raise ValueError("PUNKT_V2_CLOUD должен быть aitunnel или neuraldeep.")
        if provider == "dev_cloud" and not env.get("PUNKT_V2_MODEL"):
            # Имя по умолчанию для Ollama (qwen3.5:9b) в облаке не существует: только явно.
            raise ValueError("Для dev_cloud задайте PUNKT_V2_MODEL (например, qwen3.5-9b).")
        method = env.get("PUNKT_V2_MODEL_METHOD") or None
        for flag, default in (("PUNKT_V2_FIELDS_MODEL", "1"), ("PUNKT_V2_RISKS_MODEL", "1"),
                              ("PUNKT_V2_CLOUD_OPEN_DATA_ONLY", "0")):
            if env.get(flag, default) not in ("0", "1"):
                raise ValueError(f"{flag} должен быть 0 или 1.")
        if method not in (None, "function_calling", "json_schema"):
            raise ValueError("PUNKT_V2_MODEL_METHOD должен быть function_calling или json_schema.")
        return cls(
            provider=provider,
            # Слушаем только loopback (проверка app/config.py).
            host=validate_bind_host(env.get("PUNKT_V2_HOST", "127.0.0.1")),
            port=port,
            # Адрес Ollama проверяет validate_local_url из app/config.py: только loopback IP,
            # без пароля, параметров и пути.
            ollama_url=validate_local_url(env.get("PUNKT_V2_OLLAMA_URL", "http://127.0.0.1:11434"),
                                          provider="ollama"),
            model=env.get("PUNKT_V2_MODEL", "qwen3.5:9b"),
            cloud=cloud,
            model_method=method,
            cloud_allowlist=default_allowlist_path(env),
            cloud_open_data_only=env.get("PUNKT_V2_CLOUD_OPEN_DATA_ONLY", "0") == "1",
            data_dir=Path(env["PUNKT_V2_DATA_DIR"]).expanduser().resolve() if env.get("PUNKT_V2_DATA_DIR") else None,
            retriever=retriever_from_env(env),
            fields_model=env.get("PUNKT_V2_FIELDS_MODEL", "1") == "1",
            risks_model=env.get("PUNKT_V2_RISKS_MODEL", "1") == "1",
        )

    def resolved_data_dir(self) -> Path:
        return self.data_dir or default_data_dir()


def user_data_root(env: Mapping[str, str] | None = None, platform: str | None = None) -> Path | None:
    """Папка данных пользователя по обычаю системы (platform: значение sys.platform).

    Windows: %LOCALAPPDATA% (права только у пользователя), None, если переменной нет.
    macOS: ~/Library/Application Support (папка ~/Library закрыта от других пользователей).
    Linux: $XDG_DATA_HOME или ~/.local/share.
    """
    env = os.environ if env is None else env
    platform = platform or sys.platform
    if platform == "win32":
        return Path(env["LOCALAPPDATA"]) if env.get("LOCALAPPDATA") else None
    home = Path(env["HOME"]) if env.get("HOME") else Path.home()
    if platform == "darwin":
        return home / "Library" / "Application Support"
    return Path(env["XDG_DATA_HOME"]) if env.get("XDG_DATA_HOME") else home / ".local" / "share"


def default_allowlist_path(env: Mapping[str, str] | None = None, platform: str | None = None) -> Path | None:
    """Где лежит список разрешённых облаку документов: PUNKT_V2_CLOUD_ALLOWLIST или
    <user_data_root>/punkt-private/cloud_allowlist.txt (вне репозитория: хэши
    договоров владельца в git не попадают). None: на этой системе пути по умолчанию нет."""
    env = os.environ if env is None else env
    if env.get("PUNKT_V2_CLOUD_ALLOWLIST"):
        return Path(env["PUNKT_V2_CLOUD_ALLOWLIST"]).expanduser()
    root = user_data_root(env, platform)
    return root / "punkt-private" / "cloud_allowlist.txt" if root else None


def default_data_dir(env: Mapping[str, str] | None = None, platform: str | None = None) -> Path:
    """Windows: %LOCALAPPDATA%/Punkt/v2; macOS: ~/Library/Application Support/Punkt-v2;
    Linux: $XDG_DATA_HOME/punkt-v2 или ~/.local/share/punkt-v2.

    Windows без %LOCALAPPDATA%: как Linux.
    """
    env = os.environ if env is None else env
    platform = platform or sys.platform
    root = user_data_root(env, platform)
    if platform == "win32":
        if root:
            return root / "Punkt" / "v2"
        return Path(env.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "punkt-v2"
    return root / ("Punkt-v2" if platform == "darwin" else "punkt-v2")


# Шрифты с кириллицей вне Windows: те же пути и тот же порядок, что в app/parsing.py:_find_font.
POSIX_READING_FONTS = ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                       "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf",
                       "/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial.ttf",
                       "/System/Library/Fonts/Supplemental/Arial Unicode.ttf")


def ensure_reading_font(env: dict[str, str] | None = None, platform: str | None = None) -> str | None:
    """Шрифт с кириллицей для копии чтения PDF (app/parsing.py:_find_font).

    Старый код ищет шрифт только по путям Linux и macOS. Если PUNKT_READING_FONT
    не задан или файла нет, ставим найденный шрифт: на Windows Arial, затем DejaVu
    из папки Fonts; на Linux и macOS первый из POSIX_READING_FONTS.
    Переменная наследуется процессом чтения файла, который запускает parse_file.
    """
    env = os.environ if env is None else env
    current = env.get("PUNKT_READING_FONT")
    if current and Path(current).is_file():
        return current
    if (platform or sys.platform) == "win32":
        fonts = Path(env.get("WINDIR") or env.get("SystemRoot") or r"C:\Windows") / "Fonts"
        candidates = [fonts / name for name in ("arial.ttf", "DejaVuSans.ttf")]
    else:
        candidates = [Path(path) for path in POSIX_READING_FONTS]
    for path in candidates:
        if path.is_file():
            env["PUNKT_READING_FONT"] = str(path)
            return env["PUNKT_READING_FONT"]
    return None


TESSDATA_BEST_FILES = ("rus.traineddata", "eng.traineddata", "osd.traineddata")


def tessdata_best_dir(env: Mapping[str, str] | None = None, platform: str | None = None) -> Path:
    """Папка точных моделей Tesseract (tessdata_best): PUNKT_TESSDATA_BEST или
    <папка данных по умолчанию>/tessdata_best (default_data_dir: Windows
    %LOCALAPPDATA%/Punkt/v2, macOS ~/Library/Application Support/Punkt-v2)."""
    env = os.environ if env is None else env
    explicit = env.get("PUNKT_TESSDATA_BEST")
    return Path(explicit).expanduser() if explicit else default_data_dir(env, platform) / "tessdata_best"


def ensure_tessdata_best(env: dict[str, str] | None = None) -> str | None:
    """Распознавать сканы точными моделями tessdata_best, если они установлены.

    Отдельная папка (tessdata_best_dir), установленные модели Tesseract не заменяются.
    Если в ней есть rus, eng и osd (osd для поворота страницы: его нет в tessdata_best,
    кладётся из обычной tessdata), TESSDATA_PREFIX указывает на неё; переменную
    наследует процесс чтения файла, который запускает parse_file. Иначе ничего не
    меняется: обычные модели. Возвращает путь папки или None.
    """
    env = os.environ if env is None else env
    folder = tessdata_best_dir(env)
    if all((folder / name).is_file() for name in TESSDATA_BEST_FILES):
        env["TESSDATA_PREFIX"] = str(folder)
        return str(folder)
    return None


def disable_remote_tracing(env: dict[str, str] | None = None) -> None:
    """Выключить облачные трассы LangSmith, даже если они включены в окружении."""
    env = os.environ if env is None else env
    for name in REMOTE_TRACING_VARIABLES:
        env[name] = "false"
