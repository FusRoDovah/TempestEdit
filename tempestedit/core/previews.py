"""Small pictures for the user interface, and real test runs of image options."""

from __future__ import annotations

import base64
import io
import shutil
import uuid
from pathlib import Path
from typing import Any

from PIL import Image

from tempestedit import operations
from tempestedit.core import media
from tempestedit.core.detect import detect
from tempestedit.operations import animation
from tempestedit.operations.image_convert import to_rgb, open_image

_SIDE = 1100
_FRAME_SIDE = 480
_MAX_SHOWN = 30_000_000
_MIME = {"gif": "image/gif", "webp": "image/webp", "png": "image/png", "avif": "image/avif",
         "mp4": "video/mp4", "webm": "video/webm"}


def _encoded(data: bytes, mime: str) -> str:
    return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")


def _data_url(image: Image.Image) -> str:
    image = to_rgb(image).copy()  # thumbnail() changes the image itself
    image.thumbnail((_SIDE, _SIDE), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    # High quality: the preview must not add visible artefacts of its own.
    image.save(buffer, "WEBP", quality=95, method=2,
               icc_profile=image.info.get("icc_profile") or b"")
    return _encoded(buffer.getvalue(), "image/webp")


def picture(file: Path) -> dict[str, Any]:
    info = detect(file)
    image = open_image(info)
    return {"url": _data_url(image), "width": image.width, "height": image.height,
            "size": info.size, "format": info.format}


def open_clip(given: dict[str, Any]) -> dict[str, Any]:
    """Take a file apart for the frame editor."""
    clip = animation.to_clip(animation.clean_clip(given), Path())
    with animation.store.open(clip) as frames:
        return {"durations": frames.durations, "width": frames.size[0], "height": frames.size[1],
                "forever": frames.forever}


def frame_pictures(given: dict[str, Any], first: int, count: int) -> list[str]:
    """Small versions of some frames of a clip."""
    result = []
    with animation.store.open(animation.to_clip(animation.clean_clip(given), Path())) as frames:
        for index in range(first, min(first + count, len(frames.durations))):
            with Image.open(frames.file(index)) as image:
                image.thumbnail((_FRAME_SIDE, _FRAME_SIDE))
                buffer = io.BytesIO()
                image.save(buffer, "WEBP", quality=80, method=0)
            result.append(_encoded(buffer.getvalue(), "image/webp"))
    return result


def video_still(file: Path, position: float, temp: Path) -> str:
    temp.mkdir(parents=True, exist_ok=True)
    target = temp / f"{uuid.uuid4().hex[:12]}.jpg"
    try:
        media.still(file, position, target, _FRAME_SIDE * 2)
        return _encoded(target.read_bytes(), "image/jpeg")
    finally:
        target.unlink(missing_ok=True)


def animation_result(file: Path, options: dict[str, Any], temp: Path) -> dict[str, Any]:
    """Create the animation for real. The page plays the very file that would be saved."""
    operation = operations.find(animation.Animation.id)
    folder = temp / uuid.uuid4().hex[:12]
    folder.mkdir(parents=True)
    try:
        result = operation.run(detect(file), operation.clean(options), folder, operations.Context())
        size, mime = result.stat().st_size, _MIME.get(result.suffix[1:], "")
        shown = bool(mime) and size <= _MAX_SHOWN
        return {"size": size, "mime": mime if shown else "",
                "url": _encoded(result.read_bytes(), mime) if shown else ""}
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def trial(operation_id: str, file: Path, options: dict[str, Any], temp: Path) -> dict[str, Any]:
    """Run the operation for real in a temporary folder, so size and quality are exact."""
    operation = operations.find(operation_id)
    info = detect(file)
    operation.check(info)
    folder = temp / uuid.uuid4().hex[:12]
    folder.mkdir(parents=True)
    try:
        return picture(operation.run(info, operation.clean(options), folder, operations.Context()))
    finally:
        shutil.rmtree(folder, ignore_errors=True)
