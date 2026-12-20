"""Archives: pack, unpack and convert."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from tempestedit.core import archives
from tempestedit.core.detect import FileInfo
from tempestedit.core.errors import ProcessingError
from tempestedit.operations import edits
from tempestedit.operations.base import Context, Operation


def _password(options: dict[str, Any], key: str = "password") -> str:
    given = str(options.get(key) or "")
    if re.search(r"[\x00-\x1f]", given) or len(given) > 200:
        raise ProcessingError("This password contains characters that are not allowed, or it is too long")
    return given


def _packing(options: dict[str, Any], key: str) -> dict[str, Any]:
    """What creating and converting have in common. `key` is the option with the password of the new archive."""
    fmt = edits.choice(options, "format", archives.TARGETS, "zip")
    password = _password(options, key) if fmt in archives.PROTECTED else ""
    if fmt == "zip" and not password.isascii():
        raise ProcessingError("Passwords of ZIP files can only contain English letters, digits and common signs. 7Z allows all")
    if options.get("protected") and fmt in archives.PROTECTED and not password:
        # From the history: never write an open archive where there was a protected one.
        raise ProcessingError("Passwords are never stored. Please create this archive again in Archive Tools")
    return {"format": fmt, "level": edits.choice(options, "level", tuple(archives.LEVELS), "normal"), key: password,
            "protected": bool(password), "hide_names": bool(options.get("hide_names")) and fmt == "7z" and bool(password)}


def _label(options: dict[str, Any]) -> str:
    return options["format"].upper() + (" · with password" if options.get("protected") else "")


class ArchiveCreate(Operation):
    """`sources` are the files and folders that go into one archive; without them every file gets its own.

    `without` are files in these folders that are left out. `part` is the size of the parts in MB.
    """

    id = "archive.create"
    title = "Create Archive"
    secrets = ("password",)

    def accepts(self, info: FileInfo) -> bool:
        return True

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        packing = _packing(options, "password")
        part = edits.number(options, "part", 0, 100_000, 0) if packing["format"] in archives.PROTECTED else 0
        return {**packing, "part": part, "sources": [str(entry) for entry in options.get("sources") or []],
                "without": [str(entry) for entry in options.get("without") or []],
                "name": re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(options.get("name") or "")).strip(" .")[:150]}

    def summary(self, options: dict[str, Any]) -> str:
        count = len(options["sources"])
        return _label(options) + (f" of {count} files and folders" if count > 1 else "") \
            + (f" · parts of {options['part']:g} MB" if options["part"] else "")

    def name(self, info: FileInfo, options: dict[str, Any]) -> str:
        if options["name"]:
            return options["name"]
        if len(options["sources"]) > 1:
            return info.path.parent.name or "Archive"
        # GZ and others do not store how the file was called, so its ending stays.
        if info.path.is_dir() or options["format"] in archives.ONE_FILE:
            return info.path.name
        return archives.title_of(info.path) if archives.usable(info) else info.path.stem

    def inputs(self, info: FileInfo, options: dict[str, Any]) -> list[Path]:
        return archives.contents(self._sources(info, options), [Path(entry) for entry in options["without"]])

    @staticmethod
    def _sources(info: FileInfo, options: dict[str, Any]) -> list[Path]:
        return [Path(entry) for entry in options["sources"]] or [info.path]

    def run(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        return archives.pack(self._sources(info, options), options["format"], folder, self.name(info, options), context.step,
                             options["level"], options["password"], options["hide_names"], round(options["part"] * 1_000_000),
                             [Path(entry) for entry in options["without"]])


class ArchiveExtract(Operation):
    """`wanted` are the paths of files and folders in the archive; without them everything is unpacked."""

    id = "archive.extract"
    reusable = True
    title = "Extract Archive"
    secrets = ("password",)

    def accepts(self, info: FileInfo) -> bool:
        return archives.usable(info)

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        return {"password": _password(options), "wanted": [str(entry) for entry in options.get("wanted") or []]}

    def summary(self, options: dict[str, Any]) -> str:
        count = len(options["wanted"])
        return f"{count} chosen" if count else "everything"

    def name(self, info: FileInfo, options: dict[str, Any]) -> str:
        title = archives.title_of(info.path)
        return Path(title).stem if info.format in archives.SINGLE else title

    def run(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        result = archives.unpack(info.path, info.format, folder, context.step, options["password"], options["wanted"])
        if result.is_dir() and not any(result.iterdir()):
            raise ProcessingError("This archive is empty")
        return archives.without_double_folder(result, self.name(info, options))


class ArchiveConvert(Operation):
    """`password` opens the archive, `new_password` protects the new one."""

    id = "archive.convert"
    reusable = True
    title = "Convert Archive"
    secrets = ("password", "new_password")

    def accepts(self, info: FileInfo) -> bool:
        return archives.usable(info)

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        return {**_packing(options, "new_password"), "password": _password(options)}

    def summary(self, options: dict[str, Any]) -> str:
        return _label(options)

    def name(self, info: FileInfo, options: dict[str, Any]) -> str:
        title = archives.title_of(info.path)
        return Path(title).stem if info.format in archives.SINGLE and options["format"] not in archives.ONE_FILE else title

    def run(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        return archives.convert(info.path, info.format, options["format"], folder, context.step, options["level"],
                                options["password"], options["new_password"], options["hide_names"])
