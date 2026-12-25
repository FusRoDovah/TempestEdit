"""The fonts installed in Windows or on the phone, by name."""

from __future__ import annotations

import os
import re
from functools import cache
from pathlib import Path

from tempestedit.system import phone


_PHONE = Path("/system/fonts")
_STYLES = {"Regular": "", "Bold": " Bold", "Italic": " Italic", "BoldItalic": " Bold Italic"}


def _on_phone() -> dict[str, str]:
    """Android has no list with names. Its files are called like Roboto-Regular.ttf."""
    found: dict[str, str] = {}
    for file in sorted(_PHONE.iterdir()):
        name, _, style = file.stem.partition("-")
        if file.suffix not in (".ttf", ".otf", ".ttc") or style not in ("", *_STYLES) or re.match(r"Noto(Sans|Serif)[A-Z]|Android", name):
            continue  # one file for each script of the world, which nobody would choose from a list
        title = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name.replace("MS", ""))
        found.setdefault(title + _STYLES.get(style, ""), str(file))
    # The names that texts in PDF files ask for. Android has Roboto, Noto Serif and a font with fixed widths.
    for name, like in (("Arial", "Roboto"), ("Times New Roman", "Noto Serif"), ("Courier New", "Droid Sans Mono")):
        for style in _STYLES.values():
            if place := found.get(like + style) or found.get(like):
                found.setdefault(name + style, place)
    for name, file in (("Noto Sans CJK", "NotoSansCJK-Regular.ttc"), ("Symbols", "NotoSansSymbols-Regular-Subsetted.ttf"),
                       ("Symbols 2", "NotoSansSymbols-Regular-Subsetted2.ttf")):
        if (_PHONE / file).is_file():
            found[name] = str(_PHONE / file)
    return dict(sorted(found.items(), key=lambda entry: entry[0].lower()))


@cache
def installed() -> dict[str, str]:
    """Font names with their files, from the lists Windows keeps for the computer and the user."""
    if phone.ACTIVE and _PHONE.is_dir():
        return _on_phone()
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
