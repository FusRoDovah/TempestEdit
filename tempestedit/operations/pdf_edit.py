"""Add texts, pictures, drawings and comments to PDF pages, and change single lines of text.

Every item has a `page` and a `box` in parts of the shown page (0 to 1, from the upper left corner).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy
import pikepdf
from PIL import Image, ImageChops
from pikepdf import Array, Dictionary, Name, Pdf

from tempestedit.core import pdf as pdfs
from tempestedit.core import pdf_draw, pdf_form, pdf_text
from tempestedit.core.detect import PDF, FileInfo, detect
from tempestedit.core.errors import ProcessingError
from tempestedit.core.pdf_draw import Box, Drawing, Fonts, Sheet, numbers
from tempestedit.operations import edits
from tempestedit.operations.base import Context, Operation
from tempestedit.operations.image_convert import open_image, to_rgb
from tempestedit.operations.pdf_pages import DRAWING, is_image, photo_data

KINDS = ("text", "image", "ink", "shape", "mark", "note", "replace")
SHAPES = ("rectangle", "ellipse", "line", "arrow")
MARKS = ("highlight", "underline", "strike")
ALIGN = ("left", "center", "right")
_MAX_ITEMS = 5000
_MAX_POINTS = 20_000
_NOTE = 20.0  # points
_DRAFT = 1400  # pixels of pictures in a preview


def decimal(item: dict[str, Any], key: str, low: float, high: float, default: float) -> float:
    value = item.get(key)
    try:
        number = default if value in (None, "") else float(value)
    except (TypeError, ValueError):
        raise ProcessingError(f"{key.capitalize()} must be a number") from None
    if not low <= number <= high:  # also catches NaN
        raise ProcessingError(f"{key.capitalize()} must be between {low:g} and {high:g}")
    return number


def _box(value: Any, flat: bool = False) -> list[float]:
    wrong = ProcessingError("The position of an item is not valid")
    try:
        left, top, right, bottom = (float(side) for side in value)
    except (TypeError, ValueError):
        raise wrong from None
    least = 0.0 if flat else 1e-4
    if not (-2 <= left <= right <= 3 and -2 <= top <= bottom <= 3 and right - left >= least and bottom - top >= least):
        raise wrong
    return [left, top, right, bottom]


def _optional_color(item: dict[str, Any], key: str) -> str:
    return edits.color(item, key, "#000000") if item.get(key) else ""


def _clean_item(item: dict[str, Any]) -> dict[str, Any]:
    kind = edits.choice(item, "kind", KINDS, None)
    cleaned: dict[str, Any] = {"kind": kind, "page": edits.number(item, "page", 0, pdfs.MAX_PAGES, 0),
                               "color": edits.color(item, "color", "#000000")}
    if kind != "mark":
        cleaned["box"] = _box(item.get("box"), flat=kind in ("shape", "note", "ink"))
    if kind in ("text", "replace", "note", "mark"):
        cleaned["text"] = str(item.get("text") or "")[:20_000]
    if kind in ("text", "replace"):
        cleaned.update(font=str(item.get("font") or ""), size=decimal(item, "size", 1, 1000, 12))
        pdf_draw.locate(cleaned["font"])
    if kind in ("text", "image", "ink", "shape"):
        cleaned["opacity"] = edits.number(item, "opacity", 1, 100, 100)
        cleaned["angle"] = decimal(item, "angle", -360, 360, 0)
    if kind == "replace":
        cleaned.update(objects=[int(entry) for entry in item.get("objects") or []], old=_box(item.get("old")),
                       base=decimal(item, "base", -2, 3, 0), text=cleaned["text"].replace("\n", " "))
    elif kind == "text":
        cleaned.update(align=edits.choice(item, "align", ALIGN, "left"), back=_optional_color(item, "back"))
    elif kind == "image":
        cleaned.update(path=str(item.get("path") or ""), clear=bool(item.get("clear")))
        if not Path(cleaned["path"]).is_file():
            raise ProcessingError("A picture was moved or deleted")
    elif kind == "ink":
        strokes = [[[float(x), float(y)] for x, y in stroke] for stroke in item.get("strokes") or [] if stroke]
        if not strokes or sum(map(len, strokes)) > _MAX_POINTS:
            raise ProcessingError("A drawing is empty or too large")
        cleaned.update(strokes=strokes, width=decimal(item, "width", 0.1, 200, 2))
    elif kind == "shape":
        cleaned.update(shape=edits.choice(item, "shape", SHAPES, "rectangle"), width=decimal(item, "width", 0, 200, 2),
                       fill=_optional_color(item, "fill"), ends=[float(entry) for entry in (item.get("ends") or (0, 0, 1, 1))[:4]])
    elif kind == "mark":
        cleaned.update(style=edits.choice(item, "style", MARKS, "highlight"), quads=[_box(quad) for quad in item.get("quads") or []])
        if not cleaned["quads"]:
            raise ProcessingError("There is no text to mark")
    return cleaned


def without_white(image: Image.Image) -> Image.Image:
    """Make the paper transparent, for signatures that were photographed or scanned."""
    plain = image.convert("RGB")
    levels = numpy.asarray(plain, dtype=numpy.int16).min(axis=2)
    paper = float(numpy.percentile(levels, 75))  # paper on a photo is never really white
    ink = float(numpy.percentile(levels, 0.5))
    alpha = numpy.clip((paper * 0.9 - levels) * 255 / max(20.0, (paper - ink) * 0.6), 0, 255).astype(numpy.uint8)
    plain.putalpha(ImageChops.darker(Image.fromarray(alpha), image.convert("RGBA").getchannel("A")))
    return plain


@lru_cache(maxsize=8)
def _draft(path: str, changed: int, clear: bool) -> Image.Image:
    image = to_rgb(open_image(detect(Path(path)), _DRAFT))
    image.thumbnail((_DRAFT, _DRAFT))
    return without_white(image) if clear else image


class Pictures:
    """Image files as objects of a document. Every file is stored only once."""

    def __init__(self, pdf: Pdf, draft: bool) -> None:
        self._pdf, self._small = pdf, draft
        self._known: dict[tuple[str, bool], tuple[Any, tuple[int, int]]] = {}

    def get(self, path: str, clear: bool = False) -> tuple[Any, tuple[int, int]]:
        if (path, clear) not in self._known:
            info = detect(Path(path))
            if not is_image(info):
                raise ProcessingError(f"{info.path.name} is not a picture that can be used here")
            if self._small:
                image, jpeg = _draft(path, info.path.stat().st_mtime_ns, clear), None
            else:
                image = to_rgb(open_image(info, DRAWING))
                jpeg = None if clear else photo_data(info, image)
                image = without_white(image) if clear else image
            self._known[path, clear] = pdfs.image_stream(self._pdf, image, jpeg), image.size
        return self._known[path, clear]


def _inside(box: Box, points: Any) -> list[tuple[float, float]]:
    """Points in parts of a box as shown coordinates."""
    return [(box[0] + x * (box[2] - box[0]), box[3] - y * (box[3] - box[1])) for x, y in points]


def _color(value: str) -> Array:
    return Array([round(part, 4) for part in pdf_draw.rgb(value)])


class Editor:
    """Draws items on the pages of a document."""

    def __init__(self, pdf: Pdf, options: dict[str, Any], draft: bool = False) -> None:
        self.pdf = pdf
        self.fonts = Fonts(pdf)
        self.pictures = Pictures(pdf, draft)
        self._notes: bool = options["as_notes"]
        self._author = pikepdf.String(options["author"]) if options["author"] else None

    def add(self, sheet: Sheet, item: dict[str, Any]) -> list[float]:
        """Draw one item and return the box it fills."""
        drawing = Drawing(self.pdf, self.fonts)
        if item["kind"] == "mark":
            return self._mark(sheet, item, drawing)
        box = sheet.box(item["box"])
        if item["kind"] == "note":
            return self._note(sheet, item, drawing, box)
        if item["kind"] == "replace":
            return self._new_line(sheet, item, drawing, box)
        drawing.opacity(item["opacity"])
        box, edge = getattr(self, f"_draw_{item['kind']}")(drawing, item, box)
        outer = (box[0] - edge, box[1] - edge, box[2] + edge, box[3] + edge)
        if item["angle"]:
            turn = pdf_draw.turned(item["angle"], (box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
            drawing.commands.insert(0, f"{numbers(*turn.shorthand)} cm")
            outer = pdf_draw.bounds(turn, outer)
        form = drawing.as_form(outer)
        if self._notes:
            self._annotate(sheet, item, outer, box, form)
        else:
            sheet.place([form])
        return sheet.part(box)

    def _annotate(self, sheet: Sheet, item: dict[str, Any], outer: Box, box: Box, form: Any) -> None:
        kind = item["kind"]
        more: dict[str, Any] = {"T": self._author, "CA": item["opacity"] / 100}
        if kind in ("ink", "shape"):
            more.update(C=_color(item["color"]), BS=Dictionary(W=item["width"]))
        if kind == "text":
            name = "FreeText"
            more.update(Contents=pikepdf.String(item["text"]),
                        DA=pikepdf.String(f"{numbers(*pdf_draw.rgb(item['color']))} rg /Helv {item['size']:g} Tf"))
        elif kind == "image":
            name = "Stamp"
        elif kind == "ink":
            name = "Ink"
            more["InkList"] = Array([sheet.points(_inside(box, stroke)) for stroke in item["strokes"]])
        elif item["shape"] in ("line", "arrow"):
            name = "Line"
            more.update(L=sheet.points(_inside(box, [item["ends"][:2], item["ends"][2:]])), IC=_color(item["color"]),
                        LE=Array([Name("/None"), Name.ClosedArrow if item["shape"] == "arrow" else Name("/None")]))
        else:
            name = "Square" if item["shape"] == "rectangle" else "Circle"
            more["IC"] = _color(item["fill"]) if item["fill"] else None
        sheet.annotate(name, outer, form, **more)

    # What can be a part of the page or a comment: the box it fills, and how far it reaches beyond

    def _draw_text(self, drawing: Drawing, item: dict[str, Any], box: Box) -> tuple[Box, float]:
        path, size = pdf_draw.locate(item["font"]), item["size"]
        lines = self.fonts.wrap(item["text"], path, size, box[2] - box[0])
        box = (box[0], box[3] - size * pdf_draw.LINE * len(lines), box[2], box[3])
        edge = size * 0.25
        if item["back"]:
            drawing.fill_color(item["back"])
            drawing.rectangle((box[0] - edge, box[1] - edge, box[2] + edge, box[3] + edge), "f")
        drawing.fill_color(item["color"])
        drawing.paragraph(lines, box, path, size, item["align"])
        return box, edge

    def _draw_image(self, drawing: Drawing, item: dict[str, Any], box: Box) -> tuple[Box, float]:
        drawing.picture(self.pictures.get(item["path"], item["clear"])[0], box)
        return box, 0.0

    @staticmethod
    def _draw_ink(drawing: Drawing, item: dict[str, Any], box: Box) -> tuple[Box, float]:
        drawing.line_style(item["color"], item["width"])
        for stroke in item["strokes"]:
            drawing.curve(_inside(box, stroke))
        return box, item["width"] + 0.2 * max(box[2] - box[0], box[3] - box[1])

    @staticmethod
    def _draw_shape(drawing: Drawing, item: dict[str, Any], box: Box) -> tuple[Box, float]:
        shape, width = item["shape"], item["width"]
        if shape in ("line", "arrow"):
            width = width or 1
            (x0, y0), (x1, y1) = _inside(box, [item["ends"][:2], item["ends"][2:]])
            drawing.line_style(item["color"], width)
            drawing.fill_color(item["color"])
            head = 0.0
            far = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
            if shape == "arrow" and far:
                head = min(far, 4 + 3.5 * width)
                dx, dy = (x1 - x0) / far, (y1 - y0) / far
                x, y, side = x1 - dx * head, y1 - dy * head, head * 0.45
                drawing.lines([(x1, y1), (x - dy * side, y + dx * side), (x + dy * side, y - dx * side)], "h f")
                drawing.add("0 J")  # a round end would look out of the point
                x1, y1 = x1 - dx * head * 0.9, y1 - dy * head * 0.9
            drawing.lines([(x0, y0), (x1, y1)])
            return box, width + head
        if not width and not item["fill"]:
            raise ProcessingError("A shape needs a line or a filling")
        if item["fill"]:
            drawing.fill_color(item["fill"])
        if width:
            drawing.line_style(item["color"], width)
            drawing.add("0 j")
        how = "S" if not item["fill"] else "B" if width else "f"
        (drawing.rectangle if shape == "rectangle" else drawing.ellipse)(box, how)
        return box, width

    # What always is a comment

    def _mark(self, sheet: Sheet, item: dict[str, Any], drawing: Drawing) -> list[float]:
        boxes, style = [sheet.box(quad) for quad in item["quads"]], item["style"]
        if style == "highlight":
            drawing.opacity(100, multiply=True)
            drawing.fill_color(item["color"])
        for box in boxes:
            high = box[3] - box[1]
            if style == "highlight":
                drawing.rectangle(box, "f")
                continue
            drawing.line_style(item["color"], max(0.6, high * 0.06))
            y = box[1] + high * (0.1 if style == "underline" else 0.42)
            drawing.lines([(box[0], y), (box[2], y)])
        outer = (min(box[0] for box in boxes) - 1, min(box[1] for box in boxes) - 1,
                 max(box[2] for box in boxes) + 1, max(box[3] for box in boxes) + 1)
        quads = Array([value for box in boxes for value in sheet.points(
            [(box[0], box[3]), (box[2], box[3]), (box[0], box[1]), (box[2], box[1])])])
        sheet.annotate({"highlight": "Highlight", "underline": "Underline", "strike": "StrikeOut"}[style], outer,
                       drawing.as_form(outer), C=_color(item["color"]), QuadPoints=quads, T=self._author,
                       Contents=pikepdf.String(item["text"]) if item["text"] else None)
        return sheet.part(outer)

    def _note(self, sheet: Sheet, item: dict[str, Any], drawing: Drawing, box: Box) -> list[float]:
        left, top = box[0], box[3]
        box = (left, top - _NOTE, left + _NOTE, top)
        drawing.fill_color(item["color"])
        drawing.line_style("#404040", 0.8)
        drawing.lines([(left + 1, top - 1), (left + 19, top - 1), (left + 19, top - 14), (left + 10, top - 14),
                       (left + 5, top - 19), (left + 5, top - 14), (left + 1, top - 14)], "b")
        drawing.lines([(left + 5, top - 5.5), (left + 15, top - 5.5)])
        drawing.lines([(left + 5, top - 9.5), (left + 12, top - 9.5)])
        sheet.annotate("Text", box, drawing.as_form(box), Contents=pikepdf.String(item["text"]), Name=Name.Comment,
                       T=self._author, C=_color(item["color"]))
        return sheet.part(box)

    def _new_line(self, sheet: Sheet, item: dict[str, Any], drawing: Drawing, box: Box) -> list[float]:
        """The new text of a line that was taken out before."""
        path, size = pdf_draw.locate(item["font"]), item["size"]
        base = (1 - item["base"]) * sheet.height
        wide = self.fonts.width(item["text"], path, size)
        box = (box[0], base - 0.22 * size, box[0] + max(wide, size), base + 0.75 * size)
        if item["text"].strip():
            drawing.fill_color(item["color"])
            drawing.text(item["text"], box[0], base, path, size)
            sheet.place([drawing.as_form((box[0] - size, box[1] - size, box[2] + size, box[3] + size))])
        return sheet.part(box)


class PdfEdit(Operation):
    id = "pdf.edit"
    title = "Edit PDF"

    def accepts(self, info: FileInfo) -> bool:
        return info.kind == PDF

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        items = list(options.get("items") or [])
        if len(items) > _MAX_ITEMS:
            raise ProcessingError(f"At most {_MAX_ITEMS} items are possible")
        return {"items": [_clean_item(item) for item in items], "as_notes": bool(options.get("as_notes")),
                "author": str(options.get("author") or "")[:200]}

    def summary(self, options: dict[str, Any]) -> str:
        names = {"text": "text", "image": "picture", "ink": "drawing", "shape": "shape", "mark": "mark", "note": "comment",
                 "replace": "changed line"}
        kinds = [item["kind"] for item in options["items"]]
        return " · ".join(f"{kinds.count(kind)} {name}{'' if kinds.count(kind) == 1 else 's'}"
                          for kind, name in names.items() if kind in kinds) or "no changes"

    def run(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        if not options["items"]:
            raise ProcessingError("Nothing was added or changed yet")
        target = folder / "result.pdf"
        with pdfs.open_pdf(info.path) as pdf:
            self._apply(info, pdf, options, sorted({item["page"] for item in options["items"]}), False, context)
            pdfs.save(pdf, target, encryption=pdf.is_encrypted)
        return target

    def preview(self, info: FileInfo, options: dict[str, Any], page: int) -> tuple[bytes, list[Any]]:
        """A file with one finished page, and the boxes of its items in their order."""
        with pdfs.open_pdf(info.path) as pdf:
            pdf_form.flatten_page(pdf, pdfs.page_of(pdf, page))  # fields need the whole document to be shown
            boxes = self._apply(info, pdf, options, [page], True, Context())
            return pdfs.alone(pdf.pages[page]), boxes

    @staticmethod
    def _apply(info: FileInfo, pdf: Pdf, options: dict[str, Any], pages: list[int], draft: bool,
               context: Context) -> list[Any]:
        editor = Editor(pdf, options, draft)
        boxes: list[Any] = []
        for done, page in enumerate(pages):
            context.step(0.9 * done / len(pages))
            if page >= len(pdf.pages):
                raise ProcessingError(f"There is no page {page + 1}")
            items = [item for item in options["items"] if item["page"] == page]
            changed = [item for item in items if item["kind"] == "replace"]
            if changed:
                with pdfs.Pages(info.path) as reader:
                    pdf_text.without(reader, page, pdf, [number for item in changed for number in item["objects"]],
                                     [item["old"] for item in changed])
            sheet = Sheet(pdf, pdf.pages[page])
            boxes = [editor.add(sheet, item) for item in items]
        editor.fonts.finish()
        return boxes
