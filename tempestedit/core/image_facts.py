"""What is written in an image file besides the picture, and changes to it that leave the picture untouched."""

from __future__ import annotations

import io
import struct
import zlib
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from lxml import etree
from PIL import Image, ImageCms, TiffImagePlugin

from tempestedit.core.errors import ProcessingError

LOSSLESS = ("jpg", "png", "webp")  # formats whose metadata can be changed without saving the picture again
FIELDS = {"title": 0x010E, "author": 0x013B, "copyright": 0x8298}
_EXIF, _GPS, _ORIENTATION = 0x8769, 0x8825, 0x0112
_DATES = (0x9003, 0x9004)  # in the block for photos, the same as "date taken"
_CHANGED = 0x0132
_WINDOWS = {"title": (0x9C9B, 0x9C9C), "author": (0x9C9D,), "copyright": ()}  # copies Windows writes for itself
_XMP_NAMES = {"title": ("title", "description"), "author": ("creator",), "copyright": ("rights",),
              "date": ("DateTimeOriginal", "DateCreated", "CreateDate")}
_XMP_PLACES = ("Location", "LocationShown", "LocationCreated", "City", "State", "Country", "CountryCode")
_PNG_NAMES = {"title": ("title", "description", "comment"), "author": ("author", "artist"), "copyright": ("copyright",),
              "date": ("creation time",)}
_PNG_TEXTS = (b"tEXt", b"zTXt", b"iTXt")
_XMP_JPEG, _MORE_XMP = b"http://ns.adobe.com/xap/1.0/\0", b"http://ns.adobe.com/xmp/extension/\0"
_RDF = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}"


# Reading --------------------------------------------------------------------


def text(value: Any) -> str:
    """Pillow reads all texts as Latin-1, but most programs write UTF-8."""
    if isinstance(value, bytes):
        value = value.decode("latin-1")
    value = str(value)
    try:
        value = value.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        pass
    return "".join(char if char.isprintable() or char == "\n" else " " for char in value).strip()


def _ratio(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _degrees(value: Any, side: Any) -> float | None:
    try:
        degrees, minutes, seconds = (float(part) for part in value)
        result = degrees + minutes / 60 + seconds / 3600
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    if not 0 <= result <= 180:  # also sorts out "not a number"
        return None
    return round(-result if text(side or "").upper() in ("S", "W") else result, 6)


def _place(exif: Image.Exif) -> list[float] | None:
    block = exif.get_ifd(_GPS)
    north, east = _degrees(block.get(2), block.get(1)), _degrees(block.get(4), block.get(3))
    return [north, east] if north is not None and east is not None else None


def _camera(exif: Image.Exif) -> list[list[str]]:
    block = exif.get_ifd(_EXIF)
    maker, model = text(exif.get(0x010F) or ""), text(exif.get(0x0110) or "")
    if maker and model.lower().startswith(maker.lower().split()[0]):
        maker = ""
    time, aperture, length, small = (_ratio(block.get(tag)) for tag in (0x829A, 0x829D, 0x920A, 0xA405))
    speed = block.get(0x8827)
    speed = speed[0] if isinstance(speed, tuple) and speed else speed
    bias = _ratio(block.get(0x9204))
    exposure = focal = ""
    if time and time > 0:
        exposure = f"1/{round(1 / time)} s" if time < 0.4 else f"{time:g} s"
    if length:
        focal = f"{length:g} mm" + (f" (like {small:g} mm)" if small and small != length else "")
    rows = [("Camera", f"{maker} {model}".strip()), ("Lens", text(block.get(0xA434) or "")), ("Exposure", exposure),
            ("Aperture", f"f/{aperture:g}" if aperture else ""), ("ISO", str(speed or "")), ("Focal length", focal),
            ("Exposure correction", f"{bias:+.1f} EV" if bias else ""), ("Software", text(exif.get(0x0131) or ""))]
    return [[name, value] for name, value in rows if value and value != "----"]


def _profile(data: bytes | None) -> str:
    if not data:
        return "none (sRGB is assumed)"
    try:
        return ImageCms.getProfileDescription(ImageCms.ImageCmsProfile(io.BytesIO(data))).strip() or "unnamed"
    except (ImageCms.PyCMSError, OSError):
        return "damaged"


_MODES = {"1": "black and white", "L": "grey", "LA": "grey with transparency", "P": "palette", "PA": "palette with transparency",
          "RGB": "RGB", "RGBA": "RGB with transparency", "CMYK": "CMYK (print)", "LAB": "Lab"}


def facts(path: Path, kind: str, opened: Image.Image) -> dict[str, Any]:
    """`opened` is the picture as the program uses it. Other details are read from the file."""
    rows = [["Size", f"{opened.width} × {opened.height} pixels"], ["Megapixels", f"{opened.width * opened.height / 1e6:.1f}"]]
    exif, kinds, texts = opened.getexif(), [], []
    try:
        with Image.open(path) as image:
            if kind in (*LOSSLESS, "tiff"):
                exif = image.getexif()
                for block in (_EXIF, _GPS):  # read on demand only, so before the file is closed
                    exif.get_ifd(block)
            rows.append(["Colours", "16 bit grey" if image.mode.startswith(("I", "F")) else _MODES.get(image.mode, image.mode)])
            if (dpi := image.info.get("dpi")) and float(dpi[0]) > 1:
                rows.append(["Resolution", f"{round(float(dpi[0]))} DPI"])
            rows.append(["Colour profile", _profile(image.info.get("icc_profile"))])
            if image.info.get("xmp") or image.info.get("XML:com.adobe.xmp"):
                kinds.append("XMP")
            if image.info.get("photoshop"):
                kinds.append("IPTC/Photoshop")
            if kind == "png":
                image.load()  # texts can come after the picture
                texts = [[str(name), text(value)[:2000]] for name, value in image.text.items() if "xmp" not in str(name).lower()]
            elif image.info.get("comment"):
                texts = [["Comment", text(image.info["comment"])[:2000]]]
    except (OSError, SyntaxError, ValueError):
        pass  # RAW files and drawings
    if len(exif):
        kinds.insert(0, "EXIF")
    date = exif.get_ifd(_EXIF).get(_DATES[0]) or exif.get(_CHANGED) or ""
    return {"rows": rows, "camera": _camera(exif), "place": _place(exif), "kinds": kinds, "texts": texts,
            "fields": {**{name: text(exif.get(tag) or "") for name, tag in FIELDS.items()}, "date": text(date)},
            "editable": kind in LOSSLESS}


def colors(image: Image.Image, count: int = 8) -> list[list[Any]]:
    """The main colours of a picture and how much of it they cover."""
    small = image.convert("RGBA")
    small.thumbnail((200, 200))
    seen = small.getchannel("A").point(lambda value: 255 if value > 127 else 0)
    plain = small.convert("RGB").quantize(count, Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    palette, amounts = plain.getpalette() or [], plain.histogram(seen)[:count]
    whole = sum(amounts) or 1
    found = sorted(((amount, index) for index, amount in enumerate(amounts) if amount), reverse=True)
    return [["#{:02x}{:02x}{:02x}".format(*palette[index * 3:index * 3 + 3]), round(100 * amount / whole)] for amount, index in found]


# EXIF -------------------------------------------------------------------------


def _plain(value: Any) -> Any:
    if not isinstance(value, str) or value.isascii():
        return value
    try:
        return value.encode("latin-1")  # the bytes that were read
    except UnicodeEncodeError:
        return value.encode("utf-8")


def _drop(exif: Image.Exif, tag: int) -> None:
    exif._ifds.pop(tag, None)
    if tag in exif:
        del exif[tag]


def exif_bytes(exif: Image.Exif) -> bytes:
    """Like Exif.tobytes(), which replaces all letters outside of ASCII by question marks."""
    for tag, value in list(exif.items()):
        if isinstance(value, str):
            exif[tag] = _plain(value)
    blocks = [exif.get_ifd(block) for block in (_EXIF, _GPS)]
    for values in blocks:
        for tag, value in list(values.items()):
            values[tag] = _plain(value)
    for block, values in zip((_EXIF, _GPS), blocks):
        if not values:  # an empty block cannot be written
            _drop(exif, block)
    return exif.tobytes() if len(exif) or any(blocks) else b""


def split_blocks(exif: Image.Exif) -> dict[int, Any]:
    """Take out what Pillow cannot write into compressed TIFF files: camera settings, the place, and texts outside of ASCII."""
    blocks: dict[int, Any] = {}
    for tag, value in list(exif.items()):
        if isinstance(_plain(value), bytes) and not _plain(value).isascii() and tag in FIELDS.values():
            blocks[tag] = _plain(value)
            _drop(exif, tag)
    for block in (_EXIF, _GPS):
        values = {tag: _plain(value) for tag, value in exif.get_ifd(block).items() if not isinstance(value, dict)}
        if values:
            blocks[block] = values
        _drop(exif, block)
    return blocks


def add_blocks(file: Path, blocks: dict[int, Any]) -> None:
    """Put them into a finished TIFF file: at its end, with a new list of entries that leads to them."""
    data = bytearray(file.read_bytes())
    if data[:4] != b"II*\0" or not blocks:
        return
    start = struct.unpack("<I", data[4:8])[0]
    count = struct.unpack("<H", data[start:start + 2])[0]
    entries = [bytes(data[start + 2 + 12 * index:start + 14 + 12 * index]) for index in range(count)]
    following = bytes(data[start + 2 + 12 * count:start + 6 + 12 * count])
    for block, values in blocks.items():
        data += b"\0" * (len(data) % 2)
        if isinstance(values, bytes):
            values += b"\0"
            inside = len(values) <= 4  # there is room for these in the entry itself
            entries.append(struct.pack("<HHI", block, 2, len(values)) + (values.ljust(4, b"\0") if inside else struct.pack("<I", len(data))))
            data += b"" if inside else values
            continue
        table = TiffImagePlugin.ImageFileDirectory_v2(b"II*\0\0\0\0\0", group=block)
        for tag, value in values.items():
            table[tag] = value
        entries.append(struct.pack("<HHII", block, 4, 1, len(data)))
        data += table.tobytes(len(data))
    data += b"\0" * (len(data) % 2)
    data[4:8] = struct.pack("<I", len(data))
    entries.sort(key=lambda entry: struct.unpack("<H", entry[:2])[0])
    file.write_bytes(data + struct.pack("<H", len(entries)) + b"".join(entries) + following)


def _changed_exif(exif: Image.Exif, changes: dict[str, str], place: bool) -> bytes:
    for name, tag in FIELDS.items():
        if name not in changes:
            continue
        for old in (tag, *_WINDOWS[name]):
            _drop(exif, old)
        if changes[name]:
            exif[tag] = changes[name].encode("utf-8")
    if "date" in changes:
        block = exif.get_ifd(_EXIF)
        for tag in _DATES:
            block.pop(tag, None)
            if changes["date"]:
                block[tag] = changes["date"]
        if changes["date"]:
            exif[_CHANGED] = changes["date"]
        else:
            _drop(exif, _CHANGED)
    if not place:
        _drop(exif, _GPS)
    return exif_bytes(exif)


def clean_date(value: str) -> str:
    """Dates in the form EXIF wants."""
    value = value.strip().replace("T", " ")
    if not value:
        return ""
    for form in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%Y:%m:%d %H:%M:%S"):
        try:
            return datetime.strptime(value, form).strftime("%Y:%m:%d %H:%M:%S")
        except ValueError:
            continue
    raise ProcessingError("Enter the date like 2026-12-31 18:30")


def _only_direction(exif: Image.Exif) -> bytes:
    """Without this entry many photos would lie on their side."""
    direction = exif.get(_ORIENTATION, 1)
    if direction not in range(2, 9):
        return b""
    result = Image.Exif()
    result[_ORIENTATION] = direction
    return result.tobytes()


# XMP --------------------------------------------------------------------------


def _changed_xmp(data: bytes, changes: dict[str, str], place: bool) -> bytes:
    """Take out what does not fit to the new entries any more. Programs then use the ones in EXIF."""
    names = {name for field in changes for name in _XMP_NAMES[field]}
    try:
        root = etree.fromstring(data.strip(b"\0 \r\n\t"), etree.XMLParser(no_network=True, resolve_entities=False))
    except (etree.XMLSyntaxError, ValueError):
        return b""

    def unwanted(tag: str) -> bool:
        name = etree.QName(tag).localname
        return name in names or (not place and (name.startswith("GPS") or name in _XMP_PLACES))

    for element in list(root.iter(etree.Element)):
        for key in [key for key in element.attrib if unwanted(key)]:
            del element.attrib[key]
        if element.getparent() is not None and not element.tag.startswith(_RDF) and unwanted(element.tag):
            element.getparent().remove(element)
    return (b'<?xpacket begin="\xef\xbb\xbf" id="W5M0MpCehiHzreSzNTczkc9d"?>' + etree.tostring(root, encoding="utf-8")
            + b'<?xpacket end="w"?>')


# Files --------------------------------------------------------------------------


def rewrite(source: Path, kind: str, target: Path, changes: dict[str, str], *, place: bool = True, strip: bool = False) -> None:
    """Copy an image with other metadata. The compressed picture is taken over byte by byte."""
    try:
        with Image.open(source) as image:
            exif, size = image.getexif(), image.size
            alpha = image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info
            new = _only_direction(exif) if strip else _changed_exif(exif, changes, place)
        data = source.read_bytes()
        if kind == "jpg":
            made = _jpeg(data, new, changes, place, strip)
        elif kind == "png":
            made = _png(data, new, changes, place, strip)
        else:
            made = _webp(data, new, changes, place, strip, (*size, alpha))
        with Image.open(io.BytesIO(made)) as check:  # never hand out a file that cannot be opened
            if check.size != size:
                raise ValueError("another size")
            check.load()
    except (FileNotFoundError, PermissionError):
        raise
    except (OSError, SyntaxError, ValueError, TypeError, IndexError, struct.error, zlib.error) as exc:
        raise ProcessingError("The metadata of this file cannot be changed") from exc
    target.write_bytes(made)


def _segments(data: bytes) -> Iterator[tuple[int, int, int]]:
    """Marker, start and end of everything up to the first picture data."""
    at = 2
    while True:
        while data[at] == 0xFF and data[at + 1] == 0xFF:
            at += 1
        marker, length = data[at + 1], struct.unpack(">H", data[at + 2:at + 4])[0]
        if data[at] != 0xFF or length < 2:
            raise ValueError("no marker")
        yield marker, at, at + 2 + length
        if marker == 0xDA:
            return
        at += 2 + length


def _end_of_picture(data: bytes, at: int) -> int:
    """After the first picture. Phones put more pictures and even videos behind it, with their own metadata."""
    while 0 <= (at := data.find(b"\xff", at)) < len(data) - 1:
        marker = data[at + 1]
        if marker == 0xD9:
            return at + 2
        if marker == 0 or 0xD0 <= marker <= 0xD7:
            at += 2
        elif marker == 0xFF:
            at += 1
        else:
            at += 2 + struct.unpack(">H", data[at + 2:at + 4])[0]
    return len(data)


def _jpeg(data: bytes, exif: bytes, changes: dict[str, str], place: bool, strip: bool) -> bytes:
    if data[:2] != b"\xff\xd8":
        raise ValueError("no JPEG")
    first, rest, end = b"", [], 0
    for marker, start, end in _segments(data):
        part, body = data[start:end], data[start + 4:end]
        if marker == 0xE0 and not first and not rest:
            first = part
            continue
        if marker == 0xE1 and body.startswith(b"Exif\0"):
            continue
        if marker == 0xE1 and body.startswith(_XMP_JPEG):
            xmp = b"" if strip else _changed_xmp(body[len(_XMP_JPEG):], changes, place)
            if not xmp or len(xmp) > 65_000:
                continue
            part = b"\xff\xe1" + struct.pack(">H", 2 + len(_XMP_JPEG) + len(xmp)) + _XMP_JPEG + xmp
        elif strip and (marker in (0xE1, 0xED, 0xFE) or (marker == 0xE2 and body.startswith(b"MPF\0"))):
            continue
        elif not place and (marker == 0xED or (marker == 0xE1 and body.startswith(_MORE_XMP))
                            or (marker == 0xE2 and body.startswith(b"MPF\0"))):
            continue  # can name the place, too, or lead to pictures that do
        rest.append(part)
    if len(exif) > 65_533:
        raise ProcessingError("These metadata are too large for a JPG file")
    block = b"\xff\xe1" + struct.pack(">H", 2 + len(exif)) + exif if exif else b""
    stop = _end_of_picture(data, end) if strip or not place else len(data)
    return b"\xff\xd8" + first + block + b"".join(rest) + data[end:stop]


def _chunk(name: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + name + body + struct.pack(">I", zlib.crc32(name + body))


def _png(data: bytes, exif: bytes, changes: dict[str, str], place: bool, strip: bool) -> bytes:
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("no PNG")
    old = {name for field in changes for name in _PNG_NAMES[field]}
    result, at, waiting = [data[:8]], 8, bool(exif)
    while at < len(data):
        length, name = struct.unpack(">I4s", data[at:at + 8])
        part, body = data[at:at + length + 12], data[at + 8:at + 8 + length]
        at += length + 12
        if name == b"IDAT" and waiting:
            result.append(_chunk(b"eXIf", exif.removeprefix(b"Exif\0\0")))
            waiting = False
        if name == b"eXIf" or (strip and name in (*_PNG_TEXTS, b"tIME")):
            continue
        if name in _PNG_TEXTS:
            word, value = body.split(b"\0", 1)
            word = word.decode("latin-1").lower()
            if word in old or word.startswith("raw profile type"):
                continue
            if word == "xml:com.adobe.xmp" and name == b"iTXt":
                xmp = value[2:].split(b"\0", 2)[2]
                xmp = _changed_xmp(zlib.decompress(xmp) if value[0] else xmp, changes, place)
                if xmp:
                    result.append(_chunk(b"iTXt", b"XML:com.adobe.xmp\0\0\0\0\0" + xmp))
                continue
        result.append(part)
        if name == b"IEND":
            break
    return b"".join(result)


def _webp(data: bytes, exif: bytes, changes: dict[str, str], place: bool, strip: bool, shape: tuple[int, int, bool]) -> bytes:
    if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        raise ValueError("no WebP")
    parts: list[tuple[bytes, bytes]] = []
    at = 12
    while at + 8 <= len(data):
        name, length = data[at:at + 4], struct.unpack("<I", data[at + 4:at + 8])[0]
        parts.append((name, data[at + 8:at + 8 + length]))
        at += 8 + length + length % 2
    known = dict(parts)
    xmp = b"" if strip or not known.get(b"XMP ") else _changed_xmp(known[b"XMP "], changes, place)
    head = known.get(b"VP8X")
    parts = [(name, body) for name, body in parts if name not in (b"EXIF", b"XMP ", b"VP8X")]
    if head is None and (exif or xmp):
        width, height, alpha = shape
        head = bytes((0x10 if alpha else 0, 0, 0, 0)) + (width - 1).to_bytes(3, "little") + (height - 1).to_bytes(3, "little")
    if head is not None:
        flags = head[0] & ~0x0C | (0x08 if exif else 0) | (0x04 if xmp else 0)
        parts.insert(0, (b"VP8X", bytes((flags,)) + head[1:]))
    if exif:
        parts.append((b"EXIF", exif.removeprefix(b"Exif\0\0")))
    if xmp:
        parts.append((b"XMP ", xmp))
    body = b"WEBP" + b"".join(name + struct.pack("<I", len(part)) + part + b"\0" * (len(part) % 2) for name, part in parts)
    return b"RIFF" + struct.pack("<I", len(body)) + body
