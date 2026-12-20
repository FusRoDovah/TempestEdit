"""Writes finished frames as GIF and all other formats."""

from __future__ import annotations

import io
import math
import re
import zipfile
from functools import lru_cache
from itertools import chain
from pathlib import Path
from typing import Any, Callable, Iterator

import numpy as np
from PIL import GifImagePlugin, Image, ImageChops

from tempestedit.core import media
from tempestedit.core.errors import ProcessingError
from tempestedit.operations import edits

TARGETS = {"gif": "GIF", "webp": "WebP", "apng": "APNG", "avif": "AVIF", "mp4": "MP4", "webm": "WebM", "mov": "MOV",
           "sticker": "WhatsApp sticker", "doorbell": "Doorbell GIF",
           "png-zip": "PNG frames", "jpg-zip": "JPG frames", "webp-zip": "WebP frames", "avif-zip": "AVIF frames",
           "gif-zip": "GIF frames", "bmp-zip": "BMP frames",
           "png-sheet": "PNG sprite sheet", "webp-sheet": "WebP sprite sheet", "jpg-sheet": "JPG sprite sheet",
           "c-array": "C array for displays"}
WITH_QUALITY = {"webp", "avif", "mp4", "webm", "mov", "jpg-zip", "webp-zip", "avif-zip", "webp-sheet", "jpg-sheet"}
OPAQUE = {"mp4", "mov", "jpg-zip", "bmp-zip", "jpg-sheet", "c-array"}
GIFS = {"gif", "doorbell"}
DITHERS = {"floyd": "Floyd-Steinberg", "riemersma": "Riemersma", "none": "None", "bayer2": "Ordered 2 × 2", "bayer3": "Ordered 3 × 3",
           "bayer4": "Ordered 4 × 4", "bayer8": "Ordered 8 × 8", "dots4": "Halftone 4 × 4", "dots6": "Halftone 6 × 6",
           "dots8": "Halftone 8 × 8", "circle5": "Circles 5 × 5", "circle6": "Circles 6 × 6", "circle7": "Circles 7 × 7",
           "checks": "Checks"}
BITMAPS = ("mono", "gray", "color")
BIT_ORDERS = ("horizontal", "vertical", "xbm")
STICKER_SIDE, STICKER_BYTES = 512, 500_000
DOORBELL_SIDE, DOORBELL_BYTES = 240, 1_000_000
_MAX_ARRAY = 8_000_000
_TILE, _MEMORY = 64, 16  # for Riemersma dithering: side of the tiles, errors that are remembered

Step = Callable[[float], None]


class Rendered:
    """The finished frames as files. They are opened one at a time while a format is written."""

    def __init__(self, files: list[Path], durations: list[float], transparent: bool) -> None:
        self.files = files
        self.durations = durations
        self.transparent = transparent

    def images(self, step: Step = lambda _: None, first: int = 0) -> Iterator[Image.Image]:
        mode = "RGBA" if self.transparent else "RGB"
        for number in range(first, len(self.files)):
            step(number / len(self.files))
            with Image.open(self.files[number]) as image:
                yield image.convert(mode)

    def thinned(self, every: int) -> Rendered:
        """Only every nth frame, with the time of the ones that are left out."""
        return Rendered(self.files[::every], [sum(self.durations[i:i + every]) for i in
                                              range(0, len(self.durations), every)], self.transparent)


class _Again:
    """Can be walked through several times, as some Pillow writers do with `append_images`."""

    def __init__(self, start: Callable[[], Iterator[Image.Image]]) -> None:
        self._start = start

    def __iter__(self) -> Iterator[Image.Image]:
        return self._start()


def write(rendered: Rendered, options: dict[str, Any], folder: Path, step: Step) -> Path:
    fmt = options["format"]
    kind, _, group = fmt.partition("-")
    suffix = "zip" if group == "zip" else kind if group == "sheet" else \
        {"apng": "png", "sticker": "webp", "doorbell": "gif", "c-array": "h"}.get(fmt, fmt)
    target = folder / f"result.{suffix}"
    writer = _zip if group == "zip" else _sheet if group == "sheet" else \
        {"gif": _gif, "webp": _webp, "apng": _apng, "avif": _avif, "sticker": _sticker, "doorbell": _doorbell,
         "c-array": _array}.get(fmt, _video)
    writer(rendered, options, target, step)
    return target


def rounded(durations: list[float], unit: int, least: int) -> list[int]:
    """Durations in whole units. Rounding errors are carried over, so the total length stays."""
    result, exact, used = [], 0.0, 0
    for duration in durations:
        exact += duration
        value = max(least, round((exact - used) / unit) * unit)
        used += value
        result.append(value)
    return result


# GIF ------------------------------------------------------------------------


def _pattern(name: str) -> np.ndarray:
    """Thresholds from 0 to 1 for dithering with a repeated pattern."""
    kind, size = name.rstrip("0123456789"), int(re.sub(r"\D", "", name) or 2)
    if kind == "checks":
        ranks = np.array([[0, 1], [1, 0]]) * 2 + 1
        return ranks / 4
    if kind == "bayer":
        if size == 3:
            ranks = np.array([[0, 7, 3], [6, 5, 2], [4, 1, 8]])
        else:
            ranks = np.zeros((1, 1), int)
            while len(ranks) < size:
                ranks = np.block([[4 * ranks, 4 * ranks + 2], [4 * ranks + 3, 4 * ranks + 1]])
    else:
        y, x = np.mgrid[0:size, 0:size] + 0.5
        if kind == "circle":
            value = np.hypot(x - size / 2, y - size / 2)
        else:  # dots on a diagonal grid
            value = np.cos(2 * np.pi * x / size) + np.cos(2 * np.pi * y / size)
        turn = np.arctan2(y - size / 2, x - size / 2) * 1e-3  # a fixed order for equal values
        ranks = np.argsort(np.argsort((value + turn).ravel())).reshape(size, size)
    return (ranks + 0.5) / ranks.size


def _spread(image: Image.Image, pattern: np.ndarray, strength: float) -> Image.Image:
    """Add the pattern to the picture. Rounding to the nearest colour then makes the dots."""
    rows, columns = math.ceil(image.height / len(pattern)), math.ceil(image.width / len(pattern))
    added = np.tile((pattern - 0.5) * strength, (rows, columns))[:image.height, :image.width]
    data = np.asarray(image, dtype=np.float32)
    return Image.fromarray(np.clip(data + (added[..., None] if data.ndim == 3 else added), 0, 255).astype(np.uint8))


@lru_cache(maxsize=1)
def _curve() -> tuple[np.ndarray, np.ndarray]:
    """A Hilbert curve: a way through a square tile that always goes on to a neighbour."""
    steps = np.arange(_TILE * _TILE)
    x, y = np.zeros_like(steps), np.zeros_like(steps)
    side = 1
    while side < _TILE:
        right, up = 1 & (steps // 2), 1 & (steps ^ (steps // 2))
        flip = (up == 0) & (right == 1)
        x, y = np.where(flip, side - 1 - x, x), np.where(flip, side - 1 - y, y)
        x, y = np.where(up == 0, y, x), np.where(up == 0, x, y)
        x, y, steps = x + side * right, y + side * up, steps // 4
        side *= 2
    return x, y


def _turned(tiles: np.ndarray, turn: int, back: bool = False) -> np.ndarray:
    """One of the eight ways to lay a square tile."""
    if back:
        tiles = np.rot90(tiles, -(turn % 4))
        return tiles[::-1] if turn >= 4 else tiles
    return np.rot90(tiles[::-1] if turn >= 4 else tiles, turn % 4)


def _riemersma(data: np.ndarray, colors: np.ndarray, nearest: Callable[[np.ndarray], np.ndarray]) -> np.ndarray:
    """Spreads the errors along a curve, so there are no rows or patterns. Gives the number of the colour
    for every pixel of `data` (height, width, channels). All tiles of the picture are walked at the same time."""
    height, width, channels = data.shape
    down, across = -height % _TILE, -width % _TILE
    tiles = np.pad(data, ((0, down), (0, across), (0, 0)), "edge")
    rows, columns = tiles.shape[0] // _TILE, tiles.shape[1] // _TILE
    tiles = tiles.reshape(rows, _TILE, columns, _TILE, channels).transpose(1, 3, 0, 2, 4).reshape(_TILE, _TILE, -1, channels)
    # Every tile is turned or mirrored at random. Otherwise even areas would show the same pattern again and again.
    chance = np.random.default_rng(1)
    turns = chance.integers(0, 8, rows * columns)
    for turn in range(1, 8):
        tiles[:, :, turns == turn] = _turned(tiles[:, :, turns == turn], turn)
    result = np.zeros((_TILE, _TILE, rows * columns), np.uint8)
    weights = (1 / _MEMORY) ** (np.arange(_MEMORY)[::-1] / (_MEMORY - 1))  # the newest error counts most
    errors = chance.uniform(-8, 8, (_MEMORY, rows * columns, channels)).astype(np.float32)
    for step, (x, y) in enumerate(zip(*_curve())):
        order = np.roll(weights, step % _MEMORY).astype(np.float32)
        here = tiles[y, x]
        wanted = np.clip(here + np.einsum("e,etc->tc", order, errors), 0, 255)
        chosen = nearest(wanted)
        result[y, x] = chosen
        errors[step % _MEMORY] = here - colors[chosen]
    for turn in range(1, 8):
        result[:, :, turns == turn] = _turned(result[:, :, turns == turn], turn, back=True)
    return result.reshape(_TILE, _TILE, rows, columns).transpose(2, 0, 3, 1).reshape(
        rows * _TILE, columns * _TILE)[:height, :width]


def _along_curve(image: Image.Image, palette: Image.Image, table: list[int]) -> Image.Image:
    """`image` in the colours of a palette."""
    # The nearest colour for all colours in steps of 4
    levels = np.arange(64, dtype=np.uint8) * 4 + 2
    cube = np.stack(np.meshgrid(levels, levels, levels, indexing="ij"), axis=-1).reshape(512, 512, 3)
    known = np.asarray(Image.fromarray(cube).quantize(palette=palette, dither=Image.Dither.NONE)).reshape(64, 64, 64)

    def nearest(wanted: np.ndarray) -> np.ndarray:
        red, green, blue = (wanted.astype(np.uint8) >> 2).T
        return known[red, green, blue]

    colors = np.array(table, np.float32).reshape(-1, 3)
    result = Image.fromarray(_riemersma(np.asarray(image, np.float32), colors, nearest), "P")
    result.putpalette(table)
    return result


def _greys(image: Image.Image, count: int) -> np.ndarray:
    """A grey picture in `count` evenly spread shades."""
    factor = 255 / (count - 1)
    return _riemersma(np.asarray(image, np.float32)[..., None], (np.arange(count, dtype=np.float32) * factor)[:, None],
                      lambda wanted: np.round(wanted[:, 0] / factor).astype(np.uint8))


def _palette(rendered: Rendered, colors: int) -> Image.Image:
    """One palette for all frames. Changing palettes would make every frame a full picture."""
    count = min(24, len(rendered.files))
    tiles = []
    for number in range(count):
        with Image.open(rendered.files[number * len(rendered.files) // count]) as image:
            image = image.convert("RGBA")
            # Colours must stay as they are, so nothing is blended here.
            image.thumbnail((240, 240), Image.Resampling.NEAREST)
            tiles.append(image)
    sheet = Image.new("RGB", (max(t.width for t in tiles), sum(t.height for t in tiles)))
    top = 0
    for tile in tiles:
        sheet.paste(tile.convert("RGB"), (0, top), _solid(tile.getchannel("A")))
        top += tile.height
    # The default method loses the colour of small areas if there are few colours.
    return sheet.quantize(colors, method=Image.Quantize.MAXCOVERAGE)


def _solid(alpha: Image.Image) -> Image.Image:
    return alpha.point(lambda value: 255 if value >= 128 else 0)


def _distance(table: list[int]) -> float:
    """How far colours of a palette are apart. A pattern must be as strong as that, but not stronger."""
    colors = np.unique(np.array(table, dtype=np.int16).reshape(-1, 3), axis=0)
    if len(colors) < 2:
        return 0
    distances = np.abs(colors[:, None] - colors[None]).max(axis=2)
    np.fill_diagonal(distances, 999)
    return min(255.0, 1.5 * float(np.median(distances.min(axis=1))))


def _table(palette: Image.Image, colors: int) -> list[int]:
    """The colours with one more at the end, which is used for transparency."""
    table = (palette.getpalette() or [])[:3 * colors]
    return table + [0] * (3 * (colors + 1) - len(table))


def _gif_frames(rendered: Rendered, options: dict[str, Any], step: Step) -> Iterator[Image.Image]:
    """Frames in palette colours. The index after the last colour is transparent.

    Pixels that changed less than allowed keep the value that is already on the screen. Besides
    the file size, this stops the dithering pattern from flickering in still areas.
    """
    clear = options["colors"]
    own = options["palette"] == "frame"
    palette = None if own else _palette(rendered, clear)
    table = [] if palette is None else _table(palette, clear)
    method = Image.Dither.FLOYDSTEINBERG if options["dither"] == "floyd" else Image.Dither.NONE
    pattern = None if options["dither"] in ("floyd", "none", "riemersma") else _pattern(options["dither"])
    strength = _distance(table[:-3])
    tolerance = round(options["lossy"] * 0.5)
    shown: tuple[Image.Image, Image.Image] | None = None  # original colours, palette colours
    for image in rendered.images(step):
        alpha = image.getchannel("A") if image.mode == "RGBA" else None
        colors = image.convert("RGB")
        if own:
            palette = colors.quantize(clear, method=Image.Quantize.MAXCOVERAGE)
            table = _table(palette, clear)
            strength = _distance(table[:-3])
        ready = colors if pattern is None else _spread(colors, pattern, strength)
        if options["dither"] == "riemersma":
            frame = _along_curve(colors, palette, table)
        else:
            frame = ready.quantize(palette=palette, dither=method)
        if shown and not own:
            parts = ImageChops.difference(colors, shown[0]).split()
            change = ImageChops.lighter(ImageChops.lighter(parts[0], parts[1]), parts[2])
            changed = change.point(lambda value: 255 if value > tolerance else 0)
            colors = Image.composite(colors, shown[0], changed)
            previous = shown[1].copy()
            previous.paste(frame, mask=changed)
            frame = previous
        shown = colors, frame
        frame = frame.copy()
        if alpha:
            frame.paste(clear, mask=alpha.point(lambda value: 255 if value < 128 else 0))
        frame.putpalette(table)
        frame.info = {}
        yield frame


def _gif(rendered: Rendered, options: dict[str, Any], target: Path, step: Step) -> None:
    frames = _gif_frames(rendered, options, step)
    durations = rounded(rendered.durations, 10, 20)
    first = next(frames)
    if options["full"]:
        _full_gif(first, frames, durations, rendered.transparent, options, target)
        return
    # The format counts repetitions; a file without this entry plays once.
    extra = {} if options["loops"] == 1 else {"loop": max(0, options["loops"] - 1)}
    # `optimize` leaves unchanged pixels out, but loses transparency that is part of the picture.
    first.save(target, "GIF", save_all=True, append_images=frames, optimize=not rendered.transparent,
               duration=durations, transparency=options["colors"],
               disposal=2 if rendered.transparent else 1, **extra)


def _full_gif(first: Image.Image, rest: Iterator[Image.Image], durations: list[int], transparent: bool,
              options: dict[str, Any], target: Path) -> None:
    """Every frame as a complete picture. Larger, but simple programs and displays can show it."""
    with target.open("wb") as file:
        # Every frame has its own table of colours, so there is none for the whole file.
        file.write(b"GIF89a" + first.width.to_bytes(2, "little") + first.height.to_bytes(2, "little") + b"\x70\0\0")
        if options["loops"] != 1:
            file.write(b"\x21\xff\x0bNETSCAPE2.0\x03\x01" + max(0, options["loops"] - 1).to_bytes(2, "little") + b"\0")
        for frame, duration in zip(chain([first], rest), durations):
            _full_frame(file, frame, duration, transparent, options)
        file.write(b";")


def _full_frame(file: Any, frame: Image.Image, duration: int, transparent: bool, options: dict[str, Any]) -> None:
    extra = {"transparency": options["colors"]} if transparent else {}
    for part in GifImagePlugin.getdata(frame, (0, 0), duration=duration, disposal=2 if transparent else 1,
                                       include_color_table=True, **extra):
        file.write(part)


def _doorbell(rendered: Rendered, options: dict[str, Any], target: Path, step: Step) -> None:
    """Doorbells only take small files, so frames are left out until the size is right."""
    for every in range(1, 21):
        _gif(rendered.thinned(every), options, target, step)
        if target.stat().st_size <= DOORBELL_BYTES:
            return
    raise ProcessingError("This animation does not fit into 1 MB. Make it shorter")


# Other animated formats -------------------------------------------------------


def _pillow(rendered: Rendered, target: Path, fmt: str, step: Step, **extra: Any) -> None:
    first = next(rendered.images())
    rest = _Again(lambda: rendered.images(step, first=1))
    first.save(target, fmt, save_all=True, append_images=rest,
               duration=rounded(rendered.durations, 1, 10), **extra)


def _webp(rendered: Rendered, options: dict[str, Any], target: Path, step: Step) -> None:
    _pillow(rendered, target, "WEBP", step, quality=options["quality"], method=4,
            lossless=options["quality"] == 100, loop=options["loops"])


def _sticker(rendered: Rendered, options: dict[str, Any], target: Path, step: Step) -> None:
    """WhatsApp refuses stickers above 500 KB, so quality and then frames are reduced."""
    for quality, every in ((80, 1), (55, 1), (30, 1), (30, 2), (15, 2), (15, 3), (5, 4), (5, 8)):
        _pillow(rendered.thinned(every), target, "WEBP", step, quality=quality, method=6, loop=0)
        if target.stat().st_size <= STICKER_BYTES:
            return
    raise ProcessingError("This animation does not fit into 500 KB. Make it shorter")


def _apng(rendered: Rendered, options: dict[str, Any], target: Path, step: Step) -> None:
    _pillow(rendered, target, "PNG", step, loop=options["loops"])


def _avif(rendered: Rendered, options: dict[str, Any], target: Path, step: Step) -> None:
    _pillow(rendered, target, "AVIF", step, quality=options["quality"], speed=7)


def _video(rendered: Rendered, options: dict[str, Any], target: Path, step: Step) -> None:
    durations = rounded(rendered.durations, 1, 10)
    lines = ["ffconcat version 1.0"]
    # Players derive the end from the last picture, so the last frame is repeated for its final
    # millisecond. Otherwise its duration would be lost.
    entries = [*zip(rendered.files, [*durations[:-1], durations[-1] - 1]), (rendered.files[-1], 1)]
    for file, duration in entries:
        lines += [f"file '{file.name}'", "option framerate 1000", f"duration {duration / 1000:.3f}"]
    script = rendered.files[0].parent / "list.ffconcat"
    script.write_text("\n".join(lines), encoding="utf-8")
    quality = options["quality"]
    if options["format"] != "webm":
        # B-frames would shift the times of frames that are shown for different lengths.
        codec = ["-c:v", "libx264", "-preset", "medium", "-bf", "0", "-crf",
                 str(round(40 - 0.26 * quality)), "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
    else:
        codec = ["-c:v", "libvpx-vp9", "-crf", str(round(60 - 0.45 * quality)), "-b:v", "0",
                 "-row-mt", "1", "-cpu-used", "3",
                 "-pix_fmt", "yuva420p" if rendered.transparent else "yuv420p"]
    total = sum(durations) / 1000
    # These formats need even sides, and the colour matrix every player expects.
    layout = "format=rgba," if rendered.transparent else ""
    media.run(["-f", "concat", "-safe", "0", "-i", str(script),
               "-vf", f"{layout}pad=ceil(iw/2)*2:ceil(ih/2)*2:color=black@0,"
               "scale=out_color_matrix=bt709:out_range=tv",
               "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
               "-fps_mode", "vfr", *codec, str(target)], total, step)


# Single pictures ----------------------------------------------------------------


def _save(image: Image.Image, file: Any, kind: str, options: dict[str, Any]) -> None:
    extra = {"jpg": {"quality": options["quality"], "optimize": True}, "webp": {"quality": options["quality"]},
             "avif": {"quality": options["quality"]}}.get(kind, {})
    image.save(file, "JPEG" if kind == "jpg" else kind.upper(), **extra)


def _zip(rendered: Rendered, options: dict[str, Any], target: Path, step: Step) -> None:
    kind = options["format"].removesuffix("-zip")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_STORED) as archive:
        for number, image in enumerate(rendered.images(step), 1):
            buffer = io.BytesIO()  # some writers have to go back in the file
            _save(image, buffer, kind, options)
            archive.writestr(f"frame_{number:04}.{kind}", buffer.getvalue())


def _sheet(rendered: Rendered, options: dict[str, Any], target: Path, step: Step) -> None:
    """All frames in one picture, in rows from left to right."""
    count, gap = len(rendered.files), options["sheet_gap"]
    columns = min(count, options["sheet_columns"] or math.ceil(math.sqrt(count)))
    rows, edge = math.ceil(count / columns), gap if options["sheet_edge"] else 0
    first = next(rendered.images())
    size = columns * (first.width + gap) - gap + 2 * edge, rows * (first.height + gap) - gap + 2 * edge
    if size[0] * size[1] > edits.MAX_PIXELS or (target.suffix == ".webp" and max(size) > 16_383) or max(size) > 65_500:
        raise ProcessingError(f"The sheet would have {size[0]} × {size[1]} pixels. Make the frames smaller")
    sheet = Image.new(first.mode if target.suffix != ".jpg" else "RGB", size,
                      (0, 0, 0, 0) if first.mode == "RGBA" else options["background"])
    for number, image in enumerate(rendered.images(step)):
        row, column = divmod(number, columns)
        sheet.paste(image, (edge + column * (image.width + gap), edge + row * (image.height + gap)))
    _save(sheet, target, target.suffix[1:], options)


def _packed(image: Image.Image, options: dict[str, Any]) -> bytes:
    """One frame in the memory layout of small displays."""
    mode, dither = options["bitmap"], options["dither"]
    if mode == "color":  # RGB565, high byte first
        data = np.asarray(image.convert("RGB"), dtype=np.uint16)
        return ((data[..., 0] >> 3 << 11) | (data[..., 1] >> 2 << 5) | (data[..., 2] >> 3)).astype(">u2").tobytes()
    grey = image.convert("L")
    if mode == "gray":
        if dither not in ("none", "floyd", "riemersma"):
            grey = _spread(grey, _pattern(dither), 17)
        data = _greys(grey, 16) if dither == "riemersma" else np.round(np.asarray(grey, dtype=np.float32) / 17).astype(np.uint8)
        data = np.pad(data, ((0, 0), (0, data.shape[1] % 2)))
        return (data[:, ::2] << 4 | data[:, 1::2]).tobytes()
    moved = grey.point(lambda value: min(255, max(0, value + 128 - round(options["threshold"] * 2.56))))
    if dither == "floyd":
        data = np.asarray(moved.convert("1"))
    elif dither == "riemersma":
        data = _greys(moved, 2) == 1
    else:
        data = np.asarray(moved if dither == "none" else _spread(moved, _pattern(dither), 255)) >= 128
    if options["bit_order"] == "vertical":  # bytes stand upright, in strips of eight rows
        data = np.pad(data, ((0, -data.shape[0] % 8), (0, 0)))
        return np.packbits(data.reshape(-1, 8, data.shape[1]), axis=1, bitorder="little").tobytes()
    return np.packbits(data, axis=1, bitorder="little" if options["bit_order"] == "xbm" else "big").tobytes()


def _array(rendered: Rendered, options: dict[str, Any], target: Path, step: Step) -> None:
    durations = rounded(rendered.durations, 1, 1)
    with target.open("w", encoding="ascii", newline="\n") as file:
        for number, image in enumerate(rendered.images(step)):
            data = _packed(image, options)
            if number == 0:
                if len(data) * len(durations) > _MAX_ARRAY:
                    raise ProcessingError("This is too much data for a display. Make the animation smaller")
                layout = {"mono": f"1 bit per pixel, {options['bit_order']}", "gray": "4 bits per pixel",
                          "color": "RGB565, high byte first"}[options["bitmap"]]
                file.write(f"// {image.width} x {image.height}, {len(durations)} frames, {layout}\n#pragma once\n"
                           "#include <stdint.h>\n#ifdef __AVR__\n#include <avr/pgmspace.h>\n#endif\n"
                           "#ifndef PROGMEM\n#define PROGMEM\n#endif\n\n"
                           f"#define ANIM_WIDTH {image.width}\n#define ANIM_HEIGHT {image.height}\n"
                           f"#define ANIM_FRAMES {len(durations)}\n\n"
                           f"const uint16_t anim_delays[ANIM_FRAMES] PROGMEM = {{{', '.join(map(str, durations))}}};\n\n"
                           f"const uint8_t anim_frames[ANIM_FRAMES][{len(data)}] PROGMEM = {{\n")
            lines = (", ".join(f"0x{value:02x}" for value in data[i:i + 16]) for i in range(0, len(data), 16))
            file.write("  {\n    " + ",\n    ".join(lines) + "\n  },\n")
        file.write("};\n")
