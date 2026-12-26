"""Keep source-reading limits separate from coverage of extracted model input."""
from __future__ import annotations

import hashlib


def ocr_text_reviewed(span: dict) -> bool:
    """A human review applies only to the exact current text revision."""
    review = span.get("_ocr_review") or {}
    return (review.get("revision") == span.get("revision")
            and review.get("text_sha256") == hashlib.sha256(str(span.get("text") or "").encode()).hexdigest())


def ocr_unconfirmed(span: dict) -> bool:
    """Неуверенное распознавание, которое человек ещё не подтвердил."""
    return span.get("quality") == "needs_review" and not ocr_text_reviewed(span)


def confirmed_view(spans: list[dict]) -> list[dict]:
    """Подтверждённый человеком текст скана идёт дальше как обычный (quality=reviewed).

    Правила app/analysis.py, ответы, условия и риски смотрят только на quality. Подтверждение
    (_ocr_review) привязано к ревизии и хэшу текста (app/source_coverage.py):
    другой текст фрагмента снова считается неподтверждённым.
    """
    return [{**s, "quality": "reviewed"} if s.get("quality") == "needs_review" and ocr_text_reviewed(s) else s
            for s in spans]


def source_reading_state(document: dict) -> dict:
    """True means no known parser omission, not perfect OCR or legal coverage.

    Old saved files have no structured completeness marker. Preserve their
    text/corrections and expose that uncertainty instead of re-parsing them
    implicitly or claiming that a complete model window covers the original.
    """
    complete, warnings, limitations = True, [], []
    for file in document.get("files", []):
        label = str(file.get("name") or "Документ")
        warnings.extend(f"{label}: {warning}" for warning in file.get("warnings", []) if warning)
        if file.get("source_complete") is False:
            complete = False
            limitations.append({"file_id": file.get("id"), "codes": file.get("source_limitations") or ["known_omission"]})
            warnings.append(f"{label}: анализ исходного файла неполный; проверены только извлечённые фрагменты.")
        elif file.get("source_complete") is not True:
            complete = False
            limitations.append({"file_id": file.get("id"), "codes": ["legacy_completeness_unknown"]})
            warnings.append(f"{label}: сохранённый результат чтения не содержит отметки полноты. Проверьте исходный документ; полнота его анализа не подтверждена.")
    return {"complete": complete, "warnings": list(dict.fromkeys(warnings)), "limitations": limitations}


def review_warnings(document: dict) -> list[str]:
    return list(dict.fromkeys([*document.get("analysis", {}).get("warnings", []), *source_reading_state(document)["warnings"]]))


def present_source_coverage(document: dict) -> dict:
    """One non-mutating reading-status projection for list, detail and export.

    Saved legacy records retain their exact text and metadata; their public
    presentation must still make unknown source coverage visible consistently.
    """
    result = {**document}
    reading = source_reading_state(document)
    analysis = {**document.get("analysis", {})}
    analysis.update(
        warnings=review_warnings(document),
        source_reading_complete=reading["complete"],
        source_limitations=reading["limitations"],
        semantic_extracted_text_complete=bool(analysis.get("semantic_extracted_text_complete", analysis.get("semantic_full_document"))),
        semantic_full_document=bool(analysis.get("semantic_full_document")) and reading["complete"],
    )
    result["analysis"] = analysis
    if result.get("status") == "ready" and not reading["complete"]:
        result.update(status="partial", stage="Готово с ограничениями чтения исходника")
    return result
