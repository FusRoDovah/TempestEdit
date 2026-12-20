"""The entries in the context menu of Windows Explorer.

They are in the part of the registry that belongs to the user, so no administrator is needed. Everything has a
name that starts with TempestEdit and is removed completely when the menu is switched off.
"""

from __future__ import annotations

import ctypes
import sys
import winreg
from pathlib import Path
from typing import Any

from tempestedit import APP_NAME, __version__, conversions
from tempestedit.core import paths
from tempestedit.core.detect import ALIASES, ARCHIVE, AUDIO, DOCUMENT, EBOOK, IMAGE, PDF, VIDEO, FileInfo

BASE = "Software\\Classes"
_PREFIX = f"{APP_NAME}.Menu"
_VERB = APP_NAME
_CHANGED = 0x08000000

_PICTURES = ("png", "jpg", "webp", "avif", "pdf")
_TEXTS = ("pdf", "docx", "odt", "html", "md", "txt", "epub")
# kind: (endings, favourites for "Convert to", page in the app, name of the entry for it)
_KINDS: dict[str, tuple[tuple[str, ...], tuple[str, ...], str, str]] = {
    IMAGE: (("png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff", "avif", "ico", "heic", "heif", "jxl", "svg", "dng", "cr2", "cr3", "nef", "arw",
             "orf", "rw2", "raf"), _PICTURES, "image", "Resize or Edit Image"),
    "animation": (("gif",), ("mp4", "webm", "webp-moving", "apng", "frames"), "gif", "GIF Tools"),
    VIDEO: (("mp4", "mkv", "mov", "webm", "avi", "wmv", "m4v", "mpg", "mpeg", "flv"), ("mp4", "mkv", "webm", "mov", "gif", "mp3", "sound"),
            "video", "Video Tools"),
    AUDIO: (("mp3", "wav", "flac", "ogg", "opus", "m4a", "aac", "wma", "aiff"), ("mp3", "m4a", "ogg", "flac", "wav"), "audio", "Audio Tools"),
    PDF: (("pdf",), ("docx", "png", "jpg", "txt", "epub"), "pdf", "PDF Tools"),
    DOCUMENT: (("docx", "doc", "odt", "rtf", "md", "html", "htm", "txt", "xlsx", "xls", "ods", "csv", "pptx", "ppt", "odp"),
               (*_TEXTS, "xlsx", "ods", "csv", "pptx", "png"), "document", "Document Tools"),
    EBOOK: (("epub", "azw3", "mobi", "fb2"), ("epub", "azw3", "pdf", "docx", "txt"), "ebook", "Ebook Tools"),
    ARCHIVE: (("zip", "7z", "rar", "tar", "gz", "tgz", "bz2", "xz", "zst", "cab", "iso"), ("zip", "7z", "tar.gz"), "archive", "Look into Archive"),
}
_SMALLER = {*(_KINDS[IMAGE][0][:8]), "heic", "heif", "jxl", "gif", *_KINDS[VIDEO][0], *_KINDS[AUDIO][0], "pdf", "docx", "xlsx", "pptx", "odt", "ods", "odp"}

Entry = tuple[str, Any]  # title, and an action or a list of entries


def _command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --menu'
    program = Path(sys.executable).with_name("pythonw.exe")
    return f'"{program}" "{Path(__file__).resolve().parents[1] / "__main__.py"}" --menu'


def entries(kind: str, ending: str, wanted: dict[str, bool]) -> list[Entry]:
    """The menu for one file type. Without a kind it is the one for all other files and for folders."""
    found: list[Entry] = []
    endings, favourites, page, tools = _KINDS.get(kind, ((), (), "", ""))
    if kind and wanted["convert"]:
        info = FileInfo(Path(f"x.{ending}"), {"tgz": "tar.gz"}.get(ending, ALIASES.get(ending, ending)), IMAGE if kind == "animation" else kind, 0, kind == "animation")
        possible = conversions.targets(info)
        found.append(("Convert to", [(conversions.CATALOG[name].label, f"convert:{name}") for name in favourites if name in possible]))
    if ending in _SMALLER and wanted["compress"]:
        found.append(("Compress", "compress"))
    if kind == ARCHIVE and wanted["archive"]:
        found.append(("Extract", "extract"))
    if kind and wanted["tools"]:
        found.append((tools, f"open:{page}"))
    if kind != ARCHIVE and wanted["archive"]:
        found += [("Pack as ZIP", "pack:zip"), ("Pack as 7Z", "pack:7z")]
    return [*found, ("Open with TempestEdit", "open")]


# Registry ---------------------------------------------------------------


def _write(path: str, **values: str) -> None:
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, f"{BASE}\\{path}") as key:
        for name, value in values.items():
            winreg.SetValueEx(key, "" if name == "default" else name, 0, winreg.REG_SZ, value)


def _children(path: str) -> list[str]:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, f"{BASE}\\{path}".rstrip("\\")) as key:
            return [winreg.EnumKey(key, index) for index in range(winreg.QueryInfoKey(key)[0])]
    except FileNotFoundError:
        return []


def _delete(path: str) -> None:
    for child in _children(path):
        _delete(f"{path}\\{child}")
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, f"{BASE}\\{path}")
    except FileNotFoundError:
        pass


def _delete_empty(path: str) -> None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, f"{BASE}\\{path}") as key:
            if any(winreg.QueryInfoKey(key)[:2]):
                return
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, f"{BASE}\\{path}")
    except FileNotFoundError:
        pass


def _places() -> list[tuple[str, str, str]]:
    """(place in the registry, kind, ending)"""
    return [*((f"SystemFileAssociations\\.{ending}", kind, ending) for kind, (endings, *_) in _KINDS.items() for ending in endings),
            ("*", "", ""), ("Directory", "", "")]


def _write_menu(name: str, found: list[Entry]) -> None:
    command = _command()
    for number, (title, action) in enumerate(found, 1):
        place = f"{name}\\shell\\{number:02}"
        if isinstance(action, list):
            _write(place, MUIVerb=title, MultiSelectModel="Player", ExtendedSubCommandsKey=f"{name}.{number:02}")
            _write_menu(f"{name}.{number:02}", action)
        else:
            _write(place, MUIVerb=title, MultiSelectModel="Player")
            _write(f"{place}\\command", default=f'{command} {action} "%1"')


def _signature(wanted: dict[str, bool]) -> str:
    return f"{__version__} {_command()} {sorted(wanted.items())}"


def install(wanted: dict[str, bool]) -> None:
    remove(False)
    icon = str(paths.resource("ui", "icon.ico"))
    for place, kind, ending in _places():
        name = f"{_PREFIX}.{ending or 'all'}"
        _write(f"{place}\\shell\\{_VERB}", MUIVerb=APP_NAME, Icon=icon, MultiSelectModel="Player", ExtendedSubCommandsKey=name)
        _write_menu(name, entries(kind, ending, wanted))
    _write(_PREFIX, default=_signature(wanted))
    _announce()


def remove(announce: bool = True) -> None:
    for place, _, _ in _places():
        _delete(f"{place}\\shell\\{_VERB}")
        if place.startswith("System"):
            _delete_empty(f"{place}\\shell")
            _delete_empty(place)
    for name in _children(""):
        if name == _PREFIX or name.startswith(f"{_PREFIX}."):
            _delete(name)
    if announce:
        _announce()


def is_current(wanted: dict[str, bool]) -> bool:
    """False if the app was moved or updated since the entries were written."""
    try:
        return winreg.QueryValue(winreg.HKEY_CURRENT_USER, f"{BASE}\\{_PREFIX}") == _signature(wanted)
    except OSError:
        return False


def is_mine() -> bool:
    """Whether the entries start this copy of the program."""
    try:
        return f" {_command()} [" in winreg.QueryValue(winreg.HKEY_CURRENT_USER, f"{BASE}\\{_PREFIX}")
    except OSError:
        return False


def _announce() -> None:
    ctypes.windll.shell32.SHChangeNotify(_CHANGED, 0, None, None)


def apply(settings: Any) -> None:
    """Bring the menu in line with the settings."""
    wanted = {name: getattr(settings, f"menu_{name}") for name in ("convert", "compress", "tools", "archive")}
    if not settings.menu_on:
        if _PREFIX in _children(""):
            remove()
    elif not is_current(wanted):
        install(wanted)
