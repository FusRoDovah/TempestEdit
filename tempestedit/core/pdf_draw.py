"""Drawing on PDF pages: texts with embedded fonts, pictures, lines, and annotations.

Everything is drawn in "shown" coordinates: points, counted from the lower left corner of the page
the way it is displayed. `Sheet` knows how that fits to the page, which can be turned or cropped.
"""

from __future__ import annotations

import io
import math
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

import pikepdf
from fontTools import subset
from fontTools.cffLib.CFF2ToCFF import convertCFF2ToCFF
from fontTools.ttLib import TTCollection, TTFont, TTLibError
from fontTools.varLib import instancer
from pikepdf import Array, Dictionary, Matrix, Name, Pdf

from tempestedit.core.errors import ProcessingError
from tempestedit.system import fonts as system_fonts

STANDARD = "Arial"
LINE = 1.2  # distance of two lines in parts of the font size
Box = tuple[float, float, float, float]  # left, bottom, right, top

# Used for characters the chosen font does not have.
_FALLBACKS = ("Arial", "Segoe UI", "Segoe UI Symbol", "Segoe UI Emoji", "Microsoft YaHei", "Yu Gothic", "Malgun Gothic",
              "Microsoft JhengHei", "MS Gothic", "SimSun", "Leelawadee UI", "Ebrima", "Gadugi", "Cambria Math",
              "Symbols", "Symbols 2", "Noto Sans CJK")  # on the phone
_INVISIBLE = {0x200B, 0x200C, 0x200D, 0x2060, 0xFE0E, 0xFE0F, 0xFEFF, 0xAD}


# Fonts ------------------------------------------------------------------


def _open_font(path: str) -> TTFont:
    try:
        return TTCollection(path, lazy=True).fonts[0] if Path(path).suffix.lower() == ".ttc" else TTFont(path, lazy=True)
    except (OSError, TTLibError) as exc:
        raise ProcessingError(f"The font {Path(path).name} could not be read") from exc


class Face:
    """The measures of one font file."""

    def __init__(self, path: str) -> None:
        self.path = path
        font = _open_font(path)
        try:
            rights = font["OS/2"].fsType if "OS/2" in font else 0
            if rights & 0x000F == 2 or rights & 0x0200:
                raise ProcessingError(f"The maker of the font {Path(path).stem} does not allow it inside documents")
            order = {name: number for number, name in enumerate(font.getGlyphOrder())}
            self.glyphs = {code: order[name] for code, name in (font.getBestCmap() or {}).items()}
            self.unit = font["head"].unitsPerEm
            self.widths = [font["hmtx"].metrics[name][0] * 1000 / self.unit for name in order]
            self.ascent = font["hhea"].ascent * 1000 / self.unit
            self.descent = font["hhea"].descent * 1000 / self.unit
            head = font["head"]
            self.box = [round(side * 1000 / self.unit) for side in (head.xMin, head.yMin, head.xMax, head.yMax)]
            self.angle = float(font["post"].italicAngle) if "post" in font else 0.0
            self.outlines = "glyf" in font or "CFF " in font or "CFF2" in font
            name = font["name"].getDebugName(6) or Path(path).stem
            self.name = re.sub(r"[^A-Za-z0-9-]", "", name) or "Font"
        except (KeyError, TTLibError) as exc:
            raise ProcessingError(f"The font {Path(path).name} could not be read") from exc
        finally:
            font.close()


@lru_cache(maxsize=24)
def face(path: str) -> Face:
    return Face(path)


@lru_cache(maxsize=32)
def _reduced(path: str, glyphs: frozenset[int]) -> tuple[bytes, bool]:
    """A font file with only these glyphs, which keep their numbers, and whether it has CFF outlines."""
    options = subset.Options(retain_gids=True, notdef_outline=True, hinting=False, layout_features=[], name_IDs=[],
                             legacy_kern=False, recalc_timestamp=False)
    options.drop_tables += ["fvar", "gvar", "avar", "HVAR", "MVAR", "VVAR", "STAT", "SVG ", "COLR", "CPAL", "CBDT", "CBLC",
                            "sbix", "GSUB", "GPOS", "GDEF", "BASE", "JSTF", "MATH", "DSIG", "meta", "MERG", "vhea", "vmtx", "VORG"]
    font = _open_font(path)
    changeable = "CFF2" in font and "fvar" in font  # Android's Chinese, Japanese and Korean: all weights in one file
    if changeable:
        options.drop_tables = [table for table in options.drop_tables if table not in ("fvar", "avar", "HVAR", "STAT")]
    try:
        tool = subset.Subsetter(options)
        tool.populate(gids=sorted(glyphs | {0}))
        tool.subset(font)
        if changeable:
            smaller = io.BytesIO()
            font.save(smaller)  # its glyphs can only be changed once they are read again
            font = TTFont(smaller, recalcBBoxes=False)
            instancer.instantiateVariableFont(font, {axis.axisTag: 400 if axis.axisTag == "wght" else axis.defaultValue for axis in font["fvar"].axes}, inplace=True)
        if "CFF2" in font:  # PDF files know only the first kind
            convertCFF2ToCFF(font)
        buffer = io.BytesIO()
        font.save(buffer)
        return buffer.getvalue(), "CFF " in font
    finally:
        font.close()


def locate(name: str) -> str:
    """The file of a font. Without a name it is the standard one."""
    path = system_fonts.locate(name or STANDARD) or (None if name else next(iter(system_fonts.installed().values()), None))
    if not path:
        raise ProcessingError(f"The font {name or STANDARD} is not installed")
    return path


def _plain(name: str) -> str:
    """A font name without the spelling differences between PDF files and Windows."""
    name = re.sub(r"^[A-Z]{6}\+", "", name).lower()
    name = re.sub(r"(ps|mt|std|pro)(?=[^a-z]|mt|$)", "", name)
    name = re.sub(r"\b(regular|normal|book)\b", "", name.replace("-", " ").replace(",", " "))
    return re.sub(r"[^a-z0-9]", "", name.replace("oblique", "italic"))


_LIKE = {"helvetica": "arial", "times": "timesnewroman", "timesroman": "timesnewroman", "courier": "couriernew"}


def similar(name: str, bold: bool = False, italic: bool = False, serif: bool = False, fixed: bool = False) -> str:
    """The installed font that looks most like a font of a document."""
    installed = {_plain(entry): entry for entry in reversed(list(system_fonts.installed()))}
    wanted = _plain(name)
    style = re.search(r"(bold)?(italic)?$", wanted)
    family = wanted[:style.start()]
    serif = serif or bool(re.search(r"rom|serif|^cm[rb]|^cmti|garamond|minion|bookman|palatino|century|caslon|baskerville", family)) and "sans" not in family
    fixed = fixed or bool(re.search(r"mono|cour|typewriter|^cmtt|console", family))
    bold, italic = bold or bool(style[1]) or bool(re.search(r"medi$|black|heavy|semibold|^cmb", wanted)), italic or bool(style[2])
    ending = ("bold" if bold else "") + ("italic" if italic else "")
    base = "couriernew" if fixed else "timesnewroman" if serif else "arial"
    for candidate in (wanted, _LIKE.get(family, family) + ending, base + ending, base):
        if candidate in installed:
            return installed[candidate]
    return ""


class _Embedded:
    def __init__(self, pdf: Pdf, found: Face) -> None:
        self.face = found
        self.used: dict[int, str] = {}
        self.object = pdf.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type0, Encoding=Name("/Identity-H")))


class Fonts:
    """The fonts a document gets. finish() has to be called before it is saved."""

    def __init__(self, pdf: Pdf, strict: bool = True) -> None:
        """Not strict is for text that is only found, not read: letters without a font are left out."""
        self._pdf = pdf
        self._strict = strict
        self._embedded: dict[str, _Embedded] = {}

    def runs(self, text: str, path: str) -> list[tuple[_Embedded, list[int]]]:
        """Glyph numbers of a line, with other fonts for characters that are missing."""
        result: list[tuple[_Embedded, list[int]]] = []
        for char in unicodedata.normalize("NFC", text):
            if ord(char) in _INVISIBLE:
                continue
            if self._strict and unicodedata.bidirectional(char) in ("R", "AL") or 0x0900 <= ord(char) <= 0x0DFF:
                raise ProcessingError("Arabic, Hebrew and Indian scripts cannot be written yet")
            try:
                font = self._font_for("\u0020" if char in "\u00a0\t" else char, path)
            except ProcessingError:
                if self._strict:
                    raise
                continue
            glyph = font.face.glyphs.get(ord(char)) or font.face.glyphs.get(0x20, 0)
            font.used.setdefault(glyph, " " if char == "\t" else char)
            if result and result[-1][0] is font:
                result[-1][1].append(glyph)
            else:
                result.append((font, [glyph]))
        return result

    def _font_for(self, char: str, path: str) -> _Embedded:
        chosen = None
        for candidate in (path, *_FALLBACKS):
            file = candidate if candidate == path else system_fonts.installed().get(candidate)
            if not file:
                continue
            try:
                found = face(file)
            except ProcessingError:
                if file == path:
                    raise
                continue
            if ord(char) in found.glyphs and found.outlines:
                chosen = file
                break
        if chosen is None:
            raise ProcessingError(f"No installed font has the character “{char}”")
        if chosen not in self._embedded:
            self._embedded[chosen] = _Embedded(self._pdf, face(chosen))
        return self._embedded[chosen]

    def width(self, text: str, path: str, size: float) -> float:
        return sum(font.face.widths[glyph] for font, glyphs in self.runs(text, path) for glyph in glyphs) * size / 1000

    def wrap(self, text: str, path: str, size: float, width: float) -> list[str]:
        """Break lines at spaces, and inside words only if they are too long. 0 means no limit."""
        lines: list[str] = []
        for paragraph in text.replace("\r\n", "\n").split("\n"):
            line = ""
            for word in re.findall(r"\s*\S+|\s+$", paragraph) if width else [paragraph]:
                if not width or self.width(line + word, path, size) <= width:
                    line += word
                    continue
                if line.strip():
                    lines.append(line)
                    word = word.lstrip()
                line = ""
                for char in word:
                    if line and self.width(line + char, path, size) > width:
                        lines.append(line)
                        line = ""
                    line += char
            lines.append(line)
        return lines

    def finish(self) -> None:
        for path, font in self._embedded.items():
            data, cff = _reduced(path, frozenset(font.used))
            info, glyphs = font.face, sorted(font.used)
            tag = "".join(chr(65 + (hash_ >> shift) % 26) for hash_ in (sum(glyph * 31 for glyph in glyphs) + 7,)
                          for shift in range(0, 18, 3))
            base = Name(f"/{tag}+{info.name}")
            stream = self._pdf.make_stream(data, **({"Subtype": Name.OpenType} if cff else {"Length1": len(data)}))
            descriptor = Dictionary(
                Type=Name.FontDescriptor, FontName=base, Flags=4, FontBBox=Array(info.box), ItalicAngle=round(info.angle, 2),
                Ascent=round(info.ascent), Descent=round(info.descent), CapHeight=round(info.ascent * 0.8), StemV=80)
            descriptor["/FontFile3" if cff else "/FontFile2"] = stream
            widths = Array()
            for glyph in glyphs:
                widths.extend([glyph, Array([round(info.widths[glyph], 1)])])
            inner = Dictionary(
                Type=Name.Font, Subtype=Name.CIDFontType0 if cff else Name.CIDFontType2, BaseFont=base,
                CIDSystemInfo=Dictionary(Registry=pikepdf.String("Adobe"), Ordering=pikepdf.String("Identity"), Supplement=0),
                FontDescriptor=self._pdf.make_indirect(descriptor), DW=0, W=widths)
            if not cff:
                inner.CIDToGIDMap = Name.Identity
            font.object.BaseFont = base
            font.object.DescendantFonts = Array([self._pdf.make_indirect(inner)])
            font.object.ToUnicode = self._pdf.make_stream(_to_unicode(font.used))


def _to_unicode(used: dict[int, str]) -> bytes:
    """Lets readers copy and search the text."""
    entries = [f"<{glyph:04X}> <{char.encode('utf-16-be').hex().upper()}>" for glyph, char in sorted(used.items())]
    parts = ["/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) "
             "/Supplement 0 >> def /CMapName /Adobe-Identity-UCS def /CMapType 2 def 1 begincodespacerange <0000> <FFFF> "
             "endcodespacerange"]
    for first in range(0, len(entries), 100):
        part = entries[first:first + 100]
        parts.append(f"{len(part)} beginbfchar\n" + "\n".join(part) + "\nendbfchar")
    parts.append("endcmap CMapName currentdict /CMap defineresource pop end end")
    return "\n".join(parts).encode("ascii")


# Drawing ----------------------------------------------------------------


def rgb(color: str) -> tuple[float, float, float]:
    return tuple(int(color[start:start + 2], 16) / 255 for start in (1, 3, 5))  # type: ignore[return-value]


def numbers(*values: float) -> str:
    return " ".join(f"{value:.4f}".rstrip("0").rstrip(".") for value in values)


def turned(angle: float, x: float, y: float) -> Matrix:
    """Turn clockwise around a point."""
    cos, sin = math.cos(math.radians(angle)), -math.sin(math.radians(angle))
    return Matrix(cos, sin, -sin, cos, x - cos * x + sin * y, y - sin * x - cos * y)


def bounds(matrix: Matrix, box: Box) -> Box:
    """The upright box around a box after a transformation."""
    corners = [matrix.transform((x, y)) for x in (box[0], box[2]) for y in (box[1], box[3])]
    xs, ys = [float(x) for x, _ in corners], [float(y) for _, y in corners]
    return min(xs), min(ys), max(xs), max(ys)


@dataclass
class Drawing:
    """Drawing commands with the fonts and pictures they need."""

    pdf: Pdf
    fonts: Fonts
    commands: list[str] = field(default_factory=list)
    resources: dict[str, dict[str, Any]] = field(default_factory=dict)

    def add(self, *commands: str) -> None:
        self.commands.extend(commands)

    def _use(self, kind: str, prefix: str, entry: Any) -> str:
        known = self.resources.setdefault(kind, {})
        for name, old in known.items():
            if old is entry:
                return name
        name = f"/{prefix}{len(known)}"
        known[name] = entry
        return name

    def opacity(self, percent: float, multiply: bool = False) -> None:
        if percent >= 100 and not multiply:
            return
        state = Dictionary(Type=Name.ExtGState, ca=percent / 100, CA=percent / 100)
        if multiply:
            state.BM = Name.Multiply
        self.add(f"{self._use('/ExtGState', 'Gs', state)} gs")

    def fill_color(self, color: str) -> None:
        self.add(f"{numbers(*rgb(color))} rg")

    def line_style(self, color: str, width: float) -> None:
        self.add(f"{numbers(*rgb(color))} RG {numbers(width)} w 1 J 1 j")

    def rectangle(self, box: Box, how: str) -> None:
        self.add(f"{numbers(box[0], box[1], box[2] - box[0], box[3] - box[1])} re {how}")

    def ellipse(self, box: Box, how: str) -> None:
        x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        a, b = (box[2] - box[0]) / 2, (box[3] - box[1]) / 2
        k = 0.5523
        self.add(f"{numbers(x + a, y)} m",
                 f"{numbers(x + a, y + k * b, x + k * a, y + b, x, y + b)} c",
                 f"{numbers(x - k * a, y + b, x - a, y + k * b, x - a, y)} c",
                 f"{numbers(x - a, y - k * b, x - k * a, y - b, x, y - b)} c",
                 f"{numbers(x + k * a, y - b, x + a, y - k * b, x + a, y)} c h {how}")

    def lines(self, points: Iterable[tuple[float, float]], how: str = "S") -> None:
        points = list(points)
        self.add(f"{numbers(*points[0])} m", *(f"{numbers(*point)} l" for point in points[1:] or points), how)

    def curve(self, points: list[tuple[float, float]]) -> None:
        """A smooth line through all points."""
        if len(points) < 3:
            self.lines(points)
            return
        ends = [points[0], *points, points[-1]]
        self.add(f"{numbers(*points[0])} m")
        for a, b, c, d in zip(ends, ends[1:], ends[2:], ends[3:]):
            self.add(numbers(b[0] + (c[0] - a[0]) / 6, b[1] + (c[1] - a[1]) / 6,
                              c[0] - (d[0] - b[0]) / 6, c[1] - (d[1] - b[1]) / 6, *c) + " c")
        self.add("S")

    def picture(self, image: Any, box: Box) -> None:
        self.add(f"q {numbers(box[2] - box[0], 0, 0, box[3] - box[1], box[0], box[1])} cm "
                 f"{self._use('/XObject', 'Im', image)} Do Q")

    def form(self, form: Any) -> None:
        self.add(f"{self._use('/XObject', 'Fm', form)} Do")

    def text(self, text: str, x: float, y: float, path: str, size: float) -> None:
        """One line. x and y are the start of its base line."""
        runs = self.fonts.runs(text, path)
        if not runs:
            return
        self.add(f"BT {numbers(1, 0, 0, 1, x, y)} Tm")
        for font, glyphs in runs:
            self.add(f"{self._use('/Font', 'TeF', font.object)} {numbers(size)} Tf "
                     f"<{''.join(f'{glyph:04X}' for glyph in glyphs)}> Tj")
        self.add("ET")

    def paragraph(self, lines: list[str], box: Box, path: str, size: float, align: str = "left") -> None:
        """Lines from the top of a box downwards."""
        for number, line in enumerate(lines):
            line = line.rstrip()
            space = 0.0 if align == "left" else box[2] - box[0] - self.fonts.width(line, path, size)
            self.text(line, box[0] + (space / 2 if align == "center" else space),
                      box[3] - size * (0.95 + LINE * number), path, size)

    def content(self) -> bytes:
        return "\n".join(self.commands).encode("ascii")

    def resource_objects(self) -> Dictionary:
        return Dictionary({kind: Dictionary(entries) for kind, entries in self.resources.items()})

    def as_form(self, box: Box, matrix: Matrix | None = None) -> Any:
        """Everything drawn so far as one object, which can also be the look of an annotation."""
        form = self.pdf.make_stream(self.content(), Type=Name.XObject, Subtype=Name.Form, FormType=1,
                                    BBox=Array([round(side, 3) for side in box]), Resources=self.resource_objects())
        if matrix is not None:
            form.Matrix = Array([round(value, 6) for value in matrix.shorthand])
        return form


# Pages ------------------------------------------------------------------


def _balance(page: pikepdf.Page) -> int:
    """How many saved states a page leaves open, so that they can be closed."""
    contents = page.obj.get("/Contents")
    streams = list(contents) if isinstance(contents, Array) else [contents] if contents is not None else []
    try:
        data = b"\n".join(entry.read_bytes() for entry in streams)
        if len(re.findall(rb"(?<![^\s\]>)])q(?=[\s\[</(]|$)", data)) == len(re.findall(rb"(?<![^\s\]>)])Q(?=[\s\[</(]|$)", data)):
            return 0
        depth = 0
        for instruction in pikepdf.parse_content_stream(page, "q Q"):
            depth = max(0, depth + (1 if str(instruction.operator) == "q" else -1))
        return depth
    except (pikepdf.PdfError, AttributeError, TypeError):
        return 0


def inherited(page: pikepdf.Page, key: str) -> Any:
    """A value of the page, or of the groups of pages it belongs to."""
    holder = page.obj
    for _ in range(50):
        if key in holder:
            return holder[key]
        if "/Parent" not in holder:
            break
        holder = holder.Parent
    return None


class Sheet:
    """A page and how it is shown."""

    def __init__(self, pdf: Pdf, page: pikepdf.Page) -> None:
        self.pdf = pdf
        self.page = page
        media = [float(side) for side in page.mediabox]
        crop = [float(side) for side in page.cropbox]
        media = [min(media[0], media[2]), min(media[1], media[3]), max(media[0], media[2]), max(media[1], media[3])]
        crop = [min(crop[0], crop[2]), min(crop[1], crop[3]), max(crop[0], crop[2]), max(crop[1], crop[3])]
        left, bottom = max(media[0], crop[0]), max(media[1], crop[1])
        right, top = min(media[2], crop[2]), min(media[3], crop[3])
        if right <= left or top <= bottom:
            left, bottom, right, top = media
        try:
            turn = int(inherited(page, "/Rotate") or 0) % 360
        except (TypeError, ValueError):
            turn = 0
        size = (right - left, top - bottom)
        self.width, self.height = size[::-1] if turn in (90, 270) else size
        # From shown coordinates to those of the page
        self.matrix = {90: Matrix(0, 1, -1, 0, right, bottom), 180: Matrix(-1, 0, 0, -1, right, top),
                       270: Matrix(0, -1, 1, 0, left, top)}.get(turn, Matrix(1, 0, 0, 1, left, bottom))

    def box(self, part: Iterable[float]) -> Box:
        """Parts of the page (0 to 1, from the upper left corner) in points."""
        left, top, right, bottom = part
        return left * self.width, (1 - bottom) * self.height, right * self.width, (1 - top) * self.height

    def part(self, box: Box) -> list[float]:
        return [box[0] / self.width, 1 - box[3] / self.height, box[2] / self.width, 1 - box[1] / self.height]

    def place(self, forms: Iterable[Any], below: bool = False, label: str = "") -> None:
        """Make forms that use shown coordinates a part of the page."""
        self.place_at([(form, self.matrix) for form in forms], below, label)

    def place_at(self, forms: Iterable[tuple[Any, Matrix]], below: bool = False, label: str = "") -> None:
        """Make forms a part of the page. The matrix leads from their coordinates to those of the page."""
        resources = self._resources()
        objects = resources.get("/XObject")
        objects = resources.XObject = Dictionary(objects) if objects is not None else Dictionary()
        commands = []
        for form, matrix in forms:
            number = len(objects)
            while f"/Te{number}" in objects:
                number += 1
            objects[f"/Te{number}"] = form
            commands.append(f"q {numbers(*matrix.shorthand)} cm /Te{number} Do Q")
        if not commands:
            return
        start, end = (f"/Artifact <</Type /Pagination /Subtype /{label}>> BDC ", " EMC") if label else ("", "")
        data = f"{start}{' '.join(commands)}{end}\n".encode("ascii")
        if below:
            self.page.contents_add(data, prepend=True)
            return
        closing = b"\nQ" * (1 + _balance(self.page))
        self.page.contents_add(b"q\n", prepend=True)
        self.page.contents_add(closing + b"\n" + data)

    def _resources(self) -> Dictionary:
        """Resources that belong only to this page, because they are often shared."""
        found = inherited(self.page, "/Resources")
        self.page.obj.Resources = Dictionary(found) if found is not None else Dictionary()
        return self.page.obj.Resources

    def annotate(self, kind: str, box: Box, form: Any | None, **more: Any) -> Any:
        """Add an annotation that looks like `form`, which has to fill `box`."""
        rect = bounds(self.matrix, box)
        annotation = Dictionary(Type=Name.Annot, Subtype=Name(f"/{kind}"), F=4, P=self.page.obj,
                                Rect=Array([round(side, 3) for side in rect]),
                                M=pikepdf.String(pikepdf.models.metadata.encode_pdf_date(datetime.now().astimezone())))
        if form is not None:
            form.Matrix = Array([round(value, 6) for value in self.matrix.shorthand])
            annotation.AP = Dictionary(N=form)
        for key, value in more.items():
            if value is not None:
                annotation[f"/{key}"] = value
        annotation = self.pdf.make_indirect(annotation)
        old = self.page.obj.get("/Annots")
        self.page.obj.Annots = Array([*(old if isinstance(old, Array) else []), annotation])
        return annotation

    def points(self, points: Iterable[tuple[float, float]]) -> Array:
        """Shown points as a flat list of page coordinates."""
        return Array([round(float(value), 3) for point in points for value in self.matrix.transform(point)])
