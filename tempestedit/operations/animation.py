"""The animation engine: builds every animated format from a list of frames.

The options are a complete recipe: which files the frames come from, their order and durations, and
all changes. That makes every export repeatable and keeps the editor free of hidden state.
"""

from __future__ import annotations

import zipfile
from contextlib import ExitStack
from pathlib import Path
from typing import Any, Callable, Iterator

from PIL import Image, ImageChops

from tempestedit.core import media, paths
from tempestedit.core.detect import IMAGE, VIDEO, FileInfo
from tempestedit.core.errors import ProcessingError
from tempestedit.core.frames import MAX_FRAMES, Clip, Frames, FrameStore
from tempestedit.operations import edits
from tempestedit.operations.base import Context, Operation
from tempestedit.operations.image_convert import READABLE

TARGETS = {"gif": "GIF", "webp": "WebP", "apng": "APNG", "avif": "AVIF", "mp4": "MP4",
           "webm": "WebM", "png-zip": "PNG frames", "jpg-zip": "JPG frames"}
WITH_QUALITY = {"webp", "avif", "mp4", "webm", "jpg-zip"}
_OPAQUE = {"mp4", "jpg-zip"}
_MAX_SOURCES = 500
_MIN_MS, _MAX_MS = 10.0, 60_000.0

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


def clean_clip(given: dict[str, Any]) -> dict[str, Any]:
    return {"path": str(given["path"]) if given.get("path") else None,
            "start": _seconds(given.get("start"), 0.0), "end": _seconds(given.get("end"), None),
            "fps": edits.number(given, "fps", 1, 60, 12)}


def to_clip(clip: dict[str, Any], source: Path) -> Clip:
    """A clip without a path means the file the job runs on."""
    return Clip(Path(clip["path"]) if clip["path"] else source, clip["start"], clip["end"],
                clip["fps"])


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


class Animation(Operation):
    id = "animation"
    title = "Create animation"

    def accepts(self, info: FileInfo) -> bool:
        return info.kind == VIDEO or (info.kind == IMAGE and info.format in READABLE)

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        clips = [clean_clip(clip) for clip in options.get("clips") or [{}]]
        if len(clips) > _MAX_SOURCES:
            raise ProcessingError(f"At most {_MAX_SOURCES} files can be combined")
        return {
            **edits.clean(options),
            "format": edits.choice(options, "format", TARGETS, "gif"),
            "quality": edits.number(options, "quality", 1, 100, 80),
            "colors": edits.number(options, "colors", 2, 255, 255),
            "dither": bool(options.get("dither", True)),
            "lossy": edits.number(options, "lossy", 0, 100, 0),
            "speed": edits.number(options, "speed", 10, 1000, 100),
            "every": edits.number(options, "every", 1, 20, 1),
            "reverse": bool(options.get("reverse")),
            "boomerang": bool(options.get("boomerang")),
            "forever": bool(options.get("forever", True)),
            "fade_in": edits.number(options, "fade_in", 0, 10_000, 0),
            "fade_out": edits.number(options, "fade_out", 0, 10_000, 0),
            "background": edits.color(options, "background", "#ffffff"),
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
        if fmt == "gif" and options["colors"] < 255:
            parts.append(f"{options['colors']} colours")
        if fmt == "gif" and options["lossy"]:
            parts.append(f"lossy {options['lossy']}%")
        if options["speed"] != 100:
            parts.append(f"speed {options['speed']}%")
        if options["reverse"]:
            parts.append("reversed")
        return " · ".join(parts + edits.summary(options))

    def run(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        with ExitStack() as opened:
            sources = []
            count = len(options["clips"])
            for number, clip in enumerate(options["clips"]):
                def step(part: float, number: int = number) -> None:
                    context.step(0.35 * (number + part) / count)
                sources.append(opened.enter_context(store.open(to_clip(clip, info.path), step)))
            rendered = _render(sources, options, folder / "frames", context)
        fmt = options["format"]
        suffix = "zip" if fmt.endswith("-zip") else "png" if fmt == "apng" else fmt
        target = folder / f"result.{suffix}"

        def encoding(part: float) -> None:
            context.step(0.7 + 0.3 * part)

        {"gif": _gif, "webp": _webp, "apng": _apng, "avif": _avif, "mp4": _video, "webm": _video,
         "png-zip": _zip, "jpg-zip": _zip}[fmt](rendered, options, target, encoding)
        return target


# Rendering ----------------------------------------------------------------


class Rendered:
    """The finished frames as files. They are opened one at a time while a format is written."""

    def __init__(self, files: list[Path], durations: list[float], transparent: bool) -> None:
        self.files = files
        self.durations = durations
        self.transparent = transparent

    def images(self, step: Callable[[float], None] = lambda _: None,
               first: int = 0) -> Iterator[Image.Image]:
        mode = "RGBA" if self.transparent else "RGB"
        for number in range(first, len(self.files)):
            step(number / len(self.files))
            with Image.open(self.files[number]) as image:
                yield image.convert(mode)


class _Again:
    """Can be walked through several times, as some Pillow writers do with `append_images`."""

    def __init__(self, start: Callable[[], Iterator[Image.Image]]) -> None:
        self._start = start

    def __iter__(self) -> Iterator[Image.Image]:
        return self._start()


def timeline(sources: list[Frames], options: dict[str, Any]) -> list[tuple[Path, float]]:
    """Order and durations of all frames after the changes to time."""
    chosen = options["frames"]
    if chosen is None:
        chosen = [[number, index, duration] for number, source in enumerate(sources)
                  for index, duration in enumerate(source.durations)]
    result = []
    for clip, index, duration in chosen:
        if index >= len(sources[clip].durations):
            raise ProcessingError("The file has changed and has fewer frames now")
        result.append((sources[clip].file(index), duration))
    if options["every"] > 1:  # the remaining frames take over the time of the dropped ones
        size = options["every"]
        result = [(result[i][0], sum(entry[1] for entry in result[i:i + size]))
                  for i in range(0, len(result), size)]
    if options["reverse"]:
        result.reverse()
    if options["boomerang"]:
        result += result[-2:0:-1]
    factor = 100 / options["speed"]
    return [(file, max(_MIN_MS, duration * factor)) for file, duration in result]


def _render(sources: list[Frames], options: dict[str, Any], folder: Path,
            context: Context) -> Rendered:
    entries = timeline(sources, options)
    folder.mkdir()
    total = sum(duration for _, duration in entries)
    files: list[Path] = []
    transparent = False
    canvas: tuple[int, int] | None = None
    # The same frame can be used several times, for example in a boomerang.
    done: dict[tuple[Path, float], tuple[Path, bool]] = {}
    now = 0.0
    for number, (source, duration) in enumerate(entries):
        context.step(0.35 + 0.35 * number / len(entries))
        light = _fade(now, now + duration, total, options)
        now += duration
        if (source, light) not in done:
            with Image.open(source) as image:
                frame = edits.turn(image.convert("RGBA" if image.mode == "RGBA" else "RGB"), options)
            canvas = canvas or frame.size
            size = edits.target_size(canvas, options)
            if size[0] * size[1] * len(entries) > 4_000_000_000:
                raise ProcessingError("This animation is too large. Make it smaller or use fewer "
                                      "frames")
            frame = _finish(frame, canvas, size, light, options)
            clear = frame.mode == "RGBA" and frame.getextrema()[3][0] < 255
            file = folder / f"{len(done):05}.png"
            frame.save(file, compress_level=1)
            done[source, light] = file, clear
        file, clear = done[source, light]
        files.append(file)
        transparent = transparent or clear
    return Rendered(files, [duration for _, duration in entries], transparent)


def _finish(frame: Image.Image, canvas: tuple[int, int], size: tuple[int, int], light: float,
            options: dict[str, Any]) -> Image.Image:
    if frame.size != canvas:
        frame = _center(frame, canvas)
    if size != frame.size:
        frame = frame.resize(size, Image.Resampling.LANCZOS)
    frame = edits.look(frame, options)
    if options["format"] in _OPAQUE or light < 1:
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


def _center(frame: Image.Image, canvas: tuple[int, int]) -> Image.Image:
    """Fit a frame of another size into the first one, with transparent edges."""
    factor = min(canvas[0] / frame.width, canvas[1] / frame.height)
    size = max(1, round(frame.width * factor)), max(1, round(frame.height * factor))
    result = Image.new("RGBA", canvas)
    result.paste(frame.convert("RGBA").resize(size, Image.Resampling.LANCZOS),
                 ((canvas[0] - size[0]) // 2, (canvas[1] - size[1]) // 2))
    return result


def _flatten(frame: Image.Image, background: str) -> Image.Image:
    if frame.mode == "RGB":
        return frame
    result = Image.new("RGB", frame.size, background)
    result.paste(frame, mask=frame.getchannel("A"))
    return result


# Writing ------------------------------------------------------------------


def _rounded(durations: list[float], unit: int, least: int) -> list[int]:
    """Durations in whole units. Rounding errors are carried over, so the total length stays."""
    result, exact, used = [], 0.0, 0
    for duration in durations:
        exact += duration
        value = max(least, round((exact - used) / unit) * unit)
        used += value
        result.append(value)
    return result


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
        solid = tile.getchannel("A").point(lambda value: 255 if value >= 128 else 0)
        sheet.paste(tile.convert("RGB"), (0, top), solid)
        top += tile.height
    # The default method loses the colour of small areas if there are few colours.
    return sheet.quantize(colors, method=Image.Quantize.MAXCOVERAGE)


def _gif_frames(rendered: Rendered, options: dict[str, Any],
                step: Callable[[float], None]) -> Iterator[Image.Image]:
    """Frames in palette colours. The index after the last colour is transparent.

    Pixels that changed less than allowed keep the value that is already on the screen. Besides
    the file size, this stops the dithering pattern from flickering in still areas.
    """
    palette = _palette(rendered, options["colors"])
    clear = options["colors"]
    table = (palette.getpalette() or [])[:3 * clear]
    table += [0] * (3 * (clear + 1) - len(table))
    dither = Image.Dither.FLOYDSTEINBERG if options["dither"] else Image.Dither.NONE
    tolerance = round(options["lossy"] * 0.5)
    shown: tuple[Image.Image, Image.Image] | None = None  # original colours, palette colours
    for image in rendered.images(step):
        alpha = image.getchannel("A") if image.mode == "RGBA" else None
        colors = image.convert("RGB")
        frame = colors.quantize(palette=palette, dither=dither)
        if shown:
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


def _gif(rendered: Rendered, options: dict[str, Any], target: Path,
         step: Callable[[float], None]) -> None:
    frames = _gif_frames(rendered, options, step)
    first = next(frames)
    extra = {"loop": 0} if options["forever"] else {}
    # `optimize` leaves unchanged pixels out, but loses transparency that is part of the picture.
    first.save(target, "GIF", save_all=True, append_images=frames, optimize=not rendered.transparent,
               duration=_rounded(rendered.durations, 10, 20), transparency=options["colors"],
               disposal=2 if rendered.transparent else 1, **extra)


def _pillow(rendered: Rendered, target: Path, fmt: str, step: Callable[[float], None],
            **extra: Any) -> None:
    first = next(rendered.images())
    rest = _Again(lambda: rendered.images(step, first=1))
    first.save(target, fmt, save_all=True, append_images=rest,
               duration=_rounded(rendered.durations, 1, 10), **extra)


def _webp(rendered: Rendered, options: dict[str, Any], target: Path,
          step: Callable[[float], None]) -> None:
    _pillow(rendered, target, "WEBP", step, quality=options["quality"], method=4,
            lossless=options["quality"] == 100, loop=0 if options["forever"] else 1)


def _apng(rendered: Rendered, options: dict[str, Any], target: Path,
          step: Callable[[float], None]) -> None:
    _pillow(rendered, target, "PNG", step, loop=0 if options["forever"] else 1)


def _avif(rendered: Rendered, options: dict[str, Any], target: Path,
          step: Callable[[float], None]) -> None:
    _pillow(rendered, target, "AVIF", step, quality=options["quality"], speed=7)


def _video(rendered: Rendered, options: dict[str, Any], target: Path,
           step: Callable[[float], None]) -> None:
    durations = _rounded(rendered.durations, 1, 10)
    lines = ["ffconcat version 1.0"]
    # Players derive the end from the last picture, so the last frame is repeated for its final
    # millisecond. Otherwise its duration would be lost.
    entries = [*zip(rendered.files, [*durations[:-1], durations[-1] - 1]), (rendered.files[-1], 1)]
    for file, duration in entries:
        lines += [f"file '{file.name}'", "option framerate 1000", f"duration {duration / 1000:.3f}"]
    script = rendered.files[0].parent / "list.ffconcat"
    script.write_text("\n".join(lines), encoding="utf-8")
    quality = options["quality"]
    if options["format"] == "mp4":
        # B-frames would shift the times of frames that are shown for different lengths.
        codec = ["-c:v", "libx264", "-preset", "medium", "-bf", "0", "-crf",
                 str(round(40 - 0.26 * quality)), "-pix_fmt", "yuv420p",
                 "-movflags", "+faststart"]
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


def _zip(rendered: Rendered, options: dict[str, Any], target: Path,
         step: Callable[[float], None]) -> None:
    png = options["format"] == "png-zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_STORED) as archive:
        for number, image in enumerate(rendered.images(step), 1):
            with archive.open(f"frame_{number:04}.{'png' if png else 'jpg'}", "w") as file:
                if png:
                    image.save(file, "PNG")
                else:
                    image.save(file, "JPEG", quality=options["quality"], optimize=True)
