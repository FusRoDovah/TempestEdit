"""Recognise the text of scans and photos: as searchable PDF files or as plain text."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image
from pikepdf import Pdf

from tempestedit.core import pdf as pdfs
from tempestedit.core import pdf_draw
from tempestedit.core.detect import PDF, FileInfo
from tempestedit.core.errors import ProcessingError
from tempestedit.core.pdf_draw import Drawing, Fonts, Sheet
from tempestedit.operations import edits
from tempestedit.operations.base import Context, Operation
from tempestedit.operations.image_convert import open_image, to_rgb
from tempestedit.operations.pdf_pages import DRAWING, is_image, photo_data
from tempestedit.system import ocr

ENOUGH = 30  # letters of a page that already has text. Scans often have a stamped page number
_DPI = 300
_SIDE = 5000  # pixels


@dataclass
class Page:
    found: ocr.Found
    size: tuple[int, int]  # of the picture, the way it can be read
    turn: int  # how far the page has to be turned clockwise to be read

    @property
    def text(self) -> str:
        return "\n".join(" ".join(word.text for word in line) for line in self.found.lines)


def recognise(image: Image.Image, language: str, turns: bool = True) -> Page:
    """Read a picture. Pages that lie on their side or upside down are found by trying."""
    best = Page(ocr.read(image, language), image.size, 0)
    if turns and best.found.doubtful:
        for turn, how in ((90, Image.Transpose.ROTATE_270), (180, Image.Transpose.ROTATE_180), (270, Image.Transpose.ROTATE_90)):
            turned = image.transpose(how)
            found = ocr.read(turned, language)
            if found.weight > max(12, 1.5 * best.found.weight):
                best = Page(found, turned.size, turn)
    return best


def has_text(text: str) -> bool:
    return sum(not char.isspace() for char in text) >= ENOUGH


def page_image(pages: pdfs.Pages, index: int) -> Image.Image:
    width, height = pages.size(index)
    limit = min(_SIDE, ocr.largest())
    if max(width, height) * _DPI / 72 > limit:
        return pages.picture(index, side=limit)
    return pages.picture(index, dpi=_DPI)


def add_layer(pdf: Pdf, index: int, page: Page, fonts: Fonts) -> None:
    """Put the words invisibly above their pictures, so that they can be found and copied."""
    if page.turn:
        pdf.pages[index].rotate(page.turn, relative=True)
    sheet = Sheet(pdf, pdf.pages[index])
    across, down = sheet.width / page.size[0], sheet.height / page.size[1]
    drawing = Drawing(pdf, fonts)
    if page.found.angle:
        turn = pdf_draw.turned(page.found.angle, sheet.width / 2, sheet.height / 2)
        drawing.add(f"{pdf_draw.numbers(*turn.shorthand)} cm")
    path = pdf_draw.locate("")
    for line in page.found.lines:
        top, bottom = min(word.top for word in line) * down, max(word.bottom for word in line) * down
        size = max(1.0, (bottom - top) * 0.95)
        base = sheet.height - bottom + size * 0.2
        for word in line:
            natural = fonts.width(word.text, path, size)
            if natural > 0:
                # Stretched to the width of the word in the picture. 3 Tr makes it invisible.
                stretch = max(1.0, 100 * (word.right - word.left) * across / natural)
                drawing.add(f"3 Tr {pdf_draw.numbers(stretch)} Tz")
                # The space keeps words apart when they are copied, also at the end of a line.
                drawing.text(word.text + " ", word.left * across, base, path, size)
    if page.found.lines:
        sheet.place([drawing.as_form((-sheet.width, -sheet.height, 2 * sheet.width, 2 * sheet.height))])


class PdfOcr(Operation):
    id = "pdf.ocr"
    reusable = True
    title = "Recognise Text"

    def accepts(self, info: FileInfo) -> bool:
        return info.kind == PDF or is_image(info)

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        language = str(options.get("language") or "")
        if language and language not in dict(ocr.languages()):
            raise ProcessingError(f"Windows cannot read the language {language} on this computer")
        ranges = str(options.get("ranges") or "").strip()
        if ranges:
            pdfs.parse_ranges(ranges)
        return {"format": edits.choice(options, "format", ("pdf", "txt"), "pdf"), "language": language, "ranges": ranges,
                "turn": bool(options.get("turn", True))}

    def summary(self, options: dict[str, Any]) -> str:
        return " · ".join(filter(None, ["searchable PDF" if options["format"] == "pdf" else "text", options["language"],
                                        options["ranges"] and f"pages {options['ranges']}"]))

    def run(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        context.step(0)
        if info.kind != PDF:
            return self._picture(info, options, folder, context)
        target = folder / f"result.{options['format']}"
        texts: list[str] = []
        read = 0
        with pdfs.open_pdf(info.path) as pdf, pdfs.Pages(info.path) as source:
            fonts = Fonts(pdf, strict=False)
            count = len(source)
            chosen = list(range(count))
            if options["ranges"]:
                chosen = list(dict.fromkeys(page for part in pdfs.parse_ranges(options["ranges"], count) for page in part))
            for done, index in enumerate(chosen):
                context.step(0.95 * done / len(chosen))
                known = source.text(index)
                if has_text(known):
                    texts.append(known.strip())
                    continue
                page = recognise(page_image(source, index), options["language"], options["turn"])
                texts.append(page.text)
                read += bool(page.found.lines)
                if options["format"] == "pdf":
                    add_layer(pdf, index, page, fonts)
            if options["format"] == "txt":
                return _write(texts, target)
            if not read:
                raise ProcessingError("These pages already have text that can be searched" if any(map(has_text, texts))
                                      else "No text was recognised in these pages")
            context.step(0.95)
            fonts.finish()
            pdfs.save(pdf, target, encryption=pdf.is_encrypted)
        return target

    @staticmethod
    def _picture(info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        image = to_rgb(open_image(info, DRAWING))
        page = recognise(smaller(image), options["language"], options["turn"])
        context.step(0.6)
        target = folder / f"result.{options['format']}"
        if options["format"] == "txt":
            return _write([page.text], target)
        if not page.found.lines:
            raise ProcessingError("No text was recognised in this picture")
        with pdfs.Assembly() as result:
            result.image(image, photo_data(info, image), "image")
            fonts = Fonts(result.pdf, strict=False)
            add_layer(result.pdf, 0, page, fonts)
            fonts.finish()
            result.pdf.docinfo["/Title"] = info.path.stem
            result.finish(target)
        return target


def smaller(image: Image.Image) -> Image.Image:
    """A copy Windows accepts. Transparent parts become white like paper."""
    if image.mode == "RGBA":
        paper = Image.new("RGB", image.size, "white")
        paper.paste(image, mask=image.getchannel("A"))
        image = paper
    copy = image.convert("L")
    copy.thumbnail((min(_SIDE, ocr.largest()),) * 2, Image.Resampling.LANCZOS)
    return copy


def _write(texts: list[str], target: Path) -> Path:
    if not any(text.strip() for text in texts):
        raise ProcessingError("No text was recognised")
    target.write_text("\n\n".join(text.strip() for text in texts) + "\n", encoding="utf-8")
    return target


def look(path: Path, index: int, language: str) -> dict[str, Any]:
    """The text of one page and its words in parts of the page, for the user interface."""
    with pdfs.open_pdf(path), pdfs.Pages(path) as source:
        known = source.text(index)
        if has_text(known):
            return {"text": known.strip(), "boxes": [], "known": True, "turn": 0}
        page = recognise(page_image(source, index), language)
    width, height = page.size
    boxes = []
    turn = pdf_draw.turned(page.found.angle, width / 2, height / 2)
    for line in page.found.lines:
        for word in line:
            # Upwards, like everything that is drawn
            left, bottom, right, top = pdf_draw.bounds(turn, (word.left, height - word.bottom, word.right, height - word.top))
            box = [left / width, 1 - top / height, right / width, 1 - bottom / height]
            for _ in range(page.turn // 90):  # back to the way the page is shown now
                box = [box[1], 1 - box[2], box[3], 1 - box[0]]
            boxes.append([round(side, 5) for side in box])
    return {"text": page.text, "boxes": boxes, "known": False, "turn": page.turn}

