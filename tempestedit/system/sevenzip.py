"""7-Zip: packs and unpacks archives. Comes with the app in `bin`."""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Callable

from tempestedit.core.errors import Cancelled, ProcessingError
from tempestedit.system import tools
from tempestedit.system.processes import Family

log = logging.getLogger(__name__)

LOCKED = "This archive is protected. Enter its password"
WRONG = "The password is wrong"
_PROBLEMS = (
    (r"Wrong password", WRONG),
    (r"not enough space|disk is full", "The target disk is full"),
    (r"Unsupported Method", "This archive uses a method that 7-Zip does not know"),
    (r"Missing volume|Unexpected end of (archive|data)", "The archive is incomplete. Parts of it may be missing"),
    (r"CRC Failed|Data Error|Headers Error|as archive|is not archive|as \[|corrupt", "The archive is damaged"),
    (r"Can ?not allocate memory", "Not enough memory. Choose a lower compression"),
)
_SPACE = 100_000_000  # stop before Windows itself runs into trouble

_running: set[Family] = set()
_lock = threading.Lock()
_closing = False


class NeedsPassword(ProcessingError):
    """There is no password, or a wrong one."""


def run(args: list[str], step: Callable[[float], None] = lambda _: None, password: str = "", twice: bool = False,
        source: list[str] | None = None, space: Path | None = None, strict: bool = False) -> str:
    """Run 7-Zip and return its output.

    The password goes in through its input, so other programs never see it. `source` are the arguments of
    another 7-Zip whose output is read. `space` is a folder whose disk must not become full. With `strict`
    skipped files count as a failure.
    """
    program = tools.find("7z")
    if not program:
        raise ProcessingError("7-Zip is missing. Start TempestEdit.bat again")
    command = [program, *args, "-sccUTF-8", "-scsUTF-8", "-bsp1", "-y"]
    families: list[Family] = []
    with _lock:
        if _closing:
            raise Cancelled
        feed = subprocess.PIPE
        if source:
            first = Family([program, *source, "-so", "-bsp0", "-y"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL)
            families.append(first)
            _running.add(first)
            feed = first.process.stdout
        try:
            family = Family(command, stdin=feed, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except BaseException:
            for other in families:
                other.end()
                _running.discard(other)
            raise
        families.append(family)
        _running.add(family)
    process = family.process
    said: list[bytes] = []
    complaints: list[bytes] = []
    done = 0.0

    def listen() -> None:
        nonlocal done
        assert process.stdout
        while block := os.read(process.stdout.fileno(), 1 << 16):
            said.append(block)
            if found := re.findall(rb"(\d{1,3})%", block[-400:]):
                done = min(0.99, int(found[-1]) / 100)

    def complain() -> None:
        assert process.stderr
        complaints.append(process.stderr.read())

    threads = [threading.Thread(target=target, daemon=True) for target in (listen, complain)]
    try:
        if source:
            feed.close()  # only the two programs hold the pipe now
        else:
            assert process.stdin
            try:
                if password:
                    process.stdin.write(f"{password}\n".encode() * (2 if twice else 1))
                process.stdin.close()
            except OSError:
                pass  # it did not ask
        for thread in threads:
            thread.start()
        while threads[0].is_alive():
            step(done)
            if space and shutil.disk_usage(space).free < _SPACE:
                raise ProcessingError("The target disk is full")
            threads[0].join(0.2)
        threads[1].join(5)
        code = process.wait()
    finally:
        for entry in families:
            entry.end()
        with _lock:
            _running.difference_update(families)
    output = b"".join(said).decode("utf-8", "replace")
    if code == 0 or code == 1 and not strict:
        return output
    if _closing:
        raise Cancelled
    problems = b"".join(complaints).decode("utf-8", "replace").strip()
    log.info("7-Zip ended with %s: %s\n%s", code, args[0], problems)
    if not password and (code == 255 or "Enter password" in output):  # it asked for one and got no answer
        raise NeedsPassword(LOCKED)
    for pattern, text in _PROBLEMS:
        if re.search(pattern, problems, re.IGNORECASE):
            raise NeedsPassword(text) if text == WRONG else ProcessingError(text)
    lines = [line.strip() for line in problems.splitlines() if " : " in line]
    raise ProcessingError(lines[0][:300] if lines else "7-Zip could not finish this")


def stop_all() -> None:
    global _closing
    with _lock:
        _closing = True
        for family in _running:
            family.process.kill()
