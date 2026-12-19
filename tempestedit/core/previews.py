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
from tempestedit.core.detect import detect
from tempestedit.core.errors import ProcessingError
from tempestedit.operations.image_convert import to_rgb, open_image

_SIDE = 1100


def _data_url(image: Image.Image) -> str:
    image = to_rgb(image).copy()  # thumbnail() changes the image itself
    image.thumbnail((_SIDE, _SIDE), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    # High quality: the preview must not add visible artefacts of its own.
    image.save(buffer, "WEBP", quality=95, method=2,
               icc_profile=image.info.get("icc_profile") or b"")
    return "data:image/webp;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def picture(file: Path) -> dict[str, Any]:
    info = detect(file)
    image = open_image(info)
    return {"url": _data_url(image), "width": image.width, "height": image.height,
            "size": info.size, "format": info.format}


def trial(operation_id: str, file: Path, options: dict[str, Any], temp: Path) -> dict[str, Any]:
    """Run the operation for real in a temporary folder, so size and quality are exact."""
    operation = operations.find(operation_id)
    info = detect(file)
    if not operation.accepts(info):
        raise ProcessingError(f"{info.format.upper()} files are not supported here")
    folder = temp / uuid.uuid4().hex[:12]
    folder.mkdir(parents=True)
    try:
        return picture(operation.run(info, operation.clean(options), folder, operations.Context()))
    finally:
        shutil.rmtree(folder, ignore_errors=True)
