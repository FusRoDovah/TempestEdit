"""PDF files: opening with passwords, page pictures and text, and putting pages together.

qpdf (pikepdf) reads and writes the structure, PDFium draws pages and reads their text.
"""

from __future__ import annotations

import io
import os
import re
import threading
import warnings
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Iterator

import pikepdf
import pypdfium2 as pdfium
from pikepdf import Array, Dictionary, Name, OutlineItem, Pdf
from PIL import Image

from tempestedit.core.detect import PDF, detect
from tempestedit.core.errors import ProcessingError

A4 = (595.28, 841.89)
MAX_PAGES = 20_000
OPEN, RESTRICTED, LOCKED = "open", "restricted", "password"
_MAX_PIXELS = 120_000_000
_PASSWORD_NEEDED = "This PDF is protected by a password. Unlock it in PDF Tools first"
_OWNER_NEEDED = ("The author restricted this PDF. Enter its owner password in PDF Tools to "
                 "change it")
_DAMAGED = "This PDF is damaged or incomplete"

# Passwords the user entered, only in memory and only while the program runs.
_passwords: dict[str, str] = {}
# PDFium must not be used by two threads at once.
_pdfium_lock = threading.RLock()


def _key(path: Path) -> str:
    return os.path.normcase(os.path.abspath(path))


def password_of(path: Path) -> str | None:
    return _passwords.get(_key(path))


# Opening ----------------------------------------------------------------


def _is_restricted(pdf: Pdf) -> bool:
    if not pdf.is_encrypted or pdf.owner_password_matched:
        return False
    allow = pdf.allow
    return not (allow.extract and allow.modify_other and allow.modify_annotation
                and allow.modify_form and allow.print_highres)


def _open(path: Path, password: str) -> Pdf:
    try:
        return Pdf.open(path, password=password)
    except pikepdf.PasswordError:
        raise
    except pikepdf.PdfError as exc:
        raise ProcessingError(_DAMAGED) from exc


def open_pdf(path: Path, forms: bool = False, look: bool = False) -> Pdf:
    """Open a file to create something new from it. The author's restrictions are respected.

    `forms` is for filling in fields, which can be allowed separately. `look` is for only reading facts.
    """
    try:
        pdf = _open(path, _passwords.get(_key(path), ""))
    except pikepdf.PasswordError:
        raise ProcessingError(_PASSWORD_NEEDED) from None
    allowed = look or forms and pdf.allow.modify_form
    problem = _OWNER_NEEDED if _is_restricted(pdf) and not allowed else "" if len(pdf.pages) \
        else "This PDF has no pages"
    if problem:
        pdf.close()
        raise ProcessingError(problem)
    return pdf


def access(path: Path) -> str:
    """What can be done with a file and the password known so far."""
    try:
        with _open(path, _passwords.get(_key(path), "")) as pdf:
            return RESTRICTED if _is_restricted(pdf) else OPEN
    except pikepdf.PasswordError:
        return LOCKED


def unlock(path: Path, password: str) -> bool:
    """Remember the password of a file if it gives more access than before."""
    before = access(path)
    try:
        with _open(path, password) as pdf:
            if before == RESTRICTED and _is_restricted(pdf):
                return False
    except pikepdf.PasswordError:
        return False
    _passwords[_key(path)] = password
    return True


def info(path: Path) -> dict[str, Any]:
    """What the user interface shows about a file."""
    given = detect(path)
    if given.kind != PDF:
        raise ProcessingError("This is not a PDF file")
    result = {"access": LOCKED, "pages": [], "title": "", "encrypted": True, "signed": False,
              "size": given.size}
    try:
        pdf = _open(path, _passwords.get(_key(path), ""))
    except pikepdf.PasswordError:
        return result
    with pdf:
        result.update(access=RESTRICTED if _is_restricted(pdf) else OPEN, title=title(pdf),
                      encrypted=pdf.is_encrypted, signed=_is_signed(pdf))
    with Pages(path) as pages:
        result["pages"] = [pages.size(index) for index in range(len(pages))]
    return result


def title(pdf: Pdf) -> str:
    try:
        return str(pdf.trailer.Info.Title)[:200]
    except (AttributeError, KeyError, ValueError):
        return ""


def _is_signed(pdf: Pdf) -> bool:
    try:
        return bool(int(pdf.Root.AcroForm.SigFlags) & 1)
    except (AttributeError, KeyError, TypeError, ValueError):
        return False


# Looking at pages -------------------------------------------------------


class Pages:
    """Pictures and text of the pages of one file."""

    def __init__(self, path: Path | bytes, password: str | None = None) -> None:
        known = None if isinstance(path, bytes) else password_of(path)
        with _pdfium_lock:
            try:
                self._doc = pdfium.PdfDocument(path, password=password or known or None)
                self._doc.init_forms()  # otherwise filled in forms look empty
            except pdfium.PdfiumError as exc:
                raise ProcessingError(_PASSWORD_NEEDED if "assword" in str(exc) else _DAMAGED) \
                    from exc

    def __enter__(self) -> Pages:
        return self

    def __exit__(self, *_: object) -> None:
        with _pdfium_lock:
            self._doc.close()

    def __len__(self) -> int:
        with _pdfium_lock:
            return len(self._doc)

    def _page(self, index: int) -> pdfium.PdfPage:
        if not 0 <= index < len(self._doc):
            raise ProcessingError(f"There is no page {index + 1}")
        try:
            return self._doc[index]
        except pdfium.PdfiumError as exc:
            raise ProcessingError(f"Page {index + 1} is damaged") from exc

    def size(self, index: int) -> tuple[float, float]:
        """Width and height in points, the way the page is shown."""
        with _pdfium_lock:
            try:
                return self._doc.get_page_size(index)
            except pdfium.PdfiumError:
                return A4

    def picture(self, index: int, *, dpi: float = 0, side: int = 0) -> Image.Image:
        """Draw a page with a resolution, or so that its longer side has `side` pixels."""
        with _pdfium_lock:
            page = self._page(index)
            try:
                width, height = page.get_size()
                scale = dpi / 72 if dpi else side / max(width, height, 1)
                if width * height * scale * scale > _MAX_PIXELS:
                    raise ProcessingError(f"Page {index + 1} is too large for {dpi:g} DPI")
                bitmap = page.render(scale=scale)
                try:
                    return bitmap.to_pil().convert("RGB")
                finally:
                    bitmap.close()
            finally:
                page.close()

    @contextmanager
    def raw_page(self, index: int) -> Iterator[tuple[Any, Any, Any]]:
        """The document, the page and its text for direct calls of PDFium."""
        with _pdfium_lock:
            page = self._page(index)
            try:
                content = page.get_textpage()
                try:
                    yield self._doc.raw, page.raw, content.raw
                finally:
                    content.close()
            finally:
                page.close()

    def text(self, index: int) -> str:
        with _pdfium_lock:
            page = self._page(index)
            try:
                content = page.get_textpage()
                try:
                    return content.get_text_bounded().replace("\r\n", "\n")
                finally:
                    content.close()
            finally:
                page.close()


# Page ranges ------------------------------------------------------------


def parse_ranges(text: str, count: int | None = None) -> list[list[int]]:
    """"1-3, 7, 9-" as lists of page indexes. Without a count only the spelling is checked."""
    result = []
    for part in filter(None, re.split(r"[,;\s]+", re.sub(r"\s*[-–]\s*", "-", text.strip()))):
        match = re.fullmatch(r"(\d{0,6})(-?)(\d{0,6})", part)
        if not match or part == "-":
            raise ProcessingError(f"“{part}” is not a page range. Example: 1-8, 12, 20-24")
        first = int(match[1] or 1)
        last = int(match[3]) if match[3] else (count or first) if match[2] else first
        if first < 1 or last < 1:
            raise ProcessingError("Pages are counted from 1")
        if count is not None and max(first, last) > count:
            raise ProcessingError(f"“{part}” does not fit: this PDF has {count} "
                                  f"page{'' if count == 1 else 's'}")
        if abs(last - first) >= MAX_PAGES:
            raise ProcessingError(f"At most {MAX_PAGES} pages are possible")
        step = 1 if last >= first else -1
        result.append([page - 1 for page in range(first, last + step, step)])
    if not result:
        raise ProcessingError("Enter the pages, for example 1-8, 12, 20-24")
    return result


# Putting pages together -------------------------------------------------


@dataclass
class _Source:
    pdf: Pdf
    name: str
    positions: dict[tuple[int, int], int] = field(default_factory=dict)  # page object -> index
    targets: dict[int, int] = field(default_factory=dict)  # page index -> page in the result

    def __post_init__(self) -> None:
        for index, page in enumerate(self.pdf.pages):
            self.positions.setdefault(page.objgen, index)


def _named(pdf: Pdf, name: Any) -> Any:
    """Look up a destination that is only given by its name."""
    if isinstance(name, Name):
        old = pdf.Root.get("/Dests")
        return old.get(name) if old is not None else None
    names = pdf.Root.get("/Names")
    tree = names.get("/Dests") if names is not None else None
    return pikepdf.NameTree(tree).get(str(name)) if tree is not None else None


def _destination(source: _Source, holder: Any) -> tuple[bool, list[Any] | None]:
    """Where a bookmark or link leads: (it stays in the document, [page index, *view])."""
    target = holder.get("/Dest")
    if target is None:
        action = holder.get("/A")
        if not isinstance(action, Dictionary) or action.get("/S") != Name.GoTo:
            return False, None
        target = action.get("/D")
    try:
        if isinstance(target, (Name, pikepdf.String)):
            target = _named(source.pdf, target)
        if isinstance(target, Dictionary):
            target = target.get("/D")
        if not isinstance(target, Array) or not len(target):
            return True, None
        index = source.positions.get(target[0].objgen)
        return True, None if index is None else [index, *list(target)[1:]]
    except (AttributeError, TypeError, ValueError, pikepdf.PdfError):
        return True, None  # damaged link


def _view(result: Pdf, page: int, view: Iterable[Any]) -> Array:
    """A destination in the result. The view consists only of a name and numbers."""
    plain = [Name(str(entry)) if isinstance(entry, Name) else entry for entry in view
             if entry is None or isinstance(entry, Name) or not isinstance(entry, pikepdf.Object)]
    return Array([result.pages[page].obj, *plain])


def _relink(result: Pdf, source: _Source, index: int, position: int) -> None:
    """Links inside the document have to lead to the pages of the result."""
    old = source.pdf.pages[index].obj.get("/Annots")
    new = result.pages[position].obj.get("/Annots")
    if old is None or new is None or len(old) != len(new):
        return
    for before, after in zip(old, new):
        if not isinstance(before, Dictionary) or before.get("/Subtype") != Name.Link:
            continue
        inside, found = _destination(source, before)
        if not inside:
            continue
        for key in ("/Dest", "/A"):
            if key in after:
                del after[key]
        if found and found[0] in source.targets:
            after.Dest = _view(result, source.targets[found[0]], found[1:])


def _bookmarks(result: Pdf, source: _Source) -> list[OutlineItem]:
    def copy(items: Iterable[OutlineItem], depth: int) -> list[OutlineItem]:
        kept = []
        for item in items:
            children = copy(item.children, depth + 1) if depth < 20 else []
            found = _destination(source, item.obj)[1] if item.obj is not None else None
            page = source.targets.get(found[0]) if found else None
            if page is None and not children:
                continue
            fresh = OutlineItem(item.title, _view(result, page, found[1:])
                                if found and page is not None else None)
            fresh.children.extend(children)
            fresh.is_closed = item.is_closed
            kept.append(fresh)
        return kept

    try:
        with source.pdf.open_outline() as outline:
            return copy(outline.root, 0)
    except (pikepdf.PdfError, ValueError, TypeError):
        return []  # damaged bookmarks must not stop the pages


def _copy_layers(result: Pdf, sources: Iterable[_Source]) -> None:
    """Keep hidden layers hidden."""
    groups, hidden, order = Array(), Array(), Array()
    for source in sources:
        given = source.pdf.Root.get("/OCProperties")
        if given is None or "/OCGs" not in given:
            continue
        copied = result.copy_foreign(source.pdf.make_indirect(Dictionary(given)))
        view = copied.get("/D", Dictionary())
        shown = {entry.objgen for entry in view.get("/ON", [])}
        groups.extend(copied.OCGs)
        hidden.extend(view.get("/OFF", []))
        if view.get("/BaseState") == Name.OFF:
            hidden.extend(entry for entry in copied.OCGs if entry.objgen not in shown)
        order.extend(view.get("/Order", []))
    if len(groups):
        result.Root.OCProperties = Dictionary(
            OCGs=groups, D=Dictionary(OFF=hidden, Order=order, BaseState=Name.ON))


class Assembly:
    """A new PDF made of pages from any number of files."""

    def __init__(self) -> None:
        self.pdf = Pdf.new()
        self._sources: dict[int, _Source] = {}
        self._copied: list[tuple[_Source, int, int]] = []

    def __enter__(self) -> Assembly:
        return self

    def __exit__(self, *_: object) -> None:
        self.pdf.close()

    def add(self, pdf: Pdf, name: str, index: int, turn: int = 0) -> None:
        source = self._sources.get(id(pdf))
        if source is None:
            source = self._sources[id(pdf)] = _Source(pdf, name)
        if not 0 <= index < len(pdf.pages):
            raise ProcessingError(f"{name} has no page {index + 1}")
        position = len(self.pdf.pages)
        self.pdf.pages.append(pdf.pages[index])
        page = self.pdf.pages[position]
        if "/AcroForm" in pdf.Root and "/Annots" in pdf.pages[index].obj:
            self.pdf.acroform.fix_copied_annotations(page, pdf.pages[index], pdf.acroform)
        if turn % 360:
            page.rotate(turn % 360, relative=True)
        source.targets.setdefault(index, position)
        self._copied.append((source, index, position))

    def blank(self, width: float, height: float) -> None:
        self.pdf.add_blank_page(page_size=(width, height))

    def image(self, image: Image.Image, jpeg: bytes | None, size: str, turn: int = 0) -> None:
        """Add a page showing one image. `jpeg` is taken over as it is, without any loss."""
        if size == "a4":
            page = A4 if image.height >= image.width else A4[::-1]
            scale = min(page[0] / image.width, page[1] / image.height)
            width, height = image.width * scale, image.height * scale
        else:
            dpi = image.info.get("dpi") or (96, 96)
            width, height = page = tuple(
                min(14_400.0, max(3.0, pixels * 72 / (float(value) if value >= 10 else 96)))
                for pixels, value in zip(image.size, dpi))
        left, bottom = (page[0] - width) / 2, (page[1] - height) / 2
        self.blank(*page)
        added = self.pdf.pages[-1]
        added.obj.Resources = Dictionary(XObject=Dictionary(
            Im0=image_stream(self.pdf, image, jpeg)))
        added.obj.Contents = self.pdf.make_stream(
            f"q {width:.4f} 0 0 {height:.4f} {left:.4f} {bottom:.4f} cm /Im0 Do Q".encode())
        if turn % 360:
            added.rotate(turn % 360, relative=True)

    def finish(self, target: Path, bookmarks: bool = True) -> None:
        for source, index, position in self._copied:
            _relink(self.pdf, source, index, position)
        sources = list(self._sources.values())
        _copy_layers(self.pdf, sources)
        if bookmarks:
            self._write_bookmarks(sources)
        if sources and "/Info" in sources[0].pdf.trailer:
            for key in ("/Title", "/Author", "/Subject", "/Keywords"):
                value = sources[0].pdf.docinfo.get(key)
                if isinstance(value, pikepdf.String):
                    self.pdf.docinfo[key] = pikepdf.String(str(value))
        if "/AcroForm" in self.pdf.Root:
            # Signatures of the originals cannot be valid for a new document.
            self.pdf.acroform.disable_digital_signatures()
        save(self.pdf, target)

    def _write_bookmarks(self, sources: list[_Source]) -> None:
        found = [(source, _bookmarks(self.pdf, source)) for source in sources]
        with self.pdf.open_outline() as outline:
            for source, items in found:
                if len(sources) == 1:
                    outline.root.extend(items)
                    continue
                # Merged files get a bookmark with their name.
                top = OutlineItem(source.name, min(source.targets.values()))
                top.children.extend(items)
                top.is_closed = True
                outline.root.append(top)


def image_stream(pdf: Pdf, image: Image.Image, jpeg: bytes | None) -> pikepdf.Stream:
    """An image as a PDF object. Without JPEG data it is stored without loss."""
    plain = image if image.mode in ("L", "RGB") else image.convert("RGB")
    common = {"Type": Name.XObject, "Subtype": Name.Image, "Width": image.width,
              "Height": image.height, "BitsPerComponent": 8}
    stream = pdf.make_stream(jpeg if jpeg is not None else plain.tobytes(), **common,
                             ColorSpace=Name.DeviceGray if plain.mode == "L" else Name.DeviceRGB)
    if jpeg is not None:
        stream.Filter = Name.DCTDecode
    profile = image.info.get("icc_profile")
    if profile and plain.mode == "RGB" and profile[16:20] == b"RGB ":
        stream.ColorSpace = Array([Name.ICCBased, pdf.make_stream(profile, N=3)])
    if image.mode == "RGBA":
        stream.SMask = pdf.make_stream(image.getchannel("A").tobytes(), **common,
                                       ColorSpace=Name.DeviceGray)
    return stream


def page_of(pdf: Pdf, index: int) -> pikepdf.Page:
    if not 0 <= index < len(pdf.pages):
        raise ProcessingError(f"There is no page {index + 1}")
    return pdf.pages[index]


def alone(page: pikepdf.Page) -> bytes:
    """A file with only this page."""
    buffer = io.BytesIO()
    with Pdf.new() as single, warnings.catch_warnings(action="ignore", category=pikepdf.PageCopyWarning):
        single.pages.append(page)
        single.save(buffer, compress_streams=False)
    return buffer.getvalue()


def save(pdf: Pdf, target: Path, **more: Any) -> None:
    try:
        pdf.save(target, compress_streams=True,
                 object_stream_mode=pikepdf.ObjectStreamMode.generate, **more)
    except pikepdf.PdfError as exc:
        raise ProcessingError("This PDF is damaged and could not be saved") from exc


def jpeg_bytes(image: Image.Image, quality: int) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=quality, optimize=True)
    return buffer.getvalue()
