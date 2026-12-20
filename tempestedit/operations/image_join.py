"""Put several images together, or cut one into pieces."""

from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path
from typing import Any, NamedTuple

from PIL import Image, ImageChops, ImageDraw, ImageOps

from tempestedit.core.detect import IMAGE, FileInfo, detect
from tempestedit.core.errors import ProcessingError
from tempestedit.operations import edits
from tempestedit.operations.base import Context, Operation
from tempestedit.operations.image_convert import OPAQUE, READABLE, TARGETS, encode, open_image, to_rgb

MAX_IMAGES = 100
MAX_TILES = 2000
LAYOUTS = ("row", "column", "grid", "collage")
SHAPES = {"first": 0.0, "1:1": 1.0, "4:3": 4 / 3, "3:4": 3 / 4, "3:2": 3 / 2, "2:3": 2 / 3, "16:9": 16 / 9}
_MAX_SIDE, _MAX_AREA = 16_000, 120_000_000
_DRAFT = 900
_DRAWING = 1500  # pixels of SVG files
_COLLAGE = 2400  # width without a wish


class Place(NamedTuple):
    left: int
    top: int
    width: int
    height: int


def _rows(shapes: list[float], count: int) -> list[list[int]]:
    """Share pictures with these shapes (width / height) among rows of about the same length, in their order."""
    count = min(count, len(shapes))
    goal = sum(shapes) / count
    costs = [0.0] + [math.inf] * len(shapes)  # the best result for the first n pictures in the rows so far
    cuts: list[list[int]] = []
    for _ in range(count):
        line, cut = [math.inf] * (len(shapes) + 1), [0] * (len(shapes) + 1)
        for end in range(1, len(shapes) + 1):
            length = 0.0
            for start in range(end - 1, -1, -1):
                length += shapes[start]
                cost = costs[start] + (length - goal) ** 2
                if cost < line[end]:
                    line[end], cut[end] = cost, start
        costs = line
        cuts.append(cut)
    result, end = [], len(shapes)
    for cut in reversed(cuts):
        result.insert(0, list(range(cut[end], end)))
        end = cut[end]
    return result


def _edges(start: float, parts: list[float], gap: float) -> list[tuple[int, int]]:
    """Start and length of neighbours. Rounding the edges instead of the lengths keeps everything in line."""
    result, at = [], start
    for part in parts:
        result.append((round(at), max(1, round(at + part) - round(at))))
        at += part + gap
    return result


def _columns(count: int, options: dict[str, Any]) -> int:
    return min(count, options["columns"] or math.ceil(math.sqrt(count)))


def _natural(sizes: list[tuple[int, int]], options: dict[str, Any], width: float) -> list[Place]:
    """In a row or column, all pictures keep their size in relation to the others."""
    gap, margin = options["gap"], options["margin"]
    beside = options["layout"] == "row"
    along = 0 if beside else 1
    if beside:
        scale = max(1.0, width - 2 * margin - gap * (len(sizes) - 1)) / sum(size[0] for size in sizes)
    else:
        scale = max(1.0, width - 2 * margin) / max(size[0] for size in sizes)
    deep = max(size[1 - along] for size in sizes) * scale
    places = []
    for (at, length), size in zip(_edges(margin, [size[along] * scale for size in sizes], gap), sizes):
        across = size[1 - along] * scale
        side, thick = round(margin + (deep - across) / 2), max(1, round(across))
        places.append(Place(at, side, length, thick) if beside else Place(side, at, thick, length))
    return places


def _grid(sizes: list[tuple[int, int]], options: dict[str, Any], width: float) -> list[Place]:
    gap, margin, columns = options["gap"], options["margin"], _columns(len(sizes), options)
    cell = max(1.0, (width - 2 * margin - gap * (columns - 1)) / columns)
    high = cell / (SHAPES[options["shape"]] or sizes[0][0] / sizes[0][1])
    across = _edges(margin, [cell] * columns, gap)
    down = _edges(margin, [high] * math.ceil(len(sizes) / columns), gap)
    result = []
    for index in range(len(sizes)):
        (left, wide), (top, tall) = across[index % columns], down[index // columns]
        result.append(Place(left, top, wide, tall))
    return result


def _filled(sizes: list[tuple[int, int]], options: dict[str, Any], width: float) -> list[Place]:
    """Rows that all have the full width. Nothing is cut off."""
    gap, margin = options["gap"], options["margin"]
    shapes = [size[0] / size[1] for size in sizes]
    if options["layout"] == "row":
        rows = [list(range(len(sizes)))]
    elif options["layout"] == "column":
        rows = [[index] for index in range(len(sizes))]
    else:
        rows = _rows(shapes, options["rows"] or max(1, round(math.sqrt(sum(shapes) / 1.4))))
    heights = [max(1.0, width - 2 * margin - gap * (len(row) - 1)) / sum(shapes[index] for index in row) for row in rows]
    result = []
    for row, exact, (top, height) in zip(rows, heights, _edges(margin, heights, gap)):
        result += [Place(left, top, wide, height) for left, wide in _edges(margin, [shapes[index] * exact for index in row], gap)]
    return result


def _own_width(sizes: list[tuple[int, int]], options: dict[str, Any]) -> float:
    """How wide the result is if no picture is enlarged."""
    gap, layout = options["gap"], options["layout"]
    if layout == "row":
        low = min(size[1] for size in sizes)
        inner = sum(size[0] * (low / size[1] if options["equal"] else 1) for size in sizes) + gap * (len(sizes) - 1)
    elif layout == "column":
        inner = (min if options["equal"] else max)(size[0] for size in sizes)
    elif layout == "grid":
        columns = _columns(len(sizes), options)
        inner = min(size[0] for size in sizes) * columns + gap * (columns - 1)
    else:
        inner = min(_COLLAGE, sum(size[0] for size in sizes))
    return inner + 2 * options["margin"]


def arrange(sizes: list[tuple[int, int]], options: dict[str, Any]) -> tuple[tuple[int, int], list[Place]]:
    """The size of the result and the place of every picture."""
    width = float(options["width"] or _own_width(sizes, options))
    kind = _grid if options["layout"] == "grid" else _natural if options["layout"] != "collage" and not options["equal"] else _filled
    for _ in range(30):
        places = kind(sizes, options, width)
        size = round(width), max(place.top + place.height for place in places) + options["margin"]
        factor = min(_MAX_SIDE / max(size), math.sqrt(_MAX_AREA / (size[0] * size[1])))
        if factor >= 1:
            return size, places
        width *= min(0.99, factor)
    raise ProcessingError("The result would be too large")


@lru_cache(maxsize=MAX_IMAGES)
def _draft(path: str, changed: int) -> tuple[Image.Image, tuple[int, int]]:
    """A small version of a picture for previews, and its real size."""
    image = to_rgb(open_image(detect(Path(path)), _DRAWING))
    size = image.size
    image.thumbnail((_DRAFT, _DRAFT))
    return image.convert("RGBA"), size


def combine(options: dict[str, Any], context: Context, draft: bool = False) -> tuple[Image.Image, tuple[int, int]]:
    """The picture with everything, and the size it has when it is not a draft."""
    files = options["files"]
    drafts = []
    for number, path in enumerate(files):
        context.step(0.4 * number / len(files))
        drafts.append(_draft(path, Path(path).stat().st_mtime_ns))
    real, places = arrange([size for _, size in drafts], options)
    scale = min(1.0, 2 * _DRAFT / max(real)) if draft else 1.0
    result = Image.new("RGBA", (max(1, round(real[0] * scale)), max(1, round(real[1] * scale))), options["background"] or (0, 0, 0, 0))
    for number, (path, place) in enumerate(zip(files, places)):
        context.step(0.4 + 0.5 * number / len(files))
        left, top = round(place.left * scale), round(place.top * scale)
        size = max(1, round((place.left + place.width) * scale) - left), max(1, round((place.top + place.height) * scale) - top)
        image = drafts[number][0] if draft else to_rgb(open_image(detect(Path(path)), _DRAWING)).convert("RGBA")
        whole = options["layout"] == "grid" and options["fit"] == "whole"
        image = (ImageOps.contain if whole else ImageOps.fit)(image, size, Image.Resampling.LANCZOS)
        if options["corners"]:
            mask = Image.new("L", (image.width * 2, image.height * 2))  # twice as large for smooth edges
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, mask.width - 1, mask.height - 1), min(mask.size) * options["corners"] / 100, 255)
            image.putalpha(ImageChops.multiply(image.getchannel("A"), mask.resize(image.size, Image.Resampling.LANCZOS)))
        result.alpha_composite(image, (left + (size[0] - image.width) // 2, top + (size[1] - image.height) // 2))
    return result, real


def _target(options: dict[str, Any]) -> dict[str, Any]:
    fmt = options.get("format", "png")
    if fmt not in TARGETS or fmt == "ico":
        raise ProcessingError(f"Images cannot be saved as {fmt}")
    return {"format": fmt, "quality": edits.number(options, "quality", 1, 100, 85), "metadata": False}


def _finished(image: Image.Image, options: dict[str, Any]) -> Image.Image:
    if image.mode == "RGBA" and (options["format"] in OPAQUE or image.getextrema()[3][0] == 255):
        paper = Image.new("RGB", image.size, "white")
        paper.paste(image, mask=image.getchannel("A"))
        return paper
    return image


def _still(info: FileInfo) -> bool:
    return info.kind == IMAGE and info.format in READABLE and not info.animated


class ImageJoin(Operation):
    id = "image.join"
    title = "Combine Images"

    def accepts(self, info: FileInfo) -> bool:
        return _still(info)

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        files = [str(path) for path in options.get("files") or []]
        if len(files) > MAX_IMAGES:
            raise ProcessingError(f"At most {MAX_IMAGES} images can be combined")
        return {"files": files, "layout": edits.choice(options, "layout", LAYOUTS, "row"), "equal": bool(options.get("equal", True)),
                "gap": edits.number(options, "gap", 0, 1000, 0), "margin": edits.number(options, "margin", 0, 1000, 0),
                "columns": edits.number(options, "columns", 0, MAX_IMAGES, 0), "rows": edits.number(options, "rows", 0, MAX_IMAGES, 0),
                "shape": edits.choice(options, "shape", SHAPES, "first"), "fit": edits.choice(options, "fit", ("fill", "whole"), "fill"),
                "corners": edits.number(options, "corners", 0, 50, 0), "width": edits.number(options, "width", 1, _MAX_SIDE, None),
                "background": edits.color(options, "background", "#ffffff") if options.get("background") else "", **_target(options)}

    def summary(self, options: dict[str, Any]) -> str:
        names = {"row": "side by side", "column": "below each other", "grid": "grid", "collage": "collage"}
        return f"{len(options['files'])} images · {names[options['layout']]} · {options['format'].upper()}"

    def name(self, info: FileInfo, options: dict[str, Any]) -> str:
        return f"{info.path.stem} - {'collage' if options['layout'] == 'collage' else 'combined'}"

    def inputs(self, info: FileInfo, options: dict[str, Any]) -> list[Path]:
        return [Path(path) for path in dict.fromkeys(options["files"])] or [info.path]

    def ready(self, options: dict[str, Any]) -> None:
        if len(options["files"]) < 2:
            raise ProcessingError("Choose at least two images")
        for path in options["files"]:
            if not _still(detect(Path(path))):
                raise ProcessingError(f"{Path(path).name} cannot be used here")

    def run(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        self.ready(options)
        image = _finished(combine(options, context)[0], options)
        target = folder / f"result.{options['format']}"
        encode(image, image, options, target)
        return target


class ImageSplit(Operation):
    id = "image.split"
    reusable = True
    title = "Split Image"

    def accepts(self, info: FileInfo) -> bool:
        return _still(info)

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        return {"mode": edits.choice(options, "mode", ("parts", "size"), "parts"),
                "columns": edits.number(options, "columns", 1, 200, 2), "rows": edits.number(options, "rows", 1, 200, 2),
                "width": edits.number(options, "width", 1, 65_500, 500), "height": edits.number(options, "height", 1, 65_500, 500),
                **_target(options)}

    def summary(self, options: dict[str, Any]) -> str:
        if options["mode"] == "parts":
            return f"{options['columns']} × {options['rows']} parts · {options['format'].upper()}"
        return f"{options['width']} × {options['height']} pixels each · {options['format'].upper()}"

    def run(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        image = to_rgb(open_image(info))
        cuts = []
        for side, parts, length in ((image.width, "columns", "width"), (image.height, "rows", "height")):
            if options["mode"] == "size":
                cuts.append([*range(0, side, options[length]), side])
            elif options[parts] > side:
                raise ProcessingError("The image has fewer pixels than that")
            else:
                cuts.append([round(side * index / options[parts]) for index in range(options[parts] + 1)])
        across, down = cuts
        count = (len(across) - 1) * (len(down) - 1)
        if count > MAX_TILES:
            raise ProcessingError(f"This would be {count} files. At most {MAX_TILES} are possible")
        result = folder / "parts"
        result.mkdir()
        digits = len(str(max(len(across), len(down)) - 1))
        for number in range(count):
            context.step(number / count)
            row, column = divmod(number, len(across) - 1)
            part = _finished(image.crop((across[column], down[row], across[column + 1], down[row + 1])), options)
            part.info = {key: value for key, value in image.info.items() if key == "icc_profile"}
            encode(part, part, options, result / f"{info.path.stem} {row + 1:0{digits}}-{column + 1:0{digits}}.{options['format']}")
        return result
