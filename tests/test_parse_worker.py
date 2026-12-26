"""Чтение файла в отдельном процессе: готовый результат не теряется, когда процесс уже закончился.
Здесь же TXT в UTF-16: так «Юникод» сохраняет Блокнот."""
from __future__ import annotations

import multiprocessing.process as mp_process
import time

import pytest

from app.parsing import ParseError, parse_file


def test_result_sent_just_before_exit_is_not_lost(tmp_path, monkeypatch):
    """Родитель проверил канал (пусто), отвлёкся, а процесс за это время прислал результат и вышел.
    На загруженной машине это давало «Процесс чтения файла завершился без результата» (сбой CI 24.12.2026)."""
    source = tmp_path / "договор.txt"
    source.write_text("1.1. Исполнитель оказывает услуги.\n", encoding="utf-8")
    real = mp_process.BaseProcess.is_alive
    waited = []

    def slow_is_alive(process):
        if not waited:  # один раз ждём, пока процесс действительно закончится
            waited.append(True)
            deadline = time.monotonic() + 30
            while real(process) and time.monotonic() < deadline:
                time.sleep(0.02)
        return real(process)
    monkeypatch.setattr(mp_process.BaseProcess, "is_alive", slow_is_alive)
    result = parse_file(source, "f" * 32, "d" * 32, tmp_path / "pages")
    assert waited and "Исполнитель" in result["spans"][0]["text"]


@pytest.mark.parametrize("encoding", ["utf-16", "utf-8-sig", "cp1251"])
def test_text_from_notepad_is_read(tmp_path, encoding):
    source = tmp_path / "договор.txt"
    source.write_bytes("1.1. Исполнитель оказывает услуги.\n".encode(encoding))
    assert "Исполнитель" in parse_file(source, "f" * 32, "d" * 32, tmp_path / "pages")["spans"][0]["text"]


def test_utf16_without_mark_names_the_reason(tmp_path):
    source = tmp_path / "договор.txt"
    source.write_bytes("1.1. Исполнитель оказывает услуги.\n".encode("utf-16-le"))
    with pytest.raises(ParseError) as error:
        parse_file(source, "f" * 32, "d" * 32, tmp_path / "pages")
    assert error.value.code == "invalid_text"  # понятная фраза: punkt_v2/jobs.py, ERROR_MESSAGES
