"""Граница вызова модели: что можно отправить в модель и какой ответ принять.

Здесь три защиты, через которые проходит любой вызов модели в v2 (четвёртая, для облака:
cloud_guard.py, разрешение переключателя и потолок расходов):

1. open_data_gate: что облачный провайдер dev_cloud может получить. С 14.12.2026 по
   умолчанию любой документ (облако заменяет локальную модель на время разработки,
   OpenDataRegistry.any_document). Строгий режим (PUNKT_V2_CLOUD_OPEN_DATA_ONLY=1):
   документ уходит, только если КАЖДЫЙ его файл побайтно совпадает с файлом из
   открытых наборов репозитория (data: samples, goszakupki, labor, lease, real, sides, sides_test) или из
   локального списка разрешённых владельцем (cloud_allowlist.txt вне репозитория).
   Сверка по SHA-256 содержимого, а не по имени или пути: переименованный договор не пройдёт.
2. accept_structured_reply: ответ модели принимается, только если он не обрезан,
   не пуст, не отказ, без лишних вызовов инструментов и разобран по схеме.
   Иначе ModelBoundaryError, и граф уходит в извлечение без модели.
3. StructuredModel: единый интерфейс модели для графа. Граф не знает,
   Ollama это, облако или заглушка в тестах.

Адаптеры ChatOllama и ChatOpenAI: punkt_v2/models.py.
"""
from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol, get_args

from pydantic import BaseModel, ValidationError

from .settings import Provider

ROOT = Path(__file__).resolve().parents[1]
OPEN_DATA_DIRS = tuple(ROOT / "data" / name for name in ("samples", "goszakupki", "labor", "lease", "real", "sides", "sides_test", "second_side", "holdout_final"))


class ModelBoundaryError(RuntimeError):
    """Ответ модели не принят. code без текста договора: его можно писать в трассу.

    retryable=True: ошибка формы (схема, JSON), один повтор имеет смысл.
    retryable=False: обрезание, отказ, сеть; повтор не поможет, сразу извлечение.
    hint: что именно не сошлось со схемой. Только для повторного запроса той же модели (retry_note), в журнал не писать.
    """

    def __init__(self, code: str, *, retryable: bool = False, hint: str = ""):
        super().__init__(code)
        self.code = code
        self.retryable = retryable
        self.hint = hint


def schema_hint(error: object) -> str:
    """Ошибки формы словами Pydantic: поле и причина, без самого ответа модели."""
    if error is not None and not isinstance(error, ValidationError):  # LangChain оборачивает ошибку схемы в свою
        error = getattr(error, "__cause__", None) or getattr(error, "__context__", None)
    if not isinstance(error, ValidationError):
        return ""
    found = error.errors(include_url=False, include_context=False, include_input=False)
    return "; ".join(f"{'.'.join(map(str, e['loc'])) or 'ответ'}: {e['msg']}" for e in found[:5])[:600]


def retry_note(hint: str = "") -> str:
    """Приписка к запросу при повторе после ответа не по схеме."""
    return ("\nПредыдущий ответ не прошёл проверку схемы" + (f" ({hint})" if hint else "")
            + ". Верни ответ строго по схеме.")


# Облако остановлено не сбоем, а решением: человек переключил модель или кончился потолок расходов
# (cloud_guard.py). Повторять такой вызов нельзя, а человеку надо сказать, что произошло.
MODE_CHANGED = "mode_changed"
CLOUD_LIMIT = "cloud_limit"
LEDGER_ERROR = "cloud_ledger_error"
STOP_REASONS = {MODE_CHANGED: "Модель переключили", CLOUD_LIMIT: "Потолок расходов на облако достигнут",
                LEDGER_ERROR: "Не удалось записать расход на облако"}


class CloudNotAllowed(PermissionError):
    """Документ не из открытого набора: в облачную модель его отправлять нельзя."""


class StructuredModel(Protocol):
    """Что граф ждёт от модели: заполнить Pydantic-схему по промпту."""

    provider: Provider | Literal["stub"]
    name: str

    def answer(self, schema: type[BaseModel], system: str, prompt: str) -> BaseModel:
        """Вернуть экземпляр schema или поднять ModelBoundaryError."""
        ...


# --- 1. Облако только для открытых данных -------------------------------------

def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


_ALLOW_LINE = re.compile(r"([0-9a-fA-F]{64})(?:\s+.*)?")


def read_allowlist(path: Path | None) -> frozenset[str]:
    """Хэши из списка: строка `sha256 комментарий`, пустые строки и `#` пропускаются.
    Нет файла: пустой список (облаку только открытые наборы). Строка не по формату:
    ValueError с номером строки, чтобы ошибка в списке не прошла молча."""
    if path is None or not path.is_file():
        return frozenset()
    found = set()
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = _ALLOW_LINE.fullmatch(line)
        if not match:
            raise ValueError(f"{path}: строка {number} не начинается с SHA-256 (64 hex).")
        found.add(match.group(1).lower())
    return frozenset(found)


@dataclass(frozen=True)
class OpenDataRegistry:
    """Хэши файлов, которые можно отдавать облачной модели. Собирается один раз при старте.

    hashes: открытые наборы репозитория + локальный список владельца;
    allowlisted: сколько хэшей пришло из локального списка (для /api/health);
    any_document: облаку можно любой документ, hashes не сверяются (Settings.cloud_open_data_only=False).
    """

    hashes: frozenset[str]
    allowlisted: int = 0
    any_document: bool = False

    @classmethod
    def from_dirs(cls, directories: Iterable[Path] = OPEN_DATA_DIRS,
                  allowlist: Path | None = None, any_document: bool = False) -> "OpenDataRegistry":
        found = set()
        for directory in directories:
            if directory.is_dir():
                found.update(sha256_file(path) for path in directory.rglob("*") if path.is_file())
        allowed = read_allowlist(allowlist)
        return cls(frozenset(found | allowed), len(allowed), any_document)


def open_data_gate(provider: Provider, file_hashes: Sequence[str], registry: OpenDataRegistry) -> None:
    """Пропустить документ к провайдеру или поднять CloudNotAllowed.

    ollama: локальная модель, пропускаем любой документ.
    dev_cloud: с registry.any_document пропускаем любой; иначе только если у документа
    есть файлы и каждый из них есть в открытых наборах. Пустой список файлов тоже отказ.
    """
    if provider == "ollama":
        return
    if provider != "dev_cloud":
        raise CloudNotAllowed("unknown_provider")
    if registry.any_document:
        return
    if not file_hashes or any(value not in registry.hashes for value in file_hashes):
        raise CloudNotAllowed("document_not_in_open_datasets")


# --- 2. Какой ответ модели принять --------------------------------------------

_TRUNCATED = {"length", "max_tokens"}


def accept_structured_reply(result: dict[str, Any], *,
                            method: Literal["json_schema", "function_calling"]) -> BaseModel:
    """Проверить ответ with_structured_output(..., include_raw=True).

    result = {"raw": AIMessage, "parsed": схема или None, "parsing_error": исключение или None}.
    Правила перенесены из app/llm.py:LocalLLM._completion: обрезанный ответ,
    отказ и неожиданный вызов инструмента не принимаются никогда.
    """
    raw = result.get("raw")
    if raw is None:
        raise ModelBoundaryError("model_no_raw_message")
    metadata = getattr(raw, "response_metadata", None) or {}
    # Ollama кладёт причину в done_reason, OpenAI-совместимые серверы в finish_reason.
    reason = metadata.get("done_reason") or metadata.get("finish_reason")
    if reason in _TRUNCATED:
        raise ModelBoundaryError("model_output_truncated")
    # Отказ: поле refusal (OpenAI) или ответ, остановленный фильтром содержания.
    if reason == "content_filter" or (getattr(raw, "additional_kwargs", None) or {}).get("refusal"):
        raise ModelBoundaryError("model_refusal")
    tool_calls = getattr(raw, "tool_calls", None) or []
    # В режиме function_calling ответ по схеме и есть ровно один вызов инструмента;
    # в json_schema любой вызов инструмента означает, что модель ушла не туда.
    if method == "json_schema" and tool_calls:
        raise ModelBoundaryError("model_unexpected_tool_call")
    if method == "function_calling" and len(tool_calls) != 1:
        raise ModelBoundaryError("model_unexpected_tool_call")
    if result.get("parsing_error") is not None or result.get("parsed") is None:
        raise ModelBoundaryError("model_schema_invalid", retryable=True, hint=schema_hint(result.get("parsing_error")))
    return result["parsed"]


def told_limit(**limit: int) -> dict[str, Any]:
    """Предел поля (maxItems, maxLength), о котором модель знает из схемы, но за который ответ не бракуется.

    Строгий max_length отклонял весь ответ на группу условий, и повтор не помогал. ID всё равно
    из Literal, а текст сверяет код. JSON-схема в запросе та же, что с max_length."""
    return {"json_schema_extra": dict(limit)}


# --- 3. Заглушка модели для тестов и каркаса (без сети) ------------------------

def schema_source_aliases(schema: type[BaseModel]) -> tuple[str, ...]:
    """Достать допустимые ID фрагментов из поля source_ids: list[Literal[...]]."""
    (alias_type,) = get_args(schema.model_fields["source_ids"].annotation)
    return get_args(alias_type)


class StubModel:
    """Модель-заглушка: отвечает по сценарию, сеть не трогает.

    replies: очередь ответов. Элемент dict заполняет схему (source_ids можно
    не задавать: возьмём первый найденный фрагмент), исключение поднимается
    как ответ модели. Пустая очередь: ответ по первому фрагменту.
    """

    provider = "stub"
    name = "stub"

    def __init__(self, replies: Sequence[dict | Exception] = ()):
        self.replies = list(replies)
        self.calls: list[str] = []

    def answer(self, schema: type[BaseModel], system: str, prompt: str) -> BaseModel:
        self.calls.append(prompt)
        reply = self.replies.pop(0) if self.replies else {}
        if isinstance(reply, Exception):
            raise reply
        if "source_ids" not in schema.model_fields:  # расчёт (calculator.py): ответ целиком из сценария
            return schema.model_validate(reply)
        aliases = schema_source_aliases(schema)
        values = {"source_ids": [aliases[0]], "status": "answered", "needs_calculation": False,
                  "answer": "Ответ дан по найденному фрагменту договора.", **reply}
        return schema.model_validate({k: v for k, v in values.items() if k in schema.model_fields or k in reply})
