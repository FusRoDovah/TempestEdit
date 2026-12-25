"""Locates the external programs that do the heavy work."""

from __future__ import annotations

import os
import shutil
import sys
from functools import cache
from pathlib import Path


@cache
def find(name: str) -> str | None:
    """Look in a `bin` folder next to the application first, then on PATH."""
    if place := os.environ.get(f"TEMPESTEDIT_{name.upper()}"):  # the Android app has them among its libraries
        return place
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) \
        else Path(__file__).resolve().parents[2]
    bundled = base / "bin" / f"{name}.exe"
    return str(bundled) if bundled.is_file() else shutil.which(name)
