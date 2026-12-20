"""Big helper programs that are only downloaded when they are needed for the first time.

They are unpacked into the folder of TempestEdit, which needs no administrator rights and changes
nothing else in Windows. Programs that the user already installed are used as they are.
"""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import stat
import subprocess
import threading
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from tempestedit.core import paths
from tempestedit.core.errors import Cancelled, ProcessingError, describe
from tempestedit.system.processes import NO_WINDOW

log = logging.getLogger(__name__)
Step = Callable[[float], None]


@dataclass(frozen=True)
class Source:
    name: str
    folder: str  # in the folder of TempestEdit
    version: str
    addresses: tuple[str, ...]  # of the same MSI file
    checksum: str
    download: int  # bytes
    unpacked: int  # before everything unneeded is deleted
    disk: int  # afterwards


class Missing(ProcessingError):
    """A program is needed, but not there yet."""

    def __init__(self, installer: Installer) -> None:
        super().__init__(f"This needs {installer.source.name}, which is downloaded once")
        self.installer = installer


class Installer:
    """Downloads and unpacks once, no matter how many jobs wait for it."""

    def __init__(self, source: Source, complete: Callable[[Path], bool], installed: Callable[[], Path | None],
                 trim: Callable[[Path], None]) -> None:
        self.source = source
        self._complete = complete
        self._installed = installed
        self._trim = trim
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._wanted = 0  # how many jobs wait
        self._asked = False  # the user pressed the button
        self._closing = False
        self.progress = 0.0
        self.phase = ""
        self.error = ""

    def home(self) -> Path:
        return paths.local_dir() / self.source.folder

    def own(self) -> Path:
        return self.home() / self.source.version

    def find(self) -> Path | None:
        given = os.environ.get(f"TEMPESTEDIT_{self.source.folder.upper()}")
        if given:
            return Path(given) if self._complete(Path(given)) else None
        return self.own() if self._complete(self.own()) else self._installed()

    def remove(self) -> None:
        """Delete the downloaded copy."""
        if self.running:
            raise ProcessingError(f"{self.source.name} is being prepared")
        if self.home().exists():
            retry(lambda: discard(self.home()))

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def status(self) -> dict[str, Any]:
        place = self.find()
        return {"ready": bool(place), "own": place == self.own(), "running": self.running, "progress": self.progress,
                "phase": self.phase, "error": self.error, "version": self.source.version, "name": self.source.name,
                "download": self.source.download, "disk": self.source.disk}

    def _begin(self) -> None:
        if not self.running and not self._closing:
            self.error, self.progress, self.phase = "", 0.0, "Downloading"
            self._thread = threading.Thread(target=self._work, daemon=True)
            self._thread.start()

    def start(self) -> None:
        with self._lock:
            if not self.find():
                self._asked = True
                self._begin()

    def cancel(self) -> None:
        with self._lock:
            self._asked = False

    def close(self) -> None:
        self._closing = True

    def ensure(self, step: Step) -> None:
        """Wait until the program is there."""
        with self._lock:
            if self.find():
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
        if not self.find():
            raise ProcessingError(self.error or f"{self.source.name} was not downloaded")

    def _check(self) -> None:
        if self._closing or not (self._wanted or self._asked):
            raise Cancelled

    def _work(self) -> None:
        try:
            self._install()
        except Cancelled:
            self.error = ""
        except Exception as exc:
            log.warning("%s could not be prepared", self.source.name, exc_info=True)
            self.error = describe(exc)
        finally:
            self._asked = False
            self.phase = ""

    def _space(self) -> None:
        if shutil.disk_usage(self.home()).free < self.source.download + self.source.unpacked + 200_000_000:
            raise ProcessingError(f"{self.source.name} needs {(self.source.download + self.source.unpacked) / 1e9 + 0.2:.1f} GB of "
                                  f"free space while it is prepared, and {self.source.disk / 1e9:.1f} GB later")

    def _install(self) -> None:
        self.home().mkdir(parents=True, exist_ok=True)
        self._space()
        package = self.home() / f"{self.source.version}.msi"
        fresh = self.home() / "unpacking"
        try:
            self._download(package)
            self.phase = "Unpacking"
            discard(fresh)
            self._unpack(package, fresh)
            self._check()
            self._trim(fresh)
            retry(lambda: fresh.rename(self.own()))
            package.unlink(missing_ok=True)
        finally:
            try:
                discard(fresh)
            except OSError:
                log.info("%s stays for now", fresh, exc_info=True)

    def _download(self, target: Path) -> None:
        if target.is_file():
            return  # only complete files have this name
        part = target.with_suffix(".part")
        problem: Exception | None = None
        for address in self.source.addresses:
            try:
                self._fetch(address, part)
                problem = None
                break
            except OSError as exc:  # also everything urllib raises
                log.info("%s failed", address, exc_info=True)
                problem = exc
        if problem:
            raise ProcessingError(f"{self.source.name} could not be downloaded. Check the internet connection. What "
                                  "was loaded is kept, so the next try goes on from there") from problem
        with part.open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != self.source.checksum:
                file.close()
                part.unlink()
                raise ProcessingError(f"The download of {self.source.name} was damaged. Please try again")
        part.replace(target)

    def _fetch(self, address: str, part: Path) -> None:
        done = part.stat().st_size if part.exists() else 0
        if done == self.source.download:
            return
        if done > self.source.download:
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
                    self.progress = 0.8 * done / self.source.download
                    self._check()
        if done != self.source.download:
            raise OSError("The connection was interrupted")

    def _unpack(self, package: Path, folder: Path) -> None:
        # /a only unpacks. Nothing is installed, so no administrator rights are needed.
        process = subprocess.Popen(f'msiexec /a "{package}" /qn TARGETDIR="{folder}"', creationflags=NO_WINDOW)
        while process.poll() is None:  # must not be interrupted: a Windows service does the work
            self.progress = min(0.98, 0.8 + 0.18 * paths.folder_size(folder) / self.source.unpacked)
            time.sleep(1)
        if process.returncode == 1618:
            raise ProcessingError("Windows is installing another program. Try again when it is finished")
        if process.returncode or not self._complete(folder):
            raise ProcessingError(f"{self.source.name} could not be unpacked (Windows Installer: {process.returncode})")


def discard(path: Path) -> None:
    """Delete a file or folder, also if it is write-protected."""
    def force(function: Callable[[str], Any], name: str, _: BaseException) -> None:
        os.chmod(name, stat.S_IWRITE)
        function(name)

    if path.is_dir():
        shutil.rmtree(path, onexc=force)
    elif path.exists():
        os.chmod(path, stat.S_IWRITE)
        path.unlink()


def retry(action: Callable[[], Any]) -> None:
    """Virus scanners keep new files open for a moment."""
    for left in reversed(range(20)):
        try:
            action()
            return
        except PermissionError:
            if not left:
                raise
            time.sleep(0.5)
