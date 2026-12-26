"""Список правок Word «было / стало» для страницы и отчёта. Только код, без модели.

Читается разметка DOCX до accept_changes (app/parsing.py): потом удалённого текста уже нет. В текст договора
список не попадает, поэтому поиск, условия, риски и модель удалённого не видят.

Абзац разбирается на куски с пометкой, откуда они:
  k было и осталось, d удалено, a добавлено, m отсюда переместили, M сюда переместили, x вставлено и тут же удалено.
Правка показывается целыми словами: «10» → «100», а не «добавлено 0». Что это перечень, а не оценка, говорит страница.
"""
from __future__ import annotations

import re
import zipfile
from bisect import bisect_left

from .parsing import _CLAUSE, _M, _W

MAX_EDITS = 300        # сколько правок хранить; сколько их всего, хранится числом
MAX_EDIT_CHARS = 1000  # сколько знаков «было» и «стало» хранить
AROUND = 30            # сколько знаков рядом с правкой нужно, чтобы найти её место в договоре
NOTE_PARTS = {"word/footnotes.xml": "footnote", "word/endnotes.xml": "endnote"}

_MARKS = {_W + "ins": "a", _W + "del": "d", _W + "moveFrom": "m", _W + "moveTo": "M"}
_INSIDE = {"k": {}, "a": {"a": "a", "d": "x", "m": "x"}, "d": dict.fromkeys("admM", "d"),
           "m": dict.fromkeys("admM", "m"), "M": {"a": "a", "d": "d", "m": "x"}, "x": dict.fromkeys("admM", "x")}
# Оформление, а также рамки и формулы: их текст Пункт не читает и говорит об этом отдельно.
_SKIP = {_W + name for name in ("pPr", "rPr", "tblPr", "tblGrid", "trPr", "tcPr", "sdtPr", "sdtEndPr", "sectPr",
                                "txbxContent", "pict", "object")}
_SPACES = {_W + "tab": "\t", _W + "br": "\n", _W + "cr": "\n"}
_HYPHENS = {_W + "noBreakHyphen": "\u2011", _W + "softHyphen": "\u00ad"}


def squash(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _visible(text: str) -> str:
    """Без пробелов, мягких переносов и невидимых знаков: LibreOffice ставит такой в пустую вставленную строку."""
    return re.sub(r"[\s\u00ad\u200b-\u200d\u2060\ufeff]+", "", text)


def _shown(text: str) -> str:
    text = " ".join(text.replace("\u00ad", "").split())
    return text if len(text) <= MAX_EDIT_CHARS else text[:MAX_EDIT_CHARS].rstrip() + "…"


def _number(text: str) -> str:
    found = _CLAUSE.match(text)
    return (found[1] or found[2]) if found else ""


class _Reader:
    """Правки одной части файла (текст договора или сноска) по порядку."""

    def __init__(self, moves: dict[str, set], place: str = ""):
        self.moves, self.place = moves, place
        self.edits: list[dict] = []
        self.links: dict[tuple, str] = {}  # ссылки на сноски: что стало со ссылкой, то и со сноской
        self.moving = {"m": None, "M": None}  # имя перемещения, внутри которого мы сейчас
        self.position, self.tail = 0, ""  # сколько знаков без пробелов уже осталось в договоре и последние из них
        self.stream: list[tuple] = []  # абзац с правками; несколько, если правка захватила знак абзаца
        self.whole: list[dict] = []    # подряд идущие целиком удалённые и добавленные абзацы и строки

    # --- Обход разметки -----------------------------------------------------------

    def inside(self, node, flag: str) -> str:
        """Пометка текста внутри правки. Перемещение без второй половины становится удалением или вставкой."""
        mark = _MARKS[node.tag]
        if mark in "mM" and self.moving[mark] not in self.moves["M" if mark == "m" else "m"]:
            mark = "d" if mark == "m" else "a"
        return _INSIDE[flag].get(mark, mark)

    def range_edge(self, node) -> bool:
        for mark, name in (("m", "moveFromRange"), ("M", "moveToRange")):
            if node.tag == _W + name + "Start":
                self.moving[mark] = node.get(_W + "name")
            elif node.tag == _W + name + "End":
                self.moving[mark] = None
            else:
                continue
            return True
        return False

    def blocks(self, parent, flag: str = "k", author: str = "") -> None:
        for node in parent:
            if self.range_edge(node):
                continue
            if node.tag == _W + "p":
                self.paragraph(node, flag, author)
            elif node.tag == _W + "tbl":
                self.close()
                for row in node.iter(_W + "tr"):
                    if next(row.iterancestors(_W + "tbl")) is node:  # строки вложенной таблицы читает её ячейка
                        self.row(row, flag, author)
                self.close()
            elif node.tag in _MARKS:
                self.blocks(node, self.inside(node, flag), node.get(_W + "author") or author)
            elif node.tag in (_W + "sdt", _W + "sdtContent", _W + "customXml", _W + "smartTag"):
                self.blocks(node, flag, author)

    def pieces(self, parent, flag: str, author: str, found: list) -> list[tuple]:
        """Текст абзаца кусками (пометка, текст, автор)."""
        for node in parent:
            if not isinstance(node.tag, str) or node.tag in _SKIP or node.tag.startswith(_M) or node.tag.endswith("}AlternateContent"):
                continue
            if self.range_edge(node):
                continue
            if node.tag in (_W + "t", _W + "delText"):
                found.append((flag, node.text or "", author))
            elif node.tag in _SPACES or node.tag in _HYPHENS:
                found.append((flag, _SPACES.get(node.tag) or _HYPHENS[node.tag], author))
            elif node.tag in (_W + "footnoteReference", _W + "endnoteReference"):
                self.links[node.tag.removeprefix(_W).removesuffix("Reference"), node.get(_W + "id")] = (flag, author)
            elif node.tag in _MARKS:
                self.pieces(node, self.inside(node, flag), node.get(_W + "author") or author, found)
            else:
                self.pieces(node, flag, author, found)
        return found

    def own_mark(self, holder, flag: str, author: str) -> tuple[str, str]:
        """Что стало с самим знаком абзаца или строкой таблицы: отметка лежит в её свойствах."""
        for node in holder if holder is not None else ():
            if node.tag in _MARKS:
                flag, author = self.inside(node, flag), node.get(_W + "author") or author
        return flag, author

    def paragraph(self, node, flag: str, author: str) -> None:
        pieces = [p for p in self.pieces(node, flag, author, []) if p[0] not in "mx"]
        mark, mark_author = self.own_mark(node.find(f"{_W}pPr/{_W}rPr"), flag, author)
        if self.unit(pieces):
            return
        if any(text.strip() for _, text, _ in pieces):  # пустой абзац не разрывает удалённое и добавленное вместо него
            self.close_whole()
        self.stream += pieces
        if mark in "ad":  # абзацы слили или разделили: правка может продолжаться в следующем
            self.stream.append((mark, "\n", mark_author))
        else:
            self.close_stream()

    def row(self, node, flag: str, author: str) -> None:
        flag, author = self.own_mark(node.find(_W + "trPr"), flag, author)
        cells = [cell for cell in node.iter(_W + "tc") if next(cell.iterancestors(_W + "tr")) is node]
        if flag in "ad":
            texts = [["".join(p[1] for p in self.pieces(p, flag, author, []) if p[0] == flag) for p in cell.iter(_W + "p")] for cell in cells]
            text = " | ".join(filter(None, (" ".join(filter(None, cell)).strip() for cell in texts)))
            self.unit([(flag, text, author)])
            return
        for cell in cells:
            self.close()
            changed = next((c for c in cell.findall(f"{_W}tcPr/*") if c.tag in (_W + "cellIns", _W + "cellDel")), None)
            if changed is None:
                self.blocks(cell, flag, author)
            else:
                self.blocks(cell, "a" if changed.tag == _W + "cellIns" else "d", changed.get(_W + "author") or author)
        self.close()

    # --- Правки -------------------------------------------------------------------

    def unit(self, pieces: list[tuple]) -> bool:
        """Абзац или строка, удалённые либо добавленные целиком: одна правка."""
        kinds = {flag for flag, text, _ in pieces if text.strip()}
        if kinds not in ({"a"}, {"d"}):
            return False
        self.close_stream()
        kind, text = kinds.pop(), "".join(p[1] for p in pieces)
        self.whole.append({"kind": kind, "text": text, "number": _number(text), "before": self.tail, "position": self.position,
                           "authors": [p[2] for p in pieces if p[1].strip()]})
        if kind == "a":
            self.passed(text)
        return True

    def passed(self, text: str) -> None:
        text = squash(text)
        self.position += len(text)
        self.tail = (self.tail + text)[-AROUND:]

    def add(self, was: str, now: str, authors, before: str, after: str, position: int, **more) -> None:
        if _visible(was) != _visible(now):
            self.edits.append({"was": was, "now": now, "authors": list(dict.fromkeys(filter(None, authors))), "before": before,
                               "after": after, "position": position, "place": self.place, **more})

    def close(self) -> None:
        self.close_whole()
        self.close_stream()

    def close_whole(self) -> None:
        """Удалённый абзац и добавленный вместо него: с тем же номером или без номеров и рядом. Это замена."""
        units, self.whole = self.whole, []
        numbered = {unit["number"]: index for index, unit in reversed([*enumerate(units)]) if unit["kind"] == "d" and unit["number"]}
        pairs, used = {}, set()  # добавленный → удалённый
        for index, unit in enumerate(units):
            if unit["kind"] != "a":
                continue
            near = [numbered.get(unit["number"])] if unit["number"] else [
                other for other in (index - 1, index + 1) if 0 <= other < len(units) and units[other]["kind"] == "d" and not units[other]["number"]]
            other = next((other for other in near if other is not None and other not in used), None)
            if other is not None:
                pairs[index] = other
                used.add(other)
        for index, unit in enumerate(units):
            if index in used:
                continue
            old = units[pairs[index]] if index in pairs else None
            was, now = (unit["text"], "") if unit["kind"] == "d" else (old["text"] if old else "", unit["text"])
            self.add(was, now, [*(old["authors"] if old else ()), *unit["authors"]], unit["before"], "", unit["position"],
                     number=unit["number"], whole=True)

    def close_stream(self) -> None:
        pieces, self.stream = self.stream, []
        kept = "".join(text for flag, text, _ in pieces if flag != "d")
        if any(flag != "k" for flag, _, _ in pieces):
            chars = [(flag, char, author) for flag, text, author in pieces for char in text]
            words = [(m.start(), m.end()) for m in re.finditer(r"\S+", "".join(c[1] for c in chars))]
            spots = [(start, end, False) for start, end in self.groups(chars, words, "ad")]
            spots += [(start, end, True) for start, end in self.groups(chars, words, "M")]
            left = [(place, char) for place, (flag, char, _) in enumerate(chars) if flag != "d" and not char.isspace()]
            places = [place for place, _ in left]
            for start, end, moved in sorted(spots):
                part = chars[start:end]
                first, last = bisect_left(places, start), bisect_left(places, end)  # сколько знаков договора до правки и до её конца
                before, after = ("".join(char for _, char in left[max(a, 0):b]) for a, b in ((first - AROUND, first), (last, last + AROUND)))
                was, now = ("".join(c[1] for c in part if c[0] != flag) for flag in "ad")
                more = {"moved": True, "whole": not before, "number": "" if before else _number(now)} if moved else {}
                self.add("" if moved else was, now, [c[2] for c in part if c[0] != "k"], (self.tail + before)[-AROUND:], after,
                         self.position + first, **more)
        self.passed(kept)

    @staticmethod
    def groups(chars: list[tuple], words: list[tuple], kinds: str):
        """Подряд идущие изменённые слова. Скобки и точки по краям, которых правка не касалась, не в счёт."""
        found = []
        for index, (start, end) in enumerate(words):
            if any(chars[i][0] in kinds for i in range(start, end)):
                if found and found[-1][2] == index - 1:
                    found[-1][1:] = [end, index]
                else:
                    found.append([start, end, index])
        for start, end, _ in found:
            while chars[start][0] not in kinds and chars[start][1] in "(«\"“„[":
                start += 1
            while chars[end - 1][0] not in kinds and chars[end - 1][1] in ".,;:)»\"”]!?":
                end -= 1
            yield start, end


def _moved_whole(edits: list[dict]) -> list[dict]:
    """Абзац удалили в одном месте и добавили тот же в другом: перемещение. LibreOffice так его и записывает."""
    gone = {}
    for index, edit in enumerate(edits):
        if edit.get("whole") and not edit["now"]:
            gone.setdefault(squash(edit["was"]), []).append(index)
    taken = set()
    for edit in edits:
        if edit.get("whole") and not edit["was"] and (same := gone.get(squash(edit["now"]))):
            edit["moved"] = True
            taken.add(same.pop(0))
    return [edit for index, edit in enumerate(edits) if index not in taken]


def list_edits(body, path) -> dict:
    """{"edits": правки по порядку, "total": сколько их всего}. body: разметка договора до принятия правок."""
    from docx.oxml import parse_xml

    notes = {}
    with zipfile.ZipFile(path) as archive:
        for part, kind in NOTE_PARTS.items():
            if part in archive.namelist():
                notes.update({(kind, note.get(_W + "id")): note for note in parse_xml(archive.read(part)).iter(_W + kind)
                              if note.get(_W + "type") in (None, "normal")})
    moves = {"m": set(), "M": set()}
    for root in (body, *notes.values()):
        name = {"m": None, "M": None}
        for node in root.iter(*(_W + tag for tag in ("moveFromRangeStart", "moveToRangeStart", "moveFrom", "moveTo"))):
            mark = "m" if "moveFrom" in node.tag else "M"
            if node.tag.endswith("RangeStart"):
                name[mark] = node.get(_W + "name")
            else:
                moves[mark].add(name[mark])
    reader = _Reader(moves)
    reader.blocks(body)
    reader.close()
    edits = reader.edits
    for key, note in notes.items():
        inner = _Reader(moves, place="note")
        flag, author = reader.links.get(key, ("k", ""))
        inner.blocks(note, flag if flag in "adx" else "k", author)
        inner.close()
        edits += inner.edits
    edits = _moved_whole(edits)
    several = len({author for edit in edits for author in edit["authors"]}) > 1
    for edit in edits[:MAX_EDITS]:
        authors = edit.pop("authors")
        if edit.pop("whole", False) and edit["number"]:  # номер пункта стоит отдельно, второй раз он не нужен
            edit["was"], edit["now"] = (_CLAUSE.sub("", text, count=1) for text in (edit["was"], edit["now"]))
        edit["key"] = squash(edit["now"].replace(" | ", " "))[:AROUND]
        edit.update(was=_shown(edit["was"]), now=_shown(edit["now"]))
        if edit["was"] and edit["now"] and edit["was"][-1] == edit["now"][-1] in ".,;:":  # общий знак в конце правкой не был
            edit["was"], edit["now"] = edit["was"][:-1], edit["now"][:-1]
        if several:  # правил один человек: его имя странице не нужно, поэтому и не хранится
            edit["author"] = ", ".join(authors)[:100]
    return {"edits": edits[:MAX_EDITS], "total": len(edits)}
