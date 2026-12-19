"""FFmpeg runs with progress and cancel, and facts about media files."""

from __future__ import annotations

import json
import logging
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from tempestedit.core.errors import ProcessingError
from tempestedit.system import tools

log = logging.getLogger(__name__)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass(frozen=True)
class MediaInfo:
    duration: float
    width: int
    height: int
    fps: float


def _program(name: str) -> str:
    found = tools.find(name)
    if not found:
        raise ProcessingError("FFmpeg was not found. Run tools\\fetch_tools.py to download it")
    return found


def run(args: list[str], duration: float = 0, step: Callable[[float], None] = lambda _: None) -> None:
    """Run ffmpeg. `step` gets the progress and may raise to stop the program."""
    command = [_program("ffmpeg"), "-hide_banner", "-nostdin", "-y", "-nostats",
               "-progress", "pipe:1", *args]
    with tempfile.TemporaryFile() as log_file:
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=log_file, text=True,
                                   creationflags=NO_WINDOW)
        try:
            assert process.stdout
            done = 0.0
            for line in process.stdout:
                key, _, value = line.strip().partition("=")
                if key == "out_time_us" and value.isdigit() and duration:
                    done = min(1.0, int(value) / 1e6 / duration)
                step(done)
            code = process.wait()
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
        log_file.seek(0)
        output = log_file.read().decode("utf-8", "replace").strip()
    if code:
        log.info("ffmpeg %s\n%s", args, output)
        raise ProcessingError(f"FFmpeg failed: {output.splitlines()[-1][:140] if output else code}")


def probe(file: Path) -> MediaInfo:
    """Facts about the first video stream. Cover pictures do not count as video."""
    result = subprocess.run(
        [_program("ffprobe"), "-v", "error", "-show_entries",
         "format=duration:stream=codec_type,width,height,avg_frame_rate,duration"
         ":stream_disposition=attached_pic:stream_side_data=rotation", "-of", "json", str(file)],
        capture_output=True, text=True, encoding="utf-8", creationflags=NO_WINDOW)
    if result.returncode:
        raise ProcessingError("This file is damaged or not a media file")
    data = json.loads(result.stdout)
    stream = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"
                   and not s.get("disposition", {}).get("attached_pic")), None)
    if not stream:
        raise ProcessingError("This file contains no video")
    top, _, bottom = stream.get("avg_frame_rate", "0/1").partition("/")
    width, height = stream["width"], stream["height"]
    turned = any(abs(int(d.get("rotation", 0))) % 180 == 90 for d in stream.get("side_data_list", []))
    return MediaInfo(
        duration=float(data.get("format", {}).get("duration") or stream.get("duration") or 0),
        width=height if turned else width, height=width if turned else height,
        fps=float(top) / float(bottom) if float(bottom or 0) else 0.0)


def still(file: Path, position: float, target: Path, side: int) -> None:
    """One picture of a video, at most `side` pixels wide and high."""
    run(["-ss", f"{position:.3f}", "-i", str(file), "-frames:v", "1", "-vf", fit(side), str(target)])
    if not target.is_file():
        raise ProcessingError("There is no picture at this position")


def fit(side: int) -> str:
    """A filter that only ever makes the picture smaller."""
    return (f"scale='min({side},iw)':'min({side},ih)'"
            ":force_original_aspect_ratio=decrease:flags=lanczos")
