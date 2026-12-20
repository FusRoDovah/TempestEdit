"""PDF forms: reading their fields, filling them in, and turning them into normal page content."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterator

import pikepdf
from pikepdf import Array, Dictionary, Matrix, Name, Pdf

from tempestedit.core import pdf_draw
from tempestedit.core.errors import ProcessingError
from tempestedit.core.pdf_draw import Drawing, Fonts, Sheet

TEXT, CHECK, RADIO, CHOICE, LIST, BUTTON, SIGNATURE = "text", "check", "radio", "choice", "list", "button", "signature"
FILLABLE = (TEXT, CHECK, RADIO, CHOICE, LIST)
_READ_ONLY, _REQUIRED = 1, 1 << 1
_MULTILINE, _PASSWORD, _COMB = 1 << 12, 1 << 13, 1 << 24
_RADIO, _PUSH = 1 << 15, 1 << 16
_COMBO, _EDIT, _MANY = 1 << 17, 1 << 18, 1 << 21
_HIDDEN = 2 | 32
_INHERITED = ("/FT", "/Ff", "/V", "/DA", "/Q", "/MaxLen", "/Opt")


@dataclass
class Field:
    name: str
    object: Any
    values: dict[str, Any]  # with everything inherited from the groups above
    widgets: list[Any] = field(default_factory=list)

    @property
    def flags(self) -> int:
        return int(self.values.get("/Ff", 0))

    @property
    def kind(self) -> str:
        kind = self.values.get("/FT")
        if kind == Name.Tx:
            return TEXT
        if kind == Name.Btn:
            if self.flags & _PUSH:
                return BUTTON
            return RADIO if self.flags & _RADIO or len(self.states) > 1 else CHECK
        if kind == Name.Ch:
            return CHOICE if self.flags & _COMBO else LIST
        return SIGNATURE

    @property
    def states(self) -> list[str]:
        """The names of everything that can be switched on."""
        return list(dict.fromkeys(state for widget in self.widgets if (state := _on_state(widget))))

    @property
    def choices(self) -> list[tuple[str, str]]:
        """(stored value, shown text)"""
        result = []
        for entry in self.values.get("/Opt", []):
            pair = [str(part) for part in entry] if isinstance(entry, Array) else [str(entry)] * 2
            if len(pair) == 2:
                result.append((pair[0], pair[1]))
        return result

    @property
    def value(self) -> Any:
        value, kind = self.values.get("/V"), self.kind
        if kind in (CHECK, RADIO):
            state = str(value) if isinstance(value, Name) and value != Name.Off else ""
            return bool(state) if kind == CHECK else state if state in self.states else ""
        if kind == LIST:
            return [str(entry) for entry in value] if isinstance(value, Array) else [str(value)] if value is not None else []
        if isinstance(value, pikepdf.Stream):
            return value.read_bytes().decode("utf-8", "replace")
        return "" if value is None or isinstance(value, (Dictionary, Array)) else str(value).replace("\r\n", "\n").replace("\r", "\n")


def _on_state(widget: Any) -> str:
    look = widget.get("/AP")
    normal = look.get("/N") if look is not None else None
    if isinstance(normal, Dictionary):
        for state in normal.keys():
            if state != "/Off":
                return state
    return "/Yes"


def fields(pdf: Pdf) -> list[Field]:
    form = pdf.Root.get("/AcroForm")
    if form is None:
        return []
    found: dict[str, Field] = {}

    def walk(node: Any, above: dict[str, Any], name: str, depth: int) -> None:
        if not isinstance(node, Dictionary) or depth > 40:
            return
        values = {**above, **{key: node[key] for key in _INHERITED if key in node}}
        if "/T" in node:
            name = f"{name}.{node.T}" if name else str(node.T)
        kids = [kid for kid in node.get("/Kids", []) if isinstance(kid, Dictionary)]
        if any("/T" in kid for kid in kids):
            for kid in kids:
                walk(kid, values, name, depth + 1)
            return
        if "/FT" not in values:
            return
        entry = found.setdefault(name, Field(name, node, values))
        entry.widgets += kids or [node]

    top = {key: form[key] for key in ("/DA", "/Q") if key in form}
    for node in form.get("/Fields", []):
        walk(node, top, "", 0)
    return list(found.values())


def _rect(widget: Any) -> pdf_draw.Box:
    sides = [float(side) for side in widget.Rect]
    return min(sides[0], sides[2]), min(sides[1], sides[3]), max(sides[0], sides[2]), max(sides[1], sides[3])


def describe(pdf: Pdf) -> list[dict[str, Any]]:
    """The fields for the user interface in the order to read, with their place on the page."""
    pages: dict[tuple[int, int], int] = {}
    sheets: dict[int, Sheet] = {}
    for number, page in enumerate(pdf.pages):
        for annotation in page.obj.get("/Annots", []):
            if isinstance(annotation, Dictionary):
                pages.setdefault(annotation.objgen, number)
    result = []
    for entry in fields(pdf):
        if entry.kind not in FILLABLE:
            continue
        places = []
        for widget in entry.widgets:
            number = pages.get(widget.objgen)
            if number is None or "/Rect" not in widget or int(widget.get("/F", 0)) & _HIDDEN:
                continue
            sheet = sheets.get(number) or sheets.setdefault(number, Sheet(pdf, pdf.pages[number]))
            box = sheet.part(pdf_draw.bounds(sheet.matrix.inverse(), _rect(widget)))
            places.append({"page": number, "box": [round(side, 5) for side in box], "state": _on_state(widget)})
        if not places:
            continue
        label = str(entry.object.get("/TU") or (entry.widgets[0].get("/TU") if entry.widgets else "") or "").strip()
        limit = int(entry.values.get("/MaxLen", 0)) if entry.kind == TEXT else 0
        result.append({
            "name": entry.name, "label": label or entry.name.split(".")[-1], "kind": entry.kind, "value": entry.value,
            "choices": entry.choices if entry.kind in (CHOICE, LIST) else [], "places": places, "limit": limit,
            "multiline": bool(entry.kind == TEXT and entry.flags & _MULTILINE),
            "password": bool(entry.kind == TEXT and entry.flags & _PASSWORD),
            "editable": bool(entry.kind == CHOICE and entry.flags & _EDIT), "many": bool(entry.flags & _MANY),
            "read_only": bool(entry.flags & _READ_ONLY), "required": bool(entry.flags & _REQUIRED),
            "calculated": "/AA" in entry.object and "/C" in entry.object.AA})
    return sorted(result, key=lambda row: (row["places"][0]["page"], round(row["places"][0]["box"][1], 2), row["places"][0]["box"][0]))


# Filling in -------------------------------------------------------------


def fill(pdf: Pdf, values: dict[str, Any], fonts: Fonts) -> None:
    form = pdf.Root.get("/AcroForm")
    known = {entry.name: entry for entry in fields(pdf)}
    if form is None or not known:
        raise ProcessingError("This PDF has no form fields")
    for name, value in values.items():
        entry = known.get(name)
        if entry is None or entry.kind not in FILLABLE:
            raise ProcessingError(f"There is no field “{name}” in this PDF")
        if entry.kind in (CHECK, RADIO):
            _switch(pdf, entry, value)
        else:
            _write(pdf, entry, value, fonts, form)
    # Readers would otherwise ignore the looks that were made here, or show the older XFA copy of the form.
    for key in ("/NeedAppearances", "/XFA"):
        if key in form:
            del form[key]
    if "/Perms" in pdf.Root:
        del pdf.Root["/Perms"]  # rights that are only valid for the unchanged file


def _switch(pdf: Pdf, entry: Field, value: Any) -> None:
    states = entry.states
    if entry.kind == CHECK:
        chosen = states[0] if value else "/Off"
    else:
        chosen = str(value or "/Off")
        if chosen != "/Off" and chosen not in states:
            raise ProcessingError(f"“{entry.name}” has no choice {chosen.lstrip('/')}")
    entry.object.V = Name(chosen)
    for widget in entry.widgets:
        state = _on_state(widget)
        if widget.get("/AP") is None or not isinstance(widget.AP.get("/N"), Dictionary):
            widget.AP = Dictionary(N=Dictionary({state: _tick(pdf, _rect(widget)), "/Off": pdf.make_stream(
                b"", Type=Name.XObject, Subtype=Name.Form, BBox=Array([0, 0, 1, 1]))}))
        widget.AS = Name(state if state == chosen else "/Off")


def _tick(pdf: Pdf, rect: pdf_draw.Box) -> Any:
    drawing = Drawing(pdf, Fonts(pdf))
    wide, high = rect[2] - rect[0], rect[3] - rect[1]
    drawing.line_style("#000000", max(0.8, min(wide, high) * 0.12))
    drawing.lines([(wide * 0.2, high * 0.5), (wide * 0.42, high * 0.25), (wide * 0.8, high * 0.78)])
    return drawing.as_form((0, 0, wide, high))


def _write(pdf: Pdf, entry: Field, value: Any, fonts: Fonts, form: Any) -> None:
    if entry.kind == LIST:
        chosen = [str(part) for part in (value if isinstance(value, list) else [value] if value else [])]
    else:
        chosen = [str(value or "")]
    stored = [pair[0] for pair in entry.choices]
    if entry.kind != TEXT:
        strange = [part for part in chosen if part and part not in stored]
        if strange and not (entry.kind == CHOICE and entry.flags & _EDIT):
            raise ProcessingError(f"“{entry.name}” has no choice “{strange[0]}”")
    limit = int(entry.values.get("/MaxLen", 0)) if entry.kind == TEXT else 0
    if limit and len(chosen[0]) > limit:
        raise ProcessingError(f"“{entry.name}” can have at most {limit} characters")
    if entry.kind == LIST:
        entry.object.V = Array([pikepdf.String(part) for part in chosen]) if len(chosen) != 1 else pikepdf.String(chosen[0])
        entry.object.I = Array(sorted(stored.index(part) for part in chosen))
    else:
        entry.object.V = pikepdf.String(chosen[0])
        for key in ("/RV", "/I"):  # the same text with formatting, and the number of the choice
            if key in entry.object:
                del entry.object[key]
    shown = [dict(entry.choices).get(part, part) for part in chosen]
    for widget in entry.widgets:
        if "/Rect" in widget:
            widget.AP = Dictionary(N=_look(pdf, entry, widget, shown, fonts, form))


def _style(entry: Field, widget: Any, form: Any) -> tuple[str, float, str]:
    """Font file, size and colour of a field."""
    text = str(widget.get("/DA") or entry.values.get("/DA") or "")
    size, name = 0.0, ""
    if match := re.search(r"/(\S+)\s+([\d.]+)\s+Tf", text):
        name, size = match[1], float(match[2])
    color = "#000000"
    if match := re.search(r"((?:[\d.]+\s+)+)(g|rg|k)\b", text):
        parts = [float(part) for part in match[1].split()]
        if match[2] == "k" and len(parts) >= 4:
            parts = [(1 - part) * (1 - parts[3]) for part in parts[:3]]
        elif match[2] == "g":
            parts = parts[-1:] * 3
        color = "#" + "".join(f"{round(min(1.0, part) * 255):02x}" for part in parts[-3:])
    known = None
    for holder in (entry.object, widget, form):
        resources = holder.get("/DR")
        if known is None and resources is not None and "/Font" in resources:
            known = resources.Font.get(f"/{name}") if name else None
    real = str(known.get("/BaseFont", "")).lstrip("/") if known is not None else {"HeBo": "Helvetica-Bold", "CoBo": "Courier-Bold"}.get(name, name)
    return pdf_draw.locate(pdf_draw.similar(real)), size, color


def _look(pdf: Pdf, entry: Field, widget: Any, texts: list[str], fonts: Fonts, form: Any) -> Any:
    rect = _rect(widget)
    wide, high = rect[2] - rect[0], rect[3] - rect[1]
    looks = widget.get("/MK") or Dictionary()
    turn = int(looks.get("/R", 0)) % 360
    matrix = {90: Matrix(0, 1, -1, 0, wide, 0), 180: Matrix(-1, 0, 0, -1, wide, high),
              270: Matrix(0, -1, 1, 0, 0, high)}.get(turn)
    if turn in (90, 270):
        wide, high = high, wide
    drawing = Drawing(pdf, fonts)
    border = float((widget.get("/BS") or Dictionary()).get("/W", 1)) if "/BC" in looks else 0.0
    for key, command in (("/BG", "g rg k"), ("/BC", "G RG K")):
        parts = [float(part) for part in looks.get(key, [])]
        if len(parts) in (1, 3, 4):
            drawing.add(f"{pdf_draw.numbers(*parts)} {command.split()[{1: 0, 3: 1, 4: 2}[len(parts)]]}")
            if key == "/BG":
                drawing.rectangle((0, 0, wide, high), "f")
            elif border:
                drawing.add(f"{pdf_draw.numbers(border)} w")
                drawing.rectangle((border / 2, border / 2, wide - border / 2, high - border / 2), "S")
    path, size, color = _style(entry, widget, form)
    edge = 2 + border
    inner = (edge, border, max(edge + 1, wide - edge), max(border + 1, high - border))
    room = inner[2] - inner[0]
    align = {1: "center", 2: "right"}.get(int(entry.values.get("/Q", 0)), "left")
    text = texts[0] if texts else ""
    drawing.add("/Tx BMC q")
    drawing.rectangle((border, border, wide - border, high - border), "W n")
    drawing.fill_color(color)
    limit = int(entry.values.get("/MaxLen", 0))
    if entry.kind == LIST:
        _list(drawing, entry, texts, inner, path, size or 10)
    elif entry.kind == TEXT and entry.flags & _MULTILINE:
        sizes = [size] if size else [12, 11, 10, 9, 8, 7, 6, 5, 4]
        for size in sizes:
            lines = fonts.wrap(text, path, size, room)
            if len(lines) * size * pdf_draw.LINE <= high - 2 * border:
                break
        drawing.paragraph(lines, (inner[0], 0, inner[2], high - border - 1), path, size, align)
    elif entry.kind == TEXT and entry.flags & _COMB and limit:
        size = size or max(4.0, min(12.0, high * 0.7))
        for position, char in enumerate(text):
            middle = (position + 0.5) * wide / limit
            drawing.text(char, middle - fonts.width(char, path, size) / 2, (high - 0.7 * size) / 2, path, size)
    else:
        if entry.kind == TEXT and entry.flags & _PASSWORD:
            text = "•" * len(text)
        text = text.replace("\n", " ")
        if not size:
            size = max(4.0, min(12.0, high * 0.7))
            if (needed := fonts.width(text, path, size)) > room:
                size = max(4.0, size * room / needed)
        space = 0.0 if align == "left" else room - fonts.width(text, path, size)
        drawing.text(text, inner[0] + (space / 2 if align == "center" else space), (high - 0.7 * size) / 2, path, size)
    drawing.add("Q EMC")
    return drawing.as_form((0, 0, wide, high), matrix)


def _list(drawing: Drawing, entry: Field, chosen: list[str], box: pdf_draw.Box, path: str, size: float) -> None:
    shown = [text for _, text in entry.choices]
    rows = max(1, int((box[3] - box[1]) / (size * pdf_draw.LINE)))
    first = min((shown.index(text) for text in chosen if text in shown), default=0)
    first = 0 if first < rows else first
    for number, text in enumerate(shown[first:first + rows]):
        top = box[3] - number * size * pdf_draw.LINE
        if text in chosen:
            drawing.add("q 0.6 0.76 0.85 rg")
            drawing.rectangle((box[0] - 1, top - size * pdf_draw.LINE, box[2] + 1, top), "f")
            drawing.add("Q")
        drawing.text(text, box[0], top - 0.95 * size, path, size)


# Flattening -------------------------------------------------------------


def _shown_look(widget: Any) -> Any | None:
    look = (widget.get("/AP") or Dictionary()).get("/N")
    if isinstance(look, pikepdf.Stream):
        return look
    if isinstance(look, Dictionary) and "/AS" in widget:
        chosen = look.get(str(widget.AS))
        return chosen if isinstance(chosen, pikepdf.Stream) else None
    return None


def _placed(widget: Any) -> Iterator[tuple[Any, Matrix]]:
    """The look of a widget and how it gets to its place, as described in the PDF standard."""
    look = _shown_look(widget)
    if look is None or "/Rect" not in widget or int(widget.get("/F", 0)) & _HIDDEN:
        return
    rect = _rect(widget)
    inner = Matrix(*(float(value) for value in look.get("/Matrix", [1, 0, 0, 1, 0, 0])))
    box = pdf_draw.bounds(inner, tuple(float(side) for side in look.get("/BBox", [0, 0, 1, 1])))  # type: ignore[arg-type]
    if box[2] <= box[0] or box[3] <= box[1] or rect[2] <= rect[0] or rect[3] <= rect[1]:
        return
    across, down = (rect[2] - rect[0]) / (box[2] - box[0]), (rect[3] - rect[1]) / (box[3] - box[1])
    look.Type, look.Subtype = Name.XObject, Name.Form
    yield look, Matrix(across, 0, 0, down, rect[0] - box[0] * across, rect[1] - box[1] * down)


def flatten(pdf: Pdf) -> None:
    """Make all fields a fixed part of their pages."""
    for page in pdf.pages:
        flatten_page(pdf, page)
    if "/AcroForm" in pdf.Root:
        del pdf.Root["/AcroForm"]


def flatten_page(pdf: Pdf, page: pikepdf.Page) -> None:
    annotations = page.obj.get("/Annots")
    if not isinstance(annotations, Array):
        return

    def is_field(entry: Any) -> bool:
        return isinstance(entry, Dictionary) and entry.get("/Subtype") == Name.Widget

    widgets = [entry for entry in annotations if is_field(entry)]
    if widgets:
        Sheet(pdf, page).place_at([placed for widget in widgets for placed in _placed(widget)])
        page.obj.Annots = Array([entry for entry in annotations if not is_field(entry)])
