"""Служебные пометки фрагментов («s1», «источник s2») в тексте модели.

Фрагменты уходят в модель под короткими ID s1, s2, …; модель иногда переписывает их в ответ:
«премия не гарантируется (s1)», «согласно источнику s3, …». Человеку они ничего не говорят:
цитаты интерфейс показывает сам. strip_source_marks убирает только ID, которые были в этом
вызове; если такое слово есть в самих фрагментах (марка «S1»), текст не трогает.
"""
from __future__ import annotations

import re
from collections.abc import Iterable

# «источнику s1» → «договору»: падеж берётся у слова «источник».
_CASES = {"": "договор", "а": "договора", "у": "договору", "ом": "договором", "е": "договоре", "и": "договор",
          "ов": "договора", "ам": "договору", "ами": "договором", "ах": "договоре"}
_WORD = r"(?:источник\w*|фрагмент\w*|см\.?)"


def strip_source_marks(text: str, aliases: Iterable[str], support: str = "") -> tuple[str, bool]:
    """(текст без пометок, чист ли он). False: пометка осталась голым словом («как указано в s1»),
    вырезать её, не сломав фразу, нельзя, такой текст человеку не показывают."""
    known = [a for a in aliases if re.fullmatch(r"s\d+", a)]
    if not known:
        return text, True
    # Модель пишет и кириллическую «с1», но это бывает и настоящее «с 1 …»: такую букву берём только в скобках.
    latin = r"(?<![\w.-])(?:" + "|".join(sorted(known, key=len, reverse=True)) + r")(?![\w-]|\.\d)"
    if not re.search(latin.replace("s", "[sс]"), text, re.I) or re.search(latin, support, re.I):
        return text, True
    mark = latin.replace("s", "[sSсС]")
    marks = rf"(?:{_WORD}\s*:?\s*)?{mark}(?:\s*(?:,|;|/|и)\s*(?:{_WORD}\s*)?{mark})*"

    def in_brackets(match: re.Match) -> str:
        """«(источник s5, пункт 6.2)» → «(пункт 6.2)»; в скобках были одни пометки: скобок не остаётся."""
        rest = re.sub(rf"\s*[,;]?\s*{marks}\s*[,;]?\s*", ", ", match[2]).strip(" ,;")
        rest = re.sub(r"\s+(?:в|во|из|по|на)$", "", rest)  # «(пропуск в s5)» → «(пропуск)»
        return f"{match[1]}({rest})" if rest else ""

    text = re.sub(rf"(\s*)[(\[]([^()\[\]]*{mark}[^()\[\]]*)[)\]]", in_brackets, text)

    def named(match: re.Match) -> str:
        word = _CASES.get(match[2].lower(), "договор")
        return word.capitalize() if match[1].isupper() else word

    text = re.sub(rf"\b([Ии])сточник(ами|ах|ам|ом|ов|а|у|е|и|)\s+{latin}(?:\s*(?:,|и)\s*(?:источник\w*\s+)?{latin})*",
                  named, text)
    return text.strip(), not re.search(latin, text)


def drop_marked_sentences(text: str, aliases: Iterable[str], support: str = "") -> str:
    """Для коротких пояснений (почему это риск, вопрос контрагенту): пометки вырезаются, а фраза,
    из которой их не вырезать, выбрасывается целиком."""
    aliases = list(aliases)
    kept = (strip_source_marks(part, aliases, support) for part in re.split(r"(?<=[.!?])\s+(?=[А-ЯЁA-Z«])", text))
    return " ".join(part for part, clean in kept if clean and part)


_SAVED_MARK = re.compile(r"(?<![\w.-])[sс](\d{1,2})(?![\w-]|\.\d)", re.I)


def clean_saved(document: dict) -> dict:
    """Условия и замечания модели без пометок. Разобранное до этой чистки хранит их в базе («s5: 1 месяц»),
    а какие ID были в том вызове, уже неизвестно: берём те, что похожи на пометку и не встречаются в договоре.
    Хранилище не меняется."""
    support = "\n".join(s.get("text", "") for s in document.get("spans", []))

    def clean(item: dict) -> dict:
        changed = {}
        for name in ("value", "note", "explanation", "action"):
            text = item.get(name)
            if (name == "note" and "severity" in item) or not isinstance(text, str):
                continue  # у замечания note пишет сам человек
            aliases = {f"s{number}" for number in _SAVED_MARK.findall(text)}
            aliases -= {a for a in aliases if re.search(rf"(?<![\w.-]){a}(?![\w-]|\.\d)", support, re.I)}
            if aliases:
                changed[name] = (strip_source_marks(text, aliases)[0] if name == "value"
                                 else drop_marked_sentences(text, aliases))
        return {**item, **changed} if changed else item

    return {**document, **{key: [clean(i) if i.get("found_by") == "model" else i for i in document.get(key, [])]
                           for key in ("fields", "findings")}}
