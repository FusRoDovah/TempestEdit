"""Ebooks: convert, change metadata and covers, take out their contents."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from tempestedit.core import ebooks, epub
from tempestedit.core.detect import EBOOK, FileInfo
from tempestedit.core.errors import ProcessingError
from tempestedit.operations import edits
from tempestedit.operations.base import Context
from tempestedit.operations.document import NeedsProgram, clean_common

_NAMES = {"md": "Markdown", "txt": "Text", "azw3": "Kindle (AZW3)", "mobi": "Kindle (MOBI)"}


def _line(options: dict[str, Any], key: str, length: int = 500) -> str:
    return re.sub(r"[\x00-\x1f]+", " ", str(options.get(key) or "")).strip()[:length]


class EbookConvert(NeedsProgram):
    id = "ebook.convert"
    reusable = True
    title = "Convert Ebook"

    def accepts(self, info: FileInfo) -> bool:
        return ebooks.usable(info)

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        common = clean_common({"paper": "a5", "margin": 15, **options})
        language = _line(options, "language", 20)
        if language and not re.fullmatch(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*", language):
            raise ProcessingError("The language must be a code like en or de")
        return {"format": edits.choice(options, "format", ebooks.TARGETS, "epub"), **common, "title": _line(options, "title"),
                "author": _line(options, "author"), "language": language,
                "page_numbers": bool(options.get("page_numbers", True)), "first_page": bool(options.get("first_page", True))}

    def summary(self, options: dict[str, Any]) -> str:
        fmt = options["format"]
        return _NAMES.get(fmt, fmt.upper()) + (f" · {options['paper'].upper()}" if fmt == "pdf" else "")

    def work(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        return ebooks.convert(info.path, info.format, options["format"], options, folder, context.step)


class EbookMetadata(NeedsProgram):
    """`cover` is the path of a picture, or empty to keep the one that is there."""

    id = "ebook.metadata"
    title = "Ebook Metadata"

    def accepts(self, info: FileInfo) -> bool:
        return info.kind == EBOOK and info.format in ebooks.BOOKS

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        given = options.get("values") or {}
        values = {key: re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(given[key])).strip()[:20_000] for key in epub.FIELDS if key in given}
        for key in ("title", "language"):
            if key in values and not values[key]:
                raise ProcessingError(f"A book needs a {key}")
        if values.get("date") and not re.fullmatch(r"\d{4}(-\d\d(-\d\d)?)?", values["date"]):
            raise ProcessingError("The date must look like 2024, 2024-05 or 2024-05-31")
        return {"values": values, "cover": str(options.get("cover") or "")}

    def summary(self, options: dict[str, Any]) -> str:
        return ", ".join([*options["values"], *(["cover"] if options["cover"] else [])]) or "unchanged"

    def work(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        if not options["values"] and not options["cover"]:
            raise ProcessingError("Nothing was changed")
        target = folder / f"result.{info.format}"
        return ebooks.set_metadata(info.path, info.format, target, options["values"], options["cover"], folder, context.step)


class EbookExtract(NeedsProgram):
    id = "ebook.extract"
    reusable = True
    title = "Extract from Ebook"

    def accepts(self, info: FileInfo) -> bool:
        return info.kind == EBOOK and info.format in ebooks.BOOKS

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        return {"what": edits.choice(options, "what", ("cover", "pictures", "files"), "cover")}

    def summary(self, options: dict[str, Any]) -> str:
        return {"files": "all files"}.get(options["what"], options["what"])

    def name(self, info: FileInfo, options: dict[str, Any]) -> str:
        return f"{info.path.stem} {options['what']}"

    def work(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        return ebooks.extract(info.path, info.format, options["what"], EbookConvert().clean({}), folder, context.step)
