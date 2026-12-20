"""Cut, merge, improve and convert sound, also the sound of videos, and edit its tags."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable

from PIL import Image

from tempestedit.core import media, timeline
from tempestedit.core.detect import AUDIO, VIDEO, FileInfo, detect
from tempestedit.core.errors import ProcessingError
from tempestedit.core.timeline import Segment
from tempestedit.operations import edits
from tempestedit.operations.base import Context, Operation
from tempestedit.operations.image_convert import open_image, to_rgb
from tempestedit.operations.video import _fades

COPY = "copy"
# Format: (extension, encoder, highest bitrate, or 0 for formats without loss)
FORMATS = {
    "mp3": ("mp3", "libmp3lame", 320), "m4a": ("m4a", "aac", 512), "ogg": ("ogg", "libvorbis", 480),
    "opus": ("opus", "libopus", 450), "aac": ("aac", "aac", 512), "wma": ("wma", "wmav2", 320),
    "flac": ("flac", "flac", 0), "wav": ("wav", "pcm", 0), "alac": ("m4a", "alac", 0),
    "aiff": ("aiff", "pcm", 0),
}
# Where a sound track fits in without conversion
_HOMES = {"aac": "m4a", "alac": "m4a", "mp3": "mp3", "vorbis": "ogg", "opus": "opus", "flac": "flac",
          "wmav2": "wma", "ac3": "ac3", "eac3": "eac3", "dts": "dts"}
TAGS = ("title", "artist", "album", "album_artist", "genre", "date", "track")
_WITH_COVER = ("mp3", "m4a", "flac", "aiff")
_EFFECTS = {"denoise": "noise reduced", "silence": "silence removed", "bass": "bass", "treble": "treble",
            "compress": "evened out", "normalize": "normalized", "reverse": "reversed"}
_LOUDNESS = "I=-16:TP=-1.5:LRA=11"


class AudioConvert(Operation):
    id = "audio.convert"
    reusable = True
    only_here = ("clips", "segments", "separate")
    title = "Convert audio"

    def accepts(self, info: FileInfo) -> bool:
        return info.kind in (AUDIO, VIDEO)

    # Options ------------------------------------------------------------

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        fmt = edits.choice(options, "format", (*FORMATS, COPY), "mp3")
        cleaned = {
            **timeline.clean(options), "format": fmt,
            "bitrate": edits.number(options, "bitrate", 32, 512, 192),
            "rate": edits.choice(options, "rate", (0, 22050, 32000, 44100, 48000, 96000), 0),
            "bits": edits.choice(options, "bits", (0, 16, 24), 0),
            "channels": edits.choice(options, "channels", (0, 1, 2), 0),
            "speed": edits.number(options, "speed", 10, 1000, 100),
            "volume": edits.number(options, "volume", -40, 40, 0),
            "fade_in": edits.number(options, "fade_in", 0, 60_000, 0),
            "fade_out": edits.number(options, "fade_out", 0, 60_000, 0),
            "denoise": edits.number(options, "denoise", 0, 100, 0),
            "bass": edits.number(options, "bass", -20, 20, 0),
            "treble": edits.number(options, "treble", -20, 20, 0),
            **{key: bool(options.get(key)) for key in ("silence", "compress", "normalize", "reverse")},
            "metadata": bool(options.get("metadata", True)),
            "tags": {key: str((options.get("tags") or {}).get(key) or "").strip()[:500] for key in TAGS},
            "cover": edits.choice(options, "cover", ("keep", "remove", "file"), "keep"),
            "cover_file": str(options.get("cover_file") or ""),
        }
        if cleaned["cover"] == "file" and not cleaned["cover_file"]:
            raise ProcessingError("Choose an image for the cover")
        if fmt == COPY:
            changes = self._changes(cleaned)
            if changes:
                raise ProcessingError("Without conversion the sound cannot be changed "
                                      f"({', '.join(changes)}). Choose a format instead")
            if len(cleaned["segments"]) > 1 and not cleaned["separate"]:
                raise ProcessingError("Parts can only be joined with a conversion. Choose a format, or "
                                      "save the parts as separate files")
        return cleaned

    @staticmethod
    def _changes(options: dict[str, Any]) -> list[str]:
        parts = [f"speed {options['speed']}%"] if options["speed"] != 100 else []
        if options["volume"]:
            parts.append(f"volume {options['volume']:+} dB")
        if options["fade_in"] or options["fade_out"]:
            parts.append("faded")
        parts += [text for key, text in _EFFECTS.items() if options[key]]
        if options["channels"]:
            parts.append("mono" if options["channels"] == 1 else "stereo")
        if options["rate"]:
            parts.append(f"{options['rate'] / 1000:g} kHz")
        return parts

    def summary(self, options: dict[str, Any]) -> str:
        fmt = options["format"]
        parts = ["without conversion" if fmt == COPY else fmt.upper()]
        if fmt != COPY and FORMATS[fmt][2]:
            parts.append(f"{options['bitrate']} kbit/s")
        parts += timeline.summary(options) + self._changes(options)
        if any(options["tags"].values()) or options["cover"] != "keep" or not options["metadata"]:
            parts.append("new tags")
        return " · ".join(parts)

    def inputs(self, info: FileInfo, options: dict[str, Any]) -> list[Path]:
        return timeline.files(options, info.path)

    # Running ------------------------------------------------------------

    def run(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        segments = timeline.resolve(options, info.path)
        if not options["separate"]:
            return self._render(segments, options, folder, "result", context.step)
        output = folder / "result"
        output.mkdir()
        for number, segment in enumerate(segments):
            self._render([segment], options, output, f"{segment.path.stem} {number + 1:02}",
                         lambda done, n=number: context.step((n + done) / len(segments)), folder)
        return output

    def sample(self, info: FileInfo, options: dict[str, Any], clip: Path, position: float,
               folder: Path, length: float = 15.0) -> tuple[Path, int]:
        """A short piece of the result, and the size the whole result will have about."""
        segments = timeline.resolve(options, info.path)
        piece = timeline.window(segments, clip, position, length)
        target = self._render([piece], {**options, "fade_in": 0, "fade_out": 0, "cover": "remove"},
                              folder, "sample", lambda _: None)
        total = sum(segment.length for segment in segments)
        return target, round(target.stat().st_size * total / piece.length)

    def _render(self, segments: list[Segment], options: dict[str, Any], folder: Path, name: str,
                step: Callable[[float], None], work: Path | None = None) -> Path:
        work = work or folder
        for segment in segments:
            if not segment.facts.audio:
                raise ProcessingError(f"{segment.path.name} contains no sound")
        source = segments[0].facts.audio[0]
        if options["format"] == COPY:
            suffix = _HOMES.get(source.codec) or ("wav" if source.codec.startswith("pcm") else "mka")
            if source.codec.startswith("pcm") and segments[0].path.suffix.lower() in (".aif", ".aiff"):
                suffix = "aiff"
            codec = ["-c:a", "copy"]
        else:
            suffix = FORMATS[options["format"]][0]
            codec = self._codec(options, segments)
        target = folder / f"{name}.{suffix}"
        length = sum(segment.length for segment in segments) / (options["speed"] / 100)

        args: list[str] = []
        for segment in segments:
            args += segment.source(exact=options["format"] != COPY)
        cover = self._cover(segments[0], options, suffix, work)
        if cover:
            args += ["-i", str(cover)]
        if options["format"] == COPY:
            args += ["-map", "0:a:0"]
        else:
            graph = self._join(segments, options)
            effects = self._effects(options)
            if options["normalize"]:
                effects.append(self._loudness(args, graph, effects, length, work,
                                              lambda done: step(done * 0.4)))
            effects += self._finish(options, length)
            args += ["-filter_complex", ";\n".join([*graph, f"[joined]{','.join(effects) or 'anull'}[out]"]),
                     "-map", "[out]"]
        if cover:
            args += ["-map", f"{len(segments)}:v", "-c:v", "copy", "-disposition:v", "attached_pic",
                     "-metadata:s:v", "title=Album cover", "-metadata:s:v", "comment=Cover (front)"]
        args += [*codec, *self._about(segments, options, suffix), str(target)]
        base = 0.4 if options["normalize"] else 0.0
        media.run(args, length, lambda done: step(base + done * (1 - base)), work)
        return target

    @staticmethod
    def _join(segments: list[Segment], options: dict[str, Any]) -> list[str]:
        """All segments with the same rate and channels, one after another, as [joined]."""
        first = segments[0].facts.audio[0]
        rate = options["rate"] or first.rate or 44100
        layout = {1: "mono", 2: "stereo"}.get(options["channels"] or min(first.channels, 2), "stereo")
        if len(segments) == 1 and not options["channels"] and first.channels > 2 \
                and options["format"] not in ("mp3", "wma", "opus"):
            layout = ""  # surround sound stays as it is
        shape = f"aformat=sample_fmts=fltp:sample_rates={rate}" + (f":channel_layouts={layout}" if layout else "")
        graph = [f"[{number}:a:0]{segment.skip('atrim')}{shape},asetpts=PTS-STARTPTS[a{number}]"
                 for number, segment in enumerate(segments)]
        names = "".join(f"[a{number}]" for number in range(len(segments)))
        graph.append(f"{names}concat=n={len(segments)}:v=0:a=1[joined]" if len(segments) > 1
                     else "[a0]anull[joined]")
        return graph

    @staticmethod
    def _effects(options: dict[str, Any]) -> list[str]:
        chain = []
        if options["denoise"]:
            # The floor rises with the strength, so more than hiss is recognised as noise.
            chain.append(f"afftdn=nr={6 + options['denoise'] * 0.3:.1f}:nf={-60 + options['denoise'] * 0.3:.1f}")
        if options["silence"]:
            chain.append("silenceremove=start_periods=1:start_threshold=-50dB:"
                         "stop_periods=-1:stop_duration=0.4:stop_threshold=-50dB")
        if options["bass"]:
            chain.append(f"bass=g={options['bass']}")
        if options["treble"]:
            chain.append(f"treble=g={options['treble']}")
        if options["compress"]:
            chain.append("acompressor=threshold=-20dB:ratio=3:attack=15:release=250:makeup=2")
        if options["speed"] != 100:
            chain.append(timeline.tempo(options["speed"] / 100))
        if options["reverse"]:
            chain.append("areverse")
        return chain

    @staticmethod
    def _finish(options: dict[str, Any], length: float) -> list[str]:
        chain = []
        if options["volume"]:
            chain.append(f"volume={options['volume']}dB")
        if options["volume"] > 0 or options["bass"] > 0 or options["treble"] > 0 or options["compress"]:
            chain.append("alimiter=level=false:limit=0.97")
        if options["silence"] and options["fade_out"]:  # the end is only known when it is reached
            return [*chain, *_fades("afade", {**options, "fade_out": 0}, length),
                    f"areverse,afade=t=in:d={options['fade_out'] / 1000},areverse"]
        return chain + _fades("afade", options, length)

    @staticmethod
    def _loudness(inputs: list[str], graph: list[str], effects: list[str], length: float, work: Path,
                  step: Callable[[float], None]) -> str:
        """Measure first, so that the volume is changed evenly and not from moment to moment."""
        chain = ",".join([*effects, f"loudnorm={_LOUDNESS}:print_format=json"])
        output = media.run([*inputs, "-filter_complex", ";\n".join([*graph, f"[joined]{chain}[out]"]),
                            "-map", "[out]", "-f", "null", "-"], length, step, work)
        found = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", output)
        measured = json.loads(found[-1]) if found else {}
        if not measured or "inf" in str(measured.get("input_i")):
            return "anull"  # nothing but silence
        # Louder than the limit for peaks allows: then the limiter takes care of the peaks.
        gain = -16 - float(measured["input_i"])
        return f"volume={gain:.2f}dB,alimiter=level=false:limit=0.84"

    @staticmethod
    def _codec(options: dict[str, Any], segments: list[Segment]) -> list[str]:
        fmt = options["format"]
        _, encoder, most = FORMATS[fmt]
        if most:
            return ["-c:a", encoder, "-b:a", f"{min(most, options['bitrate'])}k"]
        deep = (options["bits"] or max(s.facts.audio[0].bits for s in segments)) > 16
        if encoder == "pcm":
            return ["-c:a", f"pcm_s{24 if deep else 16}{'be' if fmt == 'aiff' else 'le'}"]
        if encoder == "alac":
            return ["-c:a", "alac", "-sample_fmt", "s32p" if deep else "s16p"]
        return ["-c:a", "flac", "-sample_fmt", "s32" if deep else "s16",
                *(["-bits_per_raw_sample", "24"] if deep else [])]

    # Tags ---------------------------------------------------------------

    @staticmethod
    def _cover(segment: Segment, options: dict[str, Any], suffix: str, work: Path) -> Path | None:
        if suffix not in _WITH_COVER or options["cover"] == "remove":
            return None
        target = work / "cover.jpg"
        if options["cover"] == "file":
            image = to_rgb(open_image(detect(Path(options["cover_file"])))).convert("RGB")
            image.thumbnail((1200, 1200), Image.Resampling.LANCZOS)
            image.save(target, "JPEG", quality=90)
            return target
        if not segment.facts.cover or not options["metadata"]:
            return None
        media.run(["-i", str(segment.path), "-map", "0:v", "-map", "-0:V", "-frames:v", "1",
                   "-q:v", "2", "-update", "1", str(target)])
        return target if target.is_file() else None

    @staticmethod
    def _about(segments: list[Segment], options: dict[str, Any], suffix: str) -> list[str]:
        args = ["-map_metadata", "0" if options["metadata"] else "-1",
                "-map_chapters", "0" if options["metadata"] and len(segments) == 1 and segments[0].whole
                and options["speed"] == 100 and not options["silence"] else "-1"]
        tags = {key: value for key, value in segments[0].facts.tags.items()
                if key in (*TAGS, "comment", "composer", "disc")} if options["metadata"] else {}
        tags |= {key: value for key, value in options["tags"].items() if value}
        for key, value in tags.items():
            args += ["-metadata", f"{key}={value}"]
        if suffix == "mp3":
            args += ["-id3v2_version", "3"]  # Windows cannot read version 4
        elif suffix == "aiff":
            args += ["-write_id3v2", "1"]
        elif suffix == "m4a":
            args += ["-movflags", "+faststart"]
        return args
