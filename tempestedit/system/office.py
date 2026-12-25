"""LibreOffice: finds it and gives it work."""

from __future__ import annotations

import json
import logging
import os
import queue
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Any

from tempestedit.core import paths
from tempestedit.core.errors import Cancelled, ProcessingError
from tempestedit.system.downloads import Installer, Missing, Source, Step, discard
from tempestedit.system.processes import Family

log = logging.getLogger(__name__)

VERSION = "26.8.3"
_FILE = f"LibreOffice_{VERSION}_Win_x86-64.msi"
# The second address keeps old versions forever. Both files are identical.
_ADDRESSES = (
    f"https://download.documentfoundation.org/libreoffice/stable/{VERSION}/win/x86_64/{_FILE}",
    f"https://downloadarchive.documentfoundation.org/libreoffice/old/{VERSION}.1/win/x86_64/"
    f"LibreOffice_{VERSION}.1_Win_x86-64.msi")
_SOURCE = Source("LibreOffice", "office", VERSION, _ADDRESSES,
                 "0e6918c273eabbdbbd800ee0dacbbf130a14c13c2e4cec861b06dd59e015bf94",
                 376_311_808, 1_650_000_000, 840_000_000)
_IDLE = 180  # seconds until LibreOffice is closed
_OLDEST = 24  # older installations are not used

_PROFILE = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="BlockUntrustedRefererLinks" oor:op="fuse"><value>true</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="DisableActiveContent" oor:op="fuse"><value>true</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="DisableMacrosExecution" oor:op="fuse"><value>true</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/History"><prop oor:name="PickListSize" oor:op="fuse"><value>0</value></prop></item>
<item oor:path="/org.openoffice.Office.Jobs/Jobs/org.openoffice.Office.Jobs:Job['UpdateCheck']/Arguments"><prop oor:name="AutoCheckEnabled" oor:op="fuse"><value>false</value></prop></item>
</oor:items>
"""
_MESSAGES = {
    "password": "This document is protected with a password, which can be entered in Convert and Split",
    "wrong password": "The password is wrong, or the document is damaged",
    "unreadable": "This document is damaged or not what its name says",
    "failed": "LibreOffice could not convert this document",
}


def _complete(folder: Path) -> bool:
    return (folder / "program" / "soffice.exe").is_file() and (folder / "program" / "python.exe").is_file()


def _installed() -> Path | None:
    """A LibreOffice that the user installed."""
    import winreg
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(root, r"SOFTWARE\LibreOffice\LibreOffice") as key:
                for index in range(winreg.QueryInfoKey(key)[0]):
                    version = winreg.EnumKey(key, index)
                    with winreg.OpenKey(key, version) as entry:
                        folder = Path(winreg.QueryValueEx(entry, "Path")[0]).parent.parent
                    if int(version.split(".")[0]) >= _OLDEST and _complete(folder):
                        return folder
        except (OSError, ValueError):
            continue
    return None


def _trim(folder: Path) -> None:
    """Delete what a program without windows never needs: half of everything."""
    for name in ("help", "program/resource", "share/gallery"):
        discard(folder / name)
    for file in folder.glob("*.msi"):
        discard(file)
    for file in (folder / "share" / "extensions").rglob("*"):
        # Spelling and synonyms. Hyphenation stays, because it changes where lines end.
        if file.suffix in (".aff", ".dic", ".dat", ".idx") and not file.name.startswith("hyph"):
            discard(file)


installer = Installer(_SOURCE, _complete, _installed, _trim)
find = installer.find


# Giving it work ---------------------------------------------------------


class Office:
    """One LibreOffice in the background. It can only do one thing at a time."""

    def __init__(self) -> None:
        self._turn = threading.Lock()
        self._family: Family | None = None
        self._answers: queue.Queue[str | None] = queue.Queue()
        self._timer: threading.Timer | None = None
        self._closing = False

    def run(self, step: Step = lambda _: None, **task: Any) -> Any:
        while not self._turn.acquire(timeout=0.2):
            step(0)
        try:
            if self._timer:
                self._timer.cancel()
            if not self._family:
                self._start(step)
            assert self._family and self._family.process.stdin
            log.info("LibreOffice: %s %s", task["task"], task.get("filter"))
            try:
                self._family.process.stdin.write(json.dumps(task) + "\n")
                self._family.process.stdin.flush()
            except OSError:
                pass  # it ended; the missing answer tells
            answer = self._answer(step)
        except BaseException:
            self._end()  # it may still be busy with the cancelled task
            raise
        finally:
            if self._family:
                self._timer = threading.Timer(_IDLE, self._idle)
                self._timer.daemon = True
                self._timer.start()
            self._turn.release()
        if "error" in answer:
            log.info("LibreOffice: %s", answer)
            raise ProcessingError(_MESSAGES.get(answer["error"], _MESSAGES["failed"]))
        return answer["ok"]

    def _start(self, step: Step) -> None:
        folder = find()
        if not folder:
            raise Missing(installer)
        profile = installer.home() / "profile"
        for attempt in range(2):
            if self._closing:
                raise Cancelled
            settings = profile / "user" / "registrymodifications.xcu"
            if not settings.exists():
                settings.parent.mkdir(parents=True, exist_ok=True)
                settings.write_text(_PROFILE, encoding="utf-8")
            program = folder / "program"
            clean = {key: value for key, value in os.environ.items() if not key.startswith("PYTHON")}
            self._answers = queue.Queue()
            self._family = Family(
                [str(program / "python.exe"), str(paths.resource("system", "office_worker.py")),
                 str(program / "soffice.exe"), str(profile)],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                encoding="utf-8", env=clean, cwd=program)
            threading.Thread(target=self._listen, args=(self._family, self._answers), daemon=True).start()
            try:
                self._answer(step)
                return
            except ProcessingError:
                self._end()
                if attempt:
                    raise ProcessingError("LibreOffice does not start") from None
                shutil.rmtree(profile, ignore_errors=True)  # a damaged profile is the usual reason

    @staticmethod
    def _listen(family: Family, answers: queue.Queue[str | None]) -> None:
        assert family.process.stdout
        for line in family.process.stdout:
            answers.put(line)
        answers.put(None)

    def _answer(self, step: Step) -> dict[str, Any]:
        done = 0.0
        while True:
            step(done)
            try:
                line = self._answers.get(timeout=0.2)
            except queue.Empty:
                continue
            if line is None:
                if self._closing:
                    raise Cancelled
                raise ProcessingError("LibreOffice stopped while it worked on this document")
            answer = json.loads(line)
            if "progress" not in answer:
                return answer
            done = answer["progress"]

    def _end(self) -> None:
        if self._family:
            self._family.end()
            self._family = None

    def _idle(self) -> None:
        if self._turn.acquire(blocking=False):
            try:
                self._end()
            finally:
                self._turn.release()

    def close(self) -> None:
        self._closing = True
        if self._timer:
            self._timer.cancel()
        family = self._family
        if family:
            family.end()

    def remove(self) -> None:
        """Delete the downloaded copy."""
        if not self._turn.acquire(timeout=1):
            raise ProcessingError("Wait until all jobs are finished")
        try:
            self._end()
            installer.remove()
        finally:
            self._turn.release()


_office = Office()
run = _office.run
remove = _office.remove


def stop_all() -> None:
    installer.close()
    _office.close()
