"""Effects for still images and animation frames, beyond the basic changes in edits.py.

Order: turn by any angle, remove the background, resize (these three before edits.look), then colours,
styles, distortions and the canvas, then (after the layers) everything that is added around it.
"""

from __future__ import annotations

import math
from functools import lru_cache
from typing import Any, Callable

import numpy as np
from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageEnhance, ImageFilter, ImageOps

from tempestedit.core.errors import ProcessingError
from tempestedit.operations import brush, edits

PRESETS = ("none", "gotham", "lomo", "nashville", "toaster", "monochrome")
ARTS = ("none", "oil", "emboss", "posterize", "solarize", "halftone", "pixels", "pixelart")
NOISES = ("none", "gaussian", "uniform", "laplacian", "impulse", "poisson", "multiplicative")
KEYS = ("none", "edges", "all", "light", "dark")
# The colours of old computers and consoles, as one hex string each.
PALETTES = {
    "gameboy": "0f380f3062308bac0f9bbc0f", "pocket": "000000555555aaaaaaffffff",
    "pico8": "0000001d2b537e2553008751ab52365f574fc2c3c7fff1e8ff004dffa300ffec2700e43629adff83769cff77a8ffccaa",
    "c64": "000000ffffff68372b70a4b26f3d86588d43352879b8c76f6f4f254339009a67594444446c6c6c9ad2846c5eb5959595",
    "cga": "00000055ffffff55ffffffff",
    "ega": "0000000000aa00aa0000aaaaaa0000aa00aaaa5500aaaaaa5555555555ff55ff5555ffffff5555ff55ffffff55ffffff",
    "sweetie": "1a1c2c5d275db13e53ef7d57ffcd75a7f07038b76425717929366f3b5dc941a6f673eff7f4f4f494b0c2566c86333c57",
    "neon": "0b0221261447541388d90368ff2a6dff9e00f9f00205d9e801012bd1f7ff",
    "sepia": "1a0f003b24105c3a1f7d5431a0714cc19a6be0c497fff0d2",
    "bw": "000000ffffff"}
SIDES = ("none", "bottom", "top", "left", "right")
PLACES = {f"{v}-{h}" if (v, h) != ("middle", "center") else "center": (x, y)
          for v, y in (("top", 0.0), ("middle", 0.5), ("bottom", 1.0))
          for h, x in (("left", 0.0), ("center", 0.5), ("right", 1.0))}
_BAND = 256  # rows that are distorted at once, so that large photos do not need gigabytes

# Everything that is added around the picture. Without it the picture is the stage for the layers.
_AROUND = {"caption": "", "border": 0, "corners": 0, "fuzzy": 0, "camera": False, "polaroid": False,
           "reflect": "none"}


def clean(options: dict[str, Any]) -> dict[str, Any]:
    def number(key: str, low: int, high: int, default: int | None) -> Any:
        return edits.number(options, key, low, high, default)

    def color(key: str, default: str) -> str:
        return edits.color(options, key, default) if options.get(key) or default else ""

    return {
        "tilt": number("tilt", -180, 180, 0),
        "exact_mode": edits.choice(options, "exact_mode", ("stretch", "crop", "pad"), "stretch"),
        "sharp_pixels": bool(options.get("sharp_pixels")),
        "key": edits.choice(options, "key", KEYS, "none"), "key_color": color("key_color", ""),
        "key_fuzz": number("key_fuzz", 0, 100, 10), "key_soft": number("key_soft", 0, 100, 5),
        "key_shrink": number("key_shrink", 0, 20, 0), "key_feather": number("key_feather", 0, 20, 0),
        "key_despill": bool(options.get("key_despill")), "key_keep": brush.clean(options.get("key_keep")), "key_fill": color("key_fill", ""),
        "hue": number("hue", -180, 180, 0), "lightness": number("lightness", 0, 200, 100),
        "exposure": number("exposure", -50, 50, 0), "gamma": number("gamma", 10, 500, 100), "opacity": number("opacity", 1, 100, 100),
        "tint": number("tint", 0, 100, 0), "tint_color": color("tint_color", "#00e5ff"),
        "preset": edits.choice(options, "preset", PRESETS, "none"),
        "art": edits.choice(options, "art", ARTS, "none"), "art_amount": number("art_amount", 1, 100, 30),
        "art_palette": edits.choice(options, "art_palette", ("8", "16", "32", "64", *PALETTES), "16"),
        "art_dither": bool(options.get("art_dither")),
        "noise": edits.choice(options, "noise", NOISES, "none"), "noise_amount": number("noise_amount", 1, 100, 20),
        "swirl": number("swirl", -720, 720, 0), "implode": number("implode", -100, 100, 0),
        "wave": number("wave", 0, 100, 0), "wave_length": number("wave_length", 2, 100, 25),
        "vignette": number("vignette", 0, 100, 0),
        "caption": str(options.get("caption") or "")[:500],
        "caption_place": edits.choice(options, "caption_place", ("top", "bottom"), "top"),
        "caption_font": str(options.get("caption_font") or ""),
        "caption_align": edits.choice(options, "caption_align", ("left", "center", "right"), "center"),
        "caption_size": number("caption_size", 2, 30, 10), "caption_color": color("caption_color", "#000000"),
        "caption_back": color("caption_back", "#ffffff"),
        "border": number("border", 0, 500, 0), "border_color": color("border_color", "#ffffff"),
        "corners": number("corners", 0, 50, 0), "fuzzy": number("fuzzy", 0, 50, 0),
        "camera": bool(options.get("camera")), "polaroid": bool(options.get("polaroid")),
        "polaroid_angle": number("polaroid_angle", -90, 90, -5),
        "reflect": edits.choice(options, "reflect", SIDES, "none"),
        "reflect_size": number("reflect_size", 1, 100, 35), "reflect_gap": number("reflect_gap", 0, 200, 2),
        "reflect_opacity": number("reflect_opacity", 1, 100, 60),
        "canvas_width": number("canvas_width", 1, 16_000, None),
        "canvas_height": number("canvas_height", 1, 16_000, None),
        "canvas_place": edits.choice(options, "canvas_place", PLACES, "center"),
        "canvas_color": color("canvas_color", ""),
        "trim_clear": bool(options.get("trim_clear")),
    }


_NAMES = {"tilt": "tilted", "key": "background removed", "hue": "hue", "lightness": "lightness", "tint": "tinted",
          "exposure": "exposure", "gamma": "gamma", "opacity": "partly transparent",
          "noise": "noise", "swirl": "swirl", "implode": "bulge", "wave": "wave", "vignette": "vignette",
          "caption": "caption", "border": "border", "corners": "round corners", "fuzzy": "soft edges",
          "camera": "camera frame", "polaroid": "polaroid", "reflect": "reflection",
          "canvas_width": "new canvas", "canvas_height": "new canvas", "trim_clear": "trimmed"}


@lru_cache(maxsize=1)
def _defaults() -> dict[str, Any]:
    return clean({})


def summary(options: dict[str, Any]) -> list[str]:
    base = _defaults()
    parts = [text for key, text in _NAMES.items() if options[key] != base[key]]
    parts += [options[key] for key in ("preset", "art") if options[key] != "none"]
    return list(dict.fromkeys(parts))


def active(options: dict[str, Any]) -> bool:
    return bool(summary(options))


def bare(options: dict[str, Any]) -> dict[str, Any]:
    """The options without what is added around the picture."""
    return {**options, **_AROUND, "trim_clear": False}


def moves(options: dict[str, Any]) -> bool:
    """Whether the same picture looks different in every frame."""
    return options["noise"] != "none"


# Before the colours -------------------------------------------------------


def tilt(image: Image.Image, options: dict[str, Any]) -> Image.Image:
    if not options["tilt"]:
        return image
    return image.convert("RGBA").rotate(-options["tilt"], Image.Resampling.BICUBIC, expand=True)


def resize(image: Image.Image, size: tuple[int, int], options: dict[str, Any]) -> Image.Image:
    if size == image.size:
        return image
    method = Image.Resampling.NEAREST if options["sharp_pixels"] else Image.Resampling.LANCZOS
    if options["resize"] == "exact" and options["exact_mode"] == "crop":
        return ImageOps.fit(image, size, method)
    if options["resize"] == "exact" and options["exact_mode"] == "pad":
        small = ImageOps.contain(image.convert("RGBA"), size, method)
        result = Image.new("RGBA", size)
        result.paste(small, ((size[0] - small.width) // 2, (size[1] - small.height) // 2))
        return result
    return image.resize(size, method)


def corner_color(image: Image.Image) -> tuple[int, int, int]:
    """The most likely background: the colour that most pixels in the corners have."""
    data, side = np.asarray(image.convert("RGB")), max(1, min(image.size) // 40)
    spots = [data[:side, :side], data[:side, -side:], data[-side:, :side], data[-side:, -side:]]
    pixels = np.concatenate([spot.reshape(-1, 3) for spot in spots]).astype(np.int16)
    middles = [np.median(spot.reshape(-1, 3), axis=0) for spot in spots]
    best = max(middles, key=lambda middle: int((np.abs(pixels - middle).max(axis=1) < 24).sum()))
    return tuple(int(value) for value in best)  # type: ignore[return-value]


def _outside(candidate: np.ndarray) -> np.ndarray:
    """The candidates that are connected to the edge of the picture."""
    reached = np.zeros_like(candidate)
    for edge in (np.s_[0, :], np.s_[-1, :], np.s_[:, 0], np.s_[:, -1]):
        reached[edge] = candidate[edge]
    count = -1
    while (now := int(reached.sum())) != count:  # spread along rows and columns in turns
        count = now
        for turned in (False, True):
            here, known = (candidate.T, reached.T) if turned else (candidate, reached)
            padded = np.concatenate([np.zeros((here.shape[0], 1), bool), here], axis=1).ravel()
            spread = np.concatenate([np.zeros((here.shape[0], 1), bool), known], axis=1).ravel()
            runs = np.cumsum(~padded)  # the same number for all pixels of one run
            found = np.bincount(runs, weights=spread, minlength=runs[-1] + 1) > 0
            spread = (found[runs] & padded).reshape(here.shape[0], -1)[:, 1:]
            reached = spread.T.copy() if turned else spread
    return reached


def kept(size: tuple[int, int], options: dict[str, Any]) -> Image.Image | None:
    """The painted area that is never background. `size` is that of the original picture, which was painted on."""
    if options["key"] == "none" or not options["key_keep"]:
        return None
    mask = edits.turn(brush.mask(options["key_keep"], size), options)
    return mask.rotate(-options["tilt"], Image.Resampling.BICUBIC, expand=True) if options["tilt"] else mask


def cut_out(image: Image.Image, options: dict[str, Any], auto: tuple[int, int, int] | None = None,
            keep_mask: Image.Image | None = None) -> Image.Image:
    """Make the background transparent, or fill it with another colour."""
    if options["key"] == "none":
        return image
    image = image.convert("RGBA")
    data = np.array(image, dtype=np.int16)
    colors = data[..., :3]
    original = image if keep_mask else None
    fuzz, soft = options["key_fuzz"] * 2.55, options["key_soft"] * 2.55
    target = ImageColor.getrgb(options["key_color"])[:3] if options["key_color"] else auto or corner_color(image)
    if options["key"] == "light":
        distance = 255 - colors.min(axis=2)
    elif options["key"] == "dark":
        distance = colors.max(axis=2)
    else:
        distance = np.abs(colors - np.array(target, dtype=np.int16)).max(axis=2)
    if soft:
        keep = np.clip((distance - fuzz) / soft, 0, 1)
    else:
        keep = (distance > fuzz).astype(np.float32)
    if options["key"] == "edges":
        keep = np.where(_outside(distance <= fuzz + soft), keep, 1)
    if options["key_despill"] and options["key"] in ("edges", "all"):
        main = int(np.argmax(target))
        others = [channel for channel in range(3) if channel != main]
        if target[main] > max(target[channel] for channel in others) + 30:
            colors[..., main] = np.minimum(colors[..., main], colors[..., others].max(axis=2))
    result = Image.fromarray(np.dstack([colors, data[..., 3]]).astype(np.uint8), "RGBA")
    alpha = Image.fromarray((keep * 255).astype(np.uint8), "L")
    if options["key_shrink"]:
        alpha = alpha.filter(ImageFilter.MinFilter(2 * options["key_shrink"] + 1))
    if options["key_feather"]:
        alpha = ImageChops.darker(alpha, alpha.filter(ImageFilter.GaussianBlur(options["key_feather"])))
    result.putalpha(ImageChops.multiply(result.getchannel("A"), alpha))
    if original:
        result.paste(original, mask=keep_mask)
    return _on(result, options["key_fill"]) if options["key_fill"] else result


# Colours, styles and distortions --------------------------------------------


def paint(image: Image.Image, options: dict[str, Any], seed: int = 0) -> Image.Image:
    alpha = image.getchannel("A") if image.mode == "RGBA" else None
    plain = image.convert("RGB")
    plain = _tones(plain, options)
    plain = _preset(plain, options["preset"])
    plain = _art(plain, options)
    if options["noise"] != "none":
        plain = _noise(plain, options["noise"], options["noise_amount"] / 100, seed)
    if alpha:
        plain.putalpha(alpha)
    plain = _distort(plain, options)
    if options["vignette"]:
        plain = _vignette(plain, options["vignette"] / 100)
    if options["opacity"] < 100:
        plain = plain.convert("RGBA")
        plain.putalpha(plain.getchannel("A").point(lambda value: round(value * options["opacity"] / 100)))
    return plain


def _curve(image: Image.Image, *curves: Any) -> Image.Image:
    """Apply one function, or one for each of red, green and blue, to values from 0 to 1."""
    table = [min(255, max(0, round(255 * curve(value / 255)))) for curve in
             (curves * 3 if len(curves) == 1 else curves) for value in range(256)]
    return image.point(table)


def _veil(image: Image.Image, color: str, amount: float) -> Image.Image:
    return Image.blend(image, Image.new("RGB", image.size, color), amount)


def turn_hue(image: Image.Image, degrees: float) -> Image.Image:
    hue, saturation, value = image.convert("HSV").split()
    shift = round(degrees * 256 / 360)
    hue = hue.point([(entry + shift) % 256 for entry in range(256)])
    return Image.merge("HSV", (hue, saturation, value)).convert("RGB")


def _tones(image: Image.Image, options: dict[str, Any]) -> Image.Image:
    if options["exposure"]:  # in tenths of a stop; light doubles with every stop
        image = _curve(image, lambda value: value * 2 ** (options["exposure"] / 22))
    if options["gamma"] != 100:
        image = _curve(image, lambda value: value ** (100 / options["gamma"]))
    if options["hue"]:
        image = turn_hue(image, options["hue"])
    if options["lightness"] != 100:
        amount = (options["lightness"] - 100) / 100
        image = _veil(image, "#ffffff" if amount > 0 else "#000000", abs(amount))
    if options["tint"]:
        grey = ImageOps.grayscale(image)
        toned = ImageOps.colorize(grey, "#000000", "#ffffff", mid=options["tint_color"])
        image = Image.blend(image, toned, options["tint"] / 100)
    return image


def _preset(image: Image.Image, name: str) -> Image.Image:
    def color(amount: float) -> Image.Image:
        return ImageEnhance.Color(image).enhance(amount)
    if name == "gotham":
        image = _veil(color(0.12), "#222b6d", 0.2)
        image = ImageEnhance.Contrast(_curve(image, lambda v: v ** 1.25)).enhance(1.35)
    elif name == "lomo":
        def steep(value: float) -> float:
            return 0.5 + math.tanh((value - 0.5) * 3) / (2 * math.tanh(1.5))
        image = _vignette(_curve(image, steep, steep, lambda v: v), 0.65)
    elif name == "nashville":
        image = ImageChops.lighter(image, Image.new("RGB", image.size, "#222b6d"))
        image = ImageChops.multiply(image, Image.new("RGB", image.size, "#f7daae"))
        image = _curve(ImageEnhance.Contrast(ImageEnhance.Color(image).enhance(1.4)).enhance(1.15), lambda v: v ** 0.85)
    elif name == "toaster":
        image = _curve(ImageEnhance.Contrast(color(0.8)).enhance(1.2), lambda v: v ** 0.8)
        glow = _radial(image.size)  # 0 in the middle, 1 in the corners
        warm = Image.composite(Image.new("RGB", image.size, "#3b003b"), Image.new("RGB", image.size, "#ff9966"), glow)
        image = ImageChops.screen(image, _curve(warm, lambda v: v * 0.45))
    elif name == "monochrome":
        image = ImageOps.grayscale(image).point(lambda v: 255 if v >= 128 else 0).convert("RGB")
    return image


@lru_cache(maxsize=4)
def _radial(size: tuple[int, int]) -> Image.Image:
    """Distance from the middle: black in the centre, white in the corners."""
    width, height = size
    x = (np.arange(width) + 0.5) / width * 2 - 1
    y = (np.arange(height) + 0.5) / height * 2 - 1
    return Image.fromarray((np.sqrt((x[None, :] ** 2 + y[:, None] ** 2) / 2) * 255).astype(np.uint8), "L")


def _vignette(image: Image.Image, amount: float) -> Image.Image:
    dark = _radial(image.size).point([max(0, 255 - round(255 * amount * (v / 255) ** 2.2 * 1.2)) for v in range(256)])
    plain = ImageChops.multiply(image.convert("RGB"), dark.convert("RGB"))
    if image.mode == "RGBA":
        plain.putalpha(image.getchannel("A"))
    return plain


def _art(image: Image.Image, options: dict[str, Any]) -> Image.Image:
    kind, amount = options["art"], options["art_amount"]
    side = min(image.size)
    if kind == "oil":
        size = 2 * max(1, round(amount / 100 * 8)) + 1
        bands = [band.point(lambda v: v // 12 * 12 + 6).filter(ImageFilter.ModeFilter(size)) for band in image.split()]
        return Image.merge("RGB", bands).filter(ImageFilter.SMOOTH)
    if kind == "emboss":
        return Image.blend(image, image.filter(ImageFilter.EMBOSS), amount / 100)
    if kind == "posterize":
        steps = max(1, round(8 - amount * 0.07))
        return image.point([round(round(v / 255 * steps) * 255 / steps) for v in range(256)] * 3)
    if kind == "solarize":
        return ImageOps.solarize(image, round(255 - amount * 2.55))
    if kind == "halftone":
        cell = max(4, round(side * amount / 1000))
        x, y = np.arange(image.width) * math.pi / cell, np.arange(image.height) * math.pi / cell
        dots = (np.cos(x[None, :] + y[:, None]) + np.cos(x[None, :] - y[:, None])) / 4 + 0.5
        light = np.asarray(ImageOps.grayscale(image).filter(ImageFilter.GaussianBlur(cell / 3)), dtype=np.float32) / 255
        smooth = np.clip((light - dots * 0.96 - 0.02) * cell / 2 + 0.5, 0, 1)
        return Image.fromarray((smooth * 255).astype(np.uint8), "L").convert("RGB")
    if kind in ("pixels", "pixelart"):
        cell = max(2, round(side * amount / 800))
        small = image.resize((max(1, round(image.width / cell)), max(1, round(image.height / cell))), Image.Resampling.BOX)
        if kind == "pixelart":
            small = _few_colors(small, options["art_palette"], options["art_dither"])
        return small.resize(image.size, Image.Resampling.NEAREST)
    return image


def _few_colors(image: Image.Image, palette: str, dither: bool) -> Image.Image:
    method = Image.Dither.FLOYDSTEINBERG if dither else Image.Dither.NONE
    if palette.isdigit():
        table = image.quantize(int(palette), method=Image.Quantize.MEDIANCUT)
    else:
        colors = bytes.fromhex(PALETTES[palette])
        table = Image.new("P", (1, 1))
        table.putpalette(colors + colors[:3] * (256 - len(colors) // 3))
    return image.quantize(palette=table, dither=method).convert("RGB")


def _noise(image: Image.Image, kind: str, amount: float, seed: int) -> Image.Image:
    random = np.random.default_rng(seed)
    data = np.asarray(image, dtype=np.float32)
    shape = data.shape[:2] + (1,)
    if kind == "impulse":
        chance = random.random(shape, dtype=np.float32)
        data = np.where(chance < amount * 0.15, 0, np.where(chance > 1 - amount * 0.15, 255, data))
    elif kind == "poisson":
        scale = 0.02 + (1 - amount) * 0.4
        data = random.poisson(np.maximum(data * scale, 0)) / scale
    elif kind == "multiplicative":
        data = data * (1 + random.standard_normal(shape, dtype=np.float32) * amount)
    else:
        grain = {"gaussian": lambda: random.standard_normal(shape, dtype=np.float32),
                 "uniform": lambda: random.random(shape, dtype=np.float32) * 3 - 1.5,
                 "laplacian": lambda: random.laplace(0, 0.7, shape)}[kind]()
        data = data + grain * amount * 90
    return Image.fromarray(np.clip(data, 0, 255).astype(np.uint8), "RGB")


Move = Callable[[np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray]]


def warp(image: Image.Image, move: Move) -> Image.Image:
    """Take every pixel from the place that `move` returns for it. The edges are stretched."""
    width, height = image.size
    if image.mode == "RGBA":  # the colour of invisible pixels must not bleed into the edges
        image = image.convert("RGBa")
    data = np.asarray(image, dtype=np.float32)
    result = np.empty(data.shape, dtype=np.uint8)
    for start in range(0, height, _BAND):
        y, x = np.mgrid[start:min(start + _BAND, height), 0:width].astype(np.float32)
        x, y = move(x, y)
        x, y = np.clip(x, 0, width - 1), np.clip(y, 0, height - 1)
        left, upper = np.floor(x).astype(np.int32), np.floor(y).astype(np.int32)
        right, lower = np.minimum(left + 1, width - 1), np.minimum(upper + 1, height - 1)
        fx, fy = (x - left)[..., None], (y - upper)[..., None]
        band = (data[upper, left] * (1 - fx) + data[upper, right] * fx) * (1 - fy) \
            + (data[lower, left] * (1 - fx) + data[lower, right] * fx) * fy
        result[start:start + band.shape[0]] = np.clip(band + 0.5, 0, 255)
    made = Image.fromarray(result) if image.mode == "RGB" else Image.frombytes(image.mode, image.size, result.tobytes())
    return made.convert("RGBA") if made.mode == "RGBa" else made


def twirl(size: tuple[int, int], swirl: float, implode: float) -> Move:
    """Swirl by degrees; implode from 1 (pulled inwards) to -1 (bulges outwards)."""
    middle_x, middle_y, radius = (size[0] - 1) / 2, (size[1] - 1) / 2, max(1, min(size)) / 2

    def move(x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        dx, dy = x - middle_x, y - middle_y
        distance = np.sqrt(dx * dx + dy * dy) / radius
        if implode:
            power = np.where(distance < 1, np.sin(np.pi / 2 * np.clip(distance, 1e-4, 1)) ** -implode, 1)
            dx, dy = dx * power, dy * power
        angle = math.radians(swirl) * np.clip(1 - distance, 0, None) ** 2
        cos, sin = np.cos(angle), np.sin(angle)
        return middle_x + dx * cos + dy * sin, middle_y - dx * sin + dy * cos

    return move


def waves(height: float, length: float, phase: float = 0) -> Move:
    return lambda x, y: (x, y + np.sin(x * 2 * math.pi / max(2.0, length) + phase) * height)


def _distort(image: Image.Image, options: dict[str, Any]) -> Image.Image:
    if options["swirl"] or options["implode"]:
        image = warp(image, twirl(image.size, options["swirl"], options["implode"] / 100))
    if options["wave"]:
        image = warp(image, waves(options["wave"] / 100 * image.height * 0.25, max(image.size) * options["wave_length"] / 100))
    return image


# Around the picture ---------------------------------------------------------


def _on(image: Image.Image, color: str) -> Image.Image:
    if image.mode != "RGBA":
        return image
    result = Image.new("RGB", image.size, color)
    result.paste(image, mask=image.getchannel("A"))
    return result


def _cut(image: Image.Image, mask: Image.Image) -> Image.Image:
    image = image.convert("RGBA")
    image.putalpha(ImageChops.multiply(image.getchannel("A"), mask))
    return image


def frame(image: Image.Image, options: dict[str, Any]) -> Image.Image:
    if options["caption"]:
        image = _caption(image, options)
    if options["camera"]:
        image = _camera(image)
    if options["fuzzy"]:
        edge = max(1, round(min(image.size) * options["fuzzy"] / 100 / 2))
        mask = Image.new("L", image.size)
        mask.paste(255, (edge, edge, image.width - edge, image.height - edge))
        image = _cut(image, mask.filter(ImageFilter.GaussianBlur(edge / 2)))
    if options["border"]:
        width = options["border"]
        image = ImageOps.expand(image, width, options["border_color"])
    if options["corners"]:
        radius = min(image.size) * options["corners"] / 100
        large = Image.new("L", (image.width * 4, image.height * 4))
        ImageDraw.Draw(large).rounded_rectangle((0, 0, large.width - 1, large.height - 1), radius * 4, 255)
        image = _cut(image, large.resize(image.size, Image.Resampling.BOX))
    if options["polaroid"]:
        image = _polaroid(image, options["polaroid_angle"])
    if options["reflect"] != "none":
        image = _reflection(image, options)
    if image.width * image.height > edits.MAX_PIXELS:
        raise ProcessingError("The picture would get too large")
    return image


def _caption(image: Image.Image, options: dict[str, Any]) -> Image.Image:
    from tempestedit.operations import layers
    text = layers.text_tile(options["caption"], options["caption_font"], max(6, round(image.height * options["caption_size"] / 100)),
                            options["caption_color"], options["caption_color"], 0, "", round(image.width * 0.94), options["caption_align"])
    margin = round(text.height * 0.15 + image.height * 0.02)
    bar = text.height + 2 * margin
    result = Image.new("RGBA", (image.width, image.height + bar), options["caption_back"])
    above = options["caption_place"] == "top"
    result.paste(image, (0, bar if above else 0))
    free = max(0, image.width - text.width)
    left = {"left": min(free, round(image.width * 0.03)), "center": free // 2, "right": max(0, free - round(image.width * 0.03))}
    result.alpha_composite(text, (left[options["caption_align"]], (0 if above else image.height) + margin))
    return result if image.mode == "RGBA" else result.convert("RGB")


def _camera(image: Image.Image) -> Image.Image:
    """The view through a camera: corners, a cross in the middle and a red dot."""
    from tempestedit.operations import layers
    image = image.copy()
    draw, side = ImageDraw.Draw(image), min(image.size)
    gap, arm, line = round(side * 0.07), round(side * 0.14), max(1, round(side / 120))
    right, bottom = image.width - 1 - gap, image.height - 1 - gap
    for x, y, dx, dy in ((gap, gap, 1, 1), (right, gap, -1, 1), (gap, bottom, 1, -1), (right, bottom, -1, -1)):
        draw.line((x + dx * arm, y, x, y, x, y + dy * arm), "#ffffff", line)
    x, y, arm = image.width // 2, image.height // 2, arm // 2
    draw.line((x - arm, y, x + arm, y), "#ffffff", line)
    draw.line((x, y - arm, x, y + arm), "#ffffff", line)
    dot, left, top = side * 0.025, gap + side * 0.05, gap + side * 0.05
    draw.ellipse((left, top, left + 2 * dot, top + 2 * dot), "#ff2020")
    text = layers.text_tile("REC", "", max(6, round(side * 0.06)), "#ffffff", "#000000", 0, "", image.width)
    layers.put(image, text, (round(left + 3 * dot), round(top + dot - text.height / 2)))
    return image


def _polaroid(image: Image.Image, angle: int) -> Image.Image:
    edge = max(3, round(min(image.size) * 0.06))
    card = Image.new("RGBA", (image.width + 2 * edge, image.height + 4 * edge), "#fafafa")
    card.paste(image.convert("RGBA"), (edge, edge), image.getchannel("A") if image.mode == "RGBA" else None)
    ImageDraw.Draw(card).rectangle((0, 0, card.width - 1, card.height - 1), outline="#d8d8d8")
    card = card.rotate(-angle, Image.Resampling.BICUBIC, expand=True)
    blur = max(2, edge // 3)
    result = Image.new("RGBA", (card.width + 4 * blur, card.height + 4 * blur))
    shade = Image.new("L", result.size)
    shade.paste(card.getchannel("A").point(lambda v: v * 0.55), (2 * blur + blur // 2, 2 * blur + blur))
    result.putalpha(shade.filter(ImageFilter.GaussianBlur(blur)))
    result.alpha_composite(card, (2 * blur, 2 * blur))
    return result


def _reflection(image: Image.Image, options: dict[str, Any]) -> Image.Image:
    side, gap = options["reflect"], options["reflect_gap"]
    quarter = {"bottom": None, "top": Image.Transpose.ROTATE_180, "left": Image.Transpose.ROTATE_90,
               "right": Image.Transpose.ROTATE_270}[side]  # every side is done as the bottom one
    back = {"bottom": None, "top": Image.Transpose.ROTATE_180, "left": Image.Transpose.ROTATE_270,
            "right": Image.Transpose.ROTATE_90}[side]
    image = image.convert("RGBA")
    if quarter is not None:
        image = image.transpose(quarter)
    height = max(1, round(image.height * options["reflect_size"] / 100))
    mirror = image.crop((0, image.height - height, image.width, image.height)).transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    fade = Image.fromarray(np.linspace(255 * options["reflect_opacity"] / 100, 0, height).astype(np.uint8)[:, None], "L")
    result = Image.new("RGBA", (image.width, image.height + gap + height))
    result.paste(image, (0, 0))
    result.paste(_cut(mirror, fade.resize(mirror.size, Image.Resampling.NEAREST)), (0, image.height + gap))
    return result if back is None else result.transpose(back)


def extend(image: Image.Image, options: dict[str, Any]) -> Image.Image:
    """Another canvas size without scaling. It comes before the layers, so they can use the new space."""
    if not (options["canvas_width"] or options["canvas_height"]):
        return image
    size = options["canvas_width"] or image.width, options["canvas_height"] or image.height
    x, y = PLACES[options["canvas_place"]]
    at = round((size[0] - image.width) * x), round((size[1] - image.height) * y)
    result = Image.new("RGBA", size, options["canvas_color"] or (0, 0, 0, 0))
    part = image.convert("RGBA").crop((max(0, -at[0]), max(0, -at[1]), max(0, -at[0]) + size[0], max(0, -at[1]) + size[1]))
    result.alpha_composite(part.crop((0, 0, min(part.width, image.width), min(part.height, image.height))),
                           (max(0, at[0]), max(0, at[1])))
    return result.convert("RGB") if options["canvas_color"] and result.getextrema()[3][0] == 255 else result


def visible_box(image: Image.Image) -> tuple[int, int, int, int] | None:
    """The smallest box with everything that can be seen."""
    if image.mode != "RGBA":
        return 0, 0, image.width, image.height
    return image.getchannel("A").getbbox()
