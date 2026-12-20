"""Looks for new versions on GitHub, only if the user wants that. It downloads and installs nothing."""

from __future__ import annotations

import json
import re
import time
import urllib.request
from pathlib import Path
from typing import Any

from tempestedit import __version__
from tempestedit.core import paths
from tempestedit.core.errors import ProcessingError

PAGE = "https://github.com/FusRoDovah/TempestEdit/releases/latest"
_ASK = "https://api.github.com/repos/FusRoDovah/TempestEdit/releases/latest"
_DAY = 24 * 3600


def _note() -> Path:
    return paths.local_dir() / "update.json"


def _numbers(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def newer(tag: object) -> str:
    """The version of a tag like v1.2.0 if it is newer than this one, else nothing."""
    version = str(tag).removeprefix("v")
    return version if re.fullmatch(r"\d+\.\d+\.\d+", version) and _numbers(version) > _numbers(__version__) else ""


def look() -> str:
    """Ask GitHub for the newest version. Empty if this is it."""
    try:
        with urllib.request.urlopen(urllib.request.Request(_ASK, headers={"User-Agent": "TempestEdit"}), timeout=15) as reply:
            tag = str(json.loads(reply.read(2_000_000))["tag_name"])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ProcessingError("GitHub could not be asked. Check the internet connection") from exc
    paths.write_json(_note(), {"looked": time.time(), "tag": tag})
    return newer(tag)


def known() -> str:
    """The answer of the last day, or a new one."""
    stored = paths.read_json(_note())
    if isinstance(stored, dict) and isinstance(stored.get("looked"), (int, float)) and 0 <= time.time() - stored["looked"] < _DAY:
        return newer(stored.get("tag"))
    return look()
