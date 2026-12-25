"""Things on top of a picture: texts, counters, other images or animations, and hidden areas.

Positions and sizes are parts of the picture, so one recipe fits files of every size. In animations a
layer can be limited to some frames, and texts can move.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Callable

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from tempestedit.core.errors import ProcessingError
from tempestedit.operations import brush, edits
from tempestedit.system import fonts, inpaint

KINDS = ("text", "image", "area", "paint")
MOVES = ("none", "left", "right", "up", "down", "type", "fade", "blink")
METHODS = ("pixelate", "blur", "solid", "erase", "remove")
MAX_LAYERS = 50
_DEFAULT_FONTS = ("seguisb.ttf", "segoeui.ttf", "arial.ttf", "/system/fonts/Roboto-Regular.ttf")
_text_lock = threading.Lock()  # fonts are shared, and FreeType does not allow that at the same time


@dataclass(frozen=True)
class Moment:
    """Which frame of the animation is drawn. A still image is a single frame."""
    number: int = 1
    count: int = 1
    time: float = 0.0  # ms since the beginning
    total: float = 0.0
    starts: tuple[float, ...] = (0.0,)  # when every frame begins

    def span(self, layer: dict[str, Any]) -> tuple[float, float]:
        """When a layer appears and disappears."""
        first, last = min(layer["first"], self.count), min(layer["last"] or self.count, self.count)
        return self.starts[first - 1], self.starts[last] if last < self.count else self.total


# Frames of an image layer: (pictures by index, durations)
Reel = tuple[Callable[[int], Image.Image], list[float]]


def clean(options: dict[str, Any]) -> list[dict[str, Any]]:
    given = options.get("layers") or []
    if len(given) > MAX_LAYERS:
        raise ProcessingError(f"At most {MAX_LAYERS} layers are possible")
    return [_clean(layer) for layer in given]


def _clean(layer: dict[str, Any]) -> dict[str, Any]:
    def part(key: str, default: float) -> float:
        try:
            return min(2.0, max(-1.0, float(layer.get(key, default))))
        except (TypeError, ValueError):
            raise ProcessingError("The position of a layer is not valid") from None

    kind = edits.choice(layer, "kind", KINDS, "text")
    result: dict[str, Any] = {"kind": kind, "first": edits.number(layer, "first", 1, 100_000, 1),
                              "last": edits.number(layer, "last", 0, 100_000, 0)}
    if result["last"] and result["last"] < result["first"]:
        raise ProcessingError("The last frame of a layer is before its first one")
    if kind in ("area", "paint"):
        result |= {"method": edits.choice(layer, "method", METHODS, "pixelate" if kind == "area" else "remove"),
                   "strength": edits.number(layer, "strength", 1, 100, 30), "color": edits.color(layer, "color", "#000000")}
    if kind == "paint":
        return {**result, "strokes": brush.clean(layer.get("strokes"))}
    if kind == "area":
        box = [min(1.0, max(0.0, float(value))) for value in layer.get("box") or (0.3, 0.3, 0.7, 0.7)]
        if len(box) != 4 or box[2] <= box[0] or box[3] <= box[1]:
            raise ProcessingError("A hidden area is empty")
        return {**result, "box": box}
    result |= {"x": part("x", 0.5), "y": part("y", 0.85 if kind == "text" else 0.5),
               "opacity": edits.number(layer, "opacity", 1, 100, 100), "angle": edits.number(layer, "angle", -180, 180, 0)}
    if kind == "image":
        if not layer.get("path"):
            raise ProcessingError("Choose a file for the image layer")
        return {**result, "path": str(layer["path"]), "size": edits.number(layer, "size", 1, 400, 30),
                "repeat": bool(layer.get("repeat", True))}
    return {**result, "text": str(layer.get("text") or "")[:500], "font": str(layer.get("font") or ""),
            "size": edits.number(layer, "size", 1, 100, 10), "color": edits.color(layer, "color", "#ffffff"),
            "outline": edits.number(layer, "outline", 0, 100, 30), "outline_color": edits.color(layer, "outline_color", "#000000"),
            "back": edits.color(layer, "back", "#000000") if layer.get("back") else "",
            "move": edits.choice(layer, "move", MOVES, "none")}


def summary(layers: list[dict[str, Any]]) -> list[str]:
    parts = []
    for kind, one, many in (("text", "text", "texts"), ("image", "image on top", "images on top"),
                            ("area", "hidden area", "hidden areas"), ("removed", "object removed", "objects removed")):
        if count := sum(("removed" if layer.get("method") == "remove" else "area" if layer["kind"] == "paint" else layer["kind"]) == kind
                        for layer in layers):
            parts.append(one if count == 1 else f"{count} {many}")
    return parts


def needs_model(layers: list[dict[str, Any]]) -> bool:
    """Whether the AI model has something to do."""
    return any(layer.get("method") == "remove" and (layer["kind"] == "area" or layer["strokes"]) for layer in layers)


def prepare(layers: list[dict[str, Any]], step: Callable[[float], None]) -> None:
    """Get the AI model if it is needed for the first time."""
    if needs_model(layers) and not inpaint.ready():
        inpaint.installer.ensure(step)


def changes_with_time(layers: list[dict[str, Any]]) -> bool:
    return any(layer["first"] > 1 or layer["last"] or layer["kind"] == "image"
               or (layer["kind"] == "text" and (layer["move"] != "none" or "{" in layer["text"])) for layer in layers)


# Text ---------------------------------------------------------------------


@lru_cache(maxsize=64)
def _font(name: str, size: int) -> Any:
    for file in ([fonts.locate(name)] if name else []) + list(_DEFAULT_FONTS):
        try:
            if file:
                return ImageFont.truetype(file, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


@lru_cache(maxsize=64)
def text_tile(text: str, font: str, size: int, color: str, outline_color: str, outline: int, back: str,
              width: int, align: str = "center") -> Image.Image:
    """A text as a picture that is as large as necessary. Long lines are broken at `width`."""
    with _text_lock:
        face = _font(font, size)
        border = round(size * outline / 300) or (1 if outline else 0)
        wrapped = edits.wrap(text, face, max(size, width - 2 * border))
        ruler = ImageDraw.Draw(Image.new("L", (1, 1)))
        left, top, right, bottom = ruler.multiline_textbbox((0, 0), wrapped, face, stroke_width=border, align=align)
        edge = round(size * 0.25) if back else 0
        # Transparent pixels have the colour of what is beside them. Otherwise edges would look dirty.
        tile = Image.new("RGBA", (max(1, round(right - left)) + 2 * edge, max(1, round(bottom - top)) + 2 * edge),
                         back or (outline_color if border else color) + "00")
        draw = ImageDraw.Draw(tile)
        if back:
            tile.paste((0, 0, 0, 0), (0, 0, *tile.size))
            draw.rounded_rectangle((0, 0, tile.width - 1, tile.height - 1), edge * 0.8, back)
        draw.multiline_text((edge - left, edge - top), wrapped, color, face, stroke_width=border, align=align,
                            stroke_fill=outline_color, embedded_color=True)
        return tile


def _words(layer: dict[str, Any], moment: Moment) -> str:
    """The text with its placeholders filled in."""
    seconds, left = moment.time / 1000, (moment.total - moment.time) / 1000
    text = layer["text"]
    for name, value in (("{time}", f"{seconds:.1f}"), ("{seconds}", str(int(seconds))), ("{left}", f"{max(0.0, left):.1f}"),
                        ("{frame}", str(moment.number)), ("{frames}", str(moment.count))):
        text = text.replace(name, value)
    return text


# Drawing ------------------------------------------------------------------


def put(image: Image.Image, tile: Image.Image, at: tuple[int, int]) -> None:
    """Draw a picture with transparency, also if it reaches over the edge."""
    left, top = max(0, -at[0]), max(0, -at[1])
    right, bottom = min(tile.width, image.width - at[0]), min(tile.height, image.height - at[1])
    if right <= left or bottom <= top:
        return
    part, spot = tile.crop((left, top, right, bottom)), (at[0] + left, at[1] + top)
    if image.mode == "RGBA":
        image.alpha_composite(part, spot)
    else:
        image.paste(part, spot, part.getchannel("A"))


def _faded(tile: Image.Image, amount: float) -> Image.Image:
    if amount >= 1:
        return tile
    tile = tile.copy()
    tile.putalpha(tile.getchannel("A").point(lambda value: round(value * max(0.0, amount))))
    return tile


def _tile(layer: dict[str, Any], size: tuple[int, int], moment: Moment, reel: Reel | None
          ) -> tuple[Image.Image, tuple[int, int]] | None:
    """The picture of a text or image layer at this moment, and its upper left corner."""
    start, end = moment.span(layer)
    progress = (moment.time - start) / max(1.0, end - start)
    opacity = layer["opacity"] / 100
    if layer["kind"] == "image":
        if not reel:
            return None
        pictures, durations = reel
        index, time = 0, moment.time - start
        if layer["repeat"]:
            time %= max(1.0, sum(durations))
        while index < len(durations) - 1 and time >= durations[index]:
            time -= durations[index]
            index += 1
        picture = pictures(index)
        width = max(1, round(size[0] * layer["size"] / 100))
        tile = picture.resize((width, max(1, round(picture.height * width / picture.width))), Image.Resampling.LANCZOS)
        move = "none"
    else:
        text, move = _words(layer, moment), layer["move"]
        if move == "type":  # finished after four fifths, so that it can be read
            text = text[:max(1, round(len(text) * min(1.0, progress / 0.8)))]
        if not text.strip() or (move == "blink" and int((moment.time - start) / 400) % 2):
            return None
        tile = text_tile(text, layer["font"], max(6, round(size[1] * layer["size"] / 100)), layer["color"],
                         layer["outline_color"], layer["outline"], layer["back"],
                         10 ** 6 if move in ("left", "right") else round(size[0] * 0.96))
        if move == "fade":
            opacity *= min(1.0, progress * 4, (1 - progress) * 4)
    if layer["angle"]:
        tile = tile.rotate(-layer["angle"], Image.Resampling.BICUBIC, expand=True)
    x, y = layer["x"] * size[0] - tile.width / 2, layer["y"] * size[1] - tile.height / 2
    if move in ("left", "right"):
        along = progress if move == "right" else 1 - progress
        x = along * (size[0] + tile.width) - tile.width
    elif move in ("up", "down"):
        along = progress if move == "down" else 1 - progress
        y = along * (size[1] + tile.height) - tile.height
    return _faded(tile, opacity), (round(x), round(y))


def _hide(image: Image.Image, layer: dict[str, Any]) -> Image.Image:
    if layer["kind"] == "paint":
        shape = brush.mask(layer["strokes"], image.size)
        if not (box := shape.getbbox()):
            return image
    else:
        shape = None
        left, top, right, bottom = layer["box"]
        box = int(left * image.width), int(top * image.height), \
            max(int(left * image.width) + 1, round(right * image.width)), max(int(top * image.height) + 1, round(bottom * image.height))
    if layer["method"] == "remove" or (shape and layer["method"] == "erase"):
        if not shape:
            shape = Image.new("L", image.size)
            shape.paste(255, box)
        return (inpaint.fill if layer["method"] == "remove" else inpaint.smooth)(image, shape)
    part, strength = image.crop(box), layer["strength"]
    if layer["method"] == "solid":
        part = Image.new(image.mode, part.size, layer["color"])
    elif layer["method"] == "pixelate":
        cell = max(2, round(min(image.size) * strength / 500))
        small = part.resize((max(1, round(part.width / cell)), max(1, round(part.height / cell))), Image.Resampling.BOX)
        part = small.resize(part.size, Image.Resampling.NEAREST)
    elif layer["method"] == "blur":
        part = part.filter(ImageFilter.GaussianBlur(max(1.0, min(image.size) * strength / 800)))
    else:
        part = _erase(image, box)
    image = image.copy()
    image.paste(part, box[:2], shape.crop(box) if shape else None)
    return image


def _erase(image: Image.Image, box: tuple[int, int, int, int]) -> Image.Image:
    """Fill a box from the pixels around it. Good for logos on even backgrounds."""
    data = np.asarray(image, dtype=np.float32)
    left, top, right, bottom = box
    height, width = bottom - top, right - left
    sides = []  # (colours along one side, distance of every pixel to it)
    y, x = np.mgrid[0:height, 0:width].astype(np.float32)
    if top > 0:
        sides.append((np.broadcast_to(data[top - 1, left:right][None], (height, width, data.shape[2])), y + 1))
    if bottom < image.height:
        sides.append((np.broadcast_to(data[bottom, left:right][None], (height, width, data.shape[2])), height - y))
    if left > 0:
        sides.append((np.broadcast_to(data[top:bottom, left - 1][:, None], (height, width, data.shape[2])), x + 1))
    if right < image.width:
        sides.append((np.broadcast_to(data[top:bottom, right][:, None], (height, width, data.shape[2])), width - x))
    if not sides:
        return image.crop(box)
    weights = [1 / distance for _, distance in sides]
    filled = sum(colors * weight[..., None] for (colors, _), weight in zip(sides, weights)) / sum(weights)[..., None]
    return Image.fromarray(np.clip(filled + 0.5, 0, 255).astype(np.uint8), image.mode)


def _shown(layer: dict[str, Any], moment: Moment) -> bool:
    return layer["first"] <= moment.number <= (layer["last"] or moment.count)


def draw(image: Image.Image, layers: list[dict[str, Any]], moment: Moment = Moment(),
         reels: dict[str, Reel] | None = None) -> Image.Image:
    if not layers:
        return image
    image = image.copy()
    for layer in layers:
        if not _shown(layer, moment):
            continue
        if layer["kind"] in ("area", "paint"):
            image = _hide(image, layer)
            continue
        if made := _tile(layer, image.size, moment, (reels or {}).get(layer.get("path", ""))):
            put(image, *made)
    return image


def boxes(size: tuple[int, int], layers: list[dict[str, Any]], moment: Moment = Moment(),
          reels: dict[str, Reel] | None = None) -> list[list[float] | None]:
    """Where every layer is, in parts of the picture, for the handles in the user interface."""
    result: list[list[float] | None] = []
    for layer in layers:
        if not _shown(layer, moment) or layer["kind"] == "paint":
            result.append(None)
        elif layer["kind"] == "area":
            result.append(layer["box"])
        elif made := _tile(layer, size, moment, (reels or {}).get(layer.get("path", ""))):
            tile, (x, y) = made
            result.append([x / size[0], y / size[1], (x + tile.width) / size[0], (y + tile.height) / size[1]])
        else:
            result.append(None)
    return result
