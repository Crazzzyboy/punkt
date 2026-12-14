"""Пути по умолчанию на Windows, macOS и Linux и права каталога данных.

Платформа подменяется параметром (значение sys.platform), окружение словарём,
поэтому все ветки проверяются на любой системе. Права каталога: только на POSIX.
"""
from __future__ import annotations

import os
import stat

import pytest

from punkt_v2 import settings
from punkt_v2.locking import DataDirectoryLock
from punkt_v2.settings import (default_allowlist_path, default_data_dir, ensure_reading_font,
                               tessdata_best_dir, user_data_root)

WIN = {"LOCALAPPDATA": "C:/Users/u/AppData/Local", "HOME": "/home/u", "XDG_DATA_HOME": "/x"}
HOME = {"HOME": "/Users/u"}


@pytest.mark.parametrize("platform, env, data, allowlist", [
    ("win32", WIN, "C:/Users/u/AppData/Local/Punkt/v2",
     "C:/Users/u/AppData/Local/punkt-private/cloud_allowlist.txt"),
    ("darwin", {**HOME, "XDG_DATA_HOME": "/x", "LOCALAPPDATA": "C:/L"},  # на Mac XDG и LOCALAPPDATA не берутся
     "/Users/u/Library/Application Support/Punkt-v2",
     "/Users/u/Library/Application Support/punkt-private/cloud_allowlist.txt"),
    ("linux", {"HOME": "/home/u"}, "/home/u/.local/share/punkt-v2",
     "/home/u/.local/share/punkt-private/cloud_allowlist.txt"),
    ("linux", {"HOME": "/home/u", "XDG_DATA_HOME": "/data", "LOCALAPPDATA": "C:/L"}, "/data/punkt-v2",
     "/data/punkt-private/cloud_allowlist.txt"),
])
def test_default_paths(platform, env, data, allowlist):
    assert default_data_dir(env, platform).as_posix() == data
    assert default_allowlist_path(env, platform).as_posix() == allowlist
    assert tessdata_best_dir(env, platform).as_posix() == data + "/tessdata_best"


def test_windows_without_localappdata_keeps_old_behaviour():
    # Как до macOS-правок: списка по умолчанию нет, данные в XDG или ~/.local/share.
    assert user_data_root({"HOME": "/h"}, "win32") is None
    assert default_allowlist_path({"HOME": "/h"}, "win32") is None
    assert default_data_dir({"XDG_DATA_HOME": "D:/x"}, "win32").as_posix() == "D:/x/punkt-v2"


@pytest.mark.parametrize("platform", ["win32", "darwin", "linux"])
def test_explicit_variables_win_on_every_platform(platform, tmp_path):
    env = {**WIN, "PUNKT_V2_CLOUD_ALLOWLIST": str(tmp_path / "a.txt"), "PUNKT_TESSDATA_BEST": str(tmp_path / "b")}
    assert default_allowlist_path(env, platform) == tmp_path / "a.txt"
    assert tessdata_best_dir(env, platform) == tmp_path / "b"


def test_reading_font_on_posix_takes_first_existing(tmp_path, monkeypatch):
    second = tmp_path / "Arial.ttf"
    second.write_bytes(b"font")
    monkeypatch.setattr(settings, "POSIX_READING_FONTS", (str(tmp_path / "нет.ttf"), str(second)))
    env: dict[str, str] = {}
    assert ensure_reading_font(env, "darwin") == str(second) == env["PUNKT_READING_FONT"]
    monkeypatch.setattr(settings, "POSIX_READING_FONTS", (str(tmp_path / "нет.ttf"),))
    assert ensure_reading_font({}, "linux") is None


@pytest.mark.skipif(os.name == "nt", reason="права POSIX")
def test_new_data_directory_is_private(tmp_path):
    folder = tmp_path / "parent" / "data"
    DataDirectoryLock(folder).close()
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    # Уже существующий каталог (свой PUNKT_V2_DATA_DIR) не трогаем.
    shared = tmp_path / "shared"
    shared.mkdir(mode=0o755)
    shared.chmod(0o755)
    DataDirectoryLock(shared).close()
    assert stat.S_IMODE(shared.stat().st_mode) == 0o755

