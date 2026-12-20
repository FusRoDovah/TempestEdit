"""Convert subtitle files, shift their times, and take subtitle tracks out of videos."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

from tempestedit.core import media, subtitles
from tempestedit.core.detect import SUBTITLE, VIDEO, FileInfo
from tempestedit.core.errors import ProcessingError
from tempestedit.operations import edits
from tempestedit.operations.base import Context, Operation


class SubtitleConvert(Operation):
    id = "subtitles.convert"
    reusable = True
    title = "Convert subtitles"

    def accepts(self, info: FileInfo) -> bool:
        return info.kind in (SUBTITLE, VIDEO)

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        return {"format": edits.choice(options, "format", ("srt", "vtt", "ass"), "srt"),
                "shift": edits.number(options, "shift", -3_600_000, 3_600_000, 0)}

    def summary(self, options: dict[str, Any]) -> str:
        shift = f" · {options['shift'] / 1000:+g} s" if options["shift"] else ""
        return options["format"].upper() + shift

    def run(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        if info.kind == SUBTITLE:
            target = folder / f"result.{options['format']}"
            self._convert(info.path, None, options, folder, target)
            return target
        tracks = media.inspect(info.path).subtitles
        readable = [number for number, track in enumerate(tracks) if track.text]
        if not readable:
            raise ProcessingError("The subtitles of this video are pictures, not text" if tracks
                                  else "This video contains no subtitle tracks")
        output = folder / "result"
        output.mkdir()
        files = []
        for done, number in enumerate(readable):
            context.step(done / len(readable))
            language = "".join(filter(str.isalnum, tracks[number].language))
            files.append(output / f"{info.path.stem} {number + 1}{f' {language}' if language else ''}"
                                  f".{options['format']}")
            self._convert(info.path, number, options, folder, files[-1])
        return files[0].rename(folder / f"result.{options['format']}") if len(files) == 1 else output

    @staticmethod
    def _convert(source: Path, track: int | None, options: dict[str, Any], folder: Path,
                 target: Path) -> None:
        if not options["shift"]:  # keeps the styles of ASS files
            given = source if track is not None else subtitles.as_utf8(source, folder)
            media.run(["-i", str(given), "-map", f"0:s:{track or 0}", str(target)])
            return
        shift = options["shift"] / 1000
        cues = [replace(cue, start=max(0.0, cue.start + shift), end=cue.end + shift)
                for cue in subtitles.read(source, folder, track) if cue.end + shift > 0]
        if not cues:
            raise ProcessingError("All subtitles would be before the beginning")
        moved = folder / "moved.srt"
        subtitles.write(cues, moved)
        media.run(["-i", str(moved), str(target)])
