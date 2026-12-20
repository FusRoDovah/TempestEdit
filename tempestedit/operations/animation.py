"""The animation engine: builds every animated format from a list of frames.

The options are a complete recipe: which files the frames come from, their order and durations, and
all changes. That makes every export repeatable and keeps the editor free of hidden state.
"""

from __future__ import annotations

import math
from contextlib import ExitStack
from pathlib import Path
from typing import Any, NamedTuple

from PIL import Image, ImageChops, ImageDraw

from tempestedit.core import paths
from tempestedit.core.detect import IMAGE, VIDEO, FileInfo
from tempestedit.core.errors import ProcessingError
from tempestedit.core.frames import MAX_FRAMES, Clip, Frames, FrameStore, Grid, Join
from tempestedit.operations import animation_write as writing
from tempestedit.operations import edits, effects, layers, motion
from tempestedit.operations.animation_write import GIFS, OPAQUE, TARGETS, WITH_QUALITY, Rendered
from tempestedit.operations.base import Context, Operation
from tempestedit.operations.image_convert import READABLE

_MAX_SOURCES = 500
_MAX_OUTPUT = 10_000  # frames after repeating and crossfading
_MIN_MS, _MAX_MS = 10.0, 60_000.0
TRANSITIONS = {"fade": "crossfade", "push-left": "push", "push-right": "push", "push-up": "push", "push-down": "push",
               "slide-left": "slide", "slide-right": "slide", "slide-up": "slide", "slide-down": "slide",
               "wipe-left": "wipe", "wipe-right": "wipe", "wipe-up": "wipe", "wipe-down": "wipe", "circle": "circle"}
MIXED = ("fit", "fill", "stretch", "original")  # frames that are not as large as the first one

store = FrameStore(paths.temp_dir() / "frames")


def _seconds(value: Any, default: float | None) -> float | None:
    if value in (None, ""):
        return default
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise ProcessingError("Start and end must be numbers") from None
    if not 0 <= result < 1e6:
        raise ProcessingError("Start and end must not be negative")
    return result


def _clean_grid(grid: dict[str, Any]) -> dict[str, Any]:
    return {"by_size": bool(grid.get("by_size")), "x": edits.number(grid, "x", 1, 20_000, 4),
            "y": edits.number(grid, "y", 1, 20_000, 4),
            **{key: edits.number(grid, key, 0, 20_000, 0) for key in ("left", "top", "gap_x", "gap_y")}}


def _clean_join(join: dict[str, Any]) -> dict[str, Any]:
    files = [str(file) for file in join.get("files") or []]
    if not 2 <= len(files) <= 16:
        raise ProcessingError("Choose 2 to 16 files to put side by side")
    return {"files": files, "layout": edits.choice(join, "layout", ("row", "column", "grid"), "row"),
            "gap": edits.number(join, "gap", 0, 500, 0), "equal": bool(join.get("equal", True))}


def clean_clip(given: dict[str, Any]) -> dict[str, Any]:
    return {"path": str(given["path"]) if given.get("path") else None,
            "start": _seconds(given.get("start"), 0.0), "end": _seconds(given.get("end"), None),
            "fps": edits.number(given, "fps", 1, 60, 12),
            "grid": _clean_grid(given["grid"]) if given.get("grid") else None,
            "join": _clean_join(given["join"]) if given.get("join") else None}


def to_clip(clip: dict[str, Any], source: Path) -> Clip:
    """A clip without a path means the file the job runs on."""
    join = clip["join"]
    return Clip(Path(clip["path"]) if clip["path"] else source, clip["start"], clip["end"], clip["fps"],
                Grid(**clip["grid"]) if clip["grid"] else None,
                Join(**{**join, "files": tuple(map(Path, join["files"]))}) if join else None)


def _clean_frames(frames: Any, clips: int) -> list[list[Any]] | None:
    """[clip, frame in the clip, duration in ms] for every frame; None means all frames."""
    if frames is None:
        return None
    if not frames:
        raise ProcessingError("There are no frames left")
    if len(frames) > MAX_FRAMES:
        raise ProcessingError(f"At most {MAX_FRAMES} frames are possible")
    result = []
    for clip, index, duration in frames:
        if not 0 <= int(clip) < clips or int(index) < 0:
            raise ProcessingError("A frame belongs to an unknown file")
        result.append([int(clip), int(index), min(_MAX_MS, max(_MIN_MS, float(duration)))])
    return result


def _old_names(options: dict[str, Any]) -> dict[str, Any]:
    """History entries of version 0.4 and older."""
    options = dict(options)
    if isinstance(options.get("dither"), bool):
        options["dither"] = "floyd" if options["dither"] else "none"
    if "loops" not in options and options.get("forever") is False:
        options["loops"] = 1
    return options


class Animation(Operation):
    id = "animation"
    reusable = True
    only_here = ("clips", "frames")
    title = "Create animation"

    def accepts(self, info: FileInfo) -> bool:
        return info.kind == VIDEO or (info.kind == IMAGE and info.format in READABLE)

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        options = _old_names(options)

        def number(key: str, low: int, high: int, default: int) -> Any:
            return edits.number(options, key, low, high, default)

        clips = [clean_clip(clip) for clip in options.get("clips") or [{}]]
        if len(clips) > _MAX_SOURCES:
            raise ProcessingError(f"At most {_MAX_SOURCES} files can be combined")
        fmt = edits.choice(options, "format", TARGETS, "gif")
        if fmt in ("sticker", "doorbell"):  # these places only take one size
            side = writing.STICKER_SIDE if fmt == "sticker" else writing.DOORBELL_SIDE
            options |= {"resize": "exact", "width": side, "height": side,
                        "exact_mode": "pad" if fmt == "sticker" else "crop"}
        return {
            **edits.clean(options), **effects.clean(options), **motion.clean(options),
            "layers": layers.clean(options),
            "format": fmt, "quality": number("quality", 1, 100, 80),
            "colors": number("colors", 2, 255, 255),
            "dither": edits.choice(options, "dither", writing.DITHERS, "floyd"),
            "palette": edits.choice(options, "palette", ("shared", "frame"), "shared"),
            "lossy": number("lossy", 0, 100, 0), "full": bool(options.get("full")),
            "dedupe": bool(options.get("dedupe")), "dedupe_fuzz": number("dedupe_fuzz", 0, 100, 0),
            "speed": number("speed", 10, 1000, 100),
            # 0 uses the speed. A key "length" would be a problem: pywebview takes such objects for lists.
            "total_ms": number("total_ms", 0, 3_600_000, 0),
            "every": number("every", 1, 20, 1), "reverse": bool(options.get("reverse")),
            "boomerang": bool(options.get("boomerang")), "boomerang_ends": bool(options.get("boomerang_ends")),
            "repeat": number("repeat", 1, 100, 1), "hold": number("hold", 0, 60_000, 0),
            "loops": number("loops", 0, 65_535, 0),
            "fade_in": number("fade_in", 0, 10_000, 0), "fade_out": number("fade_out", 0, 10_000, 0),
            "crossfade": number("crossfade", 0, 10_000, 0), "crossfade_steps": number("crossfade_steps", 1, 30, 8),
            "crossfade_loop": bool(options.get("crossfade_loop", True)),
            "transition": edits.choice(options, "transition", TRANSITIONS, "fade"),
            "mixed": edits.choice(options, "mixed", MIXED, "fit"),
            "align": edits.choice(options, "align", effects.PLACES, "center"),
            "first_behind": bool(options.get("first_behind")),
            "sheet_columns": number("sheet_columns", 0, 1000, 0), "sheet_gap": number("sheet_gap", 0, 500, 0),
            "sheet_edge": bool(options.get("sheet_edge")),
            "bitmap": edits.choice(options, "bitmap", writing.BITMAPS, "mono"),
            "bit_order": edits.choice(options, "bit_order", writing.BIT_ORDERS, "horizontal"),
            "threshold": number("threshold", 0, 100, 50),
            "background": edits.color(options, "background", "#ffffff"), "solid": bool(options.get("solid")),
            "clips": clips,
            "frames": _clean_frames(options.get("frames"), len(clips)),
        }

    def summary(self, options: dict[str, Any]) -> str:
        fmt = options["format"]
        parts = [TARGETS[fmt]]
        if options["frames"] is not None:
            parts.append(f"{len(options['frames'])} frames")
        if fmt in WITH_QUALITY:
            parts.append(f"quality {options['quality']}%")
        if fmt in GIFS and options["colors"] < 255:
            parts.append(f"{options['colors']} colours")
        if fmt in GIFS and options["lossy"]:
            parts.append(f"lossy {options['lossy']}%")
        if options["total_ms"]:
            parts.append(f"{options['total_ms'] / 1000:g} s long")
        elif options["speed"] != 100:
            parts.append(f"speed {options['speed']}%")
        for key, text in (("reverse", "reversed"), ("boomerang", "there and back"), ("crossfade", TRANSITIONS[options["transition"]]),
                          ("motion", motion.MOTIONS[options["motion"]])):
            if options[key] and text:
                parts.append(text)
        return " · ".join(parts + edits.summary(options) + effects.summary(options)
                          + layers.summary(options["layers"]))

    def inputs(self, info: FileInfo, options: dict[str, Any]) -> list[Path]:
        if options["clips"][0]["join"]:
            return [Path(file) for file in options["clips"][0]["join"]["files"]]
        return [info.path]

    def run(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        layers.prepare(options["layers"], lambda part: context.step(0.3 * part))
        with ExitStack() as opened:
            sources = []
            count = len(options["clips"])
            for number, clip in enumerate(options["clips"]):
                def step(part: float, number: int = number) -> None:
                    context.step(0.35 * (number + part) / count)
                sources.append(opened.enter_context(store.open(to_clip(clip, info.path), step)))
            if options["frames"] is None and any(source.damaged for source in sources):
                raise ProcessingError("This file is damaged. Open it in the editor to save the part that "
                                      "can be read")
            rendered = _render(sources, options, folder / "frames", context, open_reels(options, opened))
        return writing.write(rendered, options, folder, lambda part: context.step(0.7 + 0.3 * part))


# Time -----------------------------------------------------------------------


class Entry(NamedTuple):
    file: Path
    ms: float
    index: int  # place in the list of chosen frames


def chosen(sources: list[Frames], options: dict[str, Any]) -> list[Entry]:
    """The frames as they are in the editor, before all changes to time."""
    frames = options["frames"]
    if frames is None:
        frames = [[number, index, duration] for number, source in enumerate(sources)
                  for index, duration in enumerate(source.durations)]
    result = []
    for clip, index, duration in frames:
        if index >= len(sources[clip].durations):
            raise ProcessingError("The file has changed and has fewer frames now")
        result.append(Entry(sources[clip].file(index), duration, len(result)))
    if options["motion"] != "none" and len(result) == 1:  # a still picture that starts to move
        result = [Entry(result[0].file, options["motion_ms"], index) for index in range(options["motion_frames"])]
    return result


def _factor(entries: list[Entry], options: dict[str, Any]) -> float:
    if options["total_ms"]:
        return options["total_ms"] / sum(entry.ms for entry in entries)
    return 100 / options["speed"]


def _ordered(result: list[Entry], options: dict[str, Any]) -> list[Entry]:
    if options["every"] > 1:  # the remaining frames take over the time of the dropped ones
        size = options["every"]
        result = [result[i]._replace(ms=sum(entry.ms for entry in result[i:i + size]))
                  for i in range(0, len(result), size)]
    if options["reverse"]:
        result = result[::-1]
    if options["boomerang"]:
        result += result[::-1] if options["boomerang_ends"] else result[-2:0:-1]
    if len(result) * options["repeat"] > _MAX_OUTPUT:
        raise ProcessingError(f"The result would have more than {_MAX_OUTPUT} frames")
    return result * options["repeat"]


def timeline(sources: list[Frames], options: dict[str, Any]) -> list[Entry]:
    """Order and durations of all frames after the changes to time."""
    result = _ordered(chosen(sources, options), options)
    factor = _factor(result, options)
    result = [entry._replace(ms=max(_MIN_MS, entry.ms * factor)) for entry in result]
    if options["hold"]:
        result[-1] = result[-1]._replace(ms=result[-1].ms + options["hold"])
    return result


def moments(entries: list[Entry], options: dict[str, Any]) -> list[layers.Moment]:
    """When every chosen frame is shown. Layers stick to frames, so they also run backwards."""
    factor = _factor(_ordered(entries, options), options)
    starts, now = [], 0.0
    for entry in entries:
        starts.append(now)
        now += entry.ms * factor
    return [layers.Moment(number, len(entries), start, now, tuple(starts)) for number, start in enumerate(starts, 1)]


# Rendering ----------------------------------------------------------------


def open_reels(options: dict[str, Any], opened: ExitStack) -> dict[str, layers.Reel]:
    """The frames of all files that are used as layers."""
    result: dict[str, layers.Reel] = {}
    for layer in options["layers"]:
        if layer["kind"] == "image" and layer["path"] not in result:
            frames = opened.enter_context(store.open(Clip(Path(layer["path"]))))

            def picture(index: int, frames: Frames = frames) -> Image.Image:
                with Image.open(frames.file(index)) as image:
                    return image.convert("RGBA")
            result[layer["path"]] = picture, frames.durations
    return result


class Stage:
    """Everything that turns one chosen frame into a finished one. Previews use the same way."""

    def __init__(self, entries: list[Entry], options: dict[str, Any], reels: dict[str, layers.Reel],
                 original: Path) -> None:
        """`original` is the picture that decides about the size."""
        self.options = options
        self._reels = reels
        self.moments = moments(entries, options)
        self._auto: tuple[int, int, int] | None = None
        first = self._open(entries[0].file)
        if options["key"] in ("edges", "all") and not options["key_color"]:
            self._auto = effects.corner_color(first)  # the same for all frames, or the picture would flicker
        # Not the first frame, because that one can be a smaller picture that was put in later.
        self._canvas = first.size if original == entries[0].file else self._open(original).size
        self.size = edits.target_size(self._canvas, options)
        self._behind = self._sized(first).convert("RGBA") if options["first_behind"] else None
        self._changing = (layers.changes_with_time(options["layers"]) or effects.moves(options)
                          or options["motion"] != "none")

    def key(self, entry: Entry) -> tuple[Any, ...]:
        """Frames with the same key look the same."""
        return entry.file, entry.index if self._changing else 0

    def _open(self, file: Path) -> Image.Image:
        with Image.open(file) as image:
            frame = edits.turn(image.convert("RGBA" if image.mode == "RGBA" else "RGB"), self.options)
            size = image.size
        frame = effects.tilt(frame, self.options)
        frame.info["keep"] = effects.kept(size, self.options)
        return frame

    def _sized(self, frame: Image.Image) -> Image.Image:
        frame = effects.cut_out(frame, self.options, self._auto, frame.info.get("keep"))
        if frame.size != self._canvas:
            frame = _placed(frame, self._canvas, self.options["mixed"], effects.PLACES[self.options["align"]])
        return effects.resize(frame, self.size, self.options)

    def draw(self, entry: Entry, around: bool = True) -> Image.Image:
        """A finished frame; without `around` it ends at the picture that carries the layers."""
        options, moment = self.options, self.moments[entry.index]
        frame = self._sized(self._open(entry.file))
        if self._behind and frame.mode == "RGBA":
            frame = Image.alpha_composite(self._behind, frame)
        frame = effects.paint(edits.look(frame, options), options, entry.index)
        frame = motion.apply(frame, options, moment.time / max(1.0, moment.total), entry.index)
        frame = layers.draw(effects.extend(frame, options), options["layers"], moment, self._reels)
        return effects.frame(frame, options) if around else frame

    def boxes(self, size: tuple[int, int], index: int) -> list[list[float] | None]:
        return layers.boxes(size, self.options["layers"], self.moments[index], self._reels)


def _render(sources: list[Frames], options: dict[str, Any], folder: Path, context: Context,
            reels: dict[str, layers.Reel]) -> Rendered:
    entries = timeline(sources, options)
    stage = Stage(chosen(sources, options), options, reels, sources[0].file(0))
    if stage.size[0] * stage.size[1] * len(entries) > 4_000_000_000:
        raise ProcessingError("This animation is too large. Make it smaller or use fewer frames")
    folder.mkdir()
    total = sum(entry.ms for entry in entries)
    files: list[Path] = []
    clear: set[Path] = set()  # frames with transparent places
    box: tuple[int, int, int, int] | None = None  # what is visible in any frame
    # The same frame can be used several times, for example in a boomerang.
    done: dict[tuple[Any, ...], Path] = {}
    now = 0.0
    for number, entry in enumerate(entries):
        context.step(0.35 + 0.3 * number / len(entries))
        light = _fade(now, now + entry.ms, total, options)
        now += entry.ms
        key = *stage.key(entry), light
        if key not in done:
            frame = _lit(stage.draw(entry), light, options)
            done[key] = folder / f"{len(done):05}.png"
            frame.save(done[key], compress_level=1)
            if frame.mode == "RGBA" and frame.getextrema()[3][0] < 255:
                clear.add(done[key])
            if options["trim_clear"] and (seen := effects.visible_box(frame)):
                box = seen if box is None else (min(box[0], seen[0]), min(box[1], seen[1]),
                                                max(box[2], seen[2]), max(box[3], seen[3]))
        files.append(done[key])
    if box and clear:
        for file in done.values():
            with Image.open(file) as image:
                part = image.crop(box)
            part.save(file, compress_level=1)
    rendered = Rendered(files, [entry.ms for entry in entries], bool(clear))
    if options["dedupe"]:
        rendered = _without_doubles(rendered, options["dedupe_fuzz"] * 2.55)
    if options["crossfade"] and len(rendered.files) > 1:
        rendered = _crossfaded(rendered, options, folder, context)
    return rendered


def _opaque(options: dict[str, Any]) -> bool:
    return options["format"] in OPAQUE or options["solid"]


def _lit(frame: Image.Image, light: float, options: dict[str, Any]) -> Image.Image:
    if _opaque(options) or light < 1:
        frame = _flatten(frame, options["background"])
    if light < 1:
        frame = Image.blend(Image.new("RGB", frame.size, options["background"]), frame, light)
    return frame


def _fade(start: float, end: float, total: float, options: dict[str, Any]) -> float:
    """How much of a frame is visible: 0 is only the background, 1 is everything."""
    light = 1.0
    if options["fade_in"]:
        light = min(light, start / options["fade_in"])
    if options["fade_out"]:
        light = min(light, (total - end) / options["fade_out"])
    return round(max(0.0, light), 3)


def _without_doubles(rendered: Rendered, tolerance: float) -> Rendered:
    """A frame that looks like the one before it only makes that one last longer."""
    files, durations = [], []
    last: Image.Image | None = None
    for file, duration, image in zip(rendered.files, rendered.durations, rendered.images()):
        if last is not None:
            bands = ImageChops.difference(last, image).getextrema()
            if max(high for _, high in bands) <= tolerance:
                durations[-1] += duration
                continue
        files.append(file)
        durations.append(duration)
        last = image
    return Rendered(files, durations, rendered.transparent)


def _crossfaded(rendered: Rendered, options: dict[str, Any], folder: Path, context: Context) -> Rendered:
    steps, count = options["crossfade_steps"], len(rendered.files)
    if count * (steps + 1) > _MAX_OUTPUT:
        raise ProcessingError(f"With crossfades, the result would have more than {_MAX_OUTPUT} frames")
    mode = "RGBa" if rendered.transparent else "RGB"  # multiplied, so transparent edges stay clean

    def load(number: int) -> Image.Image:
        with Image.open(rendered.files[number % count]) as image:
            return image.convert("RGBA").convert("RGBa") if rendered.transparent else image.convert("RGB")

    files, durations = [], []
    here = load(0)
    for number in range(count):
        context.step(0.65 + 0.05 * number / count)
        files.append(rendered.files[number])
        durations.append(rendered.durations[number])
        if number == count - 1 and not options["crossfade_loop"]:
            break
        there = load(number + 1)
        if rendered.files[number] != rendered.files[(number + 1) % count]:
            for part in range(1, steps + 1):
                file = folder / f"mix{number:05}-{part:02}.png"
                mixed = _between(here, there, part / (steps + 1), options["transition"])
                (mixed.convert("RGBA") if mode == "RGBa" else mixed).save(file, compress_level=1)
                files.append(file)
                durations.append(max(_MIN_MS, options["crossfade"] / steps))
        here = there
    return Rendered(files, durations, rendered.transparent)


def _between(here: Image.Image, there: Image.Image, part: float, transition: str) -> Image.Image:
    """The way from one frame to the next one. `part` is how much of it is done."""
    kind, _, direction = transition.partition("-")
    if kind == "fade":
        return Image.blend(here, there, part)
    width, height = here.size
    if kind == "circle":
        radius = part * math.hypot(width, height) / 2
        mask = Image.new("L", here.size)
        ImageDraw.Draw(mask).ellipse((width / 2 - radius, height / 2 - radius, width / 2 + radius, height / 2 + radius), 255)
        result = here.copy()
        result.paste(there, mask=mask)
        return result
    part = part * part * (3 - 2 * part) if kind != "wipe" else part  # begins and ends gently
    x, y = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}[direction]
    moved = round(part * width) * x, round(part * height) * y
    coming = moved[0] - x * width, moved[1] - y * height
    result = Image.new(here.mode, here.size) if kind == "push" else here.copy()
    if kind == "push":
        result.paste(here, moved)
    if kind == "wipe":
        left, top = max(0, coming[0]), max(0, coming[1])
        seen = left, top, min(width, coming[0] + width), min(height, coming[1] + height)
        if seen[2] > seen[0] and seen[3] > seen[1]:
            result.paste(there.crop(seen), seen[:2])
    else:
        result.paste(there, coming)
    return result


def _placed(frame: Image.Image, canvas: tuple[int, int], mode: str, at: tuple[float, float]) -> Image.Image:
    """Bring a frame of another size onto the canvas of the first one, with transparent edges."""
    across, down = canvas[0] / frame.width, canvas[1] / frame.height
    if mode == "stretch":
        return frame.resize(canvas, Image.Resampling.LANCZOS)
    factor = {"fit": min(across, down), "fill": max(across, down), "original": 1.0}[mode]
    size = max(1, round(frame.width * factor)), max(1, round(frame.height * factor))
    result = Image.new("RGBA", canvas)
    if size != frame.size:
        frame = frame.convert("RGBA").resize(size, Image.Resampling.LANCZOS)
    result.paste(frame.convert("RGBA"), (round((canvas[0] - size[0]) * at[0]), round((canvas[1] - size[1]) * at[1])))
    return result


def _flatten(frame: Image.Image, background: str) -> Image.Image:
    if frame.mode == "RGB":
        return frame
    result = Image.new("RGB", frame.size, background)
    result.paste(frame, mask=frame.getchannel("A"))
    return result


def preview(options: dict[str, Any], source: Path, position: int, around: bool
            ) -> tuple[Image.Image, list[list[float] | None]]:
    """One frame as it will look, and where its layers are."""
    with ExitStack() as opened:
        sources = [opened.enter_context(store.open(to_clip(clip, source))) for clip in options["clips"]]
        entries = chosen(sources, options)
        # A still picture that moves has only one frame in the editor. Its beginning looks like no change.
        single = options["frames"] is not None and len(options["frames"]) < len(entries)
        entry = entries[len(entries) // 5 if single else min(position, len(entries) - 1)]
        stage = Stage(entries, options, open_reels(options, opened), sources[0].file(0))
        frame = stage.draw(entry, around)
        if _opaque(options):
            frame = _flatten(frame, options["background"])
        return frame, stage.boxes(frame.size, entry.index) if not around else []
