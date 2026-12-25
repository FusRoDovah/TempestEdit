"""Pictures Pillow cannot open itself: photos from phones (HEIC), JPEG XL, RAW files of cameras, and drawings (SVG)."""

from __future__ import annotations

import gzip
import io
import re
import threading
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import pillow_heif
from lxml import etree
from PIL import Image, TiffImagePlugin

from tempestedit.core.detect import RAW
from tempestedit.core.errors import ProcessingError
from tempestedit.core.image_facts import exif_bytes
from tempestedit.system import phone

if not phone.ACTIVE:  # there is none for phones
    import pillow_jxl  # noqa: F401  (adds JPEG XL to Pillow)

pillow_heif.register_heif_opener()

_MAX_SVG = 50_000_000  # bytes
_MAX_SIDE = 12_000  # pixels of a drawing
_UNITS = {"": 1.0, "px": 1.0, "pt": 96 / 72, "pc": 16.0, "in": 96.0, "cm": 96 / 2.54, "mm": 96 / 25.4, "q": 96 / 101.6, "em": 12.0, "ex": 6.0}
_HREF = "{http://www.w3.org/1999/xlink}href"

# What is worth keeping from a RAW file. The rest describes how its own data is stored.
_EXIF, _GPS = 0x8769, 0x8825
_PLAIN_TAGS = (0x010E, 0x010F, 0x0110, 0x0131, 0x0132, 0x013B, 0x8298)
_NOT_IN_EXIF = (0x927C, 0x9286, 0xA002, 0xA003, 0xA005, 0xA001)  # maker's data, comment, size, links, colour space

_lock = threading.Lock()
_last: tuple[Any, Image.Image] | None = None  # reading a RAW file takes long, and previews need the same one again


def raw(path: Path) -> Image.Image:
    """Develop a RAW photo with the white balance of the camera, upright and in sRGB."""
    global _last
    state = path.stat()
    key = path, state.st_mtime_ns, state.st_size
    with _lock:
        if not _last or _last[0] != key:
            _last = None
            _last = key, _develop(path)
        return _last[1].copy()


def _develop(path: Path) -> Image.Image:
    if phone.ACTIVE:
        raise ProcessingError("RAW photos can only be opened by TempestEdit on the PC")
    import rawpy  # takes a moment, so only when it is needed
    try:
        # Always by path: rawpy crashes the whole program when it reads from an open file.
        with rawpy.imread(str(path)) as photo:
            image = Image.fromarray(photo.postprocess(use_camera_wb=True))
            try:
                small = photo.extract_thumb()
                small = small.data if small.format == rawpy.ThumbFormat.JPEG else b""
            except rawpy.LibRawError:
                small = b""
    except (rawpy.LibRawFileUnsupportedError, rawpy.NotSupportedError):
        raise ProcessingError("The RAW format of this camera is not supported") from None
    except (rawpy.LibRawError, ValueError) as exc:
        raise ProcessingError("This file is damaged or incomplete") from exc
    if known := facts(path, small):
        image.info["exif"] = known
    return image


def facts(path: Path, small: bytes = b"") -> bytes:
    """Camera, date and settings, from the file itself and the preview picture in it."""
    found = []
    with path.open("rb") as file:
        if file.read(4) in (b"II*\0", b"MM\0*"):
            file.seek(0)
            exif = Image.Exif()
            try:
                exif.load_from_fp(file)
                for block in (_EXIF, _GPS):  # these are only read on demand, so before the file is closed
                    exif.get_ifd(block)
                found.append(exif)
            except (OSError, SyntaxError, ValueError, KeyError):
                pass
    if small:
        try:
            with Image.open(io.BytesIO(small)) as image:
                found.append(image.getexif())
        except (OSError, SyntaxError, ValueError):
            pass
    result = Image.Exif()
    blocks: dict[int, dict[int, Any]] = {_EXIF: {}, _GPS: {}}
    for exif in found:
        try:
            for tag in _PLAIN_TAGS:
                value = exif.get(tag)
                if isinstance(value, str) and value.isprintable() and value.strip() and tag not in result:
                    result[tag] = value.strip()
            for block, unwanted in ((_EXIF, _NOT_IN_EXIF), (_GPS, ())):
                known = blocks[block]
                known.update({tag: value for tag, value in exif.get_ifd(block).items()
                              if tag not in known and tag not in unwanted and _storable(block, tag, value)})
        except (OSError, SyntaxError, ValueError, TypeError, KeyError):
            continue
    for block, values in blocks.items():
        if values:  # an empty block cannot be written
            result.get_ifd(block).update(values)
    try:
        return exif_bytes(result)
    except Exception:  # unusual values: the photo matters more than its metadata
        return b""


def _storable(block: int, tag: int, value: Any) -> bool:
    test = TiffImagePlugin.ImageFileDirectory_v2(group=block)
    try:
        test[tag] = value
        test.tobytes()
    except Exception:  # anything the writer does not like is left out
        return False
    return True


def svg(path: Path, side: int = 0) -> Image.Image:
    """Draw an SVG file in its own size, or larger so that the longer side has at least `side` pixels."""
    import resvg_py
    try:
        with path.open("rb") as file:
            data = file.read(_MAX_SVG + 1)
        if data[:2] == b"\x1f\x8b":
            with gzip.open(io.BytesIO(data)) as packed:
                data = packed.read(_MAX_SVG + 1)
        if len(data) > _MAX_SVG:
            raise ProcessingError("This SVG file is too large")
        root = etree.fromstring(data, etree.XMLParser(no_network=True, remove_comments=True, recover=False))
    except (etree.XMLSyntaxError, EOFError, gzip.BadGzipFile) as exc:
        raise ProcessingError("This file is damaged or incomplete") from exc
    texts = _clean(root, path.parent)
    size = _size(root)
    own = max(size) if size else 512.0
    wanted = min(_MAX_SIDE, max(own, side))
    along = "height" if size and size[1] > size[0] else "width"
    try:
        drawn = resvg_py.svg_to_bytes(svg_string=etree.tostring(root, encoding="unicode"), dpi=96, skip_system_fonts=not texts,
                                      resources_dir=str(path.parent), **{along: max(1, round(wanted))})
    except ValueError as exc:
        raise ProcessingError("This SVG file cannot be drawn") from exc
    image = Image.open(io.BytesIO(drawn))
    image.load()
    if image.mode == "RGBA" and image.getextrema()[3][0] == 255:
        image = image.convert("RGB")
    image.info = {"dpi": (96 * wanted / own,) * 2}
    return image


def _clean(root: Any, folder: Path) -> bool:
    """Take out links to anything that is not next to the file. Tells whether there is text to draw."""
    texts = False
    for element in root.iter(etree.Element):
        texts |= etree.QName(element).localname in ("text", "foreignObject")
        for name in ("href", _HREF):
            target = (element.get(name) or "").strip()
            if not target or target.startswith("#") or re.match(r"data:", target, re.IGNORECASE):
                continue
            target = unquote(target)
            if _beside(target, folder):
                element.set(name, target)
            else:
                del element.attrib[name]
    return texts


def _beside(target: str, folder: Path) -> bool:
    """A picture in the folder of the drawing or below. Other paths could reach private files or computers in the network."""
    if re.search(r"[:\\\0]|^/|(^|/)\.\.(/|$)", target):
        return False
    try:
        return (folder / target).resolve().is_relative_to(folder.resolve())
    except OSError:
        return False


def _size(root: Any) -> tuple[float, float] | None:
    """Width and height in pixels."""
    sides = []
    for name in ("width", "height"):
        found = re.fullmatch(r"\s*([\d.]+(?:e[+-]?\d+)?)\s*([a-z]*)\s*", root.get(name) or "", re.IGNORECASE)
        try:
            sides.append(float(found[1]) * _UNITS[found[2].lower()] if found else 0.0)
        except (KeyError, ValueError):
            sides.append(0.0)
    try:
        box = [float(part) for part in re.split(r"[\s,]+", (root.get("viewBox") or "").strip())]
    except ValueError:
        box = []
    if len(box) == 4 and box[2] > 0 and box[3] > 0:
        if not any(sides):
            sides = box[2:]
        sides = [sides[0] or sides[1] * box[2] / box[3], sides[1] or sides[0] * box[3] / box[2]]
    return (sides[0], sides[1]) if all(sides) else None


def read(path: Path, kind: str, side: int = 0) -> Image.Image:
    return raw(path) if kind in RAW else svg(path, side)
