"""Which file can become what, over all operations. The base of the page "File Conversion"."""

from __future__ import annotations

from pathlib import Path
from typing import Any, NamedTuple

from tempestedit import operations
from tempestedit.core import archives, documents, ebooks, media
from tempestedit.core.detect import ARCHIVE, AUDIO, DOCUMENT, EBOOK, IMAGE, PDF, SINGLE, SUBTITLE, VIDEO, FileInfo, detect
from tempestedit.core.errors import ProcessingError
from tempestedit.system import phone

QUALITIES = ("small", "normal", "best")


class Target(NamedTuple):
    group: str
    label: str
    quality: str = ""  # what the choice of quality is about; empty if there is none
    hint: str = ""


_PICTURE, _MOVING, _VIDEO, _AUDIO = "Image", "Animation", "Video", "Audio"
_DOCUMENT, _BOOK, _SUBTITLES, _ARCHIVE = "Document", "Ebook", "Subtitles", "Archive"
CATALOG = {
    "png": Target(_PICTURE, "PNG"), "jpg": Target(_PICTURE, "JPG", "picture"), "webp": Target(_PICTURE, "WebP", "picture"),
    "avif": Target(_PICTURE, "AVIF", "picture"), "tiff": Target(_PICTURE, "TIFF"), "bmp": Target(_PICTURE, "BMP"),
    "heic": Target(_PICTURE, "HEIC", "picture", "The format of iPhone photos. Small, but many programs cannot open it."),
    "jxl": Target(_PICTURE, "JPEG XL", "picture", "Small and good, but only few programs can open it so far."),
    "ico": Target(_PICTURE, "ICO", "", "An icon for Windows with all usual sizes up to 256 pixels."),
    "gif": Target(_MOVING, "GIF", "animation"), "webp-moving": Target(_MOVING, "WebP", "animation"),
    "apng": Target(_MOVING, "APNG", "animation"), "avif-moving": Target(_MOVING, "AVIF", "animation"),
    "frames": Target(_MOVING, "Frames (PNG)", "", "Every frame becomes a picture. They are packed into a ZIP file."),
    **{name: Target(_VIDEO, name.upper().replace("WEBM", "WebM"), "video") for name in
       ("mp4", "mkv", "webm", "mov", "m4v", "avi", "wmv", "ts", "flv", "mpeg")},
    **{name: Target(_AUDIO, {"opus": "Opus"}.get(name, name.upper()), "sound") for name in ("mp3", "m4a", "ogg", "opus", "aac", "wma")},
    "flac": Target(_AUDIO, "FLAC", "", "Without loss."), "alac": Target(_AUDIO, "M4A (ALAC)", "", "Without loss, for Apple devices."),
    "wav": Target(_AUDIO, "WAV", "", "Without compression, so the files are large."),
    "aiff": Target(_AUDIO, "AIFF", "", "Without compression, so the files are large."),
    "sound": Target(_AUDIO, "Original Sound", "", "The sound is taken out as it is, without any loss."),
    "pdf": Target(_DOCUMENT, "PDF"), "docx": Target(_DOCUMENT, "Word (DOCX)"), "odt": Target(_DOCUMENT, "ODT"),
    "doc": Target(_DOCUMENT, "Word 97–2003 (DOC)"), "rtf": Target(_DOCUMENT, "RTF"), "html": Target(_DOCUMENT, "HTML"),
    "md": Target(_DOCUMENT, "Markdown"), "txt": Target(_DOCUMENT, "Text"), "xlsx": Target(_DOCUMENT, "Excel (XLSX)"),
    "ods": Target(_DOCUMENT, "ODS"), "xls": Target(_DOCUMENT, "Excel 97–2003 (XLS)"), "csv": Target(_DOCUMENT, "CSV"),
    "pptx": Target(_DOCUMENT, "PowerPoint (PPTX)"), "odp": Target(_DOCUMENT, "ODP"),
    "ppt": Target(_DOCUMENT, "PowerPoint 97–2003 (PPT)"),
    "epub": Target(_BOOK, "EPUB"), "azw3": Target(_BOOK, "Kindle (AZW3)"), "mobi": Target(_BOOK, "Old Kindle (MOBI)"),
    "fb2": Target(_BOOK, "FB2"),
    "srt": Target(_SUBTITLES, "SRT"), "vtt": Target(_SUBTITLES, "VTT"), "ass": Target(_SUBTITLES, "ASS"),
    "folder": Target(_ARCHIVE, "Folder", "", "The archive is unpacked."),
    **{name: Target(_ARCHIVE, name.upper(), "" if name == "tar" else "archive") for name in archives.TARGETS},
}
_MOVING_FORMATS = {"gif": "gif", "webp-moving": "webp", "apng": "apng", "avif-moving": "avif", "frames": "png-zip"}
_PICTURE_FORMATS = ("png", "jpg", "webp", "avif", "tiff", "bmp", "heic", "jxl", "ico")
_VIDEOS = tuple(name for name, target in CATALOG.items() if target.group == _VIDEO)
_SOUNDS = tuple(name for name, target in CATALOG.items() if target.group == _AUDIO and name != "sound")
_PAGES = ("png", "jpg", "tiff")
# quality -> what it means for the operations
_PICTURE_QUALITY = {"small": 60, "normal": 85, "best": 95}
_VIDEO_QUALITY = {"small": 55, "normal": 75, "best": 90}
_BITRATE = {"small": 128, "normal": 192, "best": 320}
_DPI = {"small": 72, "normal": 150, "best": 300}
_LEVEL = {"small": "best", "normal": "normal", "best": "fast"}
_WIDTH = {"small": 320, "normal": 480, "best": 800}  # of animations from videos


def targets(info: FileInfo) -> list[str]:
    """Everything this kind of file can become, in the order of the catalogue."""
    own = {info.format}
    if info.kind == IMAGE and operations.find("animation").accepts(info):
        if info.animated:
            found = {*_MOVING_FORMATS, "mp4", "webm", "mov"}
            own = {{"webp": "webp-moving", "avif": "avif-moving", "png": "apng"}.get(info.format, info.format)}
        else:
            found = {*_PICTURE_FORMATS, "gif", "pdf", "txt"}
    elif info.kind == VIDEO:
        found = {*_VIDEOS, *_SOUNDS, "sound", "gif", "webp-moving", "apng", "avif-moving", "srt", "vtt", "ass"}
    elif info.kind == AUDIO:
        found = {*_SOUNDS}
    elif info.kind == PDF:
        found = {*documents.targets("pdf"), *ebooks.targets("pdf"), *_PAGES}
    elif info.kind == DOCUMENT:
        found = {*documents.targets(info.format), *ebooks.targets(info.format)}
    elif info.kind == EBOOK:
        found = {*ebooks.targets(info.format)}
    elif info.kind == SUBTITLE:
        found = {"srt", "vtt", "ass"}
    elif info.kind == ARCHIVE and archives.usable(info):
        found = {"folder", *(name for name in archives.TARGETS if info.format in SINGLE or name not in archives.ONE_FILE)}
    else:
        return []
    if phone.ACTIVE:  # without the programs for documents, books and archives, and without text recognition
        found &= {*_PAGES} if info.kind == PDF else set() if info.kind in (DOCUMENT, EBOOK, ARCHIVE) else CATALOG.keys() - {*phone.NO_PICTURES}
        if info.kind == IMAGE:
            found.discard("txt")
    return [name for name in CATALOG if name in found - own]


def possible(file: Path) -> list[str]:
    """Like targets(), but also looks into videos: not all of them have sound or subtitles."""
    info = detect(file)
    found = targets(info)
    if info.kind not in (VIDEO, AUDIO):
        return found
    facts = media.inspect(file)
    missing = {group for group, there in ((_VIDEO, facts.video), (_MOVING, facts.video), (_AUDIO, facts.audio),
                                          (_SUBTITLES, any(track.text for track in facts.subtitles))) if not there}
    return [name for name in found if CATALOG[name].group not in missing]


def resolve(info: FileInfo, target: str, quality: str = "normal") -> tuple[str, dict[str, Any]]:
    """The operation and its options that turn this file into `target`."""
    if target not in targets(info):
        raise ProcessingError(f"{info.format.upper()} files cannot become {CATALOG[target].label if target in CATALOG else target}")
    if quality not in (*QUALITIES, "copy"):
        raise ProcessingError(f"Unknown quality: {quality}")
    level = quality if quality in QUALITIES else "normal"
    if target in _MOVING_FORMATS or info.animated:
        options: dict[str, Any] = {"format": _MOVING_FORMATS.get(target, target), "quality": _PICTURE_QUALITY[level]}
        if target == "gif":
            options.update(colors={"small": 64, "normal": 255, "best": 255}[level], lossy=30 if level == "small" else 0)
        if info.kind == VIDEO:
            if media.probe(info.path).width > _WIDTH[level]:
                options.update(resize="fit", width=_WIDTH[level])
            options["clips"] = [{"fps": {"small": 8, "normal": 12, "best": 20}[level]}]
        return "animation", options
    if info.kind == IMAGE:
        if target == "pdf":
            return "pdf.build", {"image_page": "image"}
        if target == "txt":
            return "pdf.ocr", {"format": "txt"}
        return "image.convert", {"format": target, "quality": _PICTURE_QUALITY[level]}
    if target in _VIDEOS:
        return "video.convert", {"format": target, "quality": _VIDEO_QUALITY[level], "codec": "copy" if quality == "copy" else ""}
    if target in (*_SOUNDS, "sound"):
        return "audio.convert", {"format": "copy" if target == "sound" else target, "bitrate": _BITRATE[level]}
    if info.kind in (VIDEO, SUBTITLE):
        return "subtitles.convert", {"format": target}
    if info.kind == ARCHIVE:
        return ("archive.extract", {}) if target == "folder" else ("archive.convert", {"format": target, "level": _LEVEL[level]})
    if info.kind == PDF and target in _PAGES:
        return "pdf.export", {"format": target, "dpi": _DPI[level], "quality": _PICTURE_QUALITY[level]}
    if info.kind == EBOOK or target in ebooks.BOOKS:
        return "ebook.convert", {"format": target}
    return "document.convert", {"format": target, **({"dpi": _DPI[level]} if target in documents.PICTURES else {})}


def program(info: FileInfo, target: str) -> str:
    """The helper program that is needed for this: office, calibre or nothing."""
    operation = resolve(info, target)[0] if info.kind in (PDF, DOCUMENT, EBOOK) else ""
    if operation == "ebook.convert":
        if target in ebooks.KINDLE or info.format in (*ebooks.KINDLE, "docx", "odt"):
            return "calibre"
        return "office" if target in ("docx", "odt") else ""
    if operation != "document.convert":
        return ""
    simple = {"pdf": ("html", "md", "txt"), "csv": ("xlsx", "pdf", "html", "md", "txt"), "xlsx": ("csv", "md", "txt")}
    if info.format in documents.PLAIN:
        return "" if target in (*documents.PLAIN, *documents.PICTURES, "pdf") else "office"
    return "" if target in simple.get(info.format, ()) else "office"
