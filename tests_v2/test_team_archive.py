"""Архив для сокомандника (scripts/make_team_archive.py): что в нём есть, чего в нём быть не может."""
from __future__ import annotations

import sys
import time
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import make_team_archive as ma  # noqa: E402

HEAD_README = "# П\n\nтекст\n\n" + "".join(f"{h}\n\nсудья: верен 5 из 8\n\n" for h in ma.README_CUT) + "## Дальше\n\n"


def files(**extra) -> dict:
    """Коммит в миниатюре: имя → (права, байты)."""
    base = {"README.md": HEAD_README + "[код](app/x.py), [отчёт](reports/r.md), [выше](#оценка), [сайт](https://a.b)\n| `4 Ноутбук` | x |\n",
            "app/x.py": "x", "reports/r.md": "судья 5 из 8", "docs/CHECKPOINT_3.md": "x", "docs/V2_DESIGN.md": "x",
            "data/eval/review/meaning_key.json": "{}", "data/eval/review/meaning_broken.json": "[]", "data/eval/q.json": "[]",
            "запуск/1 Открыть.command": "#!/bin/bash\n", "запуск/4 Ноутбук.command": "x", "notebooks/n.ipynb": "{}",
            "scripts/make_team_archive.py": "x", "scripts/team_archive/ПРОЧТИ_СНАЧАЛА.md": "начало\n"} | extra
    return {n: (0o755 if n.endswith(".command") else 0o644, t.encode()) for n, t in base.items()}


def test_closed_set_stays_at_home():
    made = ma.collect(files(**{"data/eval/holdout_risks.json": "{}", "data/holdout_final/README.md": "x", "scripts/check_holdout.py": "x"}), "abc")
    assert not [name for name in made if "holdout" in name]


def test_only_named_files_go_in():
    made = ma.collect(files(), "abc")
    assert set(made) == {"README.md", "app/x.py", "data/eval/q.json", "запуск/1 Открыть.command", "ПРОЧТИ_СНАЧАЛА.md", "ARCHIVE.json"}
    text = made["README.md"][1].decode()
    assert "судья" not in text and "`4 " not in text and "[код](app/x.py), отчёт, выше, [сайт](https://a.b)" in text
    assert ma.check(made) == []


@pytest.mark.parametrize("name,content,why", [
    ("reports/r.md", "x", "запрещённый файл"), ("data/eval/review/meaning_key.json", "{}", "запрещённый файл"),
    ("запуск/4 Ноутбук.cmd", "x", "запрещённый файл"), (".env", "A=1", "запрещённый файл"),
    ("app/k.py", "AITUNNEL_KEY=abcdef123456", "похоже на ключ"), ("app/k.txt", "sk-abcdefghijklmnop1234", "похоже на ключ"),
    ("app/k.bin", "мой-тайный-ключ", "ключ из .env"), ("docs/x.md", "судья: следует из цитат 5 из 8", "вердикты"),
    ("docs/x.md", "[a](нет.md)", "ссылка в никуда")])
def test_bad_content_stops_the_build(name, content, why):
    problems = ma.check({name: (0o644, content.encode())}, ("мой-тайный-ключ",))
    assert len(problems) == 1 and why in problems[0] and "abcdef" not in problems[0]


@pytest.mark.parametrize("mode,data", [(0o644, b"#!/bin/bash\n"), (0o755, b"#!/bin/bash\r\n")])
def test_mac_button_must_be_runnable(mode, data):
    assert "кнопка Mac" in ma.check({"запуск/1.command": (mode, data)})[0]


def test_zip_keeps_names_and_rights(tmp_path):
    out = tmp_path / "новая папка" / "a.zip"
    ma.write_zip({"запуск/1 Открыть.command": (0o755, b"x\n"), "app/x.py": (0o644, b"y")}, out, time.localtime(0x60000000))
    with zipfile.ZipFile(out) as archive:
        info = {i.filename: i for i in archive.infolist()}
    button = info["Пункт/запуск/1 Открыть.command"]
    assert button.external_attr >> 16 == 0o100755 and button.create_system == 3 and button.flag_bits & 0x800  # Unix, имя в UTF-8
    assert info["Пункт/app/x.py"].external_attr >> 16 == 0o100644
