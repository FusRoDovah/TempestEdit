"""Subtitles as a list of cues, so that they can follow cuts and changes of speed."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from tempestedit.core import media
from tempestedit.core.errors import ProcessingError

_TIME = r"(?:(\d+):)?(\d{1,2}):(\d{2})[,.](\d{1,3})"
_LINE = re.compile(rf"\s*{_TIME}\s*-->\s*{_TIME}")
_SHORTEST = 0.05  # seconds; what is left of a cue at a cut can be too short to read


@dataclass(frozen=True)
class Cue:
    start: float
    end: float
    text: str


@dataclass(frozen=True)
class Span:
    """A part of the source and the place where it appears in the result."""
    start: float
    end: float
    place: float
    speed: float = 1.0


def _seconds(hours: str | None, minutes: str, seconds: str, fraction: str) -> float:
    return int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds) + int(fraction.ljust(3, "0")) / 1000


def parse(text: str) -> list[Cue]:
    """Read SRT text."""
    cues: list[Cue] = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip("\ufeff\n ")):
        lines = block.split("\n")
        for number, line in enumerate(lines):
            if match := _LINE.match(line):
                parts = match.groups()
                cues.append(Cue(_seconds(*parts[:4]), _seconds(*parts[4:]),
                                "\n".join(lines[number + 1:]).strip()))
                break
    return [cue for cue in cues if cue.text]


def _stamp(seconds: float) -> str:
    ms = max(0, round(seconds * 1000))
    return f"{ms // 3_600_000:02}:{ms // 60_000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


def write(cues: Iterable[Cue], target: Path) -> None:
    target.write_text("".join(f"{number}\n{_stamp(cue.start)} --> {_stamp(cue.end)}\n{cue.text}\n\n"
                              for number, cue in enumerate(cues, 1)), encoding="utf-8")


def remap(cues: Iterable[Cue], spans: Iterable[Span], shift: float = 0) -> list[Cue]:
    """The cues at the times at which their parts of the source appear in the result."""
    given = list(cues)
    result = []
    for span in spans:
        for cue in given:
            start, end = max(span.start, cue.start + shift), min(span.end, cue.end + shift)
            if end - start >= _SHORTEST:
                result.append(Cue(span.place + (start - span.start) / span.speed,
                                  span.place + (end - span.start) / span.speed, cue.text))
    return sorted(result, key=lambda cue: cue.start)


def as_utf8(file: Path, folder: Path) -> Path:
    """A copy with a plain name in UTF-8. Subtitle files come in all kinds of encodings."""
    data = file.read_bytes()
    encodings = ["utf-16"] if data[:2] in (b"\xff\xfe", b"\xfe\xff") else ["utf-8-sig", "cp1252"]
    for encoding in encodings:
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = data.decode("latin-1")
    copy = folder / f"{uuid.uuid4().hex[:8]}{file.suffix.lower()}"
    copy.write_text(text, encoding="utf-8", newline="\n")
    return copy


def read(file: Path, folder: Path, track: int | None = None) -> list[Cue]:
    """The cues of a subtitle file, or of a subtitle track of a video."""
    target = folder / f"{uuid.uuid4().hex[:8]}.srt"
    source = file if track is not None else as_utf8(file, folder)
    try:
        media.run(["-i", str(source), "-map", f"0:s:{track or 0}", "-c:s", "srt", str(target)])
    except ProcessingError as exc:
        raise ProcessingError(f"The subtitles in {file.name} could not be read") from exc
    return parse(target.read_text("utf-8", "replace"))
