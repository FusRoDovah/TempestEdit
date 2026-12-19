"""Calibre: converts ebooks from and to the formats of Kindle and others.

Only its command line programs are used, with settings of their own. So the library, the settings
and the plugins of an installed Calibre never play a role.
"""

from __future__ import annotations

import logging
import os
import queue
import re
import shutil
import subprocess
import threading
from pathlib import Path

from tempestedit.core.errors import Cancelled, ProcessingError
from tempestedit.system.downloads import Installer, Missing, Source, Step, discard
from tempestedit.system.processes import Family

log = logging.getLogger(__name__)

VERSION = "9.21.0"
_FILE = f"calibre-64bit-{VERSION}.msi"
_SOURCE = Source("Calibre", "calibre", VERSION,
                 (f"https://download.calibre-ebook.com/{VERSION}/{_FILE}",
                  f"https://github.com/kovidgoyal/calibre/releases/download/v{VERSION}/{_FILE}"),
                 "7cf0b104dc427adebd89284b6d3324da687be29a14a956ec734c14557d9d682c",
                 296_878_080, 970_000_000, 420_000_000)
_PROGRAMS = ("ebook-convert.exe", "ebook-meta.exe")

_running: set[Family] = set()
_lock = threading.Lock()
_closing = False


def _programs(folder: Path) -> Path:
    inner = folder / "PFiles64" / "Calibre2"  # the way it is unpacked
    return inner if inner.is_dir() else folder


def _complete(folder: Path) -> bool:
    return all((_programs(folder) / name).is_file() for name in _PROGRAMS)


def _installed() -> Path | None:
    places = [Path(os.environ.get("ProgramFiles", "")) / "Calibre2"]
    if found := shutil.which("ebook-convert"):
        places.append(Path(found).parent)
    return next((place for place in places if _complete(place)), None)


def _trim(folder: Path) -> None:
    """Delete what only the windows of Calibre need."""
    app = _programs(folder) / "app"
    for name in ("translations", "resources/langtool"):
        discard(app / name)
    for pattern in ("bin/Qt6WebEngineCore.dll", "bin/onnxruntime.dll", "bin/DirectML.dll", "bin/opengl32sw.dll",
                    "resources/qtwebengine*"):
        for file in app.glob(pattern):
            discard(file)
    for file in folder.glob("*.msi"):
        discard(file)


installer = Installer(_SOURCE, _complete, _installed, _trim)
find = installer.find


def run(program: str, args: list[str], folder: Path, step: Step) -> str:
    """Run one of the programs and return what it says. `folder` is for its temporary files."""
    place = find()
    if not place:
        raise Missing(installer)
    private = folder / "calibre"
    (private / "temp").mkdir(parents=True, exist_ok=True)
    clean = {key: value for key, value in os.environ.items() if not key.startswith(("PYTHON", "CALIBRE"))}
    clean.update(CALIBRE_CONFIG_DIRECTORY=str(private), CALIBRE_TEMP_DIR=str(private / "temp"),
                 CALIBRE_OVERRIDE_LANG="en", PYTHONIOENCODING="utf-8")
    with _lock:
        if _closing:
            raise Cancelled
        family = Family([str(_programs(place) / f"{program}.exe"), *args], stdin=subprocess.DEVNULL,
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                        errors="replace", env=clean, cwd=folder)
        _running.add(family)
    said: list[str] = []
    lines: queue.Queue[str | None] = queue.Queue()

    def listen() -> None:
        assert family.process.stdout
        for line in family.process.stdout:
            lines.put(line)
        lines.put(None)

    threading.Thread(target=listen, daemon=True).start()
    try:
        done = 0.0
        while True:
            step(done)
            try:
                line = lines.get(timeout=0.2)
            except queue.Empty:
                continue
            if line is None:
                break
            said.append(line)
            if found := re.match(r"(\d{1,3})% ", line):
                done = min(0.99, int(found[1]) / 100)
        code = family.process.wait()
    finally:
        family.end()
        with _lock:
            _running.discard(family)
    output = "".join(said)
    if code:
        if _closing:
            raise Cancelled
        log.info("%s %s\n%s", program, args, output)
        if "DRM" in output:
            raise ProcessingError("This book is protected against copying (DRM). TempestEdit does not remove such "
                                  "protection")
        raise ProcessingError("Calibre could not read this book. It may be damaged")
    return output


def stop_all() -> None:
    global _closing
    installer.close()
    with _lock:
        _closing = True
        for family in _running:
            family.process.kill()
