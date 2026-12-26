"""Архив «Пункта» для сокомандника: код, кнопки, тесты и открытые договоры одного коммита, без отчётов.

    python scripts/make_team_archive.py "D:/…/для_команды/Пункт_для_Mac.zip"     # из HEAD
    python scripts/make_team_archive.py <файл.zip> --commit v2

Пока люди не закончили слепую проверку ответов, в архив нельзя класть вердикты судьи и список испорченных
ответов. Поэтому берётся только то, что названо в KEEP (новый отчёт сам в архив не попадёт), а перед записью
check() ещё раз смотрит на готовый набор: запрещённые имена, вердикты в тексте, ключи, битые ссылки.

Всё берётся из git, а не с диска: .env и незакоммиченное попасть не могут.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import time
import zipfile
from fnmatch import fnmatchcase
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from punkt_v2.models import CLOUDS, read_dotenv_value  # noqa: E402

FOLDER = "Пункт"             # единственная папка внутри архива
MARKER = "ARCHIVE.json"      # коммит: git в архиве нет, а замер подписывает им отчёты (final_eval.code_version)
TEMPLATES = "scripts/team_archive/"  # эти файлы ложатся в корень архива
MAX_MB = 50

# Что взять. В fnmatch «*» захватывает и «/».
KEEP = ("app/*", "punkt_v2/*", "tests/*", "tests_v2/*", "scripts/*", "запуск/*", "deploy/*", "docs/DEPLOY.md",
        "docs/NEW_TYPES.md", "docs/THIRD_PARTY.md",  # первый читает тест норм, второй про лицензии
        "data/eval/*.json", "data/samples/*", "data/labor/*", "data/lease/*", "data/legal/*", "data/real/*", "data/sides/*", "data/second_side/*",
        "data/goszakupki/README.md", "data/goszakupki/interim/txt/*",
        # из 11 МБ исходников госзакупок нужны только три файла тестов чтения и нарезки
        "data/goszakupki/raw/egov66/223_ohrana.docx", "data/goszakupki/raw/egov66/44_gotovye_blyuda_v1.odt",
        "data/goszakupki/raw/egov66/223_ddd.doc",
        ".env.example", "LICENSE", "README.md", "package.json", "pyproject.toml",
        "requirements.lock", "requirements-v2.txt", "requirements-v2-e5.txt")
DROP = ("data/eval/review/*", "data/eval/risks_sides_test.json", "data/sides_test/*",
        "data/eval/holdout_*.json", "data/holdout_final/*", "scripts/check_holdout.py", "запуск/4 *",
        "scripts/make_team_archive.py", "tests_v2/test_team_archive.py")  # сборщику нужен git
FORBIDDEN = ("reports/*", "notebooks/*", "*meaning_key*", "*meaning_broken*", "*meaning_review.md", "*meaning_eval_*",
             "*meaning_judge*", "*CHECKPOINT*", "запуск/4*", "*.env", "*.sqlite*", "*cloud_allowlist*")
VERDICT = re.compile(r"(?i)судь\w*[^\n]{0,120}\d+\s*(?:из|/)\s*\d+")
KEYS = re.compile(r"\b(?:sk-[A-Za-z0-9_-]{16,}|hf_[A-Za-z0-9]{20,}|gh[pousr]_[A-Za-z0-9]{20,})|"
                  r"^[ \t]*[A-Z_]*(?:KEY|TOKEN|SECRET|PASSWORD)[ \t]*=[ \t]*[\"']?(?=[\w.-]*\d)[\w.-]{12,}[\"']?[ \t]*$", re.M)

# README: эти разделы и строки целиком про отчёты, описание устройства и ноутбук (кнопка 4).
README_CUT = ("## С чего читать устройство", "## Что лежит в репозитории", "## Оценка")
README_LINES = ("`4 ", "Снимки экрана: ", "Устройство и решения по шагам: ")
README_NOTE = ("> Это копия для проверки, начните с [ПРОЧТИ_СНАЧАЛА.md](ПРОЧТИ_СНАЧАЛА.md). Отчётов об оценке, описания "
               "устройства и ноутбука-путеводителя здесь нет: если текст их упоминает, они в репозитории проекта.\n\n")
LINK = re.compile(r"(!?)\[([^\]\n]*)\]\(([^)\s]+)\)")


def matches(name: str, patterns) -> bool:
    return any(fnmatchcase(name, p) for p in patterns)


def read_commit(commit: str, root: Path = ROOT) -> dict[str, tuple[int, bytes]]:
    """{путь: (права, содержимое)} файлов коммита."""
    data = subprocess.run(["git", "archive", "--format=tar", commit], cwd=root, capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(data), encoding="utf-8") as tar:
        return {m.name: (0o755 if m.mode & 0o100 else 0o644, tar.extractfile(m).read()) for m in tar if m.isfile()}


def link_target(source: str, link: str) -> str | None:
    """Путь файла, на который ведёт ссылка из source; None: адрес в интернете или место на этой же странице."""
    path = unquote(link.partition("#")[0])
    if not path or re.match(r"[a-z]+:", path):
        return None
    return os.path.normpath(os.path.join(os.path.dirname(source), path)).replace("\\", "/")


def anchors(text: str) -> set[str]:
    """Якоря заголовков, как их строит GitHub."""
    return {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in re.findall(r"^#+ +(.+?) *$", text, re.M)}


def broken_links(source: str, text: str, names) -> list[str]:
    folders = {p for n in names for p in _parents(n)}
    own, bad = anchors(text), []
    for _, _, link in LINK.findall(text):
        target = link_target(source, link)
        if target is None:
            if link.startswith("#") and unquote(link[1:]) not in own:
                bad.append(link)
        elif target not in names and target not in folders:
            bad.append(link)
    return bad


def _parents(name: str) -> list[str]:
    parts = name.split("/")[:-1]
    return ["/".join(parts[:i]) for i in range(1, len(parts) + 1)]


def tidy(source: str, text: str, names) -> str:
    """Текст без ссылок на то, чего в архиве нет: от такой ссылки остаются её слова."""
    if source == "README.md":
        for heading in README_CUT:
            text, count = re.subn(rf"^{re.escape(heading)}\n.*?(?=^## |\Z)", "", text, flags=re.M | re.S)
            if count != 1:
                raise SystemExit(f"В README нет раздела «{heading}»: поправьте README_CUT.")
        text = "".join(x for x in text.splitlines(keepends=True) if not any(words in x for words in README_LINES))
        title, _, rest = text.partition("\n\n")
        text = f"{title}\n\n{README_NOTE}{rest}"
    bad = set(broken_links(source, text, names))
    return LINK.sub(lambda m: m[2] if m[3] in bad else m[0], text)


def collect(files: dict[str, tuple[int, bytes]], commit: str) -> dict[str, tuple[int, bytes]]:
    chosen = {n: v for n, v in files.items() if matches(n, KEEP) and not matches(n, DROP)}
    chosen = {n.removeprefix(TEMPLATES): v for n, v in chosen.items()}
    chosen[MARKER] = (0o644, (json.dumps({"commit": commit}) + "\n").encode())
    for name in [n for n in chosen if n.endswith(".md")]:
        mode, data = chosen[name]
        chosen[name] = (mode, tidy(name, data.decode("utf-8"), chosen).encode("utf-8"))
    return chosen


def check(files: dict[str, tuple[int, bytes]], secrets: tuple[str, ...] = ()) -> list[str]:
    """Почему этот набор нельзя отдавать. Пустой список: можно. Найденные ключи не печатаются."""
    problems = [f"запрещённый файл: {n}" for n in files if matches(n, FORBIDDEN)]
    for name, (mode, data) in files.items():
        if name.endswith(".command") and (mode != 0o755 or b"\r" in data):
            problems.append(f"кнопка Mac без права на запуск или с CRLF: {name}")
        if any(s.encode() in data for s in secrets):
            problems.append(f"ключ из .env в файле: {name}")
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        if KEYS.search(text):
            problems.append(f"похоже на ключ: {name}")
        if name.endswith((".md", ".txt", ".json")) and not name.startswith("data/") and VERDICT.search(text):
            problems.append(f"вердикты судьи в тексте: {name}")
        if name.endswith(".md"):
            problems += [f"ссылка в никуда: {name} → {link}" for link in broken_links(name, text, files)]
    return problems


def write_zip(files: dict[str, tuple[int, bytes]], out: Path, moment: time.struct_time) -> None:
    """Имена в UTF-8 (флаг ставит zipfile), система «Unix»: иначе Mac не прочтёт права на запуск."""
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name in sorted(files):
            mode, data = files[name]
            info = zipfile.ZipInfo(f"{FOLDER}/{name}", moment[:6])
            info.create_system, info.external_attr, info.compress_type = 3, (0o100000 | mode) << 16, zipfile.ZIP_DEFLATED
            archive.writestr(info, data)
    tmp.replace(out)


def main() -> None:
    parser = argparse.ArgumentParser(description="Архив «Пункта» для сокомандника.")
    parser.add_argument("out", type=Path, help="куда записать .zip")
    parser.add_argument("--commit", default="HEAD")
    options = parser.parse_args()

    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=True, text=True, encoding="utf-8").stdout.strip()
    commit = git("rev-parse", "--short", options.commit)
    if git("status", "--porcelain"):
        print(f"В папке есть незакоммиченное: в архив оно не войдёт, берётся {commit}.")
    files = collect(read_commit(commit), commit)
    known = tuple(v for name in {c.key_variable for c in CLOUDS.values()} if (v := read_dotenv_value(name)))
    if problems := check(files, known):
        sys.exit("Архив не собран:\n  " + "\n  ".join(problems))
    write_zip(files, options.out, time.localtime(int(git("show", "-s", "--format=%ct", commit))))
    size = options.out.stat().st_size / 1e6
    if size > MAX_MB:
        sys.exit(f"Архив {size:.1f} МБ, больше {MAX_MB}: проверьте KEEP.")
    print(f"{options.out}: {len(files)} файлов, {size:.1f} МБ, коммит {commit}")


if __name__ == "__main__":
    main()
