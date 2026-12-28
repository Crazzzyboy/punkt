"""Проверка пересказанного значения условия целиком, как в fields.py: числа, правовые слова, оговорки сумм."""
from app.analysis import _monetary_claims_supported
from punkt_v2.legal_words import legal_words_supported
from punkt_v2.number_check import answer_text_safe


def condition_text_supported(text: str, support: str) -> bool:
    return answer_text_safe(text, support) and legal_words_supported(text, support) and _monetary_claims_supported(text, support)
