"""Passes wishes from newly started copies to the one that is already running.

Explorer starts one process for every selected file, so these stay tiny: each writes down what it was asked for
and ends. The first one becomes the app and collects everything. Nothing heavy may be imported here.
"""

from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path

from tempestedit.core import paths

OPEN = "open"  # or "open:page"; everything else is done without the main window
_STALE = 120.0  # seconds; older wishes are left over from a crash


def _folder() -> Path:
    return paths.local_dir() / "incoming"


def is_loud(action: str) -> bool:
    """Whether the main window is wanted."""
    return action.split(":")[0] == OPEN


def parse(arguments: list[str]) -> tuple[str, list[str]]:
    """`--menu action files...` from Explorer, or just files that shall be opened."""
    if arguments[:1] == ["--menu"] and len(arguments) > 2:
        return arguments[1], arguments[2:]
    return OPEN, [entry for entry in arguments if not entry.startswith("--")]


def send(action: str, files: list[str]) -> None:
    folder = _folder()
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{time.time_ns():020}-{uuid.uuid4().hex[:8]}"
    staged = folder / f"{name}.tmp"
    staged.write_text(json.dumps([action, [os.path.abspath(file) for file in files]]), encoding="utf-8")
    staged.rename(folder / f"{name}.json")


def _wishes() -> list[Path]:
    try:
        return sorted(_folder().glob("*.json"))
    except OSError:
        return []


def waiting() -> bool:
    return bool(_wishes())


def clear_old() -> None:
    for file in (*_wishes(), *_folder().glob("*.tmp")):
        try:
            if time.time() - file.stat().st_mtime > _STALE:
                file.unlink()
        except OSError:
            continue


def _read(file: Path) -> tuple[str, list[str]] | None:
    try:
        action, files = json.loads(file.read_text(encoding="utf-8"))
        return str(action), [str(entry) for entry in files]
    except (OSError, ValueError, TypeError):
        return None


def take(limit: float = 20.0) -> list[tuple[str, list[str]]]:
    """All wishes, the same ones together. Waits until no more files of a selection arrive."""
    end = time.monotonic() + limit
    while time.monotonic() < end:
        before = _wishes()
        found = [wish for wish in map(_read, before) if wish]
        if not any(files for _, files in found):
            break
        # An archive of a selection must not be started before the last file is known.
        time.sleep(1.5 if any(action.startswith("pack") for action, _ in found) else 0.5)
        if _wishes() == before:
            break
    result: dict[str, list[str]] = {}
    for file in _wishes():
        wish = _read(file)
        file.unlink(missing_ok=True)
        if wish:
            known = result.setdefault(wish[0], [])
            known += [entry for entry in wish[1] if entry not in known]
    return list(result.items())
