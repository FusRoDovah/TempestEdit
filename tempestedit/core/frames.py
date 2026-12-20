"""Takes animations, videos and pictures apart into single frames on disk.

Every animation tool works with these frames, whatever the source was. A source is taken apart
only once; the editor, previews and exports share the result.
"""

from __future__ import annotations

import hashlib
import math
import shutil
import threading
from collections import OrderedDict
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from itertools import accumulate
from pathlib import Path
from typing import Any, Callable, Iterator

from PIL import Image

from tempestedit.core import media, paths
from tempestedit.core.detect import VIDEO, detect
from tempestedit.core.errors import ProcessingError

MAX_FRAMES = 3000
VIDEO_SIDE = 1280  # larger videos are reduced; animated pictures of that size are unusable
PICTURE_MS = 500.0
TILE_MS = 100.0
_SHORTEST = 20.0  # ms; browsers slow down anything shorter
_KEPT = 6
_FORMAT = 2  # raise it when frames.json changes

Step = Callable[[float], None]


@dataclass(frozen=True)
class Grid:
    """How the pictures of a sprite sheet are arranged: their number, or their size in pixels."""
    by_size: bool
    x: int
    y: int
    left: int = 0
    top: int = 0
    gap_x: int = 0
    gap_y: int = 0


@dataclass(frozen=True)
class Join:
    """Several files that play at the same time, next to each other."""
    files: tuple[Path, ...]
    layout: str = "row"  # row, column or grid
    gap: int = 0
    equal: bool = True  # bring all to the size of the smallest


@dataclass(frozen=True)
class Clip:
    """Which part of a file to use. Start, end and fps only matter for videos."""
    path: Path
    start: float = 0.0
    end: float | None = None
    fps: int = 12
    grid: Grid | None = None
    join: Join | None = None

    def key(self) -> str:
        text = f"{_FORMAT}|{self.start}|{self.end}|{self.fps}|{self.grid}|{self.join}"
        for file in self.join.files if self.join else (self.path,):
            stat = file.stat()
            text += f"|{file}|{stat.st_mtime_ns}|{stat.st_size}"
        return hashlib.sha1(text.encode("utf-8", "surrogatepass")).hexdigest()[:20]


@dataclass(frozen=True)
class Frames:
    folder: Path
    durations: list[float]  # milliseconds
    size: tuple[int, int]
    loops: int = 0  # how often it plays; 0 is forever
    damaged: bool = False  # only the frames before the damage could be read

    @property
    def forever(self) -> bool:
        return self.loops == 0

    def file(self, index: int) -> Path:
        return self.folder / f"{index:05}.png"


class FrameStore:
    def __init__(self, root: Path) -> None:
        self._root = root
        self._lock = threading.Lock()
        self._used: OrderedDict[str, int] = OrderedDict()  # key -> current users, oldest first
        self._building: dict[str, threading.Lock] = {}

    @contextmanager
    def open(self, clip: Clip, step: Step = lambda _: None) -> Iterator[Frames]:
        """The frames of a clip. They stay on disk at least until the `with` block ends."""
        try:
            key = clip.key()
        except FileNotFoundError as exc:
            raise ProcessingError(f"File not found: {exc.filename}") from None
        with self._lock:
            self._used[key] = self._used.get(key, 0) + 1
            self._used.move_to_end(key)
            building = self._building.setdefault(key, threading.Lock())
        try:
            folder = self._root / key
            with building:
                data = paths.read_json(folder / "frames.json")
                if not isinstance(data, dict):
                    shutil.rmtree(folder, ignore_errors=True)
                    folder.mkdir(parents=True)
                    data = self._join(clip.join, folder, step) if clip.join \
                        else _take_apart(clip, folder, step)
                    paths.write_json(folder / "frames.json", data)  # last, so it marks success
            yield Frames(folder, data["durations"], tuple(data["size"]), data.get("loops", 0),
                         data.get("damaged", False))
        finally:
            with self._lock:
                self._used[key] -= 1
                idle = [k for k, users in self._used.items() if not users]
                for old in idle[:max(0, len(self._used) - _KEPT)]:
                    del self._used[old]
                    self._building.pop(old, None)
                    shutil.rmtree(self._root / old, ignore_errors=True)

    def _join(self, join: Join, folder: Path, step: Step) -> dict[str, Any]:
        with ExitStack() as opened:
            parts = [opened.enter_context(self.open(Clip(file))) for file in join.files]
            places, size = _places([part.size for part in parts], join)
            begins = [[0.0, *accumulate(part.durations)] for part in parts]
            total = max(begin[-1] for begin in begins)
            times = sorted({run * begin[-1] + time for begin in begins if len(begin) > 2
                            for run in range(math.ceil(total / begin[-1])) for time in begin[:-1]} | {0.0})
            kept: list[float] = []
            for time in times:
                if time < total and (not kept or time - kept[-1] >= _SHORTEST):
                    kept.append(time)
            if len(kept) > MAX_FRAMES:
                raise ProcessingError(f"Together these files have more than {MAX_FRAMES} frames")
            for number, time in enumerate(kept):
                step(number / len(kept))
                sheet = Image.new("RGBA", size)
                for part, begin, box in zip(parts, begins, places):
                    here = time % begin[-1]
                    index = max(i for i, start in enumerate(begin[:-1]) if start <= here + 0.01)
                    with Image.open(part.file(index)) as image:
                        tile = image.convert("RGBA")
                    if tile.size != box[2:]:
                        tile = tile.resize(box[2:], Image.Resampling.LANCZOS)
                    sheet.paste(tile, box[:2])
                _opaque(sheet).save(folder / f"{number:05}.png", compress_level=1)
        ends = [*kept[1:], total]
        return {"durations": [end - start for start, end in zip(kept, ends)], "size": size}


def _places(sizes: list[tuple[int, int]], join: Join) -> tuple[list[tuple[int, int, int, int]], tuple[int, int]]:
    """Where every file goes (x, y, width, height), and the size of everything."""
    columns = {"row": len(sizes), "column": 1, "grid": math.ceil(math.sqrt(len(sizes)))}[join.layout]
    if join.equal:
        width, height = min(size[0] for size in sizes), min(size[1] for size in sizes)
        if join.layout == "row":
            sizes = [(max(1, round(w * height / h)), height) for w, h in sizes]
        elif join.layout == "column":
            sizes = [(width, max(1, round(h * width / w))) for w, h in sizes]
        else:
            factors = [min(width / w, height / h) for w, h in sizes]
            sizes = [(max(1, round(w * f)), max(1, round(h * f))) for (w, h), f in zip(sizes, factors)]
    widths = [max(size[0] for size in sizes[column::columns]) for column in range(columns)]
    heights = [max(size[1] for size in sizes[start:start + columns]) for start in range(0, len(sizes), columns)]
    places = []
    for number, (w, h) in enumerate(sizes):
        row, column = divmod(number, columns)
        x, y = sum(widths[:column]) + column * join.gap, sum(heights[:row]) + row * join.gap
        places.append((x + (widths[column] - w) // 2, y + (heights[row] - h) // 2, w, h))
    size = sum(widths) + (columns - 1) * join.gap, sum(heights) + (len(heights) - 1) * join.gap
    if size[0] * size[1] > 50_000_000:
        raise ProcessingError("The files are too large to be put side by side")
    return places, size


def _opaque(image: Image.Image) -> Image.Image:
    return image.convert("RGB") if image.getextrema()[3][0] == 255 else image


def _take_apart(clip: Clip, folder: Path, step: Step) -> dict[str, Any]:
    info = detect(clip.path)
    if info.kind == VIDEO:
        return _from_video(clip, folder, step)
    if info.format == "jxl" and info.animated:
        return _from_jxl(clip.path, folder, step)
    if info.animated:
        return _from_animation(clip.path, folder, step)
    # Imported here because the operations are built on top of this module.
    from tempestedit.operations.image_convert import open_image, to_rgb
    picture = to_rgb(open_image(info))
    if clip.grid:
        return _from_sheet(picture, clip.grid, folder, step)
    picture.save(folder / "00000.png", compress_level=1)
    return {"durations": [PICTURE_MS], "size": picture.size}


def _from_sheet(sheet: Image.Image, grid: Grid, folder: Path, step: Step) -> dict[str, Any]:
    width, height = sheet.width - grid.left, sheet.height - grid.top
    if grid.by_size:
        size = grid.x, grid.y
        columns, rows = (width + grid.gap_x) // (grid.x + grid.gap_x), (height + grid.gap_y) // (grid.y + grid.gap_y)
    else:
        columns, rows = grid.x, grid.y
        size = (width - (columns - 1) * grid.gap_x) // columns, (height - (rows - 1) * grid.gap_y) // rows
    if columns < 1 or rows < 1 or min(size) < 1:
        raise ProcessingError("These tiles do not fit into the picture")
    if columns * rows > MAX_FRAMES:
        raise ProcessingError(f"This would be {columns * rows} tiles. At most {MAX_FRAMES} are possible")
    count = 0
    for number in range(columns * rows):
        step(number / (columns * rows))
        row, column = divmod(number, columns)
        x, y = grid.left + column * (size[0] + grid.gap_x), grid.top + row * (size[1] + grid.gap_y)
        tile = sheet.crop((x, y, x + size[0], y + size[1]))
        if tile.mode == "RGBA" and tile.getextrema()[3][1] == 0:
            continue  # sheets are often padded with empty places
        tile.save(folder / f"{count:05}.png", compress_level=1)
        count += 1
    if not count:
        raise ProcessingError("This picture is empty")
    return {"durations": [TILE_MS] * count, "size": size}


def _from_animation(file: Path, folder: Path, step: Step) -> dict[str, Any]:
    durations: list[float] = []
    damaged = False
    try:
        with Image.open(file) as image:
            # An animated PNG can have an extra picture for old programs.
            first = 1 if image.info.get("default_image") else 0
            loops = int(image.info.get("loop", 0))
            if image.format == "GIF":  # counts repetitions, and files without this entry play once
                loops = loops + 1 if loops else 0 if "loop" in image.info else 1
            size = image.size
            try:
                count = image.n_frames
                if count > MAX_FRAMES:
                    raise ProcessingError(f"This animation has {count} frames. At most {MAX_FRAMES} "
                                          "are possible")
            except (OSError, SyntaxError, ValueError, EOFError):
                count, damaged = MAX_FRAMES, True
            for index in range(first, count):
                step((index - first) / count)
                try:
                    image.seek(index)
                    frame = image.convert("RGBA")
                except (OSError, SyntaxError, ValueError, EOFError):
                    if not durations:
                        raise
                    damaged = True
                    break
                _opaque(frame).save(folder / f"{len(durations):05}.png", compress_level=1)
                duration = float(image.info.get("duration") or 0)
                # Browsers show frames without a sensible duration for 100 ms.
                durations.append(duration if duration > 10 else 100.0)
    except (OSError, SyntaxError, ValueError, EOFError) as exc:
        raise ProcessingError("This file is damaged or incomplete") from exc
    return {"durations": durations, "size": size, "loops": loops, "damaged": damaged}


def _from_jxl(file: Path, folder: Path, step: Step) -> dict[str, Any]:
    """Pillow only knows the first frame of these, so FFmpeg does it."""
    data = file.read_bytes()
    if len(data) < 5000:  # FFmpeg gives up on such small files, unless something follows
        file = folder / "padded.jxl"
        file.write_bytes(data + bytes(5000))
    times = media.frame_times(file)
    if len(times) > MAX_FRAMES:
        raise ProcessingError(f"This animation has {len(times)} frames. At most {MAX_FRAMES} are possible")
    media.run(["-i", str(file), "-fps_mode", "passthrough", "-pix_fmt", "rgba", "-compression_level", "1",
               "-start_number", "0", str(folder / "%05d.png")], sum(times), step)
    files = sorted(folder.glob("*.png"))
    if not files:
        raise ProcessingError("This file is damaged or incomplete")
    for name in files:
        with Image.open(name) as image:
            size, plain = image.size, _opaque(image.convert("RGBA"))
        if plain.mode == "RGB":
            plain.save(name, compress_level=1)
    durations = [1000 * time if time > 0.01 else 100.0 for time in times]
    return {"durations": (durations + [100.0] * len(files))[:len(files)], "size": size}


def _from_video(clip: Clip, folder: Path, step: Step) -> dict[str, Any]:
    total = media.probe(clip.path).duration
    end = min(clip.end or total, total) if total else clip.end
    if not end:
        raise ProcessingError("The length of this video is unknown. Enter an end")
    length = end - clip.start
    if length <= 0:
        raise ProcessingError("The end must be after the start")
    if length * clip.fps > MAX_FRAMES:
        raise ProcessingError(f"This would be {round(length * clip.fps)} frames. At most "
                              f"{MAX_FRAMES} are possible: choose a shorter part or fewer frames "
                              "per second")
    media.run(["-ss", f"{clip.start:.3f}", "-t", f"{length:.3f}", "-i", str(clip.path), "-an", "-sn",
               "-vf", f"fps={clip.fps},{media.fit(VIDEO_SIDE)}", "-pix_fmt", "rgb24",
               "-compression_level", "1", "-frames:v", str(max(1, round(length * clip.fps))),
               "-start_number", "0", str(folder / "%05d.png")], length, step)
    files = sorted(folder.glob("*.png"))
    if not files:
        raise ProcessingError("There is no picture in this part of the video")
    with Image.open(files[0]) as first:
        size = first.size
    return {"durations": [1000 / clip.fps] * len(files), "size": size}
