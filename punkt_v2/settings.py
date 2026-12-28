"""Настройки v2 из переменных окружения: что запускать и с какой моделью.

Настройки только описывают выбор, проверки живут в model_boundary.py.
"""
from __future__ import annotations

import ipaddress
import math
import os
import re
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from app.config import validate_bind_host, validate_local_url

from .retrieval import RetrieverName, retriever_from_env

Provider = Literal["ollama", "dev_cloud", "model_server", "none"]  # последние два только в демо (Demo)
CloudName = Literal["aitunnel", "neuraldeep"]
DEFAULT_LOCAL_MODEL = "qwen3.5:9b"  # имя в Ollama
DEFAULT_CLOUD_MODEL = "qwen3.5-9b"  # та же модель у AITunnel


@dataclass(frozen=True)
class CloudPrice:
    """Цена облачной модели, ₽ за 1 млн токенов: когда и где посмотрели."""

    input_rub: float
    output_rub: float
    checked: str
    source: str


_CATALOG = "api.aitunnel.ru/public/aitunnel/models"
# По цене считается резерв перед вызовом и расход, когда сервер не вернул списанную сумму
# (cloud_guard.py). Цены AITunnel плавают: для qwen3.5-9b каталог 23.12.2026 показывал 8,6/12,6,
# страница модели 17/25, а запросы расходятся по шести поставщикам (ввод 15–34, вывод 22–50).
# Взята самая высокая: списывается цена того поставщика, которому достался запрос.
# Модели нет в таблице: облако для неё не включается, пока цену не зададут в PUNKT_V2_CLOUD_PRICE_RUB.
CLOUD_PRICES: dict[tuple[str, str], CloudPrice] = {
    ("aitunnel", "qwen3.5-9b"): CloudPrice(34, 50, "2026-12-26", "aitunnel.ru/models/qwen3-5-9b"),
    ("aitunnel", "gpt-oss-20b"): CloudPrice(6, 26, "2026-12-23", _CATALOG),
    ("aitunnel", "mistral-nemo"): CloudPrice(5.8, 6, "2026-12-23", _CATALOG),
    ("aitunnel", "llama-3.2-3b-instruct"): CloudPrice(10, 66, "2026-12-23", _CATALOG),
    ("aitunnel", "qwen3.7-plus"): CloudPrice(64, 256, "2026-12-23", _CATALOG),
    ("aitunnel", "gpt-5.4-mini"): CloudPrice(150, 900, "2026-12-23", _CATALOG),
}
# Договор с разбором и десятком вопросов стоит около рубля (замер 26.12.2026), 30 ₽ хватает примерно на тридцать
# договоров, а при ошибке или забытом окне потеря ограничена этой суммой.
DEFAULT_CLOUD_LIMIT_RUB = 30.0
DEFAULT_OLLAMA_TIMEOUT = 120.0
DEFAULT_DEMO_LIMIT_RUB = 20.0  # потолок облака в демо, если его не задали

# Переменные, которыми LangChain включает отправку трасс в облако LangSmith.
# v2 всегда выключает их при старте: трассы пишутся только в локальный JSONL.
REMOTE_TRACING_VARIABLES = ("LANGSMITH_TRACING", "LANGCHAIN_TRACING",
                            "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING_V2")


@dataclass(frozen=True)
class Demo:
    """Учебное демо на сервере (docs/DEPLOY.md): один адрес, один пароль на всех, общий список договоров.

    Пароль спрашивает прокси (Caddy) и к каждому запросу прикладывает его хэш. Приложение без этого
    хэша не отвечает, поэтому обойти прокси и попасть в демо без пароля нельзя.
    """

    origin: str  # внешний адрес, как в заголовке Origin: https://punkt.example.ru
    password_hash: str = field(repr=False)

    @property
    def host(self) -> str:
        """Заголовок Host, который пришлёт браузер."""
        return urlsplit(self.origin).netloc


@dataclass(frozen=True)
class ModelServer:
    """Свой сервер модели с OpenAI-совместимым API (llama-server, vLLM, SGLang, Ollama). Адрес задаёт только владелец демо."""

    url: str
    key: str | None = field(default=None, repr=False)
    # Как выключить рассуждения: template для llama-server, vLLM и SGLang (chat_template_kwargs), effort для Ollama
    # (reasoning_effort), None: ничего не посылать.
    thinking_off: Literal["template", "effort"] | None = None
    timeout: float = 120.0
    parallel: int = 2  # вызовов модели одновременно, остальные ждут


@dataclass(frozen=True)
class Settings:
    """Выбор провайдера модели и адреса сервера.

    provider:
      ollama     по умолчанию; продукт, модель только на этом компьютере (loopback);
                 (на странице её можно сменить на облако и обратно, punkt_v2/modes.py);
      dev_cloud  явный выбор облака при запуске: OpenAI-совместимый облачный
                 сервер (AITunnel или Neural Deep, PUNKT_V2_CLOUD); получает любой документ,
                 а с PUNKT_V2_CLOUD_OPEN_DATA_ONLY=1 только открытые наборы и список владельца.
      model_server, none  только в демо: свой сервер модели и работа без модели.
    model: имя модели у провайдера (PUNKT_V2_MODEL); для dev_cloud обязательно.
    model_method: метод структурированного ответа; None = по проверке (models.CLOUD_METHODS).
    """

    provider: Provider = "ollama"
    host: str = "127.0.0.1"
    port: int = 8790
    ollama_url: str = "http://127.0.0.1:11434"
    # Сколько секунд ждать первого слова локальной модели (PUNKT_V2_OLLAMA_TIMEOUT): загрузка в память
    # и чтение промпта. Облака не касается, там свой предел (models.CLOUD_TIMEOUT_SECONDS).
    ollama_timeout: float = DEFAULT_OLLAMA_TIMEOUT
    model: str = DEFAULT_LOCAL_MODEL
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
    # Вторая проверка ответа на вопрос той же моделью (answer_review.py); PUNKT_V2_ANSWER_REVIEW=1 включает, вызовов вдвое больше.
    answer_review: bool = False
    # Потолок расходов на облако, ₽, за всё время учёта в этом каталоге данных (PUNKT_V2_CLOUD_LIMIT_RUB).
    # 0: облако не вызывается.
    cloud_limit_rub: float = DEFAULT_CLOUD_LIMIT_RUB
    # Своя цена модели «ввод/вывод» (PUNKT_V2_CLOUD_PRICE_RUB); None: из CLOUD_PRICES.
    cloud_price_rub: CloudPrice | None = None
    # Демо на сервере (PUNKT_V2_DEMO_URL и PUNKT_V2_DEMO_PASSWORD_HASH). None: обычная работа на своём компьютере.
    demo: Demo | None = None
    model_server: ModelServer | None = None

    @property
    def local_model(self) -> str:
        """Модель Ollama: выбранная при запуске или обычная, если запустили с облаком."""
        return self.model if self.provider == "ollama" else DEFAULT_LOCAL_MODEL

    @property
    def cloud_model(self) -> str:
        return self.model if self.provider == "dev_cloud" else DEFAULT_CLOUD_MODEL

    @property
    def cloud_price(self) -> CloudPrice | None:
        """None: цена неизвестна, и это не значит «бесплатно»: облако не включается."""
        return self.cloud_price_rub or CLOUD_PRICES.get((self.cloud, self.cloud_model))

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        env = os.environ if env is None else env
        demo = _demo(env)
        if demo:
            env = {name: value for name, value in env.items() if value}  # пустая строка в .env: не задано
            if env.get("PUNKT_V2_PROVIDER", "none") not in ("none", "dev_cloud", "model_server"):
                raise ValueError("В демо PUNKT_V2_PROVIDER должен быть dev_cloud, model_server или none.")
            env = {"PUNKT_V2_PROVIDER": "none", "PUNKT_V2_CLOUD_LIMIT_RUB": str(DEFAULT_DEMO_LIMIT_RUB), **env}
            if env["PUNKT_V2_PROVIDER"] == "dev_cloud":
                env.setdefault("PUNKT_V2_MODEL", DEFAULT_CLOUD_MODEL)
        provider = env.get("PUNKT_V2_PROVIDER", "ollama")
        if not demo and provider not in ("ollama", "dev_cloud"):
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
                              ("PUNKT_V2_CLOUD_OPEN_DATA_ONLY", "0"), ("PUNKT_V2_ANSWER_REVIEW", "0")):
            if env.get(flag, default) not in ("0", "1"):
                raise ValueError(f"{flag} должен быть 0 или 1.")
        if method not in (None, "function_calling", "json_schema"):
            raise ValueError("PUNKT_V2_MODEL_METHOD должен быть function_calling или json_schema.")
        return cls(
            provider=provider,
            # Слушаем только loopback (проверка app/config.py). Демо в контейнере слушает его сеть.
            host=(_ip if demo else validate_bind_host)(env.get("PUNKT_V2_HOST", "127.0.0.1")),
            port=port,
            # Адрес Ollama проверяет validate_local_url из app/config.py: только loopback IP,
            # без пароля, параметров и пути.
            ollama_url=validate_local_url(env.get("PUNKT_V2_OLLAMA_URL", "http://127.0.0.1:11434"),
                                          provider="ollama"),
            ollama_timeout=_seconds("PUNKT_V2_OLLAMA_TIMEOUT", env.get("PUNKT_V2_OLLAMA_TIMEOUT")
                                    or str(DEFAULT_OLLAMA_TIMEOUT)),
            model=env.get("PUNKT_V2_MODEL", DEFAULT_LOCAL_MODEL),
            cloud=cloud,
            model_method=method,
            cloud_allowlist=default_allowlist_path(env),
            cloud_open_data_only=env.get("PUNKT_V2_CLOUD_OPEN_DATA_ONLY", "0") == "1",
            data_dir=Path(env["PUNKT_V2_DATA_DIR"]).expanduser().resolve() if env.get("PUNKT_V2_DATA_DIR") else None,
            retriever=retriever_from_env(env),
            fields_model=env.get("PUNKT_V2_FIELDS_MODEL", "1") == "1",
            risks_model=env.get("PUNKT_V2_RISKS_MODEL", "1") == "1",
            answer_review=env.get("PUNKT_V2_ANSWER_REVIEW", "0") == "1",
            cloud_limit_rub=_rubles("PUNKT_V2_CLOUD_LIMIT_RUB", env.get("PUNKT_V2_CLOUD_LIMIT_RUB")
                                    or str(DEFAULT_CLOUD_LIMIT_RUB)),
            cloud_price_rub=_own_price(env.get("PUNKT_V2_CLOUD_PRICE_RUB")),
            demo=demo,
            model_server=_model_server(env) if provider == "model_server" else None,
        )

    def resolved_data_dir(self) -> Path:
        if self.data_dir:
            return self.data_dir
        folder = default_data_dir()
        return folder.with_name(folder.name + "-demo") if self.demo else folder


def _demo(env: Mapping[str, str]) -> Demo | None:
    """Демо включают две переменные вместе. Одна без другой, неверный адрес или испорченный хэш: ValueError."""
    url, password_hash = (env.get(f"PUNKT_V2_DEMO_{name}", "").strip() for name in ("URL", "PASSWORD_HASH"))
    if not url and not password_hash and env.get("PUNKT_V2_DEMO", "0") != "1":  # 1 стоит в образе Docker
        return None
    if not url:
        raise ValueError("Демо не запущено: задайте PUNKT_V2_DEMO_URL, адрес сайта, например https://punkt.example.ru.")
    parts = urlsplit(url)
    try:
        port = parts.port
    except ValueError:
        port = -1
    host = parts.hostname or ""
    # http только для пробы на своём компьютере: иначе пароль и договоры шли бы открытым текстом.
    secure = parts.scheme == "https" or (parts.scheme == "http" and host == "localhost")
    if (not secure or port == -1 or not re.fullmatch(r"[a-z0-9]([a-z0-9.-]*[a-z0-9])?", host)
            or parts.username is not None or parts.path not in ("", "/") or "?" in url or "#" in url):
        raise ValueError("PUNKT_V2_DEMO_URL: нужен адрес вида https://punkt.example.ru, без пути и пароля "
                         "(кириллический домен в виде xn--…).")
    usual = {"https": 443, "http": 80}[parts.scheme]
    if not re.fullmatch(r"\$2[aby]\$\d\d\$[./A-Za-z0-9]{53}", password_hash):
        raise ValueError("Демо не запущено: PUNKT_V2_DEMO_PASSWORD_HASH пуст или повреждён. Нужен вывод команды "
                         "caddy hash-password целиком, в файле .env в одинарных кавычках.")
    return Demo(f"{parts.scheme}://{host}" + (f":{port}" if port not in (None, usual) else ""), password_hash)


def _model_server(env: Mapping[str, str]) -> ModelServer:
    url, parallel = env.get("PUNKT_V2_MODEL_URL", "").strip().rstrip("/"), env.get("PUNKT_V2_MODEL_PARALLEL", "2")
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username is not None or "?" in url or "#" in url:
        raise ValueError("PUNKT_V2_MODEL_URL: нужен адрес сервера модели вместе с /v1, например http://10.0.0.5:8000/v1.")
    if not env.get("PUNKT_V2_MODEL"):
        raise ValueError("Для model_server задайте PUNKT_V2_MODEL: имя модели, как в ответе сервера на /v1/models.")
    thinking = env.get("PUNKT_V2_MODEL_THINKING_OFF") or None
    if thinking not in (None, "template", "effort"):
        raise ValueError("PUNKT_V2_MODEL_THINKING_OFF должен быть template (llama-server, vLLM, SGLang) или effort (Ollama).")
    if parallel not in {str(n) for n in range(1, 65)}:
        raise ValueError("PUNKT_V2_MODEL_PARALLEL должен быть от 1 до 64.")
    return ModelServer(url, env.get("PUNKT_V2_MODEL_KEY"), thinking,
                       _seconds("PUNKT_V2_MODEL_TIMEOUT", env.get("PUNKT_V2_MODEL_TIMEOUT", "120")), int(parallel))


def _ip(host: str) -> str:
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        raise ValueError("PUNKT_V2_HOST должен быть IP-адресом.") from None


def _number(text: str) -> float:
    """Число, запятая тоже годится; не число: nan."""
    try:
        return float(text.strip().replace(",", "."))
    except ValueError:
        return math.nan


def _rubles(name: str, text: str) -> float:
    """Сумма в рублях. nan, inf и минус отклоняются: с ними потолка бы не было."""
    value = _number(text)
    if not math.isfinite(value) or value < 0:
        raise ValueError(f"{name}: нужна сумма в рублях, 0 или больше.")
    return value


def _seconds(name: str, text: str) -> float:
    """Время ожидания. Ноль, nan и inf отклоняются: ответа не было бы никогда или ждали бы вечно."""
    value = _number(text)
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name}: нужно число секунд больше нуля.")
    return value


def _own_price(text: str | None) -> CloudPrice | None:
    if not text:
        return None
    parts = text.split("/")
    if len(parts) != 2:
        raise ValueError("PUNKT_V2_CLOUD_PRICE_RUB: нужны две цены через косую черту, ввод/вывод, например 17/25.")
    prices = [_rubles("PUNKT_V2_CLOUD_PRICE_RUB", part) for part in parts]
    if not all(prices):
        raise ValueError("PUNKT_V2_CLOUD_PRICE_RUB: цена должна быть больше нуля.")
    return CloudPrice(*prices, checked="", source="PUNKT_V2_CLOUD_PRICE_RUB")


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
