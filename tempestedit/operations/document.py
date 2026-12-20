"""Documents: convert, merge, split, make smaller and change their metadata."""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

from tempestedit.core import documents, packages, pdf, web
from tempestedit.core.detect import DOCUMENT, PDF, FileInfo, detect
from tempestedit.core.errors import ProcessingError
from tempestedit.operations import edits
from tempestedit.operations.base import Context, Operation
from tempestedit.operations.pdf_export import PdfExport
from tempestedit.system import office
from tempestedit.system.downloads import Missing

ALL = tuple(dict.fromkeys(fmt for source in (*documents.WRITER, *documents.PLAIN, *documents.SHEETS, *documents.SLIDES, "pdf")
                          for fmt in documents.targets(source)))
_DELIMITERS = {"comma": ",", "semicolon": ";", "tab": "\t"}
_NAMES = {"md": "Markdown", "txt": "Text", "png": "PNG pictures", "jpg": "JPG pictures"}


def _label(fmt: str) -> str:
    return _NAMES.get(fmt, fmt.upper())


def clean_common(options: dict[str, Any]) -> dict[str, Any]:
    """What every conversion has to know."""
    return {"password": str(options.get("password") or ""),
            "archive": bool(options.get("archive", False)), "dpi": edits.choice(options, "dpi", (0, 72, 150, 300), 0),
            "paper": edits.choice(options, "paper", tuple(web.PAPER), "a4"),
            "landscape": bool(options.get("landscape", False)),
            "margin": edits.number(options, "margin", 0, 60, 18),
            "online": bool(options.get("online", False)),
            "delimiter": _DELIMITERS.get(options.get("delimiter", "comma"), options.get("delimiter"))
            if options.get("delimiter", "comma") in (*_DELIMITERS, *_DELIMITERS.values()) else ",",
            "pdf_mode": edits.choice(options, "pdf_mode", ("flow", "layout"), "flow"),
            "images": bool(options.get("images", True))}


class NeedsProgram(Operation):
    """Gets LibreOffice or Calibre the first time it is needed, then tries again."""

    def run(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        attempt = 0
        while True:
            attempt += 1
            place = folder / f"try {attempt}"
            place.mkdir()
            try:
                return self.work(info, options, place, context)
            except Missing as need:
                need.installer.ensure(lambda done: context.step(0.95 * done))

    def work(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        raise NotImplementedError


class DocumentConvert(NeedsProgram):
    id = "document.convert"
    reusable = True
    title = "Convert Document"
    secrets = ("password",)

    def accepts(self, info: FileInfo) -> bool:
        return documents.usable(info)

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        return {"format": edits.choice(options, "format", ALL, "pdf"), **clean_common(options)}

    def summary(self, options: dict[str, Any]) -> str:
        parts = [_label(options["format"])]
        if options["format"] == "pdf" and options["archive"]:
            parts.append("PDF/A")
        return " · ".join(parts)

    def work(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        wanted = options["format"]
        if wanted not in documents.targets(info.format):
            raise ProcessingError(f"This is already {'an' if info.format[0] in 'ox' else 'a'} {info.format.upper()} file"
                                  if wanted == info.format else
                                  f"{info.format.upper()} files cannot become {_label(wanted)}")
        if wanted in documents.PICTURES:
            made = documents.to_pdf(info.path, info.format, options, folder, lambda done: context.step(0.7 * done))
            export = PdfExport()
            output = folder / "pictures"
            output.mkdir()
            # The pictures are named after the PDF, which has the name of the document.
            return export.run(detect(made), export.clean({"format": wanted, "dpi": options["dpi"] or 150}), output,
                              Context(report=lambda done: context.step(0.7 + 0.3 * done)))
        return documents.convert(info.path, info.format, wanted, options, folder, context.step)


class DocumentMerge(NeedsProgram):
    """`sources` are the files in their order."""

    id = "document.merge"
    title = "Merge Documents"

    def accepts(self, info: FileInfo) -> bool:
        return documents.usable(info)

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        return {"sources": [str(entry) for entry in options.get("sources") or []],
                "format": edits.choice(options, "format", ("pdf", "docx", "odt", "xlsx", "ods"), "pdf"),
                "name": re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(options.get("name") or "")).strip(" .")[:150],
                **clean_common(options)}

    def summary(self, options: dict[str, Any]) -> str:
        count = len(options["sources"])
        return f"{_label(options['format'])}" + (f" from {count} files" if count else "")

    def name(self, info: FileInfo, options: dict[str, Any]) -> str:
        return options["name"] or f"{info.path.stem} merged"

    def inputs(self, info: FileInfo, options: dict[str, Any]) -> list[Path]:
        return [Path(entry) for entry in options["sources"]] or [info.path]

    def work(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        wanted = options["format"]
        sources = [detect(path) for path in self.inputs(info, options)]
        if len(sources) < 2:
            raise ProcessingError("Add at least two documents")
        allowed = {"docx": documents.WRITER + documents.PLAIN, "xlsx": documents.SHEETS}
        allowed["odt"], allowed["ods"] = allowed["docx"], allowed["xlsx"]
        parts = []
        for number, source in enumerate(sources):
            if not self.accepts(source) or source.format not in allowed.get(wanted, (source.format,)):
                raise ProcessingError(f"{source.path.name} cannot become a part of {_label(wanted)}. PDF takes everything")
            place = folder / f"part {number}"
            place.mkdir()

            def step(done: float, start: int = number) -> None:
                context.step(0.85 * (start + done) / len(sources))
            try:
                if wanted == "pdf":
                    parts.append(documents.to_pdf(source.path, source.format, options, place, step))
                elif source.format in documents.WRITER + ("xlsx", "xls", "ods"):
                    parts.append(source.path)
                else:  # plain formats
                    parts.append(documents.convert(source.path, source.format, wanted, options, place, step))
            except Missing:
                raise
            except ProcessingError as exc:
                raise ProcessingError(f"{source.path.name}: {exc}") from exc
        for number, part in enumerate(parts):
            if part in parts[:number]:  # LibreOffice opens every file only once
                parts[number] = Path(shutil.copyfile(part, folder / f"part {number}" / part.name))
        target = folder / f"result.{wanted}"
        if wanted == "pdf":
            self._join(sources, parts, target)
        else:
            office.run(lambda done: context.step(0.9), task="merge_texts" if wanted in ("docx", "odt") else "merge_sheets",
                       sources=[str(part) for part in parts], names=[source.path.stem for source in sources],
                       target=str(target), filter=documents.filter_of(wanted, wanted))
        return target

    @staticmethod
    def _join(sources: list[FileInfo], parts: list[Path], target: Path) -> None:
        opened = []
        try:
            with pdf.Assembly() as result:
                for source, part in zip(sources, parts):
                    opened.append(pdf.open_pdf(part))
                    for index in range(len(opened[-1].pages)):
                        result.add(opened[-1], source.path.stem, index)
                result.finish(target)
        finally:
            for entry in opened:
                entry.close()


class DocumentSplit(NeedsProgram):
    """Texts at their headings, spreadsheets into sheets, presentations into slides."""

    id = "document.split"
    reusable = True
    title = "Split Document"
    secrets = ("password",)

    def accepts(self, info: FileInfo) -> bool:
        return info.kind == DOCUMENT and info.format in (*documents.WRITER, *documents.SHEETS[:3], *documents.SLIDES)

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        return {"level": edits.number(options, "level", 1, 3, 1), "password": str(options.get("password") or "")}

    def summary(self, options: dict[str, Any]) -> str:
        return "one file per part"

    def work(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        output = folder / "result"
        output.mkdir()
        if info.format in documents.WRITER:
            fmt = "odt" if info.format == "odt" else "docx"
            plain = documents.same_kind(info.path, info.format, fmt, {**clean_common({}), **options}, folder, context.step)
            names = packages.split_text(plain, fmt, options["level"], output, context.step)
        else:
            fmt = info.format
            names = office.run(context.step, task="split", source=str(info.path), folder=str(output), suffix=f".{fmt}",
                               filter=documents.filter_of(fmt, fmt), password=options["password"])
            if len(names) < 2:
                raise ProcessingError("This document has only one part")
        digits = len(str(len(names)))
        for number, name in enumerate(names, 1):
            safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")[:80].strip() or info.path.stem
            (output / f"{number}.{fmt}").rename(output / f"{number:0{max(2, digits)}} {safe}.{fmt}")
        return output


class DocumentCompress(Operation):
    id = "document.compress"
    reusable = True
    title = "Compress Document"

    def accepts(self, info: FileInfo) -> bool:
        return info.kind == DOCUMENT and info.format in (*packages.OOXML, *packages.ODF)

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        return {"side": edits.number(options, "side", 0, 20_000, 1920),
                "quality": edits.number(options, "quality", 10, 100, 80)}

    def summary(self, options: dict[str, Any]) -> str:
        return f"{options['quality']}%" + (f" · images up to {options['side']} px" if options["side"] else "")

    def run(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        target = folder / f"result.{info.path.suffix[1:].lower() or info.format}"
        packages.compress(info.path, info.format, target, options["side"], options["quality"], context.step)
        if target.stat().st_size >= info.size:
            raise ProcessingError("This document cannot be made smaller with these settings")
        return target


class DocumentMetadata(Operation):
    id = "document.metadata"
    title = "Document Metadata"

    def accepts(self, info: FileInfo) -> bool:
        return info.kind == PDF or info.kind == DOCUMENT and info.format in (*packages.OOXML, *packages.ODF)

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        given = options.get("values") or {}
        return {"strip": bool(options.get("strip", False)),
                "values": {key: re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(given[key])).strip()[:5000]
                           for key in packages.FIELDS if key in given}}

    def summary(self, options: dict[str, Any]) -> str:
        changed = ", ".join(options["values"])
        return "all removed" + (f", new {changed}" if changed else "") if options["strip"] else changed or "unchanged"

    def run(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        if not options["strip"] and not options["values"]:
            raise ProcessingError("Nothing was changed")
        target = folder / f"result.{info.path.suffix[1:].lower() or info.format}"
        return packages.set_metadata(info.path, info.format, target, options["values"], options["strip"])
