"""FFmpeg runs with progress and cancel, and facts about media files."""

from __future__ import annotations

import json
import logging
import re
import subprocess
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from tempestedit.core.errors import Cancelled, ProcessingError
from tempestedit.system import tools

log = logging.getLogger(__name__)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


_running: set[subprocess.Popen[str]] = set()
_running_lock = threading.Lock()
_closing = False
# Subtitles that are pictures cannot be converted to text formats.
_PICTURE_SUBTITLES = {"hdmv_pgs_subtitle", "dvd_subtitle", "dvb_subtitle", "xsub"}


@dataclass(frozen=True)
class MediaInfo:
    duration: float
    width: int
    height: int
    fps: float


@dataclass(frozen=True)
class Video:
    codec: str
    width: int  # as shown, so turned and with square pixels
    height: int
    fps: float
    plain: bool  # square pixels, so the size needs no correction
    hdr: bool


@dataclass(frozen=True)
class Audio:
    codec: str
    rate: int
    channels: int
    bits: int  # 0 for formats with loss
    language: str


@dataclass(frozen=True)
class Subtitle:
    codec: str
    language: str
    title: str
    text: bool


@dataclass(frozen=True)
class Facts:
    """Everything about a media file that operations and the user interface need."""
    duration: float
    bitrate: int
    video: Video | None
    audio: tuple[Audio, ...]
    subtitles: tuple[Subtitle, ...]
    tags: dict[str, str]
    cover: bool


def _program(name: str) -> str:
    found = tools.find(name)
    if not found:
        raise ProcessingError("FFmpeg was not found. Run tools\\fetch_tools.py to download it")
    return found


def stop_all() -> None:
    """End every running ffmpeg, because the program closes."""
    global _closing
    with _running_lock:
        _closing = True
        for process in _running:
            process.kill()


def run(args: list[str], duration: float = 0, step: Callable[[float], None] = lambda _: None,
        folder: Path | None = None) -> str:
    """Run ffmpeg in `folder` and return its messages. `step` gets the progress and may raise to
    stop the program."""
    command = [_program("ffmpeg"), "-hide_banner", "-nostdin", "-y", "-nostats",
               "-progress", "pipe:1", *args]
    with tempfile.TemporaryFile() as log_file:
        with _running_lock:
            if _closing:
                raise Cancelled
            process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=log_file, text=True,
                                       creationflags=NO_WINDOW, cwd=folder)
            _running.add(process)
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
            with _running_lock:
                _running.discard(process)
        log_file.seek(0)
        output = log_file.read().decode("utf-8", "replace").strip()
    if code:
        if _closing:
            raise Cancelled
        log.info("ffmpeg %s\n%s", args, output)
        raise ProcessingError(f"FFmpeg failed: {_reason(output) or code}")
    return output


def _reason(output: str) -> str:
    """The line that says most about a failure. The last one is often only its consequence."""
    lines = [re.sub(r"^(\[[^\]]*\] )+", "", line) for line in output.splitlines()]
    vague = re.compile(r"Conversion failed|Nothing was written|Error while (filtering|processing)|"
                       r"Task finished|Terminating thread|Could not open encoder before")
    useful = [line for line in lines if line.strip() and not vague.search(line)]
    return (useful or lines or [""])[-1][:140]


def _number(value: object) -> float:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0.0


def _ratio(text: object, separator: str = "/") -> float:
    top, _, bottom = str(text or "").partition(separator)
    return _number(top) / _number(bottom) if _number(bottom) else 0.0


def _video(stream: dict[str, Any]) -> Video:
    width, height = int(stream.get("width") or 0), int(stream.get("height") or 0)
    shape = _ratio(stream.get("sample_aspect_ratio"), ":") or 1.0
    shown = max(1, round(width * shape)), height
    turned = any(abs(int(_number(data.get("rotation")))) % 180 == 90
                 for data in stream.get("side_data_list", []))
    fps = _ratio(stream.get("avg_frame_rate")) or _ratio(stream.get("r_frame_rate"))
    return Video(stream.get("codec_name", "?"), *(shown[::-1] if turned else shown),
                 fps=fps if fps < 1000 else 0.0, plain=abs(shape - 1) < 0.001,
                 hdr=stream.get("color_transfer") in ("smpte2084", "arib-std-b67"))


def inspect(file: Path) -> Facts:
    result = subprocess.run(
        [_program("ffprobe"), "-v", "error", "-show_format", "-show_streams", "-of", "json",
         str(file)], capture_output=True, text=True, encoding="utf-8", errors="replace",
        creationflags=NO_WINDOW)
    if result.returncode:
        if not file.is_file():
            raise FileNotFoundError(2, "", str(file))
        raise ProcessingError("This file is damaged or not a media file")
    data = json.loads(result.stdout)
    streams, about = data.get("streams", []), data.get("format", {})
    moving = cover = None
    audio, subtitles = [], []
    for stream in streams:
        kind, tags = stream.get("codec_type"), stream.get("tags", {})
        language = tags.get("language", "")
        language = "" if language == "und" else language
        if kind == "video" and stream.get("disposition", {}).get("attached_pic"):
            cover = stream
        elif kind == "video" and stream.get("width"):
            moving = moving or stream
        elif kind == "audio":
            lossless = re.match(r"pcm_|flac|alac|ape|wavpack|tta", stream.get("codec_name", ""))
            bits = int(_number(stream.get("bits_per_raw_sample"))
                       or _number(stream.get("bits_per_sample")) or 16) if lossless else 0
            audio.append(Audio(stream.get("codec_name", "?"), int(_number(stream.get("sample_rate"))),
                               int(stream.get("channels") or 0), bits, language))
        elif kind == "subtitle":
            codec = stream.get("codec_name", "?")
            subtitles.append(Subtitle(codec, language, tags.get("title", ""),
                                      codec not in _PICTURE_SUBTITLES))
    # OGG keeps its tags in the audio stream.
    first = next((s for s in streams if s.get("codec_type") == "audio"), {})
    tags = {key.lower(): str(value) for key, value in
            {**(first.get("tags", {}) if not moving else {}), **about.get("tags", {})}.items()}
    duration = _number(about.get("duration")) or max(
        (_number(stream.get("duration")) for stream in streams), default=0.0)
    return Facts(duration, int(_number(about.get("bit_rate"))), _video(moving) if moving else None,
                 tuple(audio), tuple(subtitles), tags, bool(cover))


def frame_times(file: Path) -> list[float]:
    """How many seconds every picture of a file is shown."""
    result = subprocess.run(
        [_program("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries", "frame=duration_time", "-of",
         "csv=p=0", str(file)], capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
    return [_number(line.strip().strip(",")) for line in result.stdout.splitlines() if line.strip()]


def probe(file: Path) -> MediaInfo:
    """The most important facts about a video."""
    facts = inspect(file)
    if not facts.video:
        raise ProcessingError("This file contains no video")
    return MediaInfo(facts.duration, facts.video.width, facts.video.height, facts.video.fps)


def lead(file: Path, position: float) -> float:
    """How many seconds earlier to begin reading. Jumps in these formats often go too far."""
    streams = (".ts", ".m2ts", ".mts", ".mpg", ".mpeg", ".vob")
    return min(position, 8.0) if file.suffix.lower() in streams else 0.0


def still(file: Path, position: float, target: Path, side: int) -> None:
    """One picture of a video, at most `side` pixels wide and high."""
    early = lead(file, position)
    run(["-ss", f"{position - early:.3f}", "-i", str(file), "-ss", f"{early:.3f}", "-frames:v", "1", "-vf", fit(side), str(target)])
    if not target.is_file():
        raise ProcessingError("There is no picture at this position")


def fit(side: int) -> str:
    """A filter that only ever makes the picture smaller."""
    return (f"scale='min({side},iw)':'min({side},ih)'"
            ":force_original_aspect_ratio=decrease:flags=lanczos")
