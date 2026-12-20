"""File detection: what a file really is, judged by its content first.

The extension only decides where the content cannot, for example between plain text formats.
"""

from __future__ import annotations

import bz2
import gzip
import lzma
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

IMAGE, VIDEO, AUDIO, PDF = "image", "video", "audio", "pdf"
DOCUMENT, EBOOK, ARCHIVE, UNKNOWN = "document", "ebook", "archive", "unknown"
SUBTITLE, FOLDER = "subtitle", "folder"

# Formats that only compress one file. With a TAR in it they are called TAR.GZ and so on.
SINGLE = ("gz", "bz2", "xz", "zst", "z")
TARS = tuple(f"tar.{name}" for name in SINGLE)

# Different spellings of the same format.
ALIASES = {"jpeg": "jpg", "jpe": "jpg", "jfif": "jpg", "tif": "tiff", "heif": "heic",
           "htm": "html", "markdown": "md", "mpg": "mpeg", "m2ts": "ts", "aif": "aiff",
           "svgz": "svg", "hif": "heic", "oga": "ogg", "azw": "azw3",
           "tsv": "csv", "docm": "docx", "xlsm": "xlsx", "pptm": "pptx", "dot": "doc", "xlt": "xls",
           "pot": "ppt", "pps": "ppt", "text": "txt", "xhtml": "html"}

# RAW photos of cameras
RAW = frozenset(("dng", "cr2", "cr3", "crw", "nef", "nrw", "arw", "sr2", "srf", "orf", "rw2", "raf", "pef", "srw", "erf",
                 "kdc", "dcr", "mrw", "mef", "mos", "iiq", "3fr", "fff", "rwl", "x3f"))
_TEXT = {"txt": DOCUMENT, "md": DOCUMENT, "html": DOCUMENT, "csv": DOCUMENT, "fb2": EBOOK,
         "srt": SUBTITLE, "ass": SUBTITLE, "ssa": SUBTITLE, "vtt": SUBTITLE, "sub": SUBTITLE}

_MAGIC: tuple[tuple[int, bytes, str, str], ...] = (
    (0, b"\x89PNG\r\n\x1a\n", "png", IMAGE),
    (0, b"\xff\xd8\xff", "jpg", IMAGE),
    (0, b"GIF8", "gif", IMAGE),
    (0, b"\xff\x0a", "jxl", IMAGE),
    (0, b"\0\0\0\x0cJXL \r\n\x87\n", "jxl", IMAGE),
    (0, b"II*\x00", "tiff", IMAGE),
    (0, b"MM\x00*", "tiff", IMAGE),
    (0, b"\x00\x00\x01\x00", "ico", IMAGE),
    (0, b"%PDF-", "pdf", PDF),
    (0, b"fLaC", "flac", AUDIO),
    (0, b"FLV\x01", "flv", VIDEO),
    (0, b"\x00\x00\x01\xba", "mpeg", VIDEO),
    (0, b"\x00\x00\x01\xb3", "mpeg", VIDEO),
    (0, b"{\\rtf", "rtf", DOCUMENT),
    (0, b"7z\xbc\xaf\x27\x1c", "7z", ARCHIVE),
    (0, b"Rar!\x1a\x07", "rar", ARCHIVE),
    (0, b"\x1f\x8b", "gz", ARCHIVE),
    (0, b"BZh", "bz2", ARCHIVE),
    (0, b"\xfd7zXZ\x00", "xz", ARCHIVE),
    (0, b"\x28\xb5\x2f\xfd", "zst", ARCHIVE),
    (0, b"\x1f\x9d", "z", ARCHIVE),
    (0, b"MSCF\0\0\0\0", "cab", ARCHIVE),
    (0, b"MSWIM\0\0\0", "wim", ARCHIVE),
    (0, b"\x60\xea", "arj", ARCHIVE),
    (2, b"-lh", "lzh", ARCHIVE),
    (257, b"ustar", "tar", ARCHIVE),
)
_BRANDS = {b"avif": ("avif", IMAGE), b"avis": ("avif", IMAGE), b"heic": ("heic", IMAGE),
           b"heix": ("heic", IMAGE), b"heim": ("heic", IMAGE), b"heis": ("heic", IMAGE), b"hevc": ("heic", IMAGE), b"mif1": ("heic", IMAGE),
           b"msf1": ("heic", IMAGE), b"M4A ": ("m4a", AUDIO), b"M4B ": ("m4a", AUDIO),
           b"M4V ": ("m4v", VIDEO), b"qt  ": ("mov", VIDEO)}


@dataclass(frozen=True)
class FileInfo:
    path: Path
    format: str
    kind: str
    size: int
    animated: bool = False

    @property
    def mislabeled(self) -> bool:
        """The extension names another format than the content."""
        return self.kind == IMAGE and extension(self.path) != self.format


def extension(path: Path) -> str:
    suffix = path.suffix.lower().lstrip(".")
    return ALIASES.get(suffix, suffix)


def _zip_based(path: Path) -> tuple[str, str]:
    try:
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
            mimetype = ""
            if "mimetype" in names and archive.getinfo("mimetype").file_size < 200:
                mimetype = archive.read("mimetype").decode("ascii", "replace").strip()
    except Exception:  # damaged or encrypted: still a ZIP by its signature
        return "zip", ARCHIVE
    if mimetype == "application/epub+zip":
        return "epub", EBOOK
    for marker, fmt in (("opendocument.text", "odt"), ("opendocument.presentation", "odp"),
                        ("opendocument.spreadsheet", "ods")):
        if marker in mimetype:
            return fmt, DOCUMENT
    for marker, fmt in (("word/document.xml", "docx"), ("xl/workbook.xml", "xlsx"),
                        ("ppt/presentation.xml", "pptx")):
        if marker in names:
            return fmt, DOCUMENT
    return "zip", ARCHIVE


def _with_tar(path: Path, fmt: str) -> str:
    """Look whether the compressed file is a TAR."""
    opener = {"gz": gzip.open, "bz2": bz2.open, "xz": lzma.open}.get(fmt)
    if opener:
        try:
            with opener(path, "rb") as file:
                head = file.read(512)
            if head[257:262] == b"ustar":
                return f"tar.{fmt}"
        except (OSError, EOFError, ValueError, lzma.LZMAError, zlib.error):
            pass  # damaged: the name decides
    name = path.name.lower()
    tar = name.endswith((f".tar.{fmt}", f".t{fmt}", {"z": ".taz", "bz2": ".tbz"}.get(fmt, f".t{fmt}")))
    return f"tar.{fmt}" if tar else fmt


def _identify(path: Path) -> tuple[str, str]:
    with path.open("rb") as file:
        head = file.read(4096)
    named = extension(path)

    if head[:4] in (b"PK\x03\x04", b"PK\x05\x06"):
        return _zip_based(path)
    if head[:4] == b"RIFF":
        return {b"WEBP": ("webp", IMAGE), b"WAVE": ("wav", AUDIO),
                b"AVI ": ("avi", VIDEO)}.get(head[8:12], ("riff", UNKNOWN))
    if head[:4] == b"FORM" and head[8:12] in (b"AIFF", b"AIFC"):
        return "aiff", AUDIO
    if head[4:8] == b"ftyp":
        if named == "cr3":
            return named, IMAGE
        if head[8:12] in (b"mif1", b"msf1"):  # says nothing about the compression
            others = head[16:int.from_bytes(head[:4], "big")]
            return ("avif" if b"avif" in others or b"avis" in others else "heic"), IMAGE
        return _BRANDS.get(head[8:12], ("mp4", VIDEO))
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return ("webm" if b"webm" in head[:64] else "mkv"), VIDEO
    if head[:4] == b"OggS":
        if b"OpusHead" in head[:64]:
            return "opus", AUDIO
        return ("ogv", VIDEO) if b"theora" in head[:64] else ("ogg", AUDIO)
    if head[:4] == b"\x30\x26\xb2\x75":
        return ("wma", AUDIO) if named == "wma" else ("wmv", VIDEO)
    if head[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        # New Office files with a password are packed into this old container.
        return (named, DOCUMENT) if named in ("doc", "xls", "ppt", "docx", "xlsx", "pptx") \
            else ("ole", UNKNOWN)
    if head[60:68] == b"BOOKMOBI":
        start = int.from_bytes(head[78:82], "big") + 36
        with path.open("rb") as file:
            file.seek(start)
            return ("azw3" if file.read(4) == b"\0\0\0\x08" else "mobi"), EBOOK
    if named in RAW:
        return named, IMAGE  # most RAW formats look like TIFF from the outside
    if named == "svg" and head[:2] == b"\x1f\x8b":
        return "svg", IMAGE
    if head[:2] == b"BM" and head[6:10] == bytes(4):
        return "bmp", IMAGE
    for offset, magic, fmt, kind in _MAGIC:
        if head[offset:offset + len(magic)] == magic:
            return _with_tar(path, fmt) if fmt in SINGLE else fmt, kind
    if head[:1] == b"\x47" and head[188:189] == b"\x47" and head[376:377] == b"\x47":
        return "ts", VIDEO
    if head[:3] == b"ID3":
        return ("flac" if named == "flac" else "mp3"), AUDIO
    if head[:2] not in (b"\xff\xfe", b"\xfe\xff") and len(head) > 2 \
            and head[0] == 0xFF and head[1] & 0xE0 == 0xE0:
        # Both start with a sync word; layer 00 is reserved in MP3 and used by AAC.
        return ("aac" if head[1] & 0x06 == 0 else "mp3"), AUDIO

    if named in ("iso", "img"):
        with path.open("rb") as file:
            file.seek(32769)
            if file.read(5) in (b"CD001", b"BEA01"):
                return "iso", ARCHIVE
    if b"\x00" not in head or head[:2] in (b"\xff\xfe", b"\xfe\xff"):
        if named == "svg" or (b"<svg" in head.lower() and named not in ("html", "md")):
            return "svg", IMAGE
        if named in _TEXT:
            return named, _TEXT[named]
        if head.lstrip()[:14].lower() == b"<!doctype html":
            return "html", DOCUMENT
    return named or "unknown", UNKNOWN


def _gif_frames(file: BinaryIO) -> bool:
    """Walk over the blocks of a GIF until the second picture."""
    def skip_blocks() -> None:
        while length := file.read(1):
            if length == b"\0":
                return
            file.seek(length[0], 1)

    def skip_palette(flags: int) -> None:
        if flags & 0x80:
            file.seek(3 << ((flags & 7) + 1), 1)

    header = file.read(13)
    skip_palette(header[10])
    pictures = 0
    while marker := file.read(1):
        if marker == b"!":
            file.seek(1, 1)
            skip_blocks()
        elif marker == b",":
            pictures += 1
            if pictures == 2:
                return True
            skip_palette(file.read(9)[8])
            file.seek(1, 1)
            skip_blocks()
        else:
            break
    return False


def _png_frames(file: BinaryIO) -> bool:
    """An animated PNG announces its frames before the picture data."""
    file.seek(8)
    while len(head := file.read(8)) == 8:
        if head[4:] in (b"acTL", b"IDAT"):
            return head[4:] == b"acTL"
        file.seek(int.from_bytes(head[:4], "big") + 4, 1)
    return False


def _jxl_frames(file: BinaryIO) -> bool:
    """Read the first bits of a JPEG XL picture: its size, then what else there is."""
    file.seek(0)
    head = file.read(4096)
    if head[:2] != b"\xff\x0a":  # packed into boxes
        start = 0
        while head[start + 4:start + 8] not in (b"jxlc", b"jxlp"):
            length = int.from_bytes(head[start:start + 4], "big")
            if length < 8 or start + length >= len(head):
                # Metadata can be large and come first.
                file.seek(start + length if length >= 8 else 1 << 62)
                head, start = file.read(4096), 0
                if len(head) < 12 or length < 8:
                    return False
                continue
            start += length
        head = head[start + (12 if head[start + 4:start + 8] == b"jxlp" else 8):]
    bits, place = int.from_bytes(head[2:40], "little"), 0

    def read(count: int) -> int:
        nonlocal place
        value = bits >> place & (1 << count) - 1
        place += count
        return value

    def size() -> None:
        small = read(1)

        def side() -> None:
            read(5 if small else (9, 13, 18, 30)[read(2)])
        side()
        if not read(3):
            side()

    size()
    if read(1) or not read(1):  # everything, or at least these entries, as usual
        return False
    read(3)
    if read(1):
        size()
    return not read(1) and bool(read(1))


def _is_animated(path: Path, fmt: str) -> bool:
    if fmt not in ("gif", "png", "webp", "avif", "jxl"):
        return False
    with path.open("rb") as file:
        try:
            if fmt == "gif":
                return _gif_frames(file)
            if fmt == "jxl":
                return _jxl_frames(file)
            if fmt == "png":
                return _png_frames(file)
            head = file.read(32)
        except IndexError:  # cut off in the middle of a header
            return False
    if fmt == "webp":
        return head[12:16] == b"VP8X" and len(head) > 20 and bool(head[20] & 2)
    return head[8:12] == b"avis"


def detect(path: Path) -> FileInfo:
    if path.is_dir():
        return FileInfo(path, "folder", FOLDER, 0)
    fmt, kind = _identify(path)
    return FileInfo(path, fmt, kind, path.stat().st_size, _is_animated(path, fmt))
