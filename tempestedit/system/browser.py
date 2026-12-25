"""Turns web pages into PDF files with Microsoft Edge, which is a part of Windows."""

from __future__ import annotations

import os
import subprocess
import time
from functools import cache
from pathlib import Path
from typing import Callable

from tempestedit.core.errors import ProcessingError
from tempestedit.system.processes import Family

_LONGEST = 120


@cache
def find() -> Path | None:
    import winreg
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            place = winreg.QueryValue(root, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe")
            if Path(place).is_file():
                return Path(place)
        except OSError:
            continue
    for variable in ("ProgramFiles(x86)", "ProgramFiles"):
        place = Path(os.environ.get(variable, "")) / r"Microsoft\Edge\Application\msedge.exe"
        if place.is_file():
            return place
    return None


def _finished(file: Path) -> bool:
    try:
        with file.open("rb") as opened:
            opened.seek(max(0, file.stat().st_size - 32))
            return b"%%EOF" in opened.read()
    except OSError:
        return False


def print_pdf(page: Path, target: Path, folder: Path, step: Callable[[float], None], online: bool = False) -> None:
    """Print a local page. Unless `online`, nothing can be loaded from or sent to the internet."""
    program = find()
    if not program:
        raise ProcessingError("Microsoft Edge was not found")
    command = [str(program), "--headless=new", "--disable-gpu", "--no-first-run", "--disable-extensions",
               "--disable-sync", "--disable-background-networking", f"--user-data-dir={folder / 'browser'}",
               "--no-pdf-header-footer", "--generate-pdf-document-outline", f"--print-to-pdf={target}"]
    if not online:
        command += ["--host-resolver-rules=MAP * ~NOTFOUND", "--proxy-server=127.0.0.1:9"]
    family = Family([*command, page.as_uri()], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL)
    try:
        end = time.monotonic() + _LONGEST
        while family.alive() and not _finished(target):
            step(0.5)
            if time.monotonic() > end:
                raise ProcessingError("This page takes too long to load")
            time.sleep(0.1)
    finally:
        family.end()
    if not _finished(target):
        raise ProcessingError("Microsoft Edge could not turn this page into a PDF")
