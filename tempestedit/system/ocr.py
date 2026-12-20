"""Text recognition with the engine that is part of Windows. It works without the internet.

Windows only knows the languages that are set up on the computer.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from typing import Any

from PIL import Image

from tempestedit.core.errors import ProcessingError

NO_LANGUAGE = ("Windows has no language for text recognition yet. Add one in the Windows settings under "
               "Time & Language, Language & Region")


@dataclass
class Word:
    text: str
    left: float
    top: float
    right: float
    bottom: float


@dataclass
class Found:
    """Lines of words in pixels. `angle` is how far the writing is turned clockwise around the middle of the picture."""

    lines: list[list[Word]]
    angle: float = 0.0

    @property
    def weight(self) -> int:
        """Letters that are in something that looks like a word. Wrongly turned pages give crumbs like "supeuouofi uot1AN"."""
        texts = [word.text.strip(".,;:!?()\"'") for line in self.lines for word in line]
        return sum(len(text) for text in texts if len(text) > 2 and text.isalpha()
                   and text in (text.lower(), text.upper(), text[0] + text[1:].lower()))

    @property
    def doubtful(self) -> bool:
        """Of pages that are the right way up about 80 % is in words, of upside down ones less than half."""
        return self.weight < 0.6 * sum(len(word.text) for line in self.lines for word in line) or self.weight < 60


@cache
def _windows() -> Any:
    try:
        from winrt.windows.globalization import Language
        from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.media.ocr import OcrEngine
        from winrt.windows.storage.streams import DataWriter
    except (ImportError, OSError) as exc:
        raise ProcessingError("This version of Windows has no text recognition") from exc
    return Language, BitmapPixelFormat, SoftwareBitmap, OcrEngine, DataWriter


def languages() -> list[tuple[str, str]]:
    """Tag and name of all languages that can be read."""
    *_, engine, _ = _windows()
    return [(entry.language_tag, entry.display_name) for entry in engine.available_recognizer_languages]


def standard() -> str:
    """The language that fits the user best."""
    *_, engine, _ = _windows()
    found = engine.try_create_from_user_profile_languages()
    if found:
        return found.recognizer_language.language_tag
    return next((tag for tag, _ in languages()), "")


def largest() -> int:
    return _windows()[3].max_image_dimension


def read(image: Image.Image, language: str = "") -> Found:
    language_type, formats, bitmap, engine, writer_type = _windows()
    tag = language or standard()
    reader = engine.try_create_from_language(language_type(tag)) if tag else None
    if not reader:
        raise ProcessingError(f"Windows cannot read the language {language} on this computer" if language else NO_LANGUAGE)
    gray = image.convert("L")
    if min(gray.size) < 40:  # Windows refuses tiny pictures
        larger = Image.new("L", (max(40, gray.width), max(40, gray.height)), 255)
        larger.paste(gray)
        gray = larger
    writer = writer_type()
    writer.write_bytes(gray.tobytes())
    picture = bitmap.create_copy_from_buffer(writer.detach_buffer(), formats.GRAY8, gray.width, gray.height)
    try:
        found = reader.recognize_async(picture).get()
    except OSError as exc:
        raise ProcessingError("Windows could not read this page") from exc
    finally:
        picture.close()
    lines = []
    for line in found.lines:
        words = []
        for word in line.words:
            box = word.bounding_rect
            words.append(Word(word.text, box.x, box.y, box.x + box.width, box.y + box.height))
        if words:
            lines.append(words)
    return Found(lines, float(found.text_angle or 0))
