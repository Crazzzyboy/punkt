from __future__ import annotations

import ipaddress
import json
import os
import platform
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from .text_safety import valid_text

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_DIR = Path(__file__).resolve().parent
RESOURCE_DIR = ROOT / "data" if (ROOT / "data" / "legal").is_dir() else PACKAGE_DIR / "resources"
PROFILES = {"auto", "employment", "services", "supply", "lease", "works", "other"}
PARTIES = {"employee", "employer", "client", "provider", "buyer", "seller", "tenant", "landlord", "neutral"}
_SETTING_DEFAULTS = {"provider": "ollama", "base_url": "http://127.0.0.1:11434",
                     "model": "qwen3.5:9b", "timeout": 120, "mode": "auto", "ocr_engine": "tesseract"}
_SETTING_STRING_LIMITS = {"provider": 16, "base_url": 150, "model": 200, "mode": 16, "ocr_engine": 16}
MAX_LLM_TIMEOUT = 1800
_MAX_SETTINGS_BYTES = 16 * 1024
_LAN_NETWORKS = tuple(ipaddress.IPv4Network(value) for value in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


def is_lan_host(host: str) -> bool:
    try:
        address = ipaddress.IPv4Address(host)
    except ipaddress.AddressValueError:
        return False
    return any(address in network for network in _LAN_NETWORKS)


def validate_bind_host(host: str, *, allow_lan: bool = False, preview: bool = False) -> str:
    if host in {"127.0.0.1", "::1"} or preview or (allow_lan and is_lan_host(host)):
        return host
    raise ValueError("Используйте PUNKT_HOST=127.0.0.1 для локального доступа. "
                     "Для LAN задайте PUNKT_ALLOW_LAN=1 и точный частный IPv4 в PUNKT_HOST "
                     "(10.x.x.x, 172.16–31.x.x или 192.168.x.x).")


def default_data_dir() -> Path:
    if platform.system() == "Darwin":
        return Path.home() / "Library" / "Application Support" / "Punkt"
    return Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share"))) / "punkt"


def validate_local_url(value: str, *, provider: str | None = None) -> str:
    if not isinstance(value, str) or not valid_text(value) or any(char.isspace() or ord(char) < 32 for char in value):
        raise ValueError("Адрес модели не должен содержать пробелы или управляющие символы.")
    p = urlsplit(value)
    if p.scheme != "http" or p.username or p.password or "?" in value or "#" in value:
        raise ValueError("Адрес модели должен быть локальным HTTP URL без пароля, параметров и перенаправлений.")
    try:
        host = ipaddress.ip_address(p.hostname or "")
        port = p.port
    except ValueError as exc:
        raise ValueError("Укажите буквальный локальный IP: 127.0.0.1 или [::1].") from exc
    if not host.is_loopback or not port or not 1 <= port <= 65535:
        raise ValueError("Доступ разрешён только к локальной модели на loopback IP.")
    if p.path.rstrip("/") not in ("", "/v1"):
        raise ValueError("Допустим корневой адрес модели или путь /v1.")
    if provider == "ollama" and p.path.rstrip("/"):
        raise ValueError("Для Ollama укажите корневой адрес без /v1.")
    return value.rstrip("/")


def remote_model_name(name: str) -> bool:
    """Recognise explicit cloud routing names before they enter saved settings."""
    return bool(re.search(r"(?:^|[:/_-])cloud(?:$|[:/_-])|https?://", name, re.I))


@dataclass
class Config:
    data_dir: Path
    max_file_bytes: int = 25 * 1024 * 1024
    max_request_bytes: int = 80 * 1024 * 1024
    max_files: int = 12
    max_documents: int = 500
    queue_size: int = 24
    preview: bool = False
    host: str = "127.0.0.1"
    allow_lan: bool = False

    def __post_init__(self) -> None:
        validate_bind_host(self.host, allow_lan=self.allow_lan, preview=self.preview)

    @classmethod
    def from_env(cls) -> "Config":
        return cls(Path(os.environ.get("PUNKT_DATA_DIR", str(default_data_dir()))).expanduser().resolve(),
                   preview=os.environ.get("PUNKT_PREVIEW") == "1",
                   host=os.environ.get("PUNKT_HOST", "127.0.0.1"),
                   allow_lan=os.environ.get("PUNKT_ALLOW_LAN") == "1")

    def prepare(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.data_dir.chmod(0o700)
        for name in ("documents", "logs", "tmp"):
            (self.data_dir / name).mkdir(mode=0o700, exist_ok=True)

    def legal_path(self) -> Path:
        configured = os.environ.get("PUNKT_LEGAL_PACK")
        return Path(configured).expanduser().resolve() if configured else RESOURCE_DIR / "legal" / "ru_core.json"

    def default_settings(self) -> dict:
        raw_timeout = os.environ.get("PUNKT_LLM_TIMEOUT", "120")
        try:
            timeout = int(raw_timeout)
        except ValueError:
            # Validate only after persisted values have overridden env defaults.
            # A broken default must not make a saved repair unusable.
            timeout = raw_timeout
        return {"provider": os.environ.get("PUNKT_LLM_PROVIDER", "ollama"),
                "base_url": os.environ.get("PUNKT_LLM_URL", "http://127.0.0.1:11434"),
                "model": os.environ.get("PUNKT_LLM_MODEL", "qwen3.5:9b"),
                "timeout": timeout,
                "mode": os.environ.get("PUNKT_MODE", "auto"),
                "ocr_engine": os.environ.get("PUNKT_OCR_ENGINE", "tesseract")}

    def _read_settings(self) -> dict:
        path = self.data_dir / "settings.json"
        value = self.default_settings()
        if path.exists():
            with path.open("rb") as stream:
                raw = stream.read(_MAX_SETTINGS_BYTES + 1)
            if len(raw) > _MAX_SETTINGS_BYTES:
                raise ValueError("Файл настроек слишком большой.")
            saved = json.loads(raw.decode("utf-8"))
            if not isinstance(saved, dict):
                raise ValueError("Файл настроек должен содержать JSON-объект.")
            value.update({key: saved[key] for key in _SETTING_DEFAULTS if key in saved})
        return value

    def settings(self) -> dict:
        """Validated settings for inference; never use editable values for I/O."""
        return self.validate_settings(self._read_settings())

    def editable_settings(self) -> dict:
        """Let users repair legacy/broken settings without disclosing extra keys."""
        try:
            value = self._read_settings()
        except (OSError, ValueError):
            value = self.default_settings()
        else:
            try:
                return self.validate_settings(value)
            except ValueError:
                pass
        safe = dict(_SETTING_DEFAULTS)
        for key, limit in _SETTING_STRING_LIMITS.items():
            candidate = value.get(key)
            if (isinstance(candidate, str) and valid_text(candidate) and 0 < len(candidate) <= limit
                    and not any(ord(char) < 32 for char in candidate)):
                safe[key] = candidate
        timeout = value.get("timeout")
        if isinstance(timeout, int) and not isinstance(timeout, bool) and 10 <= timeout <= MAX_LLM_TIMEOUT:
            safe["timeout"] = timeout
        safe["settings_error"] = ("Настройки модели повреждены или несовместимы. Проверьте провайдер, "
                                  "локальный адрес и имя модели, затем сохраните настройки.")
        return safe

    @staticmethod
    def validate_settings(value: dict) -> dict:
        value = dict(value)
        value.setdefault("ocr_engine", "tesseract")
        if not isinstance(value["ocr_engine"], str) or value["ocr_engine"] not in {"tesseract", "vision"}:
            raise ValueError("Выберите Tesseract или локальную модель для распознавания.")
        if not isinstance(value.get("provider"), str) or value["provider"] not in {"ollama", "openai"}:
            raise ValueError("Поддерживаются локальные Ollama и OpenAI-compatible серверы.")
        if not isinstance(value.get("mode"), str) or value["mode"] not in {"auto", "rules", "llm"}:
            raise ValueError("Неизвестный режим анализа.")
        value["base_url"] = validate_local_url(value.get("base_url", ""), provider=value["provider"])
        if not isinstance(value.get("model"), str):
            raise ValueError("Укажите корректное имя локальной модели.")
        value["model"] = value["model"].strip()
        if not value["model"] or not valid_text(value["model"]) or len(value["model"]) > 200 or any(ord(c) < 32 for c in value["model"]):
            raise ValueError("Укажите корректное имя локальной модели.")
        if remote_model_name(value["model"]):
            raise ValueError("Облачные модели запрещены. Выберите установленную локальную модель.")
        if isinstance(value.get("timeout"), bool) or not isinstance(value.get("timeout"), int) or not 10 <= value["timeout"] <= MAX_LLM_TIMEOUT:
            raise ValueError(f"Тайм-аут должен быть целым числом от 10 до {MAX_LLM_TIMEOUT} секунд.")
        return {k: value[k] for k in ("provider", "base_url", "model", "timeout", "mode", "ocr_engine")}

    def save_settings(self, value: dict) -> dict:
        value = self.validate_settings(value)
        temporary = self.data_dir / "settings.tmp"
        temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.chmod(0o600)
        temporary.replace(self.data_dir / "settings.json")
        return value

