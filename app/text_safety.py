"""Text boundaries shared by the API and human-readable document exporters."""
from __future__ import annotations

import re

# XML 1.0 permits tab, LF and CR, but not other C0 controls or lone
# surrogates. Accepting those in notes can make a later DOCX impossible.
_INVALID_XML_TEXT = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def valid_text(value: str) -> bool:
    return _INVALID_XML_TEXT.search(value) is None


def visible_text(value: str) -> str:
    """Represent legacy/parser-invalid characters visibly; never mutate storage."""
    return _INVALID_XML_TEXT.sub("\ufffd", value)


def export_sections(sections: list[tuple[str, str]]) -> list[tuple[str, str]]:
    cleaned = [(kind, visible_text(value)) for kind, value in sections]
    if cleaned != sections:
        cleaned.append(("text", "В этом экспорте недопустимые управляющие символы заменены знаком �. Исходные сохранённые данные не изменены."))
    return cleaned
