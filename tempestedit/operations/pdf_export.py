"""Save the pages of a PDF as images or text, or take out the images it contains."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any, Iterator

import pikepdf
from pikepdf import Name, PdfImage
from PIL import Image

from tempestedit.core import pdf as pdfs
from tempestedit.core.detect import PDF, FileInfo
from tempestedit.core.errors import ProcessingError
from tempestedit.operations import edits
from tempestedit.operations.base import Context, Operation

log = logging.getLogger(__name__)

PICTURES = ("png", "jpg", "tiff")


class PdfExport(Operation):
    id = "pdf.export"
    reusable = True
    title = "Export PDF"

    def accepts(self, info: FileInfo) -> bool:
        return info.kind == PDF

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        ranges = str(options.get("ranges") or "").strip()
        if ranges:
            pdfs.parse_ranges(ranges)
        return {"format": edits.choice(options, "format", (*PICTURES, "txt", "images", "files"), "png"),
                "ranges": ranges, "dpi": edits.number(options, "dpi", 36, 600, 150),
                "quality": edits.number(options, "quality", 10, 100, 85)}

    def summary(self, options: dict[str, Any]) -> str:
        fmt = options["format"]
        parts = [{"images": "contained images", "txt": "text", "files": "attached files"}.get(fmt, fmt.upper())]
        if fmt in PICTURES:
            parts.append(f"{options['dpi']} DPI")
        if options["ranges"]:
            parts.append(f"pages {options['ranges']}")
        return " · ".join(parts)

    def run(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        with pdfs.open_pdf(info.path) as pdf:  # also checks the author's restrictions
            count = len(pdf.pages)
            pages = list(range(count))
            if options["ranges"]:
                pages = list(dict.fromkeys(
                    page for part in pdfs.parse_ranges(options["ranges"], count) for page in part))
            if options["format"] == "files":
                return _attached(pdf, folder, context)
            if options["format"] == "images":
                return _contained(pdf, pages, info.path.stem, folder, context)
        with pdfs.Pages(info.path) as source:
            if options["format"] == "txt":
                return _text(source, pages, folder, context)
            return _pictures(source, pages, info.path.stem, options, folder, context)


def _text(source: pdfs.Pages, pages: list[int], folder: Path, context: Context) -> Path:
    texts = []
    for done, page in enumerate(pages):
        context.step(done / len(pages))
        texts.append(source.text(page).strip())
    if not any(texts):
        raise ProcessingError("There is no text in these pages. Scans only contain pictures of it. Use Text Recognition")
    target = folder / "result.txt"
    target.write_text("\n\n".join(texts) + "\n", encoding="utf-8")
    return target


def _pictures(source: pdfs.Pages, pages: list[int], stem: str, options: dict[str, Any],
              folder: Path, context: Context) -> Path:
    fmt, dpi = options["format"], options["dpi"]
    extra: dict[str, Any] = {"dpi": (dpi, dpi)}
    if fmt == "jpg":
        extra.update(quality=options["quality"], optimize=True)
    elif fmt == "tiff":
        extra["compression"] = "tiff_adobe_deflate"
    output = folder / "result"
    output.mkdir()
    digits = len(str(len(source)))
    files = []
    for done, page in enumerate(pages):
        context.step(0.9 * done / len(pages))
        files.append(output / f"{stem} {page + 1:0{digits}}.{fmt}")
        source.picture(page, dpi=dpi).save(files[-1], **extra)
    if len(files) == 1:
        return files[0].rename(folder / f"result.{fmt}")
    if fmt != "tiff":
        return output

    def rest() -> Iterator[Image.Image]:
        for file in files[1:]:
            context.step(0.95)
            with Image.open(file) as image:
                yield image.copy()

    # One TIFF file can hold all pages.
    target = folder / "result.tiff"
    with Image.open(files[0]) as first:
        first.copy().save(target, save_all=True, append_images=rest(), **extra)
    return target


def _attached(pdf: pikepdf.Pdf, folder: Path, context: Context) -> Path:
    """The files that are attached to the document."""
    output = folder / "result"
    output.mkdir()
    files: list[Path] = []
    for name, entry in pdf.attachments.items():
        context.step(0)
        # The name comes from the document, so it must not lead to another folder.
        plain = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", (entry.filename or name).replace("\\", "/").split("/")[-1])
        plain = plain.strip(" .")[:150] or "file"
        target, number = output / plain, 1
        while target.exists():
            number += 1
            target = output / f"{Path(plain).stem} ({number}){Path(plain).suffix}"
        target.write_bytes(entry.get_file().read_bytes())
        files.append(target)
    if not files:
        raise ProcessingError("No files are attached to this PDF")
    return output


def _contained(pdf: pikepdf.Pdf, pages: list[int], stem: str, folder: Path,
               context: Context) -> Path:
    output = folder / "result"
    output.mkdir()
    found: dict[tuple[int, int], Any] = {}

    def collect(resources: Any, depth: int) -> None:
        objects = resources.get("/XObject") if resources is not None else None
        for entry in (objects.as_dict().values() if objects is not None else ()):
            if not isinstance(entry, pikepdf.Stream) or entry.objgen in found:
                continue
            if entry.get("/Subtype") == Name.Image:
                found[entry.objgen] = entry
            elif entry.get("/Subtype") == Name.Form and depth < 8:
                collect(entry.get("/Resources"), depth + 1)

    for page in pages:
        context.step(0)
        collect(pdf.pages[page].resources, 0)
    files: list[Path] = []
    for done, entry in enumerate(found.values()):
        context.step(done / len(found))
        try:
            files.append(Path(PdfImage(entry).extract_to(
                fileprefix=str(output / f"{stem} {done + 1:03}"))))
        except Exception:  # a kind of image that cannot stand alone
            log.info("Image %s was skipped", entry.objgen, exc_info=True)
    if not files:
        raise ProcessingError("The images in this PDF could not be read" if found
                              else "There are no images in these pages")
    return files[0].rename(folder / f"result{files[0].suffix}") if len(files) == 1 else output
