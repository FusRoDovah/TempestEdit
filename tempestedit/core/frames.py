"""Takes animations, videos and pictures apart into single frames on disk.

Every animation tool works with these frames, whatever the source was. A source is taken apart
only once; the editor, previews and exports share the result.
"""

from __future__ import annotations

import hashlib
import shutil
import threading
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator

from PIL import Image

from tempestedit.core import media, paths
from tempestedit.core.detect import VIDEO, detect
from tempestedit.core.errors import ProcessingError

MAX_FRAMES = 3000
VIDEO_SIDE = 1280  # larger videos are reduced; animated pictures of that size are unusable
PICTURE_MS = 500.0
_KEPT = 6

Step = Callable[[float], None]


@dataclass(frozen=True)
class Clip:
    """Which part of a file to use. Everything except the path only matters for videos."""
    path: Path
    start: float = 0.0
    end: float | None = None
    fps: int = 12

    def key(self) -> str:
        stat = self.path.stat()
        text = f"{self.path}|{stat.st_mtime_ns}|{stat.st_size}|{self.start}|{self.end}|{self.fps}"
        return hashlib.sha1(text.encode("utf-8", "surrogatepass")).hexdigest()[:20]


@dataclass(frozen=True)
class Frames:
    folder: Path
    durations: list[float]  # milliseconds
    size: tuple[int, int]
    forever: bool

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
        except FileNotFoundError:
            raise ProcessingError(f"File not found: {clip.path}") from None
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
                    data = _take_apart(clip, folder, step)
                    paths.write_json(folder / "frames.json", data)  # last, so it marks success
            yield Frames(folder, data["durations"], tuple(data["size"]), data["forever"])
        finally:
            with self._lock:
                self._used[key] -= 1
                idle = [k for k, users in self._used.items() if not users]
                for old in idle[:max(0, len(self._used) - _KEPT)]:
                    del self._used[old]
                    self._building.pop(old, None)
                    shutil.rmtree(self._root / old, ignore_errors=True)


def _take_apart(clip: Clip, folder: Path, step: Step) -> dict[str, Any]:
    info = detect(clip.path)
    if info.kind == VIDEO:
        return _from_video(clip, folder, step)
    if info.animated:
        return _from_animation(clip.path, folder, step)
    # Imported here because the operations are built on top of this module.
    from tempestedit.operations.image_convert import open_image, to_rgb
    picture = to_rgb(open_image(info))
    picture.save(folder / "00000.png", compress_level=1)
    return {"durations": [PICTURE_MS], "size": picture.size, "forever": True}


def _from_animation(file: Path, folder: Path, step: Step) -> dict[str, Any]:
    durations: list[float] = []
    try:
        with Image.open(file) as image:
            count = image.n_frames
            if count > MAX_FRAMES:
                raise ProcessingError(f"This animation has {count} frames. At most {MAX_FRAMES} "
                                      "are possible")
            # An animated PNG can have an extra picture for old programs.
            first = 1 if image.info.get("default_image") else 0
            # GIFs without this entry play once; the other formats always have it.
            forever = image.info.get("loop", 1 if image.format == "GIF" else 0) == 0
            size = image.size
            for index in range(first, count):
                step((index - first) / count)
                image.seek(index)
                frame = image.convert("RGBA")
                if frame.getextrema()[3][0] == 255:
                    frame = frame.convert("RGB")
                frame.save(folder / f"{len(durations):05}.png", compress_level=1)
                duration = float(image.info.get("duration") or 0)
                # Browsers show frames without a sensible duration for 100 ms.
                durations.append(duration if duration > 10 else 100.0)
    except (OSError, SyntaxError, ValueError, EOFError) as exc:
        raise ProcessingError("This file is damaged or incomplete") from exc
    return {"durations": durations, "size": size, "forever": forever}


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
               "-compression_level", "1",
               "-frames:v", str(max(1, round(length * clip.fps))), "-start_number", "0", str(folder / "%05d.png")],
              length, step)
    files = sorted(folder.glob("*.png"))
    if not files:
        raise ProcessingError("There is no picture in this part of the video")
    with Image.open(files[0]) as first:
        size = first.size
    return {"durations": [1000 / clip.fps] * len(files), "size": size, "forever": True}
