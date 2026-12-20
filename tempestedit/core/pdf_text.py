"""The text of a PDF page with its positions: to mark it, to find it, and to change single lines.

A PDF does not know paragraphs, only letters at fixed places. Changing text therefore means to take
out the drawing commands of one line and to write a new line at the same place.
All positions are parts of the shown page (0 to 1), counted from its upper left corner.
"""

from __future__ import annotations

import ctypes
import re
from pathlib import Path
from typing import Any

import pikepdf
import pypdfium2.raw as raw
from PIL import ImageChops, ImageDraw
from pikepdf import Array, Pdf

from tempestedit.core import pdf as pdfs
from tempestedit.core import pdf_draw
from tempestedit.core.errors import ProcessingError

_FINE = 10_000_000
_CHECK_SIDE = 900  # pixels of the pictures that are compared
_FIXED, _SERIF, _ITALIC = 1, 2, 64


def _place(page: Any, x: float, y: float) -> tuple[float, float]:
    left, top = ctypes.c_int(), ctypes.c_int()
    raw.FPDF_PageToDevice(page, 0, 0, _FINE, _FINE, 0, x, y, left, top)
    return left.value / _FINE, top.value / _FINE


def _upright(page: Any, left: float, bottom: float, right: float, top: float) -> list[float]:
    (a, b), (c, d) = _place(page, left, bottom), _place(page, right, top)
    return [round(value, 5) for value in (min(a, c), min(b, d), max(a, c), max(b, d))]


def words(pages: pdfs.Pages, index: int) -> list[list[Any]]:
    """[text, left, top, right, bottom, line] of all words in the order to read."""
    result: list[list[Any]] = []
    with pages.raw_page(index) as (_, page, text):
        current: list[Any] | None = None
        line, middle = 0, None
        edges = [ctypes.c_double() for _ in range(4)]
        for position in range(raw.FPDFText_CountChars(text)):
            code = raw.FPDFText_GetUnicode(text, position)
            char = chr(code) if 0 < code < 0x110000 else ""
            if char in ("\x02", "\ufffe"):  # how PDFium marks words that were divided at the end of a line
                char = "-"
            if not char or char.isspace():
                current = None
                continue
            rect = raw.FS_RECTF()
            # The loose box has the same height for all letters of a font.
            if not raw.FPDFText_GetLooseCharBox(text, position, rect) or rect.right <= rect.left:
                if not raw.FPDFText_GetCharBox(text, position, *(edges[i] for i in (0, 1, 2, 3))):
                    continue
                rect = raw.FS_RECTF(edges[0].value, edges[3].value, edges[1].value, edges[2].value)
            box = _upright(page, rect.left, rect.bottom, rect.right, rect.top)
            center = (box[1] + box[3]) / 2
            if middle is None or abs(center - middle[0]) > 0.6 * max(middle[1], box[3] - box[1]) \
                    or box[0] < middle[2] - 0.02:
                line += middle is not None
                current = None
            middle = (center, box[3] - box[1], box[0])
            if current is None:
                current = [char, *box, line]
                result.append(current)
            else:
                current[0] += char
                current[1:5] = [min(current[1], box[0]), min(current[2], box[1]), max(current[3], box[2]), max(current[4], box[3])]
    return [word for word in result if word[3] > 0 and word[1] < 1 and word[4] > 0 and word[2] < 1]


def lines(pages: pdfs.Pages, index: int) -> list[dict[str, Any]]:
    """The lines whose text can be changed: level and not inside of other objects."""
    found: list[dict[str, Any]] = []
    with pages.raw_page(index) as (_, page, text):
        ends = (0.0, 0.0)
        width = raw.FPDF_GetPageWidthF(page)
        for number in range(raw.FPDFPage_CountObjects(page)):
            entry = raw.FPDFPage_GetObject(page, number)
            if raw.FPDFPageObj_GetType(entry) != raw.FPDF_PAGEOBJ_TEXT:
                continue
            size_of = raw.FPDFTextObj_GetText(entry, text, None, 0)
            buffer = (raw.FPDF_WCHAR * (size_of // 2 + 1))()
            raw.FPDFTextObj_GetText(entry, text, buffer, size_of)
            content = bytes(buffer)[:max(0, size_of - 2)].decode("utf-16-le", "ignore")
            content = re.sub(r"[\x00-\x1f\uffff\ufffe]+", "", content)
            edges = [ctypes.c_float() for _ in range(4)]
            matrix = raw.FS_MATRIX()
            if not raw.FPDFPageObj_GetBounds(entry, *edges) or not raw.FPDFPageObj_GetMatrix(entry, matrix):
                continue
            start = _place(page, matrix.e, matrix.f)
            along = _place(page, matrix.e + 100 * matrix.a, matrix.f + 100 * matrix.b)
            if along[0] <= start[0] or abs(along[1] - start[1]) > 0.02 * (along[0] - start[0]):
                continue  # turned text
            size = ctypes.c_float()
            raw.FPDFTextObj_GetFontSize(entry, size)
            points = size.value * (matrix.c ** 2 + matrix.d ** 2) ** 0.5
            box = _upright(page, *(edge.value for edge in edges))
            gap = (box[0] - ends[0]) * width
            last = found[-1] if found else None
            if last and abs(start[1] - ends[1]) < 0.002 and -0.5 * points < gap < 1.5 * max(points, last["size"]):
                if gap > 0.12 * points and not last["text"].endswith(" ") and not content.startswith(" "):
                    last["text"] += " "
                last["text"] += content
                last["objects"].append(number)
                if content.strip():
                    last["box"] = [min(last["box"][0], box[0]), min(last["box"][1], box[1]),
                                   max(last["box"][2], box[2]), max(last["box"][3], box[3])]
                    ends = box[2], start[1]
                continue
            if not content.strip():
                continue
            font = raw.FPDFTextObj_GetFont(entry)
            name = ctypes.create_string_buffer(300)
            raw.FPDFFont_GetBaseFontName(font, name, 300)
            flags = raw.FPDFFont_GetFlags(font)
            color = [ctypes.c_uint() for _ in range(4)]
            raw.FPDFPageObj_GetFillColor(entry, *color)
            found.append({
                "text": content, "box": box, "base": round(start[1], 6), "size": round(points, 1), "objects": [number],
                "font": pdf_draw.similar(name.value.decode("utf-8", "ignore"), raw.FPDFFont_GetWeight(font) >= 600,
                                         bool(flags & _ITALIC), bool(flags & _SERIF), bool(flags & _FIXED)),
                "color": "#" + "".join(f"{part.value:02x}" for part in color[:3])})
            ends = box[2], start[1]
    for line in found:
        line["text"] = line["text"].strip()
    return found


def _origins(page: Any) -> list[tuple[float, float, float, float]]:
    """For every text object the start on the page and the direction of writing."""
    result = []
    for number in range(raw.FPDFPage_CountObjects(page)):
        entry = raw.FPDFPage_GetObject(page, number)
        if raw.FPDFPageObj_GetType(entry) == raw.FPDF_PAGEOBJ_TEXT:
            matrix = raw.FS_MATRIX()
            raw.FPDFPageObj_GetMatrix(entry, matrix)
            result.append((matrix.e, matrix.f, matrix.a, matrix.b))
    return result


def _numbers_of(page: Any, objects: list[int]) -> set[int]:
    """Object numbers as numbers of texts: the first, the second..."""
    texts = [number for number in range(raw.FPDFPage_CountObjects(page))
             if raw.FPDFPageObj_GetType(raw.FPDFPage_GetObject(page, number)) == raw.FPDF_PAGEOBJ_TEXT]
    if not set(objects) <= set(texts):
        raise ProcessingError("This text has changed since it was selected")
    return {texts.index(number) for number in objects}


_SHOW, _MOVE = ("Tj", "TJ", "'", '"'), ("Td", "TD", "Tm", "T*", "BT", "ET")


def _first_kerning(operator: str, operands: Any) -> float:
    """What moves a text before its first letter, in thousandths of the font size."""
    total = 0.0
    for entry in operands[0] if operator == "TJ" else ():
        if isinstance(entry, pikepdf.String):
            if bytes(entry):
                break
        else:
            total += float(entry)
    return total


def without(pages: pdfs.Pages, index: int, pdf: Pdf, objects: list[int], boxes: list[list[float]]) -> None:
    """Take text objects out of a page of `pdf`, the file `pages` shows. The rest has to look the same."""
    page = pdf.pages[index]
    sorry = f"The text of page {index + 1} cannot be changed without damage to the rest of the page"
    with pages.raw_page(index) as (_, shown, _):
        origins, gone = _origins(shown), _numbers_of(shown, objects)
    before = pdfs.alone(page)
    result: list[Any] = []
    waiting: tuple[int, float] | None = None  # the first removed text whose end decides where the next one starts
    number, size = -1, 0.0
    saved = []
    try:
        for operands, operator in pikepdf.parse_content_stream(page):
            name = str(operator)
            if name == "Tf":
                size = float(operands[1])
            elif name == "q":
                saved.append(size)
            elif name == "Q" and saved:
                size = saved.pop()
            if name in _MOVE:
                waiting = None
            if name not in _SHOW:
                result.append((operands, operator))
                continue
            if name in ("'", '"'):
                waiting = None
            texts = [entry for entry in operands[0] if isinstance(entry, pikepdf.String)] if name == "TJ" else [operands[-1]]
            if not any(bytes(entry) for entry in texts):
                result.append((operands, operator))
                continue
            number += 1
            if number >= len(origins):
                raise ProcessingError(sorry)
            kerning = _first_kerning(name, operands)
            if number in gone:
                if name == '"':
                    result += [([operands[0]], pikepdf.Operator("Tw")), ([operands[1]], pikepdf.Operator("Tc"))]
                if name in ("'", '"'):
                    result.append(([], pikepdf.Operator("T*")))
                waiting = waiting or (number, kerning)
                continue
            if waiting:
                (x, y, a, b), (later_x, later_y, _, _) = origins[waiting[0]], origins[number]
                scale = (a * a + b * b) ** 0.5
                if not size or not scale:
                    raise ProcessingError(sorry)
                way = ((later_x - x) * a + (later_y - y) * b) / scale
                move = -way * 1000 / (size * scale) + waiting[1] - kerning
                result.append(([Array([round(move, 3)])], pikepdf.Operator("TJ")))
                waiting = None
            result.append((operands, operator))
        if number + 1 != len(origins):
            raise ProcessingError(sorry)  # PDFium sees other texts than this loop
        page.obj.Contents = pdf.make_stream(pikepdf.unparse_content_stream(result))
    except (pikepdf.PdfError, TypeError, ValueError, IndexError) as exc:
        raise ProcessingError(sorry) from exc
    after = pdfs.alone(page)
    with pdfs.Pages(after) as fresh:
        with fresh.raw_page(0) as (_, shown, _):
            left = len(_origins(shown))
        picture = fresh.picture(0, side=_CHECK_SIDE)
    with pdfs.Pages(before) as old:
        difference = ImageChops.difference(old.picture(0, side=_CHECK_SIDE), picture).convert("L")
    painter = ImageDraw.Draw(difference)
    for x0, y0, x1, y1 in boxes:
        painter.rectangle((x0 * picture.width - 4, y0 * picture.height - 4, x1 * picture.width + 4, y1 * picture.height + 4), fill=0)
    if left != len(origins) - len(gone) or sum(difference.histogram()[64:]) > 12:
        raise ProcessingError(sorry)


def read(path: Path, index: int) -> dict[str, Any]:
    with pdfs.Pages(path) as pages:
        return {"words": words(pages, index), "lines": lines(pages, index)}


def search(path: Path, text: str, limit: int = 500) -> list[list[Any]]:
    """[page, some words around, left, top, right, bottom] of every place with this text."""
    wanted = text.strip()
    if not wanted:
        return []
    found: list[list[Any]] = []
    with pdfs.Pages(path) as pages:
        for index in range(len(pages)):
            with pages.raw_page(index) as (_, page, content):
                count = raw.FPDFText_CountChars(content)
                encoded = (wanted + "\0").encode("utf-16-le")
                query = ctypes.cast(ctypes.create_string_buffer(encoded, len(encoded)), ctypes.POINTER(raw.FPDF_WCHAR))
                handle = raw.FPDFText_FindStart(content, query, 0, 0)
                try:
                    while raw.FPDFText_FindNext(handle):
                        first, size = raw.FPDFText_GetSchResultIndex(handle), raw.FPDFText_GetSchCount(handle)
                        start = max(0, first - 30)
                        room = min(count - start, first - start + size + 40)
                        buffer = (ctypes.c_ushort * (room + 1))()
                        raw.FPDFText_GetText(content, start, room, buffer)
                        around = bytes(buffer)[:2 * room].decode("utf-16-le", "ignore").split("\0")[0]
                        edges = [ctypes.c_double() for _ in range(4)]
                        if raw.FPDFText_CountRects(content, first, size) < 1 or not raw.FPDFText_GetRect(content, 0, *edges):
                            continue
                        left, top, right, bottom = (edge.value for edge in edges)
                        found.append([index, " ".join(around.replace("\x02", "").replace("\ufffe", "").split()), *_upright(page, left, bottom, right, top)])
                        if len(found) >= limit:
                            return found
                finally:
                    raw.FPDFText_FindClose(handle)
    return found
