"""Takes objects out of pictures with LaMa, a neural network that invents what could be behind them.

Everything happens on this computer. The network is a file of 208 MB, so it is only downloaded when
somebody needs it. Without it, `smooth` continues the colours from the edge.
"""

from __future__ import annotations

import hashlib
import logging
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

from tempestedit.system.downloads import Installer, Source, retry

log = logging.getLogger(__name__)

_COMMIT = "c3c0c9e468934d62e79c329e35d82dd09ff8c444"
_SIZE = 208_044_816
_SOURCE = Source("LaMa (AI model)", "lama", "1",
                 (f"https://huggingface.co/Carve/LaMa-ONNX/resolve/{_COMMIT}/lama_fp32.onnx",),
                 "1faef5301d78db7dda502fe59966957ec4b79dd64e16f03ed96913c7a4eb68d6", _SIZE, 0, _SIZE)
_SIDE = 512  # the network only takes pictures of this size
_KEPT = 64
_MAX_SPOTS = 12
_IDLE = 180  # seconds until the memory is given back


class _Model(Installer):
    """A single file instead of a program that has to be unpacked."""

    def _install(self) -> None:
        self.home().mkdir(parents=True, exist_ok=True)
        self._space()
        self.own().mkdir(exist_ok=True)
        self._download(self.home() / "lama.download")
        retry(lambda: (self.home() / "lama.download").replace(self.own() / "lama.onnx"))


installer = _Model(_SOURCE, lambda folder: (folder / "lama.onnx").is_file(), lambda: None, lambda _: None)

_lock = threading.Lock()
_session: Any = None
_timer: threading.Timer | None = None
_done: OrderedDict[bytes, np.ndarray] = OrderedDict()  # frames of an animation are often the same here


def ready() -> bool:
    return installer.find() is not None


def remove() -> None:
    """Delete the downloaded model."""
    global _session
    with _lock:
        _session = None
        _done.clear()
        installer.remove()


def _forget() -> None:
    global _session
    with _lock:
        _session = None


def _network(folder: Path) -> Any:
    global _session, _timer
    if _timer:
        _timer.cancel()
    _timer = threading.Timer(_IDLE, _forget)
    _timer.daemon = True
    _timer.start()
    if _session is None:
        import onnxruntime
        onnxruntime.disable_telemetry_events()
        options = onnxruntime.SessionOptions()
        options.log_severity_level = 3
        _session = onnxruntime.InferenceSession(str(folder / "lama.onnx"), options, providers=["CPUExecutionProvider"])
    return _session


def _invent(picture: Image.Image, hole: Image.Image) -> Image.Image:
    """The square `picture` with new content where `hole` is white."""
    colors = np.asarray(picture.resize((_SIDE, _SIDE), Image.Resampling.LANCZOS), np.float32) / 255
    # Anything that is only partly in the hole still shows the object.
    missing = np.asarray(hole.resize((_SIDE, _SIDE), Image.Resampling.BILINEAR)) > 0
    key = hashlib.sha1(colors.tobytes() + missing.tobytes()).digest()
    with _lock:
        if key in _done:
            _done.move_to_end(key)
            return _large(_done[key], picture.size)
        folder = installer.find()
        if not folder:  # removed a moment ago
            return smooth(picture, hole)
        network = _network(folder)
        names = [entry.name for entry in network.get_inputs()]
        made = network.run(None, {names[0]: colors.transpose(2, 0, 1)[None],
                                  names[1]: missing[None, None].astype(np.float32)})[0][0]
        result = np.clip(made.transpose(1, 2, 0) + 0.5, 0, 255).astype(np.uint8)
        _done[key] = result
        while len(_done) > _KEPT:
            _done.popitem(last=False)
    return _large(result, picture.size)


def _large(data: np.ndarray, size: tuple[int, int]) -> Image.Image:
    return Image.fromarray(data).resize(size, Image.Resampling.LANCZOS)


def _spots(hole: Image.Image) -> list[tuple[int, int, int, int]]:
    """The boxes of all separate places. Each gets its own turn, so that small ones stay sharp."""
    factor = max(1, max(hole.size) // 160)
    small = hole.filter(ImageFilter.MaxFilter(2 * (factor // 2) + 1)).resize(
        (max(1, hole.width // factor), max(1, hole.height // factor)), Image.Resampling.NEAREST).point(lambda v: 255 if v else 0)
    small = small.filter(ImageFilter.MaxFilter(5))
    whole = hole.getbbox()
    boxes = []
    while found := small.getbbox():
        if len(boxes) == _MAX_SPOTS:
            return [whole]
        row = np.asarray(small.crop((0, found[1], small.width, found[1] + 1)))[0]
        ImageDraw.floodfill(small, (int(row.argmax()), found[1]), 128)
        spot = small.point(lambda v: 255 if v == 128 else 0)
        left, top, right, bottom = spot.getbbox()
        area = left * factor, top * factor, right * factor + factor, bottom * factor + factor
        if inner := hole.crop(area).getbbox():
            boxes.append((area[0] + inner[0], area[1] + inner[1], area[0] + inner[2], area[1] + inner[3]))
        small = small.point(lambda v: 0 if v == 128 else v)
    return boxes or [whole]


def fill(image: Image.Image, hole: Image.Image) -> Image.Image:
    """`image` without what is under the white parts of `hole`."""
    if not hole.getbbox():
        return image
    if not ready():
        return smooth(image, hole)
    # Edges of objects are soft, so a little more than painted has to go.
    painted = hole
    hole = hole.filter(ImageFilter.MaxFilter(2 * max(2, round(min(image.size) / 300)) + 1))
    border = ImageChops.lighter(painted, hole.filter(ImageFilter.GaussianBlur(1)))  # only outside of what was painted
    result = image.convert("RGB")
    for left, top, right, bottom in _spots(hole):
        side = max(round(2.2 * max(right - left, bottom - top)), min(_SIDE, max(image.size)))
        side = min(side, max(image.size))
        x, y = (max(0, min((a + b - side) // 2, total - side)) for a, b, total in
                ((left, right, image.width), (top, bottom, image.height)))
        # A picture that is narrower than the square is continued with its mirror image.
        part = _square(result, x, y, side)
        gap = Image.new("L", (side, side))
        gap.paste(hole.crop((x, y, min(x + side, image.width), min(y + side, image.height))))
        result.paste(_invent(part, gap).crop((0, 0, min(side, image.width - x), min(side, image.height - y))), (x, y),
                     border.crop((x, y, min(x + side, image.width), min(y + side, image.height))))
    if image.mode == "RGBA":
        result = result.convert("RGBA")
        alpha = image.getchannel("A")
        if alpha.getextrema()[0] < 255:
            alpha = smooth(Image.merge("RGB", (alpha,) * 3), hole).getchannel(0)
        result.putalpha(alpha)
    return result


def _square(image: Image.Image, x: int, y: int, side: int) -> Image.Image:
    part = np.asarray(image.crop((x, y, min(x + side, image.width), min(y + side, image.height))))
    down, across = side - part.shape[0], side - part.shape[1]
    return Image.fromarray(np.pad(part, ((0, down), (0, across), (0, 0)), "symmetric"))


def smooth(image: Image.Image, hole: Image.Image) -> Image.Image:
    """Continue the colours from the edge of the hole. Good for logos on even backgrounds."""
    box = hole.getbbox()
    if not box:
        return image
    room = max(8, (box[2] - box[0]) // 4, (box[3] - box[1]) // 4)
    area = max(0, box[0] - room), max(0, box[1] - room), min(image.width, box[2] + room), min(image.height, box[3] + room)
    data = np.asarray(image.crop(area), np.float32)
    known = (np.asarray(hole.crop(area)) == 0).astype(np.float32)[..., None]
    if not known.any():
        return image
    filled = _pulled(data * known, known)
    result = image.copy()
    result.paste(Image.fromarray(np.clip(filled + 0.5, 0, 255).astype(np.uint8), image.mode), area[:2], hole.crop(area))
    return result


def _pulled(colors: np.ndarray, weight: np.ndarray) -> np.ndarray:
    """Smaller and smaller versions have fewer holes; on the way back they fill the larger ones."""
    height, width = weight.shape[:2]
    if weight.min() >= 1 or max(height, width) <= 1:
        return colors / np.maximum(weight, 1e-6)
    padded = ((0, height % 2), (0, width % 2), (0, 0))
    half = [np.pad(entry, padded, "edge").reshape((height + 1) // 2, 2, (width + 1) // 2, 2, -1).sum((1, 3))
            for entry in (colors, weight)]
    most = np.maximum(1, half[1])  # whole pixels count as much as four of them
    below = _pulled(half[0] / most, half[1] / most)
    large = np.repeat(np.repeat(below, 2, 0), 2, 1)
    edge = np.pad(large, ((1, 1), (1, 1), (0, 0)), "edge")
    soft = (edge[:-2, 1:-1] + edge[2:, 1:-1] + edge[1:-1, :-2] + edge[1:-1, 2:] + 2 * large) / 6
    return colors + (1 - weight) * soft[:height, :width]
