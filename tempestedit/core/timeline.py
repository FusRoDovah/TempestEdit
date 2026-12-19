"""Parts of media files in a row. Trimming, cutting, splitting and merging are all the same:
a list of segments, each a part of one file.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from tempestedit.core import media
from tempestedit.core.errors import ProcessingError

MAX_SEGMENTS = 100
SHORTEST = 0.04  # seconds
_WHOLE = 0.05  # this close to the end of a file counts as its end


@dataclass(frozen=True)
class Segment:
    path: Path
    start: float
    end: float
    facts: media.Facts

    @property
    def length(self) -> float:
        return self.end - self.start

    @property
    def whole(self) -> bool:
        return self.start < _WHOLE and self.end > self.facts.duration - _WHOLE

    def source(self, exact: bool = True) -> list[str]:
        """The ffmpeg input for this part. skip() has to follow, except without conversion."""
        if self.whole:
            return ["-i", str(self.path)]
        early = media.lead(self.path, self.start) if exact else 0.0
        return ["-ss", f"{self.start - early:.3f}", "-t", f"{self.length + early:.3f}",
                "-i", str(self.path)]

    def skip(self, name: str) -> str:
        """The beginning of a filter chain that removes what source() reads too early."""
        early = 0.0 if self.whole else media.lead(self.path, self.start)
        return f"{name}=start={early:.3f}," if early else ""


def clean(options: dict[str, Any]) -> dict[str, Any]:
    """`clips` are files, `segments` lists [clip, start, end]. Without them a job uses its whole
    file. An end of None means the end of the file."""
    clips = [str(clip) for clip in options.get("clips") or []]
    segments = []
    for clip, start, end in options.get("segments") or []:
        if not 0 <= int(clip) < len(clips):
            raise ProcessingError("A part belongs to an unknown file")
        start = max(0.0, float(start or 0))
        end = None if end is None else float(end)
        if end is not None and end - start < SHORTEST:
            raise ProcessingError("A part is too short")
        segments.append([int(clip), start, end])
    if clips and not segments:
        raise ProcessingError("There is nothing left")
    if len(segments) > MAX_SEGMENTS:
        raise ProcessingError(f"At most {MAX_SEGMENTS} parts are possible")
    return {"clips": clips, "segments": segments,
            "separate": bool(options.get("separate")) and len(segments) > 1}


def summary(options: dict[str, Any]) -> list[str]:
    count = len(options["segments"])
    files = len({segment[0] for segment in options["segments"]})
    if count > 1:
        text = f"{count} parts" + (f" of {files} files" if files > 1 else "")
        return [text + (" as separate files" if options["separate"] else "")]
    if count and (options["segments"][0][1] or options["segments"][0][2] is not None):
        return ["trimmed"]
    return []


def files(options: dict[str, Any], path: Path) -> list[Path]:
    used = sorted({segment[0] for segment in options["segments"]})
    return [Path(options["clips"][clip]) for clip in used] or [path]


def resolve(options: dict[str, Any], path: Path) -> list[Segment]:
    given = options["segments"] or [[0, 0.0, None]]
    clips = [Path(clip) for clip in options["clips"]] or [path]
    facts = {clip: media.inspect(clips[clip]) for clip in {segment[0] for segment in given}}
    result = []
    for clip, start, end in given:
        length = facts[clip].duration
        if length <= 0:
            raise ProcessingError(f"The length of {clips[clip].name} is unknown")
        end = length if end is None else min(end, length)
        if end - start < SHORTEST:
            raise ProcessingError(f"A part starts behind the end of {clips[clip].name}")
        result.append(Segment(clips[clip], start, end, facts[clip]))
    return result


def window(segments: list[Segment], clip: Path, position: float, length: float) -> Segment:
    """A short piece around a position, for a preview."""
    fitting = [s for s in segments if s.path == clip and s.start <= position <= s.end]
    segment = (fitting or segments)[0]
    start = min(max(segment.start, position if fitting else segment.start),
                max(segment.start, segment.end - length))
    return Segment(segment.path, start, min(segment.end, start + length), segment.facts)


def tempo(speed: float) -> str:
    """A filter that changes the speed of sound without changing its pitch."""
    steps = []
    while speed < 0.5:
        steps.append("atempo=0.5")
        speed /= 0.5
    return ",".join([*steps, f"atempo={speed:.5f}"])
