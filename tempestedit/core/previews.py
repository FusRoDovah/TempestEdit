"""Small pictures for the user interface, and real test runs of image options."""

from __future__ import annotations

import base64
import io
import shutil
import threading
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable

from PIL import Image

from tempestedit import operations
from tempestedit.core import documents, ebooks, image_facts, media, packages, paths, pdf, pdf_compare, web
from tempestedit.core.detect import IMAGE, FileInfo, detect
from tempestedit.core.errors import Cancelled, ProcessingError
from tempestedit.operations import animation
from tempestedit.operations import image_join
from tempestedit.operations.image_convert import READABLE, open_image, to_rgb
from tempestedit.system.downloads import Missing

_SIDE = 1100
_FRAME_SIDE = 480
_PAGE_VIEW = 1800
_PAGE_SIDE = 360
_MAX_SHOWN = 30_000_000
_MAX_TEXT = 30_000
_MIME = {"gif": "image/gif", "jpg": "image/jpeg", "webp": "image/webp", "png": "image/png", "avif": "image/avif",
         "mp4": "video/mp4", "webm": "video/webm", "mov": "video/mp4"}


def _encoded(data: bytes, mime: str) -> str:
    return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")


def _data_url(image: Image.Image, side: int = _SIDE) -> str:
    image = to_rgb(image).copy()  # thumbnail() changes the image itself
    image.thumbnail((side, side), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    # High quality: the preview must not add visible artefacts of its own.
    image.save(buffer, "WEBP", quality=95, method=2,
               icc_profile=image.info.get("icc_profile") or b"")
    return _encoded(buffer.getvalue(), "image/webp")


def picture(file: Path) -> dict[str, Any]:
    info = detect(file)
    image = open_image(info)
    return {"url": _data_url(image), "width": image.width, "height": image.height,
            "size": info.size, "format": info.format}


@lru_cache(maxsize=2)
def _opened(file: Path, changed: int) -> Image.Image:
    return open_image(detect(file))


def image_stage(file: Path, options: dict[str, Any]) -> dict[str, Any]:
    """A picture with its layers, and their places."""
    operation, info = operations.find("image.convert"), detect(file)
    operation.check(info)
    image, boxes = operation.stage(info, operation.clean(options))
    return {"url": _data_url(image), "width": image.width, "height": image.height, "format": info.format, "boxes": boxes}


def image_joined(options: dict[str, Any]) -> dict[str, Any]:
    operation = operations.find("image.join")
    options = operation.clean(options)
    operation.ready(options)
    image, size = image_join.combine(options, operations.Context(), draft=True)
    return {"url": _data_url(image), "width": size[0], "height": size[1]}


def image_details(file: Path) -> dict[str, Any]:
    info, image = detect(file), _opened(file, file.stat().st_mtime_ns)
    return {**image_facts.facts(file, info.format, image), "colors": image_facts.colors(to_rgb(image)), "format": info.format,
            "mislabeled": info.mislabeled, "width": image.width, "height": image.height, "url": _data_url(image)}


def image_color(file: Path, x: float, y: float) -> str:
    """The exact colour at a place given in parts of the picture."""
    image = _opened(file, file.stat().st_mtime_ns)
    at = min(image.width - 1, max(0, int(x * image.width))), min(image.height - 1, max(0, int(y * image.height)))
    red, green, blue, *alpha = to_rgb(image.crop((*at, at[0] + 1, at[1] + 1))).getpixel((0, 0))
    return f"#{red:02x}{green:02x}{blue:02x}" + (f"{alpha[0]:02x}" if alpha and alpha[0] < 255 else "")


def open_clip(given: dict[str, Any]) -> dict[str, Any]:
    """Take a file apart for the frame editor."""
    clip = animation.to_clip(animation.clean_clip(given), Path())
    with animation.store.open(clip) as frames:
        return {"durations": frames.durations, "width": frames.size[0], "height": frames.size[1],
                "loops": frames.loops, "damaged": frames.damaged}


def frame_pictures(given: dict[str, Any], first: int, count: int) -> list[str]:
    """Small versions of some frames of a clip."""
    result = []
    with animation.store.open(animation.to_clip(animation.clean_clip(given), Path())) as frames:
        for index in range(first, min(first + count, len(frames.durations))):
            with Image.open(frames.file(index)) as image:
                image.thumbnail((_FRAME_SIDE, _FRAME_SIDE))
                buffer = io.BytesIO()
                image.save(buffer, "WEBP", quality=80, method=0)
            result.append(_encoded(buffer.getvalue(), "image/webp"))
    return result


def animation_frame(file: Path, options: dict[str, Any], position: int, around: bool) -> dict[str, Any]:
    """One frame with all changes, for the editor. Without `around` with the places of the layers."""
    image, boxes = animation.preview(operations.find(animation.Animation.id).clean(options), file, position, around)
    return {"url": _data_url(image, _FRAME_SIDE * 2), "width": image.width, "height": image.height, "boxes": boxes}


def video_still(file: Path, position: float, temp: Path) -> str:
    temp.mkdir(parents=True, exist_ok=True)
    target = temp / f"{uuid.uuid4().hex[:12]}.jpg"
    try:
        media.still(file, position, target, _FRAME_SIDE * 2)
        return _encoded(target.read_bytes(), "image/jpeg")
    finally:
        target.unlink(missing_ok=True)


def animation_result(file: Path, options: dict[str, Any], temp: Path) -> dict[str, Any]:
    """Create the animation for real. The page plays the very file that would be saved."""
    operation = operations.find(animation.Animation.id)
    folder = temp / uuid.uuid4().hex[:12]
    folder.mkdir(parents=True)
    try:
        result = operation.run(detect(file), operation.clean(options), folder, operations.Context())
        size, mime = result.stat().st_size, _MIME.get(result.suffix[1:], "")
        shown = bool(mime) and size <= _MAX_SHOWN
        return {"size": size, "mime": mime if shown else "",
                "url": _encoded(result.read_bytes(), mime) if shown else ""}
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def pdf_info(file: Path) -> dict[str, Any]:
    """Facts about a PDF. An image counts as a document with one page."""
    info = detect(file)
    if info.kind != IMAGE:
        return pdf.info(file)
    image = open_image(info)
    return {"access": pdf.OPEN, "title": "", "encrypted": False, "signed": False,
            "size": info.size, "pages": [pdf.A4 if image.height >= image.width else pdf.A4[::-1]]}


def pdf_pictures(file: Path, first: int, count: int) -> list[str]:
    """Small pictures of some pages of a PDF."""
    if (info := detect(file)).kind == IMAGE:
        return [_data_url(open_image(info), _PAGE_SIDE)]
    result = []
    with pdf.Pages(file) as pages:
        for index in range(first, min(first + count, len(pages))):
            buffer = io.BytesIO()
            pages.picture(index, side=_PAGE_SIDE).save(buffer, "WEBP", quality=80, method=0)
            result.append(_encoded(buffer.getvalue(), "image/webp"))
    return result


def pdf_page(file: Path, index: int, password: str | None = None) -> str:
    with pdf.Pages(file, password) as pages:
        return _data_url(pages.picture(index, side=_SIDE))


def pdf_edited(operation_id: str, file: Path, options: dict[str, Any], index: int) -> dict[str, Any]:
    """A page the way it looks after an operation, and the boxes of the items that were added."""
    operation = operations.find(operation_id)
    data, boxes = operation.preview(detect(file), operation.clean(options), index)
    with pdf.Pages(data) as pages:
        return {"url": _data_url(pages.picture(0, side=_PAGE_VIEW), _PAGE_VIEW), "boxes": boxes}


class Compared:
    """The last comparison is kept, because the report and other pages follow."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._wanted: tuple[Any, ...] = ()
        self._made: tuple[tuple[Any, ...], dict[str, Any]] | None = None

    def view(self, first: Path, second: Path) -> dict[str, Any]:
        key = tuple((str(path), path.stat().st_size, path.stat().st_mtime_ns) for path in (first, second))
        self._wanted = key

        def step(_: float) -> None:
            if self._wanted != key:
                raise Cancelled

        with self._lock:
            if not self._made or self._made[0] != key:
                self._made = key, pdf_compare.compare(first, second, step).view()
            return self._made[1]


class Compressed:
    """The last compressed PDF is kept, so that looking at its other pages is quick."""

    def __init__(self, temp: Path) -> None:
        self._temp = temp
        self._lock = threading.Lock()
        self._made: tuple[Any, ...] = ()
        self._folder: Path | None = None
        self._file = Path()

    def page(self, file: Path, options: dict[str, Any], index: int) -> dict[str, Any]:
        operation = operations.find("pdf.compress")
        options = operation.clean(options)
        info = detect(file)
        wanted = (file, info.size, file.stat().st_mtime_ns, options)
        with self._lock:
            if wanted != self._made:
                if self._folder:
                    shutil.rmtree(self._folder, ignore_errors=True)
                self._made = ()
                self._folder = self._temp / uuid.uuid4().hex[:12]
                self._folder.mkdir(parents=True)
                self._file = operation.run(info, options, self._folder, operations.Context())
                self._made = wanted
            return {"size": self._file.stat().st_size,
                    "url": pdf_page(self._file, index, pdf.password_of(file))}


def document_facts(file: Path) -> dict[str, Any]:
    info = detect(file)
    return packages.facts(file, info.format)


def ebook_facts(file: Path, temp: Path) -> dict[str, Any]:
    """Metadata, cover, chapters and problems of an ebook."""
    info = detect(file)
    folder = temp / uuid.uuid4().hex[:12]
    folder.mkdir(parents=True)
    try:
        found = ebooks.facts(file, info.format, operations.find("ebook.convert").clean({}), folder)
        cover = found.pop("cover")
        try:
            found["cover"] = picture(cover) if cover else None
        except ProcessingError:  # for example SVG
            found["cover"] = None
        return found
    except Missing:
        return {"missing": True}
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _as_pdf(file: Path, fmt: str, folder: Path, step: Callable[[float], None], password: str = "") -> Path:
    """Any document or ebook as pages to look at."""
    if fmt in ebooks.BOOKS:
        return ebooks.convert(file, fmt, "pdf", operations.find("ebook.convert").clean({}), folder, step)
    return documents.to_pdf(file, fmt, operations.find("document.convert").clean({"password": password}), folder, step)


class Documents:
    """Documents as pages to look at. The last ones are kept, because converting takes a while."""

    _KEPT = 8

    def __init__(self, temp: Path) -> None:
        self._temp = temp
        self._lock = threading.Lock()
        self._made: dict[str, tuple[Path, list[Path], int]] = {}
        self._wanted = ""

    def stop(self) -> None:
        """Nobody looks at the result any more."""
        self._wanted = ""

    def view(self, operation_id: str, file: Path, options: dict[str, Any], side: str, index: int) -> dict[str, Any]:
        """One page of the document or of its converted version: a picture or text."""
        operation = operations.find(operation_id)
        info = detect(file)
        # The original is shown as it is, so only the password matters.
        options = operation.clean(options) if side == "result" else {"password": str(options.get("password") or "")}
        key = repr((operation_id, file, info.size, file.stat().st_mtime_ns, side, options))
        self._wanted = key

        def step(_: float = 0) -> None:
            if self._wanted != key:  # something else was asked for in the meantime
                raise Cancelled

        with self._lock:
            step()
            if key not in self._made:
                folder = self._temp / uuid.uuid4().hex[:12]
                folder.mkdir(parents=True)
                try:
                    files, size = self._make(operation, info, options, side, folder, step)
                except Missing:
                    shutil.rmtree(folder, ignore_errors=True)
                    return {"missing": True}
                except BaseException:
                    shutil.rmtree(folder, ignore_errors=True)
                    raise
                self._made[key] = folder, files, size
                while len(self._made) > self._KEPT:
                    shutil.rmtree(self._made.pop(next(iter(self._made)))[0], ignore_errors=True)
            _, files, size = self._made[key]
            return {"size": size, **self._show(files, index)}

    @staticmethod
    def _make(operation: operations.Operation, info: FileInfo, options: dict[str, Any], side: str, folder: Path,
              step: Callable[[float], None]) -> tuple[list[Path], int]:
        if side != "result":
            if info.kind == IMAGE:
                return [info.path], info.size
            return [_as_pdf(info.path, info.format, folder, step, options["password"])], info.size
        operation.check(info)
        # work() says what is missing, while run() would download it.
        result = getattr(operation, "work", operation.run)(info, options, folder, operations.Context(report=step))
        size = paths.size(result)
        files = sorted(entry for entry in result.iterdir() if entry.is_file()) if result.is_dir() else [result]
        if files[0].suffix[1:] in ("md", "txt", "csv", "pdf", *READABLE):
            return files, size
        shown = folder / "shown"
        shown.mkdir()
        if info.format == "pdf" and options["pdf_mode"] == "layout" and options["format"] in documents.WRITER:
            # LibreOffice takes minutes to draw thousands of text boxes from a Word file.
            return [documents.layout_view(info.path, shown / "view.pdf", step)], size
        return [_as_pdf(files[0], files[0].suffix[1:], shown, step)], size

    @staticmethod
    def _show(files: list[Path], index: int) -> dict[str, Any]:
        if files[0].suffix == ".pdf":
            with pdf.Pages(files[0]) as pages:
                return {"count": len(pages), "url": _data_url(pages.picture(min(index, len(pages) - 1), side=_SIDE))}
        file = files[min(index, len(files) - 1)]
        info = detect(file)
        if info.animated:
            if info.size > _MAX_SHOWN:
                raise ProcessingError("This animation is too large for the preview")
            return {"count": len(files), "url": _encoded(file.read_bytes(), _MIME[info.format])}
        if info.kind == IMAGE:
            return {"count": len(files), "url": picture(file)["url"]}
        text = web.read_text(file)
        return {"count": len(files), "text": text[:_MAX_TEXT] + ("\n…" if len(text) > _MAX_TEXT else "")}


def trial(operation_id: str, file: Path, options: dict[str, Any], temp: Path) -> dict[str, Any]:
    """Run the operation for real in a temporary folder, so size and quality are exact."""
    operation = operations.find(operation_id)
    info = detect(file)
    operation.check(info)
    folder = temp / uuid.uuid4().hex[:12]
    folder.mkdir(parents=True)
    try:
        return picture(operation.run(info, operation.clean(options), folder, operations.Context()))
    finally:
        shutil.rmtree(folder, ignore_errors=True)
