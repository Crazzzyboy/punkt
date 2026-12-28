"""Тип договора и названия сторон, когда код их не узнал: короткие вызовы модели по началу договора.

Тип. Название договора («договор аренды») код узнаёт сам (app/analysis.py), а выбранный человеком тип не меняет никто.
Иначе тип говорит модель: jobs.py зовёт её до правил, поэтому условия и замечания сразу строятся для верного типа. Нет
модели или ответ негоден: тип остаётся тем, что насчитал код.

Названия сторон («Автошкола», «Ученица») нужны перепроверке кнопки «Поискать ещё» (more_risks.py): в договоре, где нет слов
«заказчик» и «исполнитель», модель путала, кто из сторон кто. Обычные названия есть: спрашивать нечего (usual_names).
Это отдельный вопрос: спрошенные заодно с типом, стороны менялись местами в тех самых договорах, где названия необычные.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, create_model

from app.analysis import normalise, titled_profile, _other_paper

from .risks import BOTH, NOBODY, SIDE_WORDS, SIDES

PROMPT_VERSION = "kind-v1"
KEY = "_kind"        # {"by": "model" или "words", "profile"}; нет записи: тип назван в договоре или выбран человеком
TEXT_CHARS = 3_000   # начало договора: предмет и стороны стоят там
NAME_CHARS = 60
OTHER = "другой"

# Чем типы отличаются: модель выбирает по сути договора, а не по словам.
KINDS = {
    "employment": ("трудовой", "человека нанимают на работу и платят ему зарплату"),
    "services": ("услуги", "одна сторона за плату что-то делает для другой, и вещи в итоге не остаётся: учит, лечит, советует, обслуживает"),
    "supply": ("поставка или купля-продажа", "товар за плату переходит в собственность покупателя"),
    "lease": ("аренда или наём", "вещь или помещение дают во временное пользование за плату"),
    "works": ("подряд", "по заказу за плату делают, строят или чинят вещь и сдают готовый результат"),
}
OTHER_KIND = ("любой другой договор (заём, кредит, хранение, перевозка, страхование, посредничество, бесплатное пользование, совместная "
              "работа) или бумага, которая не договор: приказ, акт, письмо")
ROLES = {"employee": "кто работает и получает зарплату", "employer": "кто нанимает и платит зарплату",
         "client": "кто заказывает и платит", "provider": "кто выполняет и получает плату",
         "buyer": "кто покупает и платит", "seller": "кто продаёт",
         "tenant": "кто снимает и платит", "landlord": "кто сдаёт и получает плату"}


def contract_text(spans: Sequence[dict]) -> str:
    """Текст договоров комплекта без приказов и актов. spans: только то, что можно показать модели (more_risks.readable)."""
    files: dict[str, list[str]] = {}
    for span in spans:
        files.setdefault(str(span.get("file_id", "")), []).append(span["text"])
    texts = ("\n".join(parts) for parts in files.values())
    return "\n".join(text for text in texts if not _other_paper(normalise(text)))


def unknown(document: dict) -> bool:
    """Тип назвал не человек и не сам договор, и модель о нём ещё не говорила."""
    saved = document.get(KEY) or {}
    guessed = document["profile"] == "auto" or (saved.get("by") == "words" and saved.get("profile") == document["profile"])
    return guessed and titled_profile(document["spans"]) is None


def usual_names(profile: str, text: str) -> bool:
    """Обе стороны хоть раз названы обычными для типа словами."""
    return all(re.search(rf"\b(?:{'|'.join(w.rstrip('ь') for w in words)})\w{{0,3}}\b", text, re.I) for words in SIDE_WORDS[profile])


def kind_request(text: str) -> tuple[type[BaseModel], str]:
    """Какой это тип: (схема, запрос)."""
    lines = [f"- {title}: {about}." for title, about in KINDS.values()]
    prompt = (f"Начало договора:\n{text[:TEXT_CHARS]}\n\nОпредели тип договора по тому, что стороны на самом деле делают, а не по отдельным словам. "
              "Типы:\n" + "\n".join(lines) + f"\n- {OTHER}: {OTHER_KIND}.\nЕсли ни один из первых пяти типов не подходит точно, это «{OTHER}».")
    return create_model(
        "Kind", __config__=ConfigDict(extra="forbid"),
        subject=(str, Field(description="Одним предложением: что по этому тексту одна сторона делает или передаёт другой и за что платят.")),
        kind=(Literal[(*(title for title, _ in KINDS.values()), OTHER)], Field(description="Тип по subject.")),
    ), prompt


def names_request(text: str, sides: Sequence[str], codes: Sequence[str]) -> tuple[type[BaseModel], str]:
    """Как стороны названы в самом договоре: (схема, запрос)."""
    (a, b), (x, y) = sides, (ROLES[code] for code in codes)

    def named(who: str, role: str):
        return str, Field(description=f"Как договор называет сторону «{who}» ({role}): одно слово, в именительном падеже, как в договоре.")
    return create_model("Names", __config__=ConfigDict(extra="forbid"), first=named(a, x), second=named(b, y)), (
        f"Начало договора:\n{text[:TEXT_CHARS]}\n\nОдна сторона: {a}, {x}. Другая сторона: {b}, {y}. "
        "Найди, какими словами договор называет каждую из них.")


def profile_of(reply: BaseModel) -> str:
    """Код типа из ответа на kind_request."""
    return next((code for code, (title, _) in KINDS.items() if title == reply.kind), "other")


def names_of(reply: BaseModel, text: str) -> list[str]:
    """Названия сторон в порядке SIDES. Пусто, если хоть одного нет в договоре дословно или они совпали."""
    names = [" ".join(name.split()).strip(" «»\".,") for name in (reply.first, reply.second)]
    known = all(name and len(name) <= NAME_CHARS and name.lower() not in (BOTH, NOBODY)
                and re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.I) for name in names)
    return names if known and names[0].lower() != names[1].lower() else []


def side_for(profile: str, party: str) -> str:
    """Выбранная сторона при новом типе: своя остаётся, чужая заменяется первой стороной типа."""
    sides = SIDES.get(profile, ())
    return party if party in (*sides, "neutral") else sides[0] if sides else "neutral"
