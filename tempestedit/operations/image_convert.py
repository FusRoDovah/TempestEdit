"""Edit, convert and compress still images."""

from __future__ import annotations

import io
import math
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy
from PIL import Image, ImageCms, ImageOps

from tempestedit.core import image_facts, pictures  # pictures adds formats to Pillow
from tempestedit.core.detect import IMAGE, RAW, FileInfo, detect
from tempestedit.core.errors import ProcessingError
from tempestedit.operations import edits, effects, layers
from tempestedit.operations.base import Context, Operation

Image.MAX_IMAGE_PIXELS = 125_000_000  # Pillow refuses files above twice this size

READABLE = {"png", "jpg", "webp", "bmp", "tiff", "avif", "ico", "gif", "heic", "svg", "jxl", *RAW}
TARGETS = {"webp": "WEBP", "png": "PNG", "jpg": "JPEG", "avif": "AVIF", "tiff": "TIFF",
           "bmp": "BMP", "heic": "HEIF", "jxl": "JXL", "ico": "ICO"}
LOSSY = {"webp", "jpg", "avif", "heic", "jxl"}
# The HEIC encoder counts differently: the second row looks like a JPG with the first (measured with photos).
_HEIC_QUALITY = (1, 30, 60, 85, 95, 100), (5, 31, 43, 54, 62, 80)
_OVERLAY = 2000  # pixels of an SVG file on top of a picture
_ORIENTATION = 0x0112
_ICONS = (16, 24, 32, 48, 64, 128, 256)
OPAQUE = {"jpg", "bmp"}
_MAX_SIDE = {"webp": 16_383, "jpg": 65_500}
_COPYABLE = {"1", "L", "LA", "P", "RGB", "RGBA", "I;16"}  # PNG and TIFF store these unchanged


def open_image(info: FileInfo, side: int = 0) -> Image.Image:
    """Open a still image, upright as the camera meant it. Drawings get at least `side` pixels."""
    if info.format not in READABLE:
        raise ProcessingError(f"{info.format.upper()} files are not supported here")
    try:
        if info.format == "svg" or info.format in RAW:
            return pictures.read(info.path, info.format, side)
        with Image.open(info.path) as image:
            # Phones store extra views next to the photo (MPO, HEIF); the one that is open is the photo.
            if getattr(image, "is_animated", False) and image.format not in ("MPO", "HEIF"):
                raise ProcessingError("This file has several frames or pages. Only still images "
                                      "are supported so far")
            if image.format == "JXL" and not image.jpeg:  # is upright already, only its metadata do not know
                image.getexif().pop(_ORIENTATION, None)
                image.load()
                upright = image.copy()
                upright.info["exif"] = image_facts.exif_bytes(image.getexif())
            else:
                upright = ImageOps.exif_transpose(image)
            if info.format == "tiff" and (facts := pictures.facts(info.path)):
                upright.info["exif"] = facts  # Pillow does not hand them on from TIFF files
            return upright
    except (FileNotFoundError, PermissionError):
        raise
    except Image.DecompressionBombError:
        raise ProcessingError("This image has too many pixels") from None
    except (OSError, SyntaxError, ValueError, RuntimeError) as exc:  # what Pillow and the JPEG XL reader raise for broken data
        raise ProcessingError("This file is damaged or incomplete") from exc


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


@lru_cache(maxsize=4)
def _overlay(path: str, changed: int) -> Image.Image:
    return to_rgb(open_image(detect(Path(path)), _OVERLAY)).convert("RGBA")


def _reels(options: dict[str, Any]) -> dict[str, layers.Reel]:
    """The pictures that are put on top."""
    paths = {layer["path"] for layer in options["layers"] if layer["kind"] == "image"}
    return {path: (lambda _, path=path: _overlay(path, Path(path).stat().st_mtime_ns), [1000.0]) for path in paths}


def render(image: Image.Image, options: dict[str, Any], context: Context) -> Image.Image:
    """Apply all changes. The result carries no metadata."""
    target = options["format"]
    info, original = image.info, image.size
    image = edits.turn(image, options)
    image.info = info
    changed = effects.active(options) or bool(options["layers"])
    if changed:
        image = effects.cut_out(effects.tilt(to_rgb(image), options), options, keep_mask=effects.kept(original, options))
        image.info = info
    size = edits.target_size(image.size, options)
    limit = _MAX_SIDE.get(target)
    if limit and max(size) > limit:
        raise ProcessingError(f"{target.upper()} allows at most {limit} pixels per side")

    profile = image.info.get("icc_profile")
    unchanged = (size == image.size and target in ("png", "tiff") and not options["palette"]
                 and image.mode in _COPYABLE and not edits.needs_color(options) and not changed)
    if not unchanged:
        if image.mode not in ("RGB", "RGBA", "P", "PA"):
            profile = None  # it describes the old colour mode
        image = to_rgb(image)
        image = edits.look(effects.resize(image, size, options), options)
        if changed:
            image = effects.extend(effects.paint(image, options), options)
            image = effects.frame(layers.draw(image, options["layers"], reels=_reels(options)), options)
            if options["trim_clear"] and (box := effects.visible_box(image)):
                image = image.crop(box)
            if limit and max(image.size) > limit:
                raise ProcessingError(f"{target.upper()} allows at most {limit} pixels per side")
        context.step(0.5)
        if target in OPAQUE and image.mode == "RGBA":
            backdrop = Image.new("RGB", image.size, options["background"])
            backdrop.paste(image, mask=image.getchannel("A"))
            image = backdrop
        if options["palette"]:
            method = Image.Quantize.FASTOCTREE if image.mode == "RGBA" else Image.Quantize.MAXCOVERAGE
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
    blocks: dict[int, Any] = {}
    if image.info.get("icc_profile"):
        extra["icc_profile"] = image.info["icc_profile"]
    if options["metadata"]:
        exif = source.getexif()
        if fmt == "tiff":
            blocks = image_facts.split_blocks(exif)
        if len(exif) and fmt != "bmp":
            extra["exif"] = image_facts.exif_bytes(exif)
        if source.info.get("dpi") and fmt in ("png", "jpg", "tiff", "bmp"):
            extra["dpi"] = source.info["dpi"]
    if fmt in LOSSY:
        quality = options["quality"]
        extra["quality"] = round(float(numpy.interp(quality, *_HEIC_QUALITY))) if fmt == "heic" else quality
    if fmt == "ico":
        # Icons are square and contain several sizes
        icon = ImageOps.contain(image, (256, 256)) if max(image.size) > 256 else image
        longest = max(icon.size)
        image = Image.new("RGBA", (longest, longest))
        image.paste(icon, ((longest - icon.width) // 2, (longest - icon.height) // 2))
        extra = {"sizes": [(size, size) for size in {*_ICONS, longest} if size <= longest]}
    elif fmt == "jpg":
        extra.update(optimize=True, progressive=True)
    elif fmt == "webp":
        extra["method"] = 5
    elif fmt == "jxl":
        extra.update(lossless_jpeg=False, lossless=options["quality"] == 100)
    elif fmt == "png":
        extra["optimize"] = True
    elif fmt == "tiff":
        extra["compression"] = "tiff_adobe_deflate"
    image.save(target, TARGETS[fmt], **extra)
    if blocks:
        image_facts.add_blocks(target, blocks)


def _enlarged(info: FileInfo, drawing: Image.Image, options: dict[str, Any]) -> tuple[Image.Image, dict[str, Any]]:
    """Draw an SVG in the size that is wanted in the end, so that it stays sharp."""
    size = edits.turn(drawing, options).size
    wanted = edits.target_size(size, options)
    factor = max(wanted[0] / size[0], wanted[1] / size[1])
    if options["resize"] == "none" and options["format"] == "ico":
        factor = 256 / max(size)
    if factor <= 1:
        return drawing, options
    if options["resize"] != "none":
        options = {**options, "resize": "exact", "width": wanted[0], "height": wanted[1]}
    larger = open_image(info, math.ceil(max(drawing.size) * factor))
    larger.info["dpi"] = drawing.info["dpi"]
    return larger, options


class ImageConvert(Operation):
    id = "image.convert"
    reusable = True
    title = "Convert image"

    def accepts(self, info: FileInfo) -> bool:
        return info.kind == IMAGE and info.format in READABLE and not info.animated

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        fmt = options.get("format", "webp")
        if fmt not in TARGETS:
            raise ProcessingError(f"Images cannot be saved as {fmt}")
        return {
            **edits.clean(options), **effects.clean(options), "layers": layers.clean(options),
            "format": fmt,
            "quality": edits.number(options, "quality", 1, 100, 85),
            "palette": bool(options.get("palette")) and fmt == "png",
            "metadata": bool(options.get("metadata", True)),
            "background": edits.color(options, "background", "#ffffff"),
        }

    def summary(self, options: dict[str, Any]) -> str:
        parts = [options["format"].upper()]
        if options["format"] in LOSSY:
            parts.append(f"quality {options['quality']}%")
        if options["palette"]:
            parts.append("256 colours")
        return " · ".join(parts + edits.summary(options) + effects.summary(options) + layers.summary(options["layers"]))

    def inputs(self, info: FileInfo, options: dict[str, Any]) -> list[Path]:
        return [info.path, *{Path(layer["path"]) for layer in options["layers"] if layer["kind"] == "image"}]

    def stage(self, info: FileInfo, options: dict[str, Any]) -> tuple[Image.Image, list[list[float] | None]]:
        """The picture without anything around it, and where its layers are."""
        options = {**effects.bare(options), "format": "png", "palette": False}
        source = open_image(info)
        if info.format == "svg":
            source, options = _enlarged(info, source, options)
        image = render(source, options, Context())
        return image, layers.boxes(image.size, options["layers"], reels=_reels(options))

    def run(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        context.step(0.05)
        layers.prepare(options["layers"], lambda part: context.step(0.3 * part))
        source = open_image(info)
        if info.format == "svg":
            source, options = _enlarged(info, source, options)
        context.step(0.3)
        result = render(source, options, context)
        context.step(0.6)
        target = folder / f"result.{options['format']}"
        encode(result, source, options, target)
        context.step(0.95)
        return target
