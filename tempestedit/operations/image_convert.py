"""Resize, convert and compress still images."""

from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Any

from PIL import Image, ImageCms, ImageOps

from tempestedit.core.detect import IMAGE, FileInfo
from tempestedit.core.errors import ProcessingError
from tempestedit.operations.base import Context, Operation

Image.MAX_IMAGE_PIXELS = 125_000_000  # Pillow refuses files above twice this size

READABLE = {"png", "jpg", "webp", "bmp", "tiff", "avif", "ico", "gif"}
TARGETS = {"webp": "WEBP", "png": "PNG", "jpg": "JPEG", "avif": "AVIF", "tiff": "TIFF",
           "bmp": "BMP"}
LOSSY = {"webp", "jpg", "avif"}
RESIZE = ("none", "percent", "fit", "exact")
_OPAQUE = {"jpg", "bmp"}
_MAX_SIDE = {"webp": 16_383, "jpg": 65_500}
_COPYABLE = {"1", "L", "LA", "P", "RGB", "RGBA", "I;16"}  # PNG and TIFF store these unchanged


def _number(options: dict[str, Any], key: str, low: int, high: int,
            default: int | None) -> int | None:
    value = options.get(key)
    if value in (None, ""):
        return default
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ProcessingError(f"{key.capitalize()} must be a whole number") from None
    if not low <= number <= high:
        raise ProcessingError(f"{key.capitalize()} must be between {low} and {high}")
    return number


def open_image(info: FileInfo) -> Image.Image:
    """Open a still image, upright as the camera meant it."""
    if info.format not in READABLE:
        raise ProcessingError(f"{info.format.upper()} files are not supported here")
    try:
        with Image.open(info.path) as image:
            # Phones store extra views next to the photo (MPO); the first one is the photo.
            if getattr(image, "is_animated", False) and image.format != "MPO":
                raise ProcessingError("This file has several frames or pages. Only still images "
                                      "are supported so far")
            return ImageOps.exif_transpose(image)
    except (FileNotFoundError, PermissionError):
        raise
    except Image.DecompressionBombError:
        raise ProcessingError("This image has too many pixels") from None
    except (OSError, SyntaxError, ValueError) as exc:  # what Pillow raises for broken data
        raise ProcessingError("This file is damaged or incomplete") from exc


def target_size(size: tuple[int, int], options: dict[str, Any]) -> tuple[int, int]:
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
    return max(1, round(width * factor)), max(1, round(height * factor))


def to_rgb(image: Image.Image) -> Image.Image:
    """Any colour mode as RGB, or RGBA if the image has transparency."""
    alpha = "transparency" in image.info or image.mode in ("RGBA", "LA", "PA")
    if image.mode == ("RGBA" if alpha else "RGB"):
        return image
    if image.mode.startswith("I"):
        # 16 bit grey: scale down instead of cutting everything above 255 off.
        return image.convert("I").point(lambda value: value * (1 / 256)).convert("L").convert("RGB")
    profile = image.info.get("icc_profile")
    if image.mode in ("CMYK", "L") and profile and not alpha:
        try:
            return ImageCms.profileToProfile(image, ImageCms.ImageCmsProfile(io.BytesIO(profile)),
                                             ImageCms.createProfile("sRGB"), outputMode="RGB")
        except ImageCms.PyCMSError:
            pass  # damaged profile: the plain conversion is the best that is left
    return image.convert("RGBA" if alpha else "RGB")


def render(image: Image.Image, options: dict[str, Any], context: Context) -> Image.Image:
    """Apply size and colour changes. The result carries no metadata."""
    target = options["format"]
    size = target_size(image.size, options)
    limit = _MAX_SIDE.get(target)
    if limit and max(size) > limit:
        raise ProcessingError(f"{target.upper()} allows at most {limit} pixels per side")
    if size[0] * size[1] > 2 * Image.MAX_IMAGE_PIXELS:
        raise ProcessingError(f"{size[0]} × {size[1]} pixels is too large")

    profile = image.info.get("icc_profile")
    unchanged = (size == image.size and target in ("png", "tiff") and not options["palette"]
                 and image.mode in _COPYABLE)
    if not unchanged:
        if image.mode not in ("RGB", "RGBA", "P", "PA"):
            profile = None  # it describes the old colour mode
        image = to_rgb(image)
        if size != image.size:
            image = image.resize(size, Image.Resampling.LANCZOS)
        context.step(0.5)
        if target in _OPAQUE and image.mode == "RGBA":
            backdrop = Image.new("RGB", image.size, options["background"])
            backdrop.paste(image, mask=image.getchannel("A"))
            image = backdrop
        if options["palette"]:
            method = Image.Quantize.FASTOCTREE if image.mode == "RGBA" else Image.Quantize.MEDIANCUT
            image = image.quantize(256, method=method)
    result = image.copy()
    # Formats differ in what they copy from here, so only wanted entries stay.
    result.info = {"transparency": image.info["transparency"]} \
        if "transparency" in image.info else {}
    if profile:
        result.info["icc_profile"] = profile
    return result


def encode(image: Image.Image, source: Image.Image, options: dict[str, Any], target: Any) -> None:
    fmt = options["format"]
    extra: dict[str, Any] = {}
    if image.info.get("icc_profile"):
        extra["icc_profile"] = image.info["icc_profile"]
    if options["metadata"]:
        exif = source.getexif()
        if len(exif) and fmt != "bmp":
            extra["exif"] = exif.tobytes()
        if source.info.get("dpi") and fmt in ("png", "jpg", "tiff", "bmp"):
            extra["dpi"] = source.info["dpi"]
    if fmt in LOSSY:
        extra["quality"] = options["quality"]
    if fmt == "jpg":
        extra.update(optimize=True, progressive=True)
    elif fmt == "webp":
        extra["method"] = 5
    elif fmt == "png":
        extra["optimize"] = True
    elif fmt == "tiff":
        extra["compression"] = "tiff_adobe_deflate"
    image.save(target, TARGETS[fmt], **extra)


class ImageConvert(Operation):
    id = "image.convert"
    title = "Convert image"

    def accepts(self, info: FileInfo) -> bool:
        return info.kind == IMAGE and info.format in READABLE

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        fmt = options.get("format", "webp")
        if fmt not in TARGETS:
            raise ProcessingError(f"Images cannot be saved as {fmt}")
        resize = options.get("resize", "none")
        if resize not in RESIZE:
            raise ProcessingError(f"Unknown resize mode: {resize}")
        background = str(options.get("background") or "#ffffff")
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", background):
            raise ProcessingError("The background must be a colour like #ffffff")
        sized = resize in ("fit", "exact")
        width = _number(options, "width", 1, 65_500, None) if sized else None
        height = _number(options, "height", 1, 65_500, None) if sized else None
        if resize == "fit" and not (width or height):
            raise ProcessingError("Enter a width or a height")
        if resize == "exact" and not (width and height):
            raise ProcessingError("Enter a width and a height")
        return {
            "format": fmt,
            "quality": _number(options, "quality", 1, 100, 85),
            "resize": resize,
            "width": width,
            "height": height,
            "percent": _number(options, "percent", 1, 1000, 100) if resize == "percent" else 100,
            "palette": bool(options.get("palette")) and fmt == "png",
            "metadata": bool(options.get("metadata", True)),
            "background": background,
        }

    def summary(self, options: dict[str, Any]) -> str:
        parts = [options["format"].upper()]
        if options["format"] in LOSSY:
            parts.append(f"quality {options['quality']}%")
        if options["palette"]:
            parts.append("256 colours")
        if options["resize"] == "percent":
            parts.append(f"size {options['percent']}%")
        elif options["resize"] != "none":
            sides = " × ".join(str(options[side] or "auto") for side in ("width", "height"))
            parts.append(("fit " if options["resize"] == "fit" else "") + sides)
        return " · ".join(parts)

    def run(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        context.step(0.05)
        source = open_image(info)
        context.step(0.3)
        result = render(source, options, context)
        context.step(0.6)
        target = folder / f"result.{options['format']}"
        encode(result, source, options, target)
        context.step(0.95)
        return target
