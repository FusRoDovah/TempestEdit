"""The text of a PDF as a web page again: headings, paragraphs, lists, tables and images.

A PDF only knows where letters are. What belongs together is concluded here from positions and
sizes, so the result is easy to edit, but does not look like the original.
"""

from __future__ import annotations

import base64
import io
import logging
import re
from collections import Counter
from dataclasses import dataclass, field
from html import escape
from pathlib import Path
from typing import Callable, Iterator

import pypdfium2.raw as raw

from tempestedit.core import pdf as pdfs

log = logging.getLogger(__name__)
_BULLET = re.compile(r"^\s*([•◦▪▫●○■□‣⁃∙·\uf0b7\uf0a7]|[-–*](?=\s))\s*")
_NUMBERED = re.compile(r"^\s*(\d{1,3}|[a-zA-Z])[.)]\s+")


@dataclass
class _Piece:
    text: str
    left: float
    right: float
    bottom: float
    size: float
    bold: bool
    italic: bool


@dataclass
class _Line:
    pieces: list[_Piece]
    page: int
    height: float  # of the page

    @property
    def left(self) -> float:
        return self.pieces[0].left

    @property
    def right(self) -> float:
        return self.pieces[-1].right

    @property
    def bottom(self) -> float:
        return self.pieces[0].bottom

    @property
    def size(self) -> float:
        weights: Counter[float] = Counter()
        for piece in self.pieces:
            weights[round(piece.size * 2) / 2] += len(piece.text)
        return weights.most_common(1)[0][0]

    @property
    def text(self) -> str:
        return "".join(text for text, *_ in self.runs())

    @property
    def bold(self) -> bool:
        return all(piece.bold for piece in self.pieces if piece.text.strip())

    def cells(self) -> list[_Line]:
        """The line cut at wide gaps."""
        parts = [[self.pieces[0]]]
        for before, piece in zip(self.pieces, self.pieces[1:]):
            if piece.left - before.right > max(1.6 * self.size, 10):
                parts.append([])
            parts[-1].append(piece)
        return [_Line(part, self.page, self.height) for part in parts]

    def runs(self) -> Iterator[tuple[str, bool, bool]]:
        before: _Piece | None = None
        for piece in self.pieces:
            gap = before is not None and piece.left - before.right > 0.12 * piece.size \
                and not before.text.endswith(" ") and not piece.text.startswith(" ")
            yield (" " if gap else "") + piece.text, piece.bold, piece.italic
            before = piece


@dataclass
class _Image:
    url: str
    width: float


@dataclass
class _Block:
    kind: str  # p, h1 to h3, bullet, number, table, image
    lines: list[_Line] = field(default_factory=list)
    rows: list[list[str]] = field(default_factory=list)
    image: _Image | None = None


def _html(lines: list[_Line], plain: bool = False) -> str:
    """Join the lines of a paragraph, with words that were divided at the end of a line."""
    runs: list[list] = []
    for line in lines:
        for number, (text, bold, italic) in enumerate(line.runs()):
            if number == 0 and runs:
                last = runs[-1][0].rstrip()
                if re.search(r"\w[-\u00ad\u2010]$", last) and text.lstrip()[:1].islower():
                    last = last[:-1]
                elif last:
                    last += " "
                runs[-1][0], text = last, text.lstrip()
            style = (False, False) if plain else (bold, italic)
            if runs and (runs[-1][1], runs[-1][2]) == style:
                runs[-1][0] += text
            else:
                runs.append([text, *style])
    result = ""
    for text, bold, italic in runs:
        text = escape(text, quote=False)
        start, text, end = re.fullmatch(r"(\s*)(.*?)(\s*)", text, re.DOTALL).groups()  # type: ignore[union-attr]
        if text:
            text = f"<i>{text}</i>" if italic else text
            text = f"<b>{text}</b>" if bold else text
        result += start + text + end
    return re.sub(r"\s+", " ", result).strip()


# Reading ----------------------------------------------------------------


def _pieces(page: raw.FPDF_PAGE, text: raw.FPDF_TEXTPAGE) -> Iterator[_Piece | raw.FPDF_PAGEOBJECT]:
    """Text and image objects in the order they are drawn, which nearly always is the order to read."""
    def walk(holder: object, count: Callable, get: Callable, depth: int) -> Iterator[object]:
        for index in range(count(holder)):
            entry = get(holder, index)
            kind = raw.FPDFPageObj_GetType(entry)
            if kind == raw.FPDF_PAGEOBJ_FORM and depth < 8:
                yield from walk(entry, raw.FPDFFormObj_CountObjects, raw.FPDFFormObj_GetObject, depth + 1)
            elif kind in (raw.FPDF_PAGEOBJ_TEXT, raw.FPDF_PAGEOBJ_IMAGE):
                yield entry, kind

    for entry, kind in walk(page, raw.FPDFPage_CountObjects, raw.FPDFPage_GetObject, 0):
        if kind == raw.FPDF_PAGEOBJ_IMAGE:
            yield entry
            continue
        length = raw.FPDFTextObj_GetText(entry, text, None, 0)
        buffer = (raw.FPDF_WCHAR * (length // 2 + 1))()
        raw.FPDFTextObj_GetText(entry, text, buffer, length)
        content = bytes(buffer)[:max(0, length - 2)].decode("utf-16-le", "ignore")
        content = re.sub("[\x02\ufffe]", "\u00ad", content)  # how PDFium marks divided words
        content = re.sub(r"[\x00-\x1f\uffff]+", " ", content)
        if not content:
            continue
        edges = [raw.ctypes.c_float() for _ in range(4)]
        if not raw.FPDFPageObj_GetBounds(entry, *edges):
            continue
        matrix = raw.FS_MATRIX()
        raw.FPDFPageObj_GetMatrix(entry, matrix)
        if abs(matrix.b) > abs(matrix.a):
            continue  # turned text, for example at the edge of a page
        size = raw.ctypes.c_float()
        raw.FPDFTextObj_GetFontSize(entry, size)
        font = raw.FPDFTextObj_GetFont(entry)
        name = raw.ctypes.create_string_buffer(200)
        raw.FPDFFont_GetBaseFontName(font, name, 200)
        style = name.value.decode("utf-8", "ignore").lower()
        left, _, right, _ = (edge.value for edge in edges)
        yield _Piece(content, left, right, matrix.f, abs(size.value * matrix.d) or 10.0,
                     "bold" in style or "black" in style or raw.FPDFFont_GetWeight(font) >= 600,
                     "italic" in style or "oblique" in style)


def _image(document: raw.FPDF_DOCUMENT, page: raw.FPDF_PAGE, entry: raw.FPDF_PAGEOBJECT) -> _Image | None:
    import pypdfium2 as pdfium
    edges = [raw.ctypes.c_float() for _ in range(4)]
    raw.FPDFPageObj_GetBounds(entry, *edges)
    left, bottom, right, top = (edge.value for edge in edges)
    if right - left < 12 or top - bottom < 12:
        return None  # lines and dots
    # PDFium draws it as large as on the page (72 DPI), so it is enlarged to its real pixels before.
    width, height = raw.ctypes.c_uint(), raw.ctypes.c_uint()
    raw.FPDFImageObj_GetImagePixelSize(entry, width, height)
    scale = min(max(1.0, width.value / (right - left), height.value / (top - bottom)), 3000 / max(right - left, top - bottom))
    matrix = raw.FS_MATRIX()
    raw.FPDFPageObj_GetMatrix(entry, matrix)
    raw.FPDFPageObj_SetMatrix(entry, raw.FS_MATRIX(*(getattr(matrix, name) * scale for name in "abcdef")))
    rendered = raw.FPDFImageObj_GetRenderedBitmap(document, page, entry)
    raw.FPDFPageObj_SetMatrix(entry, matrix)
    if not rendered:
        return None
    bitmap = pdfium.PdfBitmap.from_raw(rendered)
    bitmap.warn_on_close = False  # the copy does not need it any more
    try:
        picture = bitmap.to_pil().copy()
    finally:
        bitmap.close()
    buffer = io.BytesIO()
    solid = "A" not in picture.mode or picture.getchannel("A").getextrema()[0] == 255
    kind = "JPEG" if solid and picture.width * picture.height > 40_000 else "PNG"
    (picture.convert("RGB") if kind == "JPEG" else picture).save(buffer, kind, quality=88)
    data = base64.b64encode(buffer.getvalue()).decode("ascii")
    return _Image(f"data:image/{kind.lower()};base64,{data}", right - left)


def _read(pages: pdfs.Pages, images: bool, step: Callable[[float], None]) -> list[_Line | _Image]:
    found: list[_Line | _Image] = []
    for number in range(len(pages)):
        step(number / len(pages))
        with pages.raw_page(number) as (document, page, text):
            height = raw.FPDF_GetPageHeightF(page)
            line: _Line | None = None
            for entry in _pieces(page, text):
                if not isinstance(entry, _Piece):
                    picture = _image(document, page, entry) if images else None
                    if picture:
                        found.append(picture)
                        line = None
                    continue
                last = line.pieces[-1] if line else None
                # Small raised signs belong to their line as well.
                if last and min(abs(entry.bottom - last.bottom), abs(entry.bottom - line.bottom)) \
                        < (0.35 if entry.size > 0.85 * last.size else 0.6) * max(entry.size, last.size) \
                        and entry.left >= last.right - 0.6 * last.size:
                    line.pieces.append(entry)
                elif entry.text.strip():
                    line = _Line([entry], number, height)
                    found.append(line)
    return [entry for entry in found if isinstance(entry, _Image) or entry.text.strip()]


def _without_margins(found: list[_Line | _Image], count: int) -> list[_Line | _Image]:
    """Drop headers, footers and page numbers: the same text at the same place of most pages."""
    def key(line: _Line) -> tuple[str, int]:
        return re.sub(r"\d+", "#", line.text.strip()), round(line.bottom / 4)

    def outside(line: _Line) -> bool:
        return not 0.1 * line.height < line.bottom < 0.9 * line.height

    if count < 3:
        return found
    seen = Counter(entry for entry, _ in {(key(line), line.page) for line in found
                                         if isinstance(line, _Line) and outside(line)})
    return [line for line in found if isinstance(line, _Image) or not outside(line)
            or seen[key(line)] <= count / 2]


# Understanding ----------------------------------------------------------


def _table(lines: list[_Line]) -> list[list[str]] | None:
    """Rows of cells if all these lines have cells at the same places."""
    starts: list[list[float]] = []  # left and right edge of every column
    rows = [line.cells() for line in lines]
    for cell in sorted((cell for row in rows for cell in row), key=lambda cell: cell.left):
        if starts and cell.left < starts[-1][1] - 1:
            starts[-1][1] = max(starts[-1][1], cell.right)
        else:
            starts.append([cell.left, cell.right])
    if len(starts) < 2 or sum(len(row) for row in rows) < 0.5 * len(starts) * len(rows):
        return None
    result = []
    for row in rows:
        texts = [""] * len(starts)
        for cell in row:
            column = next(index for index, (left, right) in enumerate(starts) if left <= cell.left <= right)
            texts[column] = f"{texts[column]} {_html([cell])}".strip()
        result.append(texts)
    return result


def _edges(found: list[_Line | _Image]) -> list[float]:
    """For every line: where the lines around it end. Shorter ones end a paragraph."""
    result = [0.0] * len(found)
    start = 0
    for index in range(1, len(found) + 1):
        before, line = found[index - 1], found[index] if index < len(found) else None
        if isinstance(before, _Line) and isinstance(line, _Line) and before.page == line.page \
                and abs(before.left - line.left) < 4 * line.size and 0 < before.bottom - line.bottom < 3 * line.size:
            continue
        widest = max((entry.right for entry in found[start:index] if isinstance(entry, _Line)), default=0.0)
        result[start:index] = [widest] * (index - start)
        start = index
    return result


def _understand(found: list[_Line | _Image]) -> list[_Block]:
    sizes: Counter[float] = Counter()
    for line in found:
        if isinstance(line, _Line):
            sizes[line.size] += len(line.text)
    body = sizes.most_common(1)[0][0] if sizes else 10
    large = sorted((size for size in sizes if size >= body * 1.15), reverse=True)[:3]
    blocks: list[_Block] = []
    edges = _edges(found)
    edge = 0.0  # of the line before
    index = 0
    while index < len(found):
        line = found[index]
        if isinstance(line, _Image):
            blocks.append(_Block("image", image=line))
            index += 1
            continue
        end = index
        while end < len(found) and isinstance(found[end], _Line) and found[end].page == line.page \
                and len(found[end].cells()) > 1 and (end == index or 0 < found[end - 1].bottom - found[end].bottom
                                                     < 3 * line.size):
            end += 1
        rows = _table(found[index:end]) if end - index >= 2 else None  # type: ignore[arg-type]
        if rows:
            blocks.append(_Block("table", rows=rows))
            index = end
            continue
        index += 1
        right, edge = edge, edges[index - 1]
        bullet, numbered = _BULLET.match(line.text), _NUMBERED.match(line.text)
        heading = next((f"h{rank}" for rank, size in enumerate(large, 1) if line.size >= size), "")
        kind = heading or ("bullet" if bullet else "number" if numbered else "p")
        last = blocks[-1] if blocks else None
        before = last.lines[-1] if last and last.lines else None
        if before and last and not bullet and not numbered:
            gap = before.bottom - line.bottom
            close = before.page == line.page and 0 < gap < 1.75 * max(line.size, before.size)
            turned = before.page != line.page and line.text.lstrip()[:1].islower()
            alike = abs(before.size - line.size) < 0.6 and before.bold == line.bold if len(last.lines) == 1 \
                else abs(before.size - line.size) < 0.6
            full = before.right > right - 6 * line.size or heading
            if (close or turned) and alike and full and (last.kind == kind or kind == "p" and not heading
                                                         and last.kind in ("bullet", "number")):
                last.lines.append(line)
                continue
        blocks.append(_Block(kind, [line]))
    return blocks


def to_html(file: Path, step: Callable[[float], None] = lambda _: None, images: bool = True) -> str:
    """The content between <body> and </body>. Empty if the PDF contains no text."""
    with pdfs.Pages(file) as pages:
        found = _read(pages, images, step)
        found = _without_margins(found, len(pages))
    if not any(isinstance(entry, _Line) for entry in found):
        return ""
    parts: list[str] = []
    group = ""
    for block in _understand(found):
        wanted = {"bullet": "ul", "number": "ol"}.get(block.kind, "")
        if wanted != group:
            parts.append((f"</{group}>" if group else "") + (f"<{wanted}>" if wanted else ""))
            group = wanted
        if block.image:
            parts.append(f'<p><img src="{block.image.url}" width="{block.image.width * 96 / 72:.0f}"></p>')
        elif block.kind == "table":
            rows = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>\n" for row in block.rows)
            parts.append(f'<table border="1">\n{rows}</table>')
        elif wanted:
            first = block.lines[0]
            marker = (_BULLET if wanted == "ul" else _NUMBERED).match(first.text)
            text = _html(block.lines)
            if marker:  # the sign is drawn by the list again
                plain = re.escape(escape(marker[0].strip(), quote=False))
                text = re.sub(rf"^((?:<[bi]>)*)\s*{plain}\s*", r"\1", text)
            start = f' value="{marker[1]}"' if wanted == "ol" and marker and marker[1].isdigit() else ""
            parts.append(f"<li{start}>{text}</li>")
        else:
            parts.append(f"<{block.kind}>{_html(block.lines, block.kind != 'p')}</{block.kind}>")
    if group:
        parts.append(f"</{group}>")
    return re.sub(r"(<[bi]>)\s*(</[bi]>)", "", "\n".join(part for part in parts if part))
