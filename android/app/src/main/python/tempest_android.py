"""Runs TempestEdit inside the Android app: what app.py is on the PC. Host is the Java side (Host.java)."""

from __future__ import annotations

import logging
import os
import shutil
import stat
import threading
import time
import zipfile
from logging.handlers import RotatingFileHandler
from pathlib import Path

from com.fusrodovah.tempestedit import Host
from java import jarray
from java.lang import String

log = logging.getLogger("tempestedit")
_program = None
_originals: Path


class Phone:
    """The phone, as mobile.py uses it."""

    def choose(self, kinds, several: bool) -> list[str]:
        return [str(path) for path in Host.choose(jarray(String)(kinds), several, str(_originals))]

    def open(self, path: str) -> None:
        if not Host.open(path):
            self._none("No app on this phone can open this file")

    def share(self, files: list[str]) -> None:
        Host.share(jarray(String)(files))

    def folder(self) -> None:
        if not Host.folder():
            self._none("The results are in the folder Download/TempestEdit")

    def url(self, address: str) -> None:
        if not Host.url(address):
            self._none("There is no browser on this phone")

    def tell(self, script: str) -> None:
        Host.tell(script)

    def finished(self, files: list[str]) -> None:
        if files:
            Host.finished(jarray(String)(files))

    @staticmethod
    def _none(text: str) -> None:
        from tempestedit.core.errors import ProcessingError
        raise ProcessingError(text)


def _unpack_ffmpeg(files: Path, native: Path) -> None:
    """The libraries of FFmpeg come packed. The program itself has to stay where Android has put it."""
    packed = [native / "libffmpeg.zip.so", native / "libffmpeg.more.zip.so"]
    folder = files / "ffmpeg"
    stamp, state = folder / "state.txt", " ".join(f"{part.stat().st_size} {part.stat().st_mtime_ns} {part.parent.parent.parent.name}" for part in packed)
    if not stamp.is_file() or stamp.read_text() != state:
        shutil.rmtree(folder, ignore_errors=True)
        for part in packed:
            with zipfile.ZipFile(part) as archive:
                for entry in archive.infolist():
                    target = folder / entry.filename
                    if not entry.filename.startswith("usr/lib/") or ".." in entry.filename or ".so" not in target.name:
                        continue
                    target.parent.mkdir(parents=True, exist_ok=True)
                    if stat.S_ISLNK(entry.external_attr >> 16):
                        target.symlink_to(archive.read(entry).decode())
                    else:
                        with archive.open(entry) as source, target.open("wb") as copy:
                            shutil.copyfileobj(source, copy, 1 << 20)
        stamp.write_text(state)
    os.environ["LD_LIBRARY_PATH"] = str(folder / "usr/lib")
    os.environ["TEMPESTEDIT_FFMPEG"] = str(native / "libffmpeg.so")
    os.environ["TEMPESTEDIT_FFPROBE"] = str(native / "libffprobe.so")


def _keep_awake() -> None:
    """The phone stops apps in the background; long work has to go on."""
    now = ""
    while True:
        time.sleep(1.5)
        try:
            wanted = _program.busy()
            if wanted != now:
                Host.keepAlive(wanted or None)
                now = wanted
        except Exception:
            log.exception("Looking for background work failed")
            time.sleep(30)


def start(files: str, output: str, native: str) -> str:
    """Start the program and its server. Returns the address of the page."""
    global _program, _originals
    home = Path(files) / "data"
    home.mkdir(parents=True, exist_ok=True)
    os.environ["TEMPESTEDIT_HOME"] = str(home)
    os.environ["TEMPEST_DIR"] = str(Path(files) / "tempest")
    _originals = Path(files) / "originals"  # copies of the chosen files, only as long as the app runs
    shutil.rmtree(_originals, ignore_errors=True)
    _originals.mkdir()
    handler = RotatingFileHandler(home / "tempestedit.log", maxBytes=1_000_000, backupCount=1, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.getLogger().addHandler(handler)
    log.setLevel(logging.INFO)
    _unpack_ffmpeg(Path(files), Path(native))

    from tempestedit import __version__
    from tempestedit.mobile import Program, Server

    _program = Program(Phone(), Path(output))
    server = Server(_program.bridge)
    server.start()
    threading.Thread(target=_keep_awake, daemon=True, name="awake").start()
    log.info("Started %s", __version__)
    return server.url


def originals() -> str:
    return str(_originals)


def given(files) -> None:
    _program.bridge._given([str(file) for file in files])
