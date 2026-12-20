"""Shortcuts to the program: in the start menu, on the desktop, and in the menu "Send to" of Windows."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from tempestedit import APP_NAME
from tempestedit.core import paths
from tempestedit.core.errors import ProcessingError
from tempestedit.system.processes import NO_WINDOW

# The places come as variables of the environment, so that no name can be taken for a command.
_MAKE = ("$link = (New-Object -ComObject WScript.Shell).CreateShortcut($env:TE_LINK); $link.TargetPath = $env:TE_PROGRAM; "
         "$link.Arguments = $env:TE_ARGUMENTS; $link.IconLocation = $env:TE_ICON; $link.Save()")
START_MENU, DESKTOP, SEND_TO = "start_menu", "desktop", "send_to"


def _link(kind: str) -> Path:
    if kind == DESKTOP:  # can be in OneDrive
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\User Shell Folders") as key:
            return Path(os.path.expandvars(winreg.QueryValueEx(key, "Desktop")[0])) / f"{APP_NAME}.lnk"
    return Path(os.environ["APPDATA"], "Microsoft", "Windows", *(("SendTo",) if kind == SEND_TO else ("Start Menu", "Programs"))) / f"{APP_NAME}.lnk"


def _target() -> tuple[str, str]:
    if getattr(sys, "frozen", False):
        return sys.executable, ""
    return str(Path(sys.executable).with_name("pythonw.exe")), f'"{Path(__file__).resolve().parents[1] / "__main__.py"}"'


def _note(kind: str) -> Path:
    """Remembers which copy of the program made the shortcut."""
    return paths.local_dir() / f"{kind}.txt"


def is_mine(kind: str) -> bool:
    return _note(kind).is_file() and _note(kind).read_text(encoding="utf-8") == " ".join(_target())


def add(kind: str) -> None:
    """Make the shortcut, or correct it if the program was moved."""
    link = _link(kind)
    if link.is_file() and is_mine(kind):
        return
    program, arguments = _target()
    link.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _MAKE], capture_output=True, text=True, timeout=60,
        creationflags=NO_WINDOW, env={**os.environ, "TE_LINK": str(link), "TE_PROGRAM": program, "TE_ARGUMENTS": arguments,
                                      "TE_ICON": str(paths.resource("ui", "icon.ico"))})
    if result.returncode or not link.is_file():
        raise ProcessingError("The shortcut could not be made")
    _note(kind).parent.mkdir(parents=True, exist_ok=True)
    _note(kind).write_text(" ".join(_target()), encoding="utf-8")


def remove(kind: str) -> None:
    _link(kind).unlink(missing_ok=True)
    _note(kind).unlink(missing_ok=True)
