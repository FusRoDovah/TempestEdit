"""Puts the program on the computer and takes it away again. Only the standard library, and only the current user."""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import winreg
import zipfile
from pathlib import Path
from typing import Callable

NAME = "TempestEdit"
PROGRAM = f"{NAME}.exe"
REMOVER = "Uninstall.exe"
LIST = "installed-files.txt"  # everything that belongs to the program; nothing else is ever deleted
KEY = f"Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\{NAME}"


def running() -> bool:
    kernel = ctypes.WinDLL("kernel32")
    kernel.OpenMutexW.restype = ctypes.c_void_p
    handle = kernel.OpenMutexW(0x00100000, False, f"Local\\{NAME}")
    if handle:
        kernel.CloseHandle(ctypes.c_void_p(handle))
    return bool(handle)


def installed() -> Path | None:
    """Where it is already."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as key:
            folder = Path(winreg.QueryValueEx(key, "InstallLocation")[0])
    except OSError:
        return None
    return folder if (folder / LIST).is_file() else None


def usual_place() -> Path:
    return installed() or Path(os.environ["LOCALAPPDATA"]) / "Programs" / NAME


def problem_with(folder: Path) -> str:
    """Why this folder cannot be used. Empty if it can."""
    if not folder.is_absolute():
        return "Enter a full folder path."
    if folder.is_dir() and any(folder.iterdir()) and not (folder / LIST).is_file():
        return "This folder contains other files. Choose an empty or a new one."
    return ""


def _inside(folder: Path, name: str) -> Path | None:
    """The place of a file, if it really is in the folder."""
    place = Path(os.path.normpath(folder / name))
    return place if place != folder and place.is_relative_to(folder) else None


def delete_listed(folder: Path, keep: str = "") -> None:
    """Delete what was installed, and the folders that are empty then."""
    names = (folder / LIST).read_text(encoding="utf-8").splitlines()
    places = [place for name in names if name and name != keep and (place := _inside(folder, name))]
    for place in places:
        if not place.is_symlink() and place.is_dir():
            continue
        place.unlink(missing_ok=True)
    for parent in sorted({parent for place in places for parent in place.parents if parent.is_relative_to(folder)},
                         key=lambda path: -len(path.parts)):
        try:
            parent.rmdir()
        except OSError:
            continue  # not empty


def unpack(package: Path, folder: Path, step: Callable[[float], None]) -> None:
    """The ZIP file has everything in one folder, which is left out here."""
    folder = Path(os.path.normpath(folder))
    if (folder / LIST).is_file():
        delete_listed(folder)  # an older version
    folder.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(package) as content:
        entries = [(entry, entry.filename.partition("/")[2]) for entry in content.infolist() if not entry.is_dir()]
        # Written first, so that an interrupted installation can be repeated or removed.
        (folder / LIST).write_text("\n".join([*(name for _, name in entries), REMOVER, LIST]), encoding="utf-8")
        total, done = sum(entry.file_size for entry, _ in entries), 0
        for entry, name in entries:
            place = _inside(folder, name)
            if not place:
                raise ValueError(f"Unexpected file in the package: {name}")
            place.parent.mkdir(parents=True, exist_ok=True)
            with content.open(entry) as source, place.open("wb") as file:
                while block := source.read(1 << 20):
                    file.write(block)
                    done += len(block)
                    step(done / total)


def register(folder: Path, version: str) -> None:
    """The entry in the list of apps of Windows."""
    size = sum(file.stat().st_size for file in folder.rglob("*") if file.is_file()) // 1024
    texts = {"DisplayName": NAME, "DisplayVersion": version, "Publisher": "FusRoDovah", "InstallLocation": str(folder),
             "DisplayIcon": str(folder / PROGRAM), "UninstallString": f'"{folder / REMOVER}"',
             "QuietUninstallString": f'"{folder / REMOVER}" --silent', "URLInfoAbout": "https://github.com/FusRoDovah/TempestEdit"}
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY) as key:
        for name, value in texts.items():
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        for name, number in {"EstimatedSize": size, "NoModify": 1, "NoRepair": 1}.items():
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, number)


def forget() -> None:
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, KEY)
    except FileNotFoundError:
        pass


def start(folder: Path, *arguments: str) -> subprocess.Popen[bytes]:
    # Windows would let the program look for its parts in the temporary folder of the installer otherwise.
    ctypes.WinDLL("kernel32").SetDllDirectoryW(None)
    return subprocess.Popen([str(folder / PROGRAM), *arguments], cwd=folder)


def ask_program(folder: Path, *arguments: str) -> None:
    """Menus and shortcuts are made and removed by the program itself."""
    start(folder, *arguments).wait(120)


def data_folders() -> list[Path]:
    """Settings and history, and the downloaded helper programs."""
    return [folder for variable in ("APPDATA", "LOCALAPPDATA") if (folder := Path(os.environ[variable]) / NAME).is_dir()]


def bundled(name: str) -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / name
