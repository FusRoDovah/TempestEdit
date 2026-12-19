"""LibreOffice: finds it, downloads it when it is needed for the first time, and gives it work.

An installed LibreOffice is used if there is one. Otherwise a copy of its own is unpacked into the
folder of TempestEdit, which needs no administrator rights and changes nothing else in Windows.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import queue
import shutil
import subprocess
import threading
import time
import urllib.request
import winreg
from pathlib import Path
from typing import Any, Callable

from tempestedit.core import paths
from tempestedit.core.errors import Cancelled, ProcessingError, describe
from tempestedit.system.processes import NO_WINDOW, Family

log = logging.getLogger(__name__)
Step = Callable[[float], None]

VERSION = "26.8.3"
_FILE = f"LibreOffice_{VERSION}_Win_x86-64.msi"
# The second address keeps old versions forever. Both files are identical.
_ADDRESSES = (
    f"https://download.documentfoundation.org/libreoffice/stable/{VERSION}/win/x86_64/{_FILE}",
    f"https://downloadarchive.documentfoundation.org/libreoffice/old/{VERSION}.1/win/x86_64/"
    f"LibreOffice_{VERSION}.1_Win_x86-64.msi")
_CHECKSUM = "0e6918c273eabbdbbd800ee0dacbbf130a14c13c2e4cec861b06dd59e015bf94"
DOWNLOAD_SIZE = 376_311_808
DISK_SIZE = 840_000_000
_UNPACKED_SIZE = 1_650_000_000  # before everything unneeded is deleted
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


class Missing(ProcessingError):
    """LibreOffice is needed, but not there yet."""

    def __init__(self) -> None:
        super().__init__("This needs LibreOffice, which is downloaded once")


def home() -> Path:
    return paths.local_dir() / "office"


def _complete(folder: Path) -> bool:
    return (folder / "program" / "soffice.exe").is_file() and (folder / "program" / "python.exe").is_file()


def _own() -> Path:
    return home() / VERSION


def _installed() -> Path | None:
    """A LibreOffice that the user installed."""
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


def find() -> Path | None:
    given = os.environ.get("TEMPESTEDIT_OFFICE")
    if given:
        return Path(given) if _complete(Path(given)) else None
    return _own() if _complete(_own()) else _installed()


# Getting LibreOffice ----------------------------------------------------


class Installer:
    """Downloads and unpacks once, no matter how many jobs wait for it."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._wanted = 0  # how many jobs and buttons wait
        self._asked = False  # the user pressed the button
        self._closing = False
        self.progress = 0.0
        self.phase = ""
        self.error = ""

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def status(self) -> dict[str, Any]:
        place = find()
        return {"ready": bool(place), "own": place == _own(), "running": self.running, "progress": self.progress,
                "phase": self.phase, "error": self.error, "version": VERSION,
                "download": DOWNLOAD_SIZE, "disk": DISK_SIZE}

    def _begin(self) -> None:
        if not self.running and not self._closing:
            self.error, self.progress, self.phase = "", 0.0, "Downloading"
            self._thread = threading.Thread(target=self._work, daemon=True)
            self._thread.start()

    def start(self) -> None:
        with self._lock:
            if not find():
                self._asked = True
                self._begin()

    def cancel(self) -> None:
        with self._lock:
            self._asked = False

    def close(self) -> None:
        self._closing = True

    def ensure(self, step: Step) -> None:
        """Wait until LibreOffice is there."""
        with self._lock:
            if find():
                return
            self._wanted += 1
            self._begin()
        try:
            while self.running:
                step(self.progress)
                time.sleep(0.2)
        finally:
            with self._lock:
                self._wanted -= 1
        if not find():
            raise ProcessingError(self.error or "LibreOffice was not downloaded")

    def _check(self) -> None:
        if self._closing or not (self._wanted or self._asked):
            raise Cancelled

    def _work(self) -> None:
        try:
            self._install()
        except Cancelled:
            self.error = ""
        except Exception as exc:
            log.warning("LibreOffice could not be prepared", exc_info=True)
            self.error = describe(exc)
        finally:
            self._asked = False
            self.phase = ""

    def _install(self) -> None:
        home().mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(home()).free < DOWNLOAD_SIZE + _UNPACKED_SIZE + 200_000_000:
            raise ProcessingError("LibreOffice needs 2.3 GB of free space while it is prepared, and 0.8 GB later")
        package = home() / f"{VERSION}.msi"
        fresh = home() / "unpacking"
        try:
            self._download(package)
            self.phase = "Unpacking"
            shutil.rmtree(fresh, ignore_errors=True)
            self._unpack(package, fresh)
            self._check()
            _trim(fresh)
            _retry(lambda: fresh.rename(_own()))
            package.unlink(missing_ok=True)
        finally:
            shutil.rmtree(fresh, ignore_errors=True)

    def _download(self, target: Path) -> None:
        if target.is_file():
            return  # only complete files have this name
        part = target.with_suffix(".part")
        problem: Exception | None = None
        for address in _ADDRESSES:
            try:
                self._fetch(address, part)
                problem = None
                break
            except OSError as exc:  # also everything urllib raises
                log.info("%s failed", address, exc_info=True)
                problem = exc
        if problem:
            raise ProcessingError("LibreOffice could not be downloaded. Check the internet connection. What "
                                  "was loaded is kept, so the next try goes on from there") from problem
        with part.open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != _CHECKSUM:
                file.close()
                part.unlink()
                raise ProcessingError("The download of LibreOffice was damaged. Please try again")
        part.replace(target)

    def _fetch(self, address: str, part: Path) -> None:
        done = part.stat().st_size if part.exists() else 0
        if done == DOWNLOAD_SIZE:
            return
        if done > DOWNLOAD_SIZE:
            part.unlink()
            done = 0
        request = urllib.request.Request(address, headers={"Range": f"bytes={done}-"} if done else {})
        with urllib.request.urlopen(request, timeout=30) as reply:
            if reply.status != 206:
                done = 0
            with part.open("ab" if done else "wb") as file:
                while block := reply.read(1 << 18):
                    file.write(block)
                    done += len(block)
                    self.progress = 0.8 * done / DOWNLOAD_SIZE
                    self._check()
        if done != DOWNLOAD_SIZE:
            raise OSError("The connection was interrupted")

    def _unpack(self, package: Path, folder: Path) -> None:
        # /a only unpacks. Nothing is installed, so no administrator rights are needed.
        process = subprocess.Popen(f'msiexec /a "{package}" /qn TARGETDIR="{folder}"', creationflags=NO_WINDOW)
        while process.poll() is None:  # must not be interrupted: a Windows service does the work
            self.progress = min(0.98, 0.8 + 0.18 * paths.folder_size(folder) / _UNPACKED_SIZE)
            time.sleep(1)
        if process.returncode == 1618:
            raise ProcessingError("Windows is installing another program. Try again when it is finished")
        if process.returncode or not _complete(folder):
            raise ProcessingError(f"LibreOffice could not be unpacked (Windows Installer: {process.returncode})")


def _retry(action: Callable[[], Any]) -> None:
    """Virus scanners keep new files open for a moment."""
    for left in reversed(range(20)):
        try:
            action()
            return
        except PermissionError:
            if not left:
                raise
            time.sleep(0.5)


def _trim(folder: Path) -> None:
    """Delete what a program without windows never needs: half of everything."""
    for name in ("help", "program/resource", "share/gallery"):
        shutil.rmtree(folder / name, ignore_errors=True)
    for file in folder.glob("*.msi"):
        file.unlink(missing_ok=True)
    for file in (folder / "share" / "extensions").rglob("*"):
        # Spelling and synonyms. Hyphenation stays, because it changes where lines end.
        if file.suffix in (".aff", ".dic", ".dat", ".idx") and not file.name.startswith("hyph"):
            file.unlink(missing_ok=True)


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
            raise Missing
        profile = home() / "profile"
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
        if installer.running:
            raise ProcessingError("LibreOffice is being prepared")
        if not self._turn.acquire(timeout=1):
            raise ProcessingError("Wait until all jobs are finished")
        try:
            self._end()
            if home().exists():
                _retry(lambda: shutil.rmtree(home()))
        finally:
            self._turn.release()


installer = Installer()
_office = Office()
run = _office.run
remove = _office.remove


def stop_all() -> None:
    installer.close()
    _office.close()
