"""Приём .odt, .rtf, .doc и .pages: конвертация в DOCX через LibreOffice без окна.

Загруженный файл остаётся оригиналом (его можно скачать), а разбирается
DOCX-копия. Pages (Apple) LibreOffice читает через libetonyek; автонумерация
списков Pages при этом может потеряться (PAGES_NOTE). На каждый вызов свой
временный каталог и свой профиль пользователя LibreOffice: открытый у человека LibreOffice не мешает, а
параллельные вызовы не делят профиль. Макросы и обновление ссылок в профиле
выключены; настоящей сетевой изоляции нет (см. docs/V2_DESIGN.md, раздел 14).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path

from app.parsing import PARSER_LIMITS, ParseError, _preflight, without_credentials

CONVERTIBLE = {".odt", ".rtf", ".doc", ".pages"}
CONVERT_TIMEOUT = 180  # секунд на один файл: RTF от Роструда на этом ПК конвертируется около 50 с
MISSING_MESSAGE = ("Для файлов ODT, RTF, DOC и Pages нужен LibreOffice. Установите его "
                   "или сохраните файл как DOCX или PDF.")
# Оговорка к файлу Pages: libetonyek теряет стартовые номера списков («3.» становится «1.»).
PAGES_NOTE = ("Файл Pages: автоматическая нумерация пунктов при конвертации может теряться. "
              "Для точных номеров загрузите PDF-экспорт из Pages (Файл → Экспортировать → PDF).")
# Документ Pages 2013+ это ZIP с этим файлом внутри (формат IWA).
PAGES_MARKER = "Index/Document.iwa"
ODT_MIMETYPE = b"application/vnd.oasis.opendocument.text"
OLE_MAGIC = bytes.fromhex("d0cf11e0a1b11ae1")
# Профиль LibreOffice: макросы выключены, ссылки из документа не обновляются.
PROFILE_SETTINGS = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="DisableMacrosExecution" oor:op="fuse"><value>true</value></prop></item>
<item oor:path="/org.openoffice.Office.Writer/Content/Update"><prop oor:name="Link" oor:op="fuse"><value>2</value></prop></item>
</oor:items>
"""


class ConversionError(Exception):
    """Ошибка для пользователя: status и code уходят в ответ API."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def find_soffice() -> Path | None:
    """PUNKT_SOFFICE, затем PATH, затем стандартные пути Windows и Linux."""
    explicit = os.environ.get("PUNKT_SOFFICE")
    if explicit:  # явная настройка не заменяется молча другим LibreOffice
        return Path(explicit) if Path(explicit).is_file() else None
    for name in ("soffice", "soffice.exe", "libreoffice"):
        found = shutil.which(name)
        if found:
            return Path(found)
    roots = [os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")]
    candidates = [Path(root) / "LibreOffice" / "program" / "soffice.exe" for root in roots if root]
    candidates += [Path("/usr/bin/soffice"), Path("/usr/local/bin/soffice"),
                   Path("/Applications/LibreOffice.app/Contents/MacOS/soffice")]
    return next((c for c in candidates if c.is_file()), None)


def check_signature(path: Path, suffix: str) -> None:
    """Содержимое должно соответствовать расширению; иначе 415."""
    wrong = ConversionError(415, "invalid_signature", f"Содержимое файла не соответствует формату {suffix.upper()[1:]}.")
    with path.open("rb") as stream:
        head = stream.read(16)
    if suffix == ".rtf":
        if not head.startswith(b"{\\rtf"):
            raise wrong
    elif suffix == ".doc":
        if not head.startswith(OLE_MAGIC):
            raise wrong
    elif suffix in (".odt", ".pages"):
        try:
            with zipfile.ZipFile(path) as archive:
                if suffix == ".odt" and archive.read("mimetype").strip() != ODT_MIMETYPE:
                    raise wrong
                if suffix == ".pages" and PAGES_MARKER not in archive.namelist():
                    raise wrong
                infos = archive.infolist()
                if len(infos) > PARSER_LIMITS["max_zip_entries"] or sum(i.file_size for i in infos) > PARSER_LIMITS["max_zip_bytes"]:
                    raise ConversionError(422, "unsafe_archive", f"Слишком большой распакованный {suffix.upper()[1:]}.")
        except (zipfile.BadZipFile, KeyError, RuntimeError) as exc:
            raise wrong from exc
    else:
        raise wrong


def _kill_tree(process: subprocess.Popen) -> None:
    """Остановить soffice вместе с дочерним soffice.bin."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True, check=False)
    else:
        import signal
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.kill()
    process.wait()


def _remove_dir(path: Path, attempts: int = 25) -> None:
    """Удалить каталог; на Windows soffice.bin ещё мгновение держит файлы профиля после выхода."""
    # Профиль LibreOffice глубокий: на Windows путь длиннее 260 знаков удаляется только с префиксом UNC-типа.
    target = Path("\\\\?\\" + str(path.resolve())) if os.name == "nt" else path
    for _ in range(attempts):
        shutil.rmtree(target, ignore_errors=True)
        if not path.exists():
            return
        time.sleep(0.2)


def convert_to_docx(source: Path, suffix: str, destination: Path, *, timeout: float = CONVERT_TIMEOUT) -> None:
    """Записать DOCX-копию source в destination. Ошибки: ConversionError."""
    soffice = find_soffice()
    if soffice is None:
        raise ConversionError(503, "libreoffice_missing", MISSING_MESSAGE)
    work = Path(tempfile.mkdtemp(prefix="punkt-convert-"))
    try:
        # В рабочем каталоге имена только из ASCII: путь профиля и файла не зависит от кириллицы.
        incoming, outgoing, profile = work / "in", work / "out", work / "profile"
        for folder in (incoming, outgoing, profile / "user"):
            folder.mkdir(parents=True)
        (profile / "user" / "registrymodifications.xcu").write_text(PROFILE_SETTINGS, encoding="utf-8")
        shutil.copyfile(source, incoming / ("input" + suffix))
        command = [str(soffice), f"-env:UserInstallation={profile.as_uri()}", "--headless", "--norestore",
                   "--nologo", "--nodefault", "--nolockcheck", "--convert-to", "docx:MS Word 2007 XML",
                   "--outdir", str(outgoing), str(incoming / ("input" + suffix))]
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   env=without_credentials(os.environ), start_new_session=(os.name != "nt"))
        try:
            process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            _kill_tree(process)
            raise ConversionError(504, "conversion_timeout", "Конвертация файла заняла слишком много времени. "
                                  "Сохраните файл как DOCX или PDF и загрузите его снова.") from None
        result = outgoing / "input.docx"
        if process.returncode != 0 or not result.is_file() or result.stat().st_size == 0:
            raise ConversionError(422, "conversion_failed", "LibreOffice не смог прочитать файл. "
                                  "Сохраните его как DOCX или PDF и загрузите снова.")
        if result.stat().st_size > PARSER_LIMITS["max_file_bytes"]:
            raise ConversionError(413, "converted_too_large", "После конвертации файл превышает допустимый размер.")
        try:  # результат проверяется теми же правилами, что и загруженный DOCX
            _preflight(result, dict(PARSER_LIMITS), deep=True)
        except ParseError as exc:
            raise ConversionError(422, "conversion_failed", "LibreOffice создал некорректный DOCX. "
                                  "Сохраните файл как DOCX или PDF и загрузите снова.") from exc
        shutil.move(result, destination)
    finally:
        _remove_dir(work)
