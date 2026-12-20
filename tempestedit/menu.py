"""What the entries in the menu of Explorer do, without the main window."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from tempestedit import conversions, operations
from tempestedit.core.detect import AUDIO, IMAGE, VIDEO, FileInfo, detect
from tempestedit.core.errors import ProcessingError, describe
from tempestedit.core.jobs import JobEngine


def compress(info: FileInfo) -> tuple[str, dict[str, Any]]:
    """The same format, but smaller."""
    if info.animated:
        if info.format == "gif":
            return "animation", {"format": "gif", "colors": 128, "lossy": 40}
        return "animation", {"format": "apng" if info.format == "png" else info.format, "quality": 60}
    if info.kind == IMAGE and operations.find("image.convert").accepts(info):
        if info.format == "png":
            return "image.convert", {"format": "png", "palette": True}
        return "image.convert", {"format": info.format if info.format in ("jpg", "webp", "avif", "heic", "jxl") else "webp", "quality": 70}
    if info.kind == VIDEO:
        return "video.convert", {"format": "mp4", "quality": 55}
    if info.kind == AUDIO:
        return "audio.convert", {"format": info.format if info.format in ("mp3", "m4a", "ogg", "opus") else "m4a", "bitrate": 128}
    for operation in ("pdf.compress", "document.compress"):
        if operations.find(operation).accepts(info):
            return operation, {}
    raise ProcessingError(f"{info.format.upper()} files cannot be made smaller")


def _plan(action: str, info: FileInfo) -> tuple[str, dict[str, Any]]:
    name, _, what = action.partition(":")
    if name == "convert":
        return conversions.resolve(info, what)
    if name == "compress":
        return compress(info)
    if name == "extract":
        return "archive.extract", {}
    raise ProcessingError(f"Unknown action: {action}")


def run(engine: JobEngine, action: str, files: list[str], beside: bool) -> list[str]:
    """Start the jobs. Returns the problems with files that do not fit."""
    if action.startswith("pack:"):
        engine.submit("archive.create", [Path(files[0])], {"format": action[5:], "sources": files}, beside)
        return []
    groups: dict[str, tuple[str, dict[str, Any], list[Path]]] = {}
    problems = []
    for file in map(Path, files):
        try:
            operation, options = _plan(action, detect(file))
        except Exception as exc:
            problems.append(f"{file.name}: {describe(exc)}")
            continue
        groups.setdefault(repr((operation, options)), (operation, options, []))[2].append(file)
    for operation, options, chosen in groups.values():
        engine.submit(operation, chosen, options, beside)
    return problems
