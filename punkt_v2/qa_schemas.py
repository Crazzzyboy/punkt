"""Pydantic-схемы вопроса: что заполняет модель и что получает интерфейс.

Главное правило: модель выбирает только ID найденных фрагментов. Текст цитаты,
номер пункта, страницу и имя файла подставляет код из хранилища (app/analysis.py:
_citation), поэтому модель не может «придумать» цитату или адрес.
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, create_model

from .model_boundary import told_limit


def make_answer_schema(source_aliases: Sequence[str]) -> type[BaseModel]:
    """Схема ответа модели, собранная под конкретный вопрос.

    source_aliases: короткие ID найденных фрагментов (s1, s2, …). Они становятся
    Literal, то есть JSON-схема для модели содержит enum ровно из этих ID:
    сослаться на фрагмент, которого нет в выдаче поиска, нельзя ни при генерации,
    ни при проверке Pydantic. Приём из ДЗ 2 (create_model + Literal[tuple(...)]).

    Порядок полей задаёт порядок рассуждения (schema-guided reasoning, лекция 4):
    сначала модель выбирает опору, потом вердикт, потом пишет текст.
    """
    if not source_aliases:
        raise ValueError("Без найденных фрагментов модель не вызывают.")
    alias = Literal[tuple(source_aliases)]
    return create_model(
        "ContractAnswer",
        __config__=ConfigDict(extra="forbid"),
        source_ids=(list[alias], Field(
            **told_limit(maxItems=8),
            description="ID фрагментов, на которые опирается ответ. Только из списка источников.")),
        status=(Literal["answered", "partial", "not_found"], Field(
            description="answered: ответ есть в фрагментах; partial: ответ неполный; "
                        "not_found: в фрагментах ответа нет (это честный отказ, не ошибка).")),
        needs_calculation=(bool, Field(
            description="true: спросили «сколько», «какая сумма», «какая доля», готовым это число в источниках не стоит, но его можно "
                        "получить из двух или больше чисел источников и вопроса. Считает программа. "
                        "false: ответ стоит в источнике готовым, спросили не о числе или чисел не хватает.")),
        answer=(str, Field(
            **told_limit(maxLength=2500),
            description="Ответ своими словами без цитат, ссылок и номеров пунктов: их покажет интерфейс.")),
    )


class Citation(BaseModel):
    """Цитата в ответе. Все поля берутся из хранилища по source_id, не от модели."""

    model_config = ConfigDict(extra="allow")

    source_id: str
    text: str
    clause: str
    page: int
    file_name: str


class Answer(BaseModel):
    """Ответ на POST /api/documents/{id}/ask.

    mode: llm (модель ответила и прошла проверку кодом), extractive (модели нет
    или ответ не прошёл проверку: показаны найденные фрагменты),
    unavailable (в договоре ничего подходящего не нашлось).
    """

    model_config = ConfigDict(extra="allow")

    id: str
    question: str
    answer: str
    citations: list[Citation]
    mode: Literal["llm", "extractive", "unavailable"]
    limitations: list[str]
