"""Changes to a picture that still images and animation frames have in common.

The order is fixed: crop, turn, flip, resize, colours, text. The crop box is given in parts of the
picture (0 to 1), so one setting fits files of different sizes.
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from tempestedit.core.errors import ProcessingError

RESIZE = ("none", "percent", "fit", "exact")
FILTERS = ("none", "grayscale", "sepia", "invert")
TEXT_PLACES = ("top", "middle", "bottom")
MAX_PIXELS = 250_000_000
FULL = [0.0, 0.0, 1.0, 1.0]
_COLORS = ("brightness", "contrast", "saturation")


def number(options: dict[str, Any], key: str, low: int, high: int, default: int | None) -> int | None:
    value = options.get(key)
    if value in (None, ""):
        return default
    try:
        result = int(value)
    except (TypeError, ValueError):
        raise ProcessingError(f"{key.capitalize()} must be a whole number") from None
    if not low <= result <= high:
        raise ProcessingError(f"{key.capitalize()} must be between {low} and {high}")
    return result


def choice(options: dict[str, Any], key: str, allowed: Any, default: Any) -> Any:
    value = options.get(key, default)
    if value not in allowed:
        raise ProcessingError(f"Unknown value for {key}: {value}")
    return value


def color(options: dict[str, Any], key: str, default: str) -> str:
    value = str(options.get(key) or default)
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        raise ProcessingError(f"The {key} must be a colour like #ffffff")
    return value


def clean(options: dict[str, Any]) -> dict[str, Any]:
    resize = choice(options, "resize", RESIZE, "none")
    sized = resize in ("fit", "exact")
    width = number(options, "width", 1, 65_500, None) if sized else None
    height = number(options, "height", 1, 65_500, None) if sized else None
    if resize == "fit" and not (width or height):
        raise ProcessingError("Enter a width or a height")
    if resize == "exact" and not (width and height):
        raise ProcessingError("Enter a width and a height")
    try:
        left, top, right, bottom = (min(1.0, max(0.0, float(v))) for v in options.get("crop") or FULL)
    except (TypeError, ValueError):
        raise ProcessingError("The crop area is not valid") from None
    if right <= left or bottom <= top:
        raise ProcessingError("The crop area is empty")
    return {
        "crop": [left, top, right, bottom],
        "rotate": choice(options, "rotate", (0, 90, 180, 270), 0),
        "flip_h": bool(options.get("flip_h")),
        "flip_v": bool(options.get("flip_v")),
        "resize": resize,
        "width": width,
        "height": height,
        "percent": number(options, "percent", 1, 1000, 100) if resize == "percent" else 100,
        **{key: number(options, key, 0, 300, 100) for key in _COLORS},
        "filter": choice(options, "filter", FILTERS, "none"),
        "blur": number(options, "blur", 0, 100, 0),
        "sharpen": number(options, "sharpen", 0, 100, 0),
        "text": str(options.get("text") or "")[:500],
        "text_place": choice(options, "text_place", TEXT_PLACES, "bottom"),
        "text_size": number(options, "text_size", 1, 50, 10),
        "text_color": color(options, "text_color", "#ffffff"),
    }


def summary(options: dict[str, Any]) -> list[str]:
    parts = []
    if options["crop"] != FULL:
        parts.append("cropped")
    if options["rotate"]:
        parts.append(f"turned {options['rotate']}°")
    if options["flip_h"] or options["flip_v"]:
        parts.append("flipped")
    if options["resize"] == "percent":
        parts.append(f"size {options['percent']}%")
    elif options["resize"] != "none":
        sides = " × ".join(str(options[side] or "auto") for side in ("width", "height"))
        parts.append(("fit " if options["resize"] == "fit" else "") + sides)
    if changes_look(options):
        parts.append("colours changed")
    if options["text"]:
        parts.append("with text")
    return parts


def changes_look(options: dict[str, Any]) -> bool:
    return (any(options[key] != 100 for key in _COLORS) or options["filter"] != "none"
            or options["blur"] > 0 or options["sharpen"] > 0)


def needs_color(options: dict[str, Any]) -> bool:
    """Whether the changes need a picture in RGB instead of its own colour mode."""
    return changes_look(options) or bool(options["text"])


def turn(image: Image.Image, options: dict[str, Any]) -> Image.Image:
    """Crop, rotate and flip. Works without loss in every colour mode."""
    if options["crop"] != FULL:
        left, top, right, bottom = options["crop"]
        x, y = min(image.width - 1, round(left * image.width)), \
            min(image.height - 1, round(top * image.height))
        image = image.crop((x, y, max(x + 1, round(right * image.width)),
                            max(y + 1, round(bottom * image.height))))
    if options["rotate"]:  # clockwise for the user, Pillow counts the other way
        image = image.transpose({90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180,
                                 270: Image.Transpose.ROTATE_90}[options["rotate"]])
    if options["flip_h"]:
        image = image.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if options["flip_v"]:
        image = image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    return image


def target_size(size: tuple[int, int], options: dict[str, Any]) -> tuple[int, int]:
    """The size after resizing a picture that is turned already."""
    width, height = size
    mode = options["resize"]
    if mode == "percent":
        factor = options["percent"] / 100
    elif mode == "fit":
        factor = min((options["width"] or 10**9) / width, (options["height"] or 10**9) / height)
    elif mode == "exact":
        return options["width"], options["height"]
    else:
        return size
    result = max(1, round(width * factor)), max(1, round(height * factor))
    if result[0] * result[1] > MAX_PIXELS:
        raise ProcessingError(f"{result[0]} × {result[1]} pixels is too large")
    return result


def look(image: Image.Image, options: dict[str, Any]) -> Image.Image:
    """Colours, filters and text on an RGB or RGBA picture. Transparency is left alone."""
    if changes_look(options):
        alpha = image.getchannel("A") if image.mode == "RGBA" else None
        image = image.convert("RGB")
        for key, tool in zip(_COLORS, (ImageEnhance.Brightness, ImageEnhance.Contrast,
                                       ImageEnhance.Color)):
            if options[key] != 100:
                image = tool(image).enhance(options[key] / 100)
        if options["filter"] == "grayscale":
            image = ImageOps.grayscale(image).convert("RGB")
        elif options["filter"] == "sepia":
            image = ImageOps.colorize(ImageOps.grayscale(image), "#1a0f00", "#fff0d2", mid="#a67c4d")
        elif options["filter"] == "invert":
            image = ImageOps.invert(image)
        if options["blur"]:  # relative to the picture, so a small preview looks the same
            image = image.filter(ImageFilter.GaussianBlur(
                options["blur"] / 100 * max(image.size) / 40))
        if options["sharpen"]:
            image = image.filter(ImageFilter.UnsharpMask(2, options["sharpen"] * 3, 2))
        if alpha:
            image.putalpha(alpha)
    if options["text"]:
        image = _write(image, options)
    return image


@lru_cache(maxsize=64)
def _font(size: int) -> Any:
    for name in ("seguisb.ttf", "segoeui.ttf", "arial.ttf", "/system/fonts/Roboto-Regular.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def wrap(text: str, font: Any, width: float) -> str:
    """Break lines between words, where the text gets wider than allowed."""
    lines = []
    for paragraph in text.splitlines():
        line = ""
        for word in paragraph.split():
            longer = f"{line} {word}" if line else word
            if line and font.getlength(longer) > width:
                lines.append(line)
                line = word
            else:
                line = longer
        lines.append(line)
    return "\n".join(lines)


def text_layer(size: tuple[int, int], options: dict[str, Any]) -> Image.Image:
    """Only the text on a transparent picture, its colours multiplied with its transparency."""
    return _write(Image.new("RGBA", size), options)


def _write(image: Image.Image, options: dict[str, Any]) -> Image.Image:
    size = max(6, round(image.height * options["text_size"] / 100))
    image = image.copy()
    draw = ImageDraw.Draw(image)
    while True:  # text that does not fit in spite of line breaks gets smaller
        font, border = _font(size), max(1, size // 14)
        text = wrap(options["text"], font, image.width * 0.92 - 2 * border)
        left, top, right, bottom = draw.multiline_textbbox((0, 0), text, font, stroke_width=border,
                                                           align="center")
        if size <= 6 or (right - left <= image.width * 0.96 and bottom - top <= image.height * 0.92):
            break
        size = max(6, int(size * 0.9))
    margin = image.height * 0.04
    place = {"top": margin, "middle": (image.height - bottom + top) / 2,
             "bottom": image.height - bottom + top - margin}[options["text_place"]]
    red, green, blue = (int(options["text_color"][i:i + 2], 16) for i in (1, 3, 5))
    bright = red * 3 + green * 6 + blue > 1280
    draw.multiline_text(((image.width - right + left) / 2 - left, place - top), text,
                        options["text_color"], font, stroke_width=border, align="center",
                        stroke_fill="#000000" if bright else "#ffffff")
    return image
