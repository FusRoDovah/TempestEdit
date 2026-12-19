"""Movements that bring a still picture to life, or add to the movement of an animation.

`progress` runs from 0 to 1 over the whole animation. Nearly all movements end where they began, so the
animation repeats without a jump.
"""

from __future__ import annotations

import math
import random
from typing import Any

from PIL import Image, ImageChops, ImageEnhance, ImageOps

from tempestedit.operations import edits, effects

MOTIONS = {"none": "", "flag": "waving flag", "zoom_in": "zooming in", "zoom_out": "zooming out", "pulse": "pulse",
           "bob": "bobbing", "sway": "swaying", "shake": "shaking", "left": "scrolling", "right": "scrolling",
           "up": "scrolling", "down": "scrolling", "spin": "turning", "spin_back": "turning", "swing": "swinging",
           "hue": "colour cycle", "glow": "glowing", "negative": "flashing", "white": "flashing", "black": "flashing",
           "squash": "squash and stretch", "swirl": "swirling", "bulge": "bulging", "pixelate": "pixel pulse",
           "glitch": "glitch"}


def clean(options: dict[str, Any]) -> dict[str, Any]:
    return {"motion": edits.choice(options, "motion", MOTIONS, "none"),
            "motion_amount": edits.number(options, "motion_amount", 1, 100, 30),
            "motion_rounds": edits.number(options, "motion_rounds", 1, 20, 1),
            "motion_frames": edits.number(options, "motion_frames", 2, 300, 24),
            "motion_ms": edits.number(options, "motion_ms", 20, 2000, 60)}


def _place(image: Image.Image, scale_x: float = 1, scale_y: float = 1, angle: float = 0, x: float = 0, y: float = 0,
           pivot: tuple[float, float] = (0.5, 0.5)) -> Image.Image:
    """Scale and turn (clockwise) around a point, then move by parts of the picture."""
    if (scale_x, scale_y, angle, x, y) == (1, 1, 0, 0, 0):
        return image
    middle_x, middle_y = pivot[0] * image.width, pivot[1] * image.height
    cos, sin = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    left, top = middle_x + x * image.width, middle_y + y * image.height
    a, b, d, e = cos / scale_x, sin / scale_x, -sin / scale_y, cos / scale_y
    return image.convert("RGBA").convert("RGBa").transform(
        image.size, Image.Transform.AFFINE,
        (a, b, middle_x - a * left - b * top, d, e, middle_y - d * left - e * top),
        Image.Resampling.BICUBIC).convert("RGBA")


def _plain(image: Image.Image, change: Any) -> Image.Image:
    """Change only the colours."""
    result = change(image.convert("RGB"))
    if image.mode == "RGBA":
        result.putalpha(image.getchannel("A"))
    return result


def apply(image: Image.Image, options: dict[str, Any], progress: float, number: int) -> Image.Image:
    kind = options["motion"]
    if kind == "none":
        return image
    amount = options["motion_amount"] / 100
    here = progress * options["motion_rounds"] % 1
    wave = math.sin(2 * math.pi * here)  # 0, 1, 0, -1, 0
    swell = (1 - math.cos(2 * math.pi * here)) / 2  # 0, 1, 0
    width, height = image.size
    if kind == "flag":
        return effects.warp(image, effects.waves(amount * height * 0.15, width * 0.6, -2 * math.pi * here))
    if kind in ("zoom_in", "zoom_out"):
        size = 1 + 2 * amount * (here if kind == "zoom_in" else 1 - here)
        return _place(image, size, size)
    if kind == "pulse":
        return _place(image, 1 + amount * swell, 1 + amount * swell)
    if kind == "bob":
        return _place(image, y=-wave * amount * 0.3)
    if kind == "sway":
        return _place(image, x=wave * amount * 0.3)
    if kind == "shake":
        chance = random.Random(number)
        return _place(image, x=chance.uniform(-0.1, 0.1) * amount, y=chance.uniform(-0.1, 0.1) * amount)
    if kind in ("left", "right", "up", "down"):
        way = round(here * (width if kind in ("left", "right") else height)) * (-1 if kind in ("left", "up") else 1)
        return ImageChops.offset(image, way, 0) if kind in ("left", "right") else ImageChops.offset(image, 0, way)
    if kind in ("spin", "spin_back"):
        return _place(image, angle=360 * here * (1 if kind == "spin" else -1))
    if kind == "swing":
        return _place(image, angle=wave * amount * 60, pivot=(0.5, 0))
    if kind == "hue":
        return _plain(image, lambda plain: effects.turn_hue(plain, 360 * here))
    if kind == "glow":
        return _plain(image, lambda plain: ImageEnhance.Brightness(plain).enhance(1 + amount * 1.5 * swell))
    if kind in ("negative", "white", "black"):
        if here < 0.5:
            return image
        if kind == "negative":
            return _plain(image, ImageOps.invert)
        return _plain(image, lambda plain: Image.blend(plain, Image.new("RGB", plain.size, kind), amount))
    if kind == "squash":
        tall = 1 + wave * amount * 0.5
        return _place(image, 1 / tall, tall, pivot=(0.5, 1))
    if kind == "swirl":
        return effects.warp(image, effects.twirl(image.size, wave * amount * 360, 0))
    if kind == "bulge":
        return effects.warp(image, effects.twirl(image.size, 0, -swell * amount))
    if kind == "pixelate":
        cell = 1 + swell * amount * min(image.size) / 6
        small = image.resize((max(1, round(width / cell)), max(1, round(height / cell))), Image.Resampling.BOX)
        return small.resize(image.size, Image.Resampling.NEAREST)
    return _glitch(image, amount, random.Random(number))


def _glitch(image: Image.Image, amount: float, chance: random.Random) -> Image.Image:
    """Colour channels that slide apart, and some torn lines."""
    if image.mode != "RGBA":
        image = image.convert("RGB")
    reach = max(1, round(image.width * amount * 0.08))
    bands = list(image.split())
    bands[0] = ImageChops.offset(bands[0], chance.randint(-reach, reach), 0)
    bands[2] = ImageChops.offset(bands[2], chance.randint(-reach, reach), 0)
    image = Image.merge(image.mode, bands)
    for _ in range(round(1 + amount * 6)):
        top = chance.randrange(image.height)
        box = 0, top, image.width, min(image.height, top + max(1, chance.randint(1, max(1, image.height // 12))))
        image.paste(ImageChops.offset(image.crop(box), chance.randint(-2 * reach, 2 * reach), 0), box[:2])
    return image
