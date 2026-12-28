"""Local Russian lexical retrieval and lossless document windows.

No external embedding service is used. The intentionally small suffix stemmer
and synonym groups are a transparent baseline, not a full Russian morphology
model. Analysis windows cover every character; Q&A uses ranked sources.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from typing import Iterable

_STOP = set("а и в во на по для к ко из от до с со у за не ни то что как ли же бы или это этот эта эти тот там где когда мне я мы вы он она они мой договор документ пункт условия какой какая какие чем о об при есть будет быть все его ее их еще под над также между стороны сторона настоящего настоящему настоящим".split())
_SUFFIX = re.compile(r"(?:иями|ями|ами|ого|ему|ому|ими|ыми|иях|ах|ях|ение|ения|ений|анию|ании|ость|ости|овать|овать|ются|ется|ются|ются|ить|ать|ять|ешь|ете|ем|ет|ют|ят|ов|ев|ей|ий|ый|ой|ая|яя|ое|ее|ые|ие|ую|юю|ом|ым|им|ам|ям|а|я|ы|и|у|ю|о|е)$")
_GROUPS = [
    "зарплата оклад заработная плата вознаграждение оплата доход деньги выплата получать заработок salary",
    "премия премирование бонус стимулирующая переменная гарантированная",
    "цена стоимость сумма бюджет рубль платеж",
    "расторжение расторгнуть отказ отказаться уволиться увольнение прекращение прекратить уход выйти",
    "неустойка штраф пеня ответственность санкция просрочка нарушение",
    "срок дата длительность окончание начало действие когда",
    "пролонгация автопролонгация продление продлить автоматически",
    "подсудность суд споры арбитраж юрисдикция",
    "приложение положение регламент локальный акт приложен отсутствует",
    "испытание испытательный probation",
    "аренда арендатор арендодатель помещение залог депозит",
    "поставка поставщик покупатель товар количество качество доставка",
    "услуга исполнитель заказчик работа результат акт приемка",
    "работник сотрудник работодатель должность трудовой",
    "изменение изменить односторонний согласование согласие",
    "обязанность обязан обязуется обязательство должен",
    "график режим время часы рабочий день отпуск выходной",
]


# Латинские буквы, неотличимые на вид от русских: «аpенда», «договоp» в официальных формах Мурманска.
_LOOKALIKE = str.maketrans("ABCEHKMOPTXYaceopxyk", "АВСЕНКМОРТХУасеорхук")
_MIXED_WORD = re.compile(r"[A-Za-zА-Яа-яЁё]*(?:[A-Za-z][А-Яа-яЁё]|[А-Яа-яЁё][A-Za-z])[A-Za-zА-Яа-яЁё]*")


def fold_lookalikes(text: str) -> str:
    """Латинские двойники внутри русских слов заменены на русские буквы, длина текста та же.

    Только для поиска, сопоставления и промпта: цитата показывается как в файле. Не меняются чисто
    латинские слова и слова, где латинский кусок настоящий: в нём три буквы подряд («HTTPсервер»)
    или есть буква без двойника («wifiроутер»)."""
    def fold(match: re.Match) -> str:
        word = match[0].translate(_LOOKALIKE)
        return match[0] if re.search(r"[A-Za-z]", word) or re.search(r"[A-Za-z]{3}", match[0]) else word
    return _MIXED_WORD.sub(fold, text)


def strip_invisible(text: str) -> str:
    """Только для проверок: исходный текст и позиции цитат остаются прежними."""
    return "".join(ch for ch in text if unicodedata.category(ch) != "Cf" and ch not in "\u034f\u115f\u1160\u3164\uffa0")


def normalise(text: str) -> str:
    return " ".join(fold_lookalikes(unicodedata.normalize("NFKC", strip_invisible(text))).lower().replace("ё", "е").split())


def _stem(word: str) -> str:
    if len(word) < 5 or not re.fullmatch(r"[а-я]+", word):
        return word
    result = _SUFFIX.sub("", word)
    return result if len(result) >= 3 else word


def tokens(text: str) -> list[str]:
    return [_stem(w) for w in re.findall(r"[a-zа-я]+|\d+(?:[.,]\d+)*", normalise(text)) if w not in _STOP]


_TOKEN_GROUPS = [set(tokens(group)) for group in _GROUPS]


def search_spans(spans: Iterable[dict], query: str, limit: int = 6) -> list[dict]:
    material = [s for s in spans if s.get("text", "").strip()]
    q_tokens = set(tokens(query))
    if not material or not q_tokens:
        return []
    expanded = set(q_tokens)
    for group in _TOKEN_GROUPS:
        if q_tokens & group:
            expanded |= group
    bags = [Counter(tokens(s["text"])) for s in material]
    frequencies = Counter(token for bag in bags for token in bag)
    average = sum(sum(b.values()) for b in bags) / max(1, len(bags))
    clause_query = re.search(r"(?:пункт(?:а|е)?|п\.)\s*(\d+(?:\.\d+)*)", normalise(query))
    results = []
    for index, (span, bag) in enumerate(zip(material, bags)):
        length, score = sum(bag.values()), 0.0
        matched = set(bag) & expanded
        for term in matched:
            frequency = bag[term]
            idf = math.log(1 + (len(bags) - frequencies[term] + 0.5) / (frequencies[term] + 0.5))
            boost = 1.0 if term in q_tokens else 0.35
            score += boost * idf * frequency * 2.2 / (frequency + 1.2 * (0.25 + 0.75 * length / max(1.0, average)))
        if clause_query and str(span.get("clause", "")).strip(". ") == clause_query.group(1):
            score += 8.0
        if score > 0:
            results.append({"span": span, "score": round(score, 6), "matched_terms": sorted(matched), "index": index})
    results.sort(key=lambda item: (-item["score"], item["index"]))
    return results[:max(0, min(limit, 40))]


def retrieve_spans(spans: list[dict], query: str, limit: int = 6, max_chars: int = 18000) -> list[dict]:
    ranked = search_spans(spans, query, limit)
    chosen, length, seen = [], 0, set()
    for result in ranked:
        span = result["span"]
        if length + len(span["text"]) > max_chars and chosen:
            continue
        if len(span["text"]) > max_chars:
            # A long source is kept exact. Callers can window it, but must never
            # fabricate a citation from a truncated value.
            continue
        chosen.append(span)
        seen.add(span["id"])
        length += len(span["text"])
    # Add short context immediately adjoining selected paragraphs in the same
    # source file. Ranking still determines the main sources.
    by_id = {s["id"]: i for i, s in enumerate(spans)}
    for span in list(chosen):
        index = by_id[span["id"]]
        for other_index in (index - 1, index + 1):
            if 0 <= other_index < len(spans):
                other = spans[other_index]
                if (other["id"] not in seen and other.get("file_id") == span.get("file_id")
                        and len(other["text"]) < 1000 and length + len(other["text"]) <= max_chars
                        and len(chosen) < limit + 2):
                    chosen.append(other)
                    seen.add(other["id"])
                    length += len(other["text"])
    return chosen


def document_windows(spans: list[dict], max_chars: int = 12000, max_sources: int = 48) -> list[list[dict]]:
    """Partition all text without silently dropping long paragraphs or tails.

    Chunk offsets refer to the original source text; citations always resolve
    through the original SourceSpan. Repeated IDs are expected only when a
    paragraph itself spans more than one processing window.
    """
    if max_chars < 256 or max_sources < 1:
        raise ValueError("window_too_small")
    windows, window, size = [], [], 0
    for span in spans:
        text = span.get("text", "")
        start = 0
        while start < len(text):
            if len(window) >= max_sources:
                windows.append(window)
                window, size = [], 0
            capacity = max_chars - size
            if capacity < 128 and window:
                windows.append(window)
                window, size, capacity = [], 0, max_chars
            end = min(len(text), start + capacity)
            if end < len(text):
                split = text.rfind(" ", start + max(1, capacity // 2), end)
                if split > start:
                    end = split + 1
            fragment = {"id": span["id"], "text": text[start:end],
                        "start": start, "end": end, "clause": span.get("clause", ""),
                        "page": span.get("page", 1), "file_name": span.get("file_name", ""),
                        "quality": span.get("quality", "normal"), "revision": span.get("revision", 1)}
            window.append(fragment)
            size += end - start
            start = end
            if size >= max_chars:
                windows.append(window)
                window, size = [], 0
    if window:
        windows.append(window)
    return windows
