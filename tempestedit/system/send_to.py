"""The entry "TempestEdit" in the menu "Send to" of Windows: a shortcut in a folder of the user."""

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
_SCRIPT = ("$link = (New-Object -ComObject WScript.Shell).CreateShortcut($env:TE_LINK); $link.TargetPath = $env:TE_PROGRAM; "
           "$link.Arguments = $env:TE_ARGUMENTS; $link.IconLocation = $env:TE_ICON; $link.Save()")


def _link() -> Path:
    return Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "SendTo" / f"{APP_NAME}.lnk"


def _target() -> tuple[str, str]:
    if getattr(sys, "frozen", False):
        return sys.executable, ""
    return str(Path(sys.executable).with_name("pythonw.exe")), f'"{Path(__file__).resolve().parents[1] / "__main__.py"}"'


def _note() -> Path:
    return paths.local_dir() / "send_to.txt"


def add() -> None:
    """Make the shortcut, or correct it if the program was moved."""
    program, arguments = _target()
    link, wanted = _link(), f"{program} {arguments}"
    if link.is_file() and _note().is_file() and _note().read_text(encoding="utf-8") == wanted:
        return
    link.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _SCRIPT], capture_output=True, text=True, timeout=60,
        creationflags=NO_WINDOW, env={**os.environ, "TE_LINK": str(link), "TE_PROGRAM": program, "TE_ARGUMENTS": arguments,
                                      "TE_ICON": str(paths.resource("ui", "icon.ico"))})
    if result.returncode or not link.is_file():
        raise ProcessingError("The entry in “Send to” could not be made")
    _note().parent.mkdir(parents=True, exist_ok=True)
    _note().write_text(wanted, encoding="utf-8")


def remove() -> None:
    _link().unlink(missing_ok=True)
    _note().unlink(missing_ok=True)
