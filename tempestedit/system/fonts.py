"""The fonts installed in Windows, by name."""

from __future__ import annotations

import os
import re
from functools import cache
from pathlib import Path


@cache
def installed() -> dict[str, str]:
    """Font names with their files, from the lists Windows keeps for the computer and the user."""
    import winreg
    found: dict[str, str] = {}
    system = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts") as key:
                for index in range(winreg.QueryInfoKey(key)[1]):
                    name, file, _ = winreg.EnumValue(key, index)
                    path = Path(str(file)) if os.path.isabs(str(file)) else system / str(file)
                    name = re.sub(r"\s*\((TrueType|OpenType)\)$", "", name).split(" & ")[0]
                    if path.suffix.lower() in (".ttf", ".otf", ".ttc") and path.is_file():
                        found.setdefault(name, str(path))
        except OSError:
            continue
    return dict(sorted(found.items(), key=lambda entry: entry[0].lower()))


def locate(name: str) -> str | None:
    """The file of a font name. A path to a font file is taken as it is."""
    if name.lower().endswith((".ttf", ".otf", ".ttc")):
        return name if Path(name).is_file() else None
    return installed().get(name)
