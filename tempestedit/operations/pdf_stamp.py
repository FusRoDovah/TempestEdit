"""Page numbers, headers, footers and watermarks for the pages of PDF files."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from pikepdf import Pdf

from tempestedit.core import pdf as pdfs
from tempestedit.core import pdf_draw, pdf_form
from tempestedit.core.detect import PDF, FileInfo
from tempestedit.core.errors import ProcessingError
from tempestedit.core.pdf_draw import Drawing, Fonts, Sheet
from tempestedit.operations import edits
from tempestedit.operations.base import Context, Operation
from tempestedit.operations.pdf_edit import Pictures, decimal

PLACES = tuple(f"{row}_{column}" for row in ("top", "bottom") for column in ("left", "center", "right"))
WATERMARKS = ("none", "text", "image")
_MM = 72 / 25.4


def roman(number: int) -> str:
    if not 0 < number < 4000:
        return str(number)
    result = ""
    for value, sign in ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"),
                        (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        result += sign * (number // value)
        number %= value
    return result


class PdfStamp(Operation):
    id = "pdf.stamp"
    reusable = True
    title = "Number & Watermark PDF"

    def accepts(self, info: FileInfo) -> bool:
        return info.kind == PDF

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        ranges = str(options.get("ranges") or "").strip()
        if ranges:
            pdfs.parse_ranges(ranges)
        cleaned = {
            **{place: str(options.get(place) or "")[:500] for place in PLACES},
            "ranges": ranges, "font": str(options.get("font") or ""), "size": decimal(options, "size", 2, 200, 10),
            "color": edits.color(options, "color", "#000000"), "margin": decimal(options, "margin", 0, 200, 10),
            "start": edits.number(options, "start", 0, 1_000_000, 1),
            "numbers": edits.choice(options, "numbers", ("1", "i", "I"), "1"),
            "mark": edits.choice(options, "mark", WATERMARKS, "none"),
            "mark_text": str(options.get("mark_text") or "")[:500], "mark_font": str(options.get("mark_font") or ""),
            "mark_image": str(options.get("mark_image") or ""), "mark_color": edits.color(options, "mark_color", "#808080"),
            "mark_size": edits.number(options, "mark_size", 1, 100, 70),
            "mark_angle": decimal(options, "mark_angle", -360, 360, -45),
            "mark_opacity": edits.number(options, "mark_opacity", 1, 100, 25),
            "mark_tile": bool(options.get("mark_tile")), "mark_below": bool(options.get("mark_below"))}
        for font in ("font", "mark_font"):
            pdf_draw.locate(cleaned[font])
        if cleaned["mark"] == "image" and cleaned["mark_image"] and not Path(cleaned["mark_image"]).is_file():
            raise ProcessingError("The picture for the watermark was moved or deleted")
        return cleaned

    @staticmethod
    def _marked(options: dict[str, Any]) -> bool:
        return bool({"text": options["mark_text"].strip(), "image": options["mark_image"]}.get(options["mark"]))

    def summary(self, options: dict[str, Any]) -> str:
        texts = [options[place] for place in PLACES if options[place].strip()]
        parts = ["page numbers"] if any("{page}" in text for text in texts) else []
        if any("{page}" not in text for text in texts):
            parts.append("header or footer")
        if self._marked(options):
            parts.append("watermark")
        if options["ranges"]:
            parts.append(f"pages {options['ranges']}")
        return " · ".join(parts) or "no changes"

    def run(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        if not any(options[place].strip() for place in PLACES) and not self._marked(options):
            raise ProcessingError("Enter a text for the pages, or choose a watermark")
        target = folder / "result.pdf"
        with pdfs.open_pdf(info.path) as pdf:
            self._apply(info, pdf, options, None, context)
            pdfs.save(pdf, target, encryption=pdf.is_encrypted)
        return target

    def preview(self, info: FileInfo, options: dict[str, Any], page: int) -> tuple[bytes, list[Any]]:
        with pdfs.open_pdf(info.path) as pdf:
            pdf_form.flatten_page(pdf, pdfs.page_of(pdf, page))  # fields need the whole document to be shown
            self._apply(info, pdf, options, page, Context())
            return pdfs.alone(pdf.pages[page]), []

    def _apply(self, info: FileInfo, pdf: Pdf, options: dict[str, Any], only: int | None, context: Context) -> None:
        count = len(pdf.pages)
        chosen = list(range(count))
        if options["ranges"]:
            chosen = list(dict.fromkeys(page for part in pdfs.parse_ranges(options["ranges"], count) for page in part))
        fonts, pictures = Fonts(pdf), Pictures(pdf, only is not None)
        marks: dict[tuple[float, float], Any] = {}
        last = self._number(options, len(chosen) - 1)
        values = {"{pages}": last, "{file}": info.path.stem, "{title}": pdfs.title(pdf) or info.path.stem,
                  "{date}": date.today().isoformat()}
        for done, page in enumerate(chosen):
            if only not in (None, page):
                continue
            context.step(0.9 * done / len(chosen))
            sheet = Sheet(pdf, pdf.pages[page])
            form = self._lines(Drawing(pdf, fonts), sheet, options, {**values, "{page}": self._number(options, done)})
            if self._marked(options):
                size = (round(sheet.width, 1), round(sheet.height, 1))
                if size not in marks:  # pages of the same size share it
                    marks[size] = self._watermark(Drawing(pdf, fonts), sheet, options, pictures)
                sheet.place([marks[size]], below=options["mark_below"], label="Watermark")
            if form is not None:
                sheet.place([form], label="Header" if any(options[place].strip() for place in PLACES[:3]) else "Footer")
        fonts.finish()

    @staticmethod
    def _number(options: dict[str, Any], position: int) -> str:
        number = options["start"] + position
        return str(number) if options["numbers"] == "1" else roman(number) if options["numbers"] == "i" else roman(number).upper()

    @staticmethod
    def _lines(drawing: Drawing, sheet: Sheet, options: dict[str, Any], values: dict[str, str]) -> Any | None:
        path, size, margin = pdf_draw.locate(options["font"]), options["size"], options["margin"] * _MM
        box = (margin, margin, sheet.width - margin, sheet.height - margin)
        if box[2] - box[0] < size or box[3] - box[1] < size:
            raise ProcessingError("The margin is too large for these pages")
        drawing.fill_color(options["color"])
        empty = True
        for place in PLACES:
            text = options[place]
            if not text.strip():
                continue
            for key, value in values.items():
                text = text.replace(key, value)
            lines = drawing.fonts.wrap(text, path, size, box[2] - box[0])
            row, align = place.split("_")
            top = box[3] if row == "top" else box[1] + size * pdf_draw.LINE * len(lines)
            drawing.paragraph(lines, (box[0], 0, box[2], top), path, size, align)
            empty = False
        return None if empty else drawing.as_form((0, 0, sheet.width, sheet.height))

    @staticmethod
    def _watermark(drawing: Drawing, sheet: Sheet, options: dict[str, Any], pictures: Pictures) -> Any:
        wide = sheet.width * options["mark_size"] / 100
        path, size, lines, image = "", 0.0, [], None
        if options["mark"] == "text":
            path = pdf_draw.locate(options["mark_font"])
            lines = [line.strip() for line in options["mark_text"].split("\n") if line.strip()]
            size = min(2000.0, 100 * wide / max(1.0, max(drawing.fonts.width(line, path, 100) for line in lines)))
            high = size * pdf_draw.LINE * len(lines)
        else:
            image, (across, down) = pictures.get(options["mark_image"])
            high = wide * down / across
        turn = pdf_draw.turned(options["mark_angle"], 0, 0)
        box = (-wide / 2, -high / 2, wide / 2, high / 2)
        places = [(sheet.width / 2, sheet.height / 2)]
        if options["mark_tile"]:
            outer = pdf_draw.bounds(turn, box)
            across, down = (max(20.0, side * 1.15) for side in (outer[2] - outer[0], outer[3] - outer[1]))
            places = [(x * across, y * down) for y in range(int(sheet.height / down) + 2)
                      for x in range(int(sheet.width / across) + 2)]
        drawing.opacity(options["mark_opacity"])
        drawing.fill_color(options["mark_color"])
        for x, y in places:
            drawing.add(f"q 1 0 0 1 {pdf_draw.numbers(x, y)} cm", f"{pdf_draw.numbers(*turn.shorthand)} cm")
            if image is None:
                drawing.paragraph(lines, box, path, size, "center")
            else:
                drawing.picture(image, box)
            drawing.add("Q")
        return drawing.as_form((0, 0, sheet.width, sheet.height))
