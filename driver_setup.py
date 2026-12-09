"""Open VB-Audio's download page or a locally supplied, verified installer."""
from __future__ import annotations

import ctypes
import hashlib
import sys
import tempfile
import webbrowser
from pathlib import Path, PurePosixPath
from zipfile import ZipFile


ARCHIVE_NAME = "VBCABLE_Driver_Pack46.zip"
ARCHIVE_SHA256 = "bc44e8974191a5a2427d6c979e2dab08dbb09925f3f435dfa2f0ba3e45b6eb90"
SETUP_NAME = "VBCABLE_Setup_x64.exe"
DOWNLOAD_URL = "https://vb-audio.com/Cable/"


def archive_path() -> Path:
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return root / "vendor" / ARCHIVE_NAME


def prepare_driver_setup() -> Path:
    archive = archive_path()
    if not archive.is_file():
        raise FileNotFoundError("Пакет VB-CABLE не найден в папке vendor.")
    if hashlib.sha256(archive.read_bytes()).hexdigest() != ARCHIVE_SHA256:
        raise ValueError("Пакет VB-CABLE повреждён. Переустановите VEIL VOICE.")
    target = Path(tempfile.mkdtemp(prefix="VEIL_VBCABLE_"))
    with ZipFile(archive) as package:
        if package.testzip() is not None:
            raise ValueError("Архив VB-CABLE повреждён.")
        for member in package.infolist():
            path = PurePosixPath(member.filename.replace("\\", "/"))
            if path.is_absolute() or ".." in path.parts or ":" in member.filename:
                raise ValueError("Архив VB-CABLE содержит недопустимый путь.")
        package.extractall(target)
    setup = target / SETUP_NAME
    if not setup.is_file():
        raise FileNotFoundError("В пакете VB-CABLE не найден установщик x64.")
    return setup


def launch_driver_setup() -> bool:
    """Return True when a local installer opened, False for the official download page."""
    if sys.platform != "win32":
        raise OSError("Установка драйвера доступна только на Windows.")
    if not archive_path().is_file():
        if not webbrowser.open(DOWNLOAD_URL):
            raise OSError(f"Откройте страницу VB-Audio вручную: {DOWNLOAD_URL}")
        return False
    setup = prepare_driver_setup()
    result = ctypes.windll.shell32.ShellExecuteW(
        None, "runas", str(setup), None, str(setup.parent), 1
    )
    if result <= 32:
        raise OSError("Windows не открыл установщик VB-CABLE. Проверьте права администратора.")
    return True
