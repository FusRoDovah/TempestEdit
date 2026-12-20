"""Build PDF files from pages: merge, reorder, rotate, split, and images as pages."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

from pikepdf import Pdf
from PIL import Image

from tempestedit.core import pdf as pdfs
from tempestedit.core.detect import IMAGE, PDF, RAW, FileInfo, detect
from tempestedit.core.errors import ProcessingError
from tempestedit.operations import edits
from tempestedit.operations.base import Context, Operation
from tempestedit.operations.image_convert import READABLE, open_image, to_rgb

BLANK = -1
_MAX_PARTS = 2000
_ORIENTATION = 0x0112
DRAWING = 2500  # pixels of an SVG file on a page


def is_image(info: FileInfo) -> bool:
    return info.kind == IMAGE and info.format in READABLE and not info.animated


def untouched_jpeg(info: FileInfo) -> bytes | None:
    """JPEG data that can be used as it is, because nothing has to be turned or converted."""
    if info.format != "jpg":
        return None
    with Image.open(info.path) as image:
        if image.format != "JPEG" or image.mode not in ("L", "RGB") \
                or image.getexif().get(_ORIENTATION, 1) != 1:
            return None
    return info.path.read_bytes()


def photo_data(info: FileInfo, image: Image.Image) -> bytes | None:
    """JPEG data for a PDF. Photos that are no JPEG files would make it huge otherwise."""
    if (info.format in ("heic", "jxl") or info.format in RAW) and image.mode == "RGB":
        buffer = io.BytesIO()
        image.save(buffer, "JPEG", quality=93, subsampling=0)
        return buffer.getvalue()
    return untouched_jpeg(info)


def _safe_name(text: str) -> str:
    """A file name without the characters Windows forbids."""
    name = "".join("_" if char in '<>:"/\\|?*' or ord(char) < 32 else char for char in text)
    name = name.strip()
    return (name[:-4] if name.lower().endswith(".pdf") else name)[:150].strip(" .")


class PdfBuild(Operation):
    """`sources` are files, `pages` is a list of [source, page, turn] or [-1, width, height]."""

    id = "pdf.build"
    title = "Build PDF"

    def accepts(self, info: FileInfo) -> bool:
        return info.kind == PDF or is_image(info)

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        sources = [str(entry) for entry in options.get("sources") or []]
        pages: list[list[float]] = []
        for source, second, third in options.get("pages") or []:
            if int(source) == BLANK:
                pages.append([BLANK, *(min(14_400.0, max(3.0, float(side)))
                                       for side in (second, third))])
            elif 0 <= int(source) < len(sources) and int(second) >= 0 and int(third) % 90 == 0:
                pages.append([int(source), int(second), int(third) % 360])
            else:
                raise ProcessingError("A page belongs to an unknown file")
        if sources and not pages:
            raise ProcessingError("There are no pages left")
        if len(pages) > pdfs.MAX_PAGES:
            raise ProcessingError(f"At most {pdfs.MAX_PAGES} pages are possible")
        return {"sources": sources, "pages": pages,
                "name": _safe_name(str(options.get("name") or "")),
                "bookmarks": bool(options.get("bookmarks", True)),
                "image_page": edits.choice(options, "image_page", ("a4", "image"), "a4")}

    def summary(self, options: dict[str, Any]) -> str:
        if not options["sources"]:
            return "PDF"
        used = len({page[0] for page in options["pages"]} - {BLANK})
        count = len(options["pages"])
        return f"PDF · {count} page{'' if count == 1 else 's'}" \
            + (f" from {used} files" if used > 1 else "")

    def name(self, info: FileInfo, options: dict[str, Any]) -> str:
        return options["name"] or info.path.stem

    def inputs(self, info: FileInfo, options: dict[str, Any]) -> list[Path]:
        used = {page[0] for page in options["pages"]} - {BLANK}
        return [Path(options["sources"][index]) for index in sorted(used)] or [info.path]

    def run(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        # Without a list the whole file becomes a PDF, which turns an image into one.
        sources = [detect(Path(path)) for path in options["sources"]] or [info]
        for source in sources:
            if not self.accepts(source):
                raise ProcessingError(f"{source.path.name} cannot be added to a PDF")
        opened: dict[int, Pdf] = {}

        def document(number: int) -> Pdf:
            if number not in opened:
                try:
                    opened[number] = pdfs.open_pdf(sources[number].path)
                except ProcessingError as exc:
                    raise ProcessingError(f"{sources[number].path.name}: {exc}") from exc
            return opened[number]

        target = folder / "result.pdf"
        try:
            pages = options["pages"]
            if not options["sources"]:
                count = len(document(0).pages) if info.kind == PDF else 1
                pages = [[0, index, 0] for index in range(count)]
            with pdfs.Assembly() as result:
                for done, (number, second, third) in enumerate(pages):
                    context.step(0.9 * done / len(pages))
                    if number == BLANK:
                        result.blank(second, third)
                    elif sources[number].kind == PDF:
                        result.add(document(number), sources[number].path.stem, second, third)
                    else:
                        picture = to_rgb(open_image(sources[number], DRAWING))
                        result.image(picture, photo_data(sources[number], picture), options["image_page"], third)
                context.step(0.9)
                result.finish(target, options["bookmarks"])
        finally:
            for entry in opened.values():
                entry.close()
        return target


class PdfSplit(Operation):
    id = "pdf.split"
    reusable = True
    title = "Split PDF"

    def accepts(self, info: FileInfo) -> bool:
        return info.kind == PDF

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        mode = edits.choice(options, "mode", ("extract", "remove", "ranges", "every"), "extract")
        ranges = "" if mode == "every" else str(options.get("ranges") or "").strip()
        if mode != "every":
            pdfs.parse_ranges(ranges)
        return {"mode": mode, "ranges": ranges,
                "every": edits.number(options, "every", 1, pdfs.MAX_PAGES, 1),
                "bookmarks": bool(options.get("bookmarks", True))}

    def summary(self, options: dict[str, Any]) -> str:
        every, ranges = options["every"], options["ranges"]
        return {"extract": f"pages {ranges}", "remove": f"without pages {ranges}",
                "ranges": f"one file each for {ranges}",
                "every": "one file per page" if every == 1 else f"every {every} pages",
                }[options["mode"]]

    @staticmethod
    def parts(options: dict[str, Any], count: int) -> list[list[int]]:
        """The pages of every file that will be created."""
        if options["mode"] == "every":
            step = options["every"]
            return [list(range(first, min(first + step, count)))
                    for first in range(0, count, step)]
        ranges = pdfs.parse_ranges(options["ranges"], count)
        if options["mode"] == "ranges":
            return ranges
        chosen = [page for part in ranges for page in part]
        if options["mode"] == "remove":
            gone = set(chosen)
            chosen = [page for page in range(count) if page not in gone]
            if not chosen:
                raise ProcessingError("There are no pages left")
        return [chosen]

    def run(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        output = folder / "result"
        output.mkdir()
        with pdfs.open_pdf(info.path) as source:
            count = len(source.pages)
            parts = self.parts(options, count)
            if len(parts) > _MAX_PARTS:
                raise ProcessingError(f"This would create {len(parts)} files. At most "
                                      f"{_MAX_PARTS} are possible")
            done, total = 0, sum(map(len, parts))
            target = output
            for part in parts:
                with pdfs.Assembly() as result:
                    for index in part:
                        context.step(0.95 * done / total)
                        result.add(source, info.path.stem, index)
                        done += 1
                    target = self._free(output, info.path.stem, part, count)
                    result.finish(target, options["bookmarks"])
        return target.rename(folder / "result.pdf") if len(parts) == 1 else output

    @staticmethod
    def _free(folder: Path, stem: str, part: list[int], count: int) -> Path:
        digits = len(str(count))  # 007 keeps the files in order
        name = f"{stem} {part[0] + 1:0{digits}}"
        if len(part) > 1:
            name += f"-{part[-1] + 1:0{digits}}"
        target, number = folder / f"{name}.pdf", 1
        while target.exists():  # the same range was entered twice
            number += 1
            target = folder / f"{name} ({number}).pdf"
        return target
