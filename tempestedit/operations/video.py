"""Cut, merge, change, convert and compress videos."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from functools import cache
from pathlib import Path
from typing import Any, Callable

from PIL import Image

from tempestedit.core import media, subtitles, timeline
from tempestedit.core.detect import VIDEO, FileInfo
from tempestedit.core.errors import ProcessingError
from tempestedit.core.timeline import Segment
from tempestedit.operations import edits
from tempestedit.operations.base import Context, Operation
from tempestedit.system import phone

COPY = "copy"


@dataclass(frozen=True)
class Container:
    video: tuple[str, ...]
    audio: str
    subtitles: str = ""  # codec for subtitle tracks, empty if there cannot be any


CONTAINERS = {
    "mp4": Container(("h264", "h265", "av1"), "aac", "mov_text"),
    "mkv": Container(("h264", "h265", "av1", "vp9"), "aac", "srt"),
    "webm": Container(("vp9", "av1"), "libopus", "webvtt"),
    "mov": Container(("h264", "h265"), "aac", "mov_text"),
    "m4v": Container(("h264",), "aac", "mov_text"),
    "ts": Container(("h264", "h265"), "aac"),
    "avi": Container(("mpeg4",), "libmp3lame"),
    "wmv": Container(("wmv2",), "wmav2"),
    "flv": Container(("h264",), "aac"),
    "mpeg": Container(("mpeg2",), "mp2"),
}
_SPEEDS = ("fast", "balanced", "small")
_EFFORTS = (*_SPEEDS, "hardware")
_CARDS = ("nvenc", "qsv", "amf")
_ENCODERS = {"h264": "h264", "h265": "hevc", "av1": "av1"}
_PLACES = {"top-left": ("{m}", "{m}"), "top-right": ("W-w-{m}", "{m}"), "center": ("(W-w)/2", "(H-h)/2"),
           "bottom-left": ("{m}", "H-h-{m}"), "bottom-right": ("W-w-{m}", "H-h-{m}")}
_MPEG2_RATES = (24, 25, 30, 50, 60)
_REVERSE_LIMIT = 6_000_000_000  # bytes; the whole video has to fit into memory
_QUALITY = ("-crf", "-q:v", "-b:v", "-cq", "-global_quality", "-qp_i", "-qp_p", "-rc")  # replaced by a bit rate
_SEPIA = ("colorchannelmixer=.393:.769:.189:0:.349:.686:.168:0:.272:.534:.131")


@cache
def hardware(codec: str) -> str:
    """The encoder of the graphics card for this kind of video. Empty if it has none that works."""
    for maker in ("nvenc", "qsv", "amf") if codec in _ENCODERS else ():
        encoder = f"{_ENCODERS[codec]}_{maker}"
        try:  # FFmpeg knows them all; only a try tells whether the card and its driver do
            media.run(["-f", "lavfi", "-i", "color=s=320x240:d=0.2", "-pix_fmt", "nv12", "-c:v", encoder, "-f", "null", "-"])
            return encoder
        except ProcessingError:
            continue
    return ""


def _on_graphics_card(encoder: str, loss: int) -> list[str]:
    level = str(round((24 if encoder.startswith("av1") else 18) + (0.4 if encoder.startswith("av1") else 0.24) * loss))
    if encoder.endswith("nvenc"):
        return ["-c:v", encoder, "-preset", "p5", "-rc", "vbr", "-b:v", "0", "-cq", level]
    if encoder.endswith("qsv"):
        return ["-c:v", encoder, "-preset", "medium", "-global_quality", level]
    return ["-c:v", encoder, "-quality", "balanced", "-rc", "cqp", "-qp_i", level, "-qp_p", level]


def _codec_args(codec: str, options: dict[str, Any]) -> list[str]:
    """Encoder, speed and quality. Quality 75 is hard to tell from the original."""
    loss = 100 - options["quality"]
    if options["effort"] == "hardware" and (encoder := hardware(codec)):
        return _on_graphics_card(encoder, loss)
    speed = _SPEEDS.index(options["effort"]) if options["effort"] in _SPEEDS else 0
    if codec == "h264":
        return ["-c:v", "libx264", "-preset", ("veryfast", "medium", "slow")[speed],
                "-crf", str(round(16 + 0.24 * loss))]
    if codec == "h265":
        return ["-c:v", "libx265", "-preset", ("faster", "medium", "slow")[speed],
                "-crf", str(round(19 + 0.24 * loss))]
    if codec == "av1":
        return ["-c:v", "libsvtav1", "-preset", ("10", "7", "4")[speed],
                "-crf", str(round(22 + 0.36 * loss))]
    if codec == "vp9":
        return ["-c:v", "libvpx-vp9", "-row-mt", "1", "-deadline", "good",
                "-cpu-used", ("5", "3", "1")[speed], "-b:v", "0", "-crf", str(round(22 + 0.36 * loss))]
    encoder = {"mpeg4": "mpeg4", "wmv2": "wmv2", "mpeg2": "mpeg2video"}[codec]
    return ["-c:v", encoder, "-q:v", str(round(2 + 0.2 * loss))]


def _even(value: float) -> int:
    return max(2, round(value / 2) * 2)


def _sec(value: float) -> str:
    return f"{value:.4f}"


@dataclass
class _Plan:
    """One ffmpeg call in the making."""
    inputs: list[str]
    graph: list[str]
    picture: str = ""
    sounds: tuple[str, ...] = ()
    count: int = 0

    def add(self, args: list[str]) -> int:
        self.inputs += args
        self.count += 1
        return self.count - 1


class VideoConvert(Operation):
    id = "video.convert"
    reusable = True
    only_here = ("clips", "segments", "separate")
    title = "Convert video"

    def accepts(self, info: FileInfo) -> bool:
        return info.kind == VIDEO

    # Options ------------------------------------------------------------

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        fmt = edits.choice(options, "format", CONTAINERS, "mp4")
        codecs = CONTAINERS[fmt].video
        codec = options.get("codec") or codecs[0]
        if codec != COPY and codec not in codecs:
            raise ProcessingError(f"{fmt.upper()} files cannot hold {codec} video")
        cleaned = {
            **edits.clean(options), **timeline.clean(options),
            "format": fmt, "codec": codec,
            "mode": edits.choice(options, "mode", ("quality", "size"), "quality"),
            "quality": edits.number(options, "quality", 1, 100, 75),
            "megabytes": edits.number(options, "megabytes", 1, 100_000, 25),
            "effort": edits.choice(options, "effort", _EFFORTS, "balanced"),
            "fps": edits.number(options, "fps", 0, 240, 0),
            "speed": edits.number(options, "speed", 10, 1000, 100),
            "reverse": bool(options.get("reverse")),
            "deinterlace": bool(options.get("deinterlace")),
            "fade_in": edits.number(options, "fade_in", 0, 60_000, 0),
            "fade_out": edits.number(options, "fade_out", 0, 60_000, 0),
            "audio": edits.choice(options, "audio", ("keep", "remove", "file"), "keep"),
            "audio_file": str(options.get("audio_file") or ""),
            "volume": edits.number(options, "volume", 0, 400, 100),
            "audio_bitrate": edits.number(options, "audio_bitrate", 32, 512, 160),
            "subtitles": edits.choice(options, "subtitles", ("keep", "remove", "file"), "keep"),
            "subtitle_file": str(options.get("subtitle_file") or ""),
            "subtitle_shift": edits.number(options, "subtitle_shift", -3_600_000, 3_600_000, 0),
            "burn": bool(options.get("burn")),
            "watermark": str(options.get("watermark") or ""),
            "watermark_place": edits.choice(options, "watermark_place", _PLACES, "bottom-right"),
            "watermark_size": edits.number(options, "watermark_size", 1, 100, 15),
            "watermark_opacity": edits.number(options, "watermark_opacity", 1, 100, 80),
            "metadata": bool(options.get("metadata", True)),
        }
        for key, file in (("audio", "audio_file"), ("subtitles", "subtitle_file")):
            if cleaned[key] == "file" and not cleaned[file]:
                raise ProcessingError(f"Choose the file for the {key}")
        if codec == COPY:
            self._check_copy(cleaned)
        return cleaned

    @staticmethod
    def _check_copy(options: dict[str, Any]) -> None:
        changes = edits.summary(options)
        for key, default, text in (("speed", 100, "speed"), ("fps", 0, "frame rate"),
                                   ("reverse", False, "reversed"), ("fade_in", 0, "fade"),
                                   ("fade_out", 0, "fade"), ("volume", 100, "volume"),
                                   ("deinterlace", False, "deinterlaced"), ("watermark", "", "watermark")):
            if options[key] != default:
                changes.append(text)
        if options["burn"] and options["subtitles"] != "remove":
            changes.append("burned in subtitles")
        if changes:
            raise ProcessingError("Without conversion the picture and sound cannot be changed "
                                  f"({', '.join(changes)}). Choose a video format instead")

    def summary(self, options: dict[str, Any]) -> str:
        parts = [options["format"].upper()]
        if options["codec"] == COPY:
            parts.append("without conversion")
        else:
            if len(CONTAINERS[options["format"]].video) > 1:
                parts.append(options["codec"].upper())
            parts.append(f"about {options['megabytes']} MB" if options["mode"] == "size"
                         else f"quality {options['quality']}%")
        parts += timeline.summary(options) + edits.summary(options)
        for text, wanted in ((f"speed {options['speed']}%", options["speed"] != 100),
                             (f"{options['fps']} FPS", options["fps"]), ("reversed", options["reverse"]),
                             ("no sound", options["audio"] == "remove"),
                             ("new sound", options["audio"] == "file"),
                             ("watermark", options["watermark"]),
                             ("subtitles in the picture", options["burn"]),
                             ("on the graphics card", options["effort"] == "hardware" and options["codec"] != COPY)):
            if wanted:
                parts.append(text)
        return " · ".join(parts)

    def inputs(self, info: FileInfo, options: dict[str, Any]) -> list[Path]:
        return timeline.files(options, info.path)

    # Running ------------------------------------------------------------

    def run(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        segments = timeline.resolve(options, info.path)
        if not options["separate"]:
            target = folder / f"result.{options['format']}"
            self._render(segments, options, target, folder, context.step)
            return target
        output = folder / "result"
        output.mkdir()
        total, before = sum(s.length for s in segments), 0.0
        for number, segment in enumerate(segments, 1):
            self._render([segment], options,
                         output / f"{segment.path.stem} {number:02}.{options['format']}", folder,
                         lambda done, b=before, s=segment: context.step((b + done * s.length) / total))
            before += segment.length
        return output

    def sample(self, info: FileInfo, options: dict[str, Any], clip: Path, position: float,
               folder: Path, length: float = 5.0) -> tuple[Path, int]:
        """A short piece of the result, and the size the whole result will have about."""
        segments = timeline.resolve(options, info.path)
        total = sum(segment.length for segment in segments)
        piece = timeline.window(segments, clip, position, length)
        target = folder / f"sample.{options['format']}"
        self._render([piece], {**options, "separate": False, "fade_in": 0, "fade_out": 0}, target, folder,
                     lambda _: None, whole=total, canvas=segments[0].facts.video)
        size = target.stat().st_size * total / piece.length
        if options["mode"] == "size" and options["codec"] != COPY:
            size = options["megabytes"] * 1_000_000
        return target, round(size)

    def _render(self, segments: list[Segment], options: dict[str, Any], target: Path, folder: Path,
                step: Callable[[float], None], whole: float | None = None,
                canvas: media.Video | None = None) -> None:
        """`canvas` decides about size and frame rate, normally the first video. `whole` is the length
        of the complete result, if this is only a sample of it."""
        for segment in segments:
            if not segment.facts.video:
                raise ProcessingError(f"{segment.path.name} contains no video")
        if options["codec"] == COPY:
            self._copy(segments, options, target, folder, step)
            return
        container = CONTAINERS[options["format"]]
        speed = options["speed"] / 100
        length = sum(segment.length for segment in segments) / speed
        tracks, burned = self._subtitles(segments, options, folder)

        plan = _Plan([], [])
        for segment in segments:
            plan.add(segment.source())
        canvas = canvas or segments[0].facts.video
        assert canvas
        self._join(plan, segments, canvas, options)
        self._picture(plan, canvas, options, folder, length, burned)
        self._sound(plan, options, length)
        added = [plan.add(["-i", file.name]) for file, _ in tracks] if container.subtitles else []

        args = list(plan.inputs)
        graph = ";\n".join(plan.graph)
        if len(graph) > 6000:  # Windows limits the length of a command
            (folder / "graph.txt").write_text(graph, encoding="utf-8")
            args += ["-/filter_complex", "graph.txt"]
        else:
            args += ["-filter_complex", graph]
        args += ["-map", plan.picture]
        sound: list[str] = []
        for name in plan.sounds:
            sound += ["-map", name]
        sound += self._sound_codec(options) if plan.sounds else []
        extra: list[str] = []
        for number, index in enumerate(added):
            extra += ["-map", f"{index}:s"]
            if tracks[number][1]:
                extra += [f"-metadata:s:s:{number}", f"language={tracks[number][1]}"]
        if added:
            extra += ["-c:s", container.subtitles]
        extra += self._about(segments, options)
        if options["format"] in ("mp4", "mov", "m4v"):
            extra += ["-movflags", "+faststart"]

        codec = _codec_args(options["codec"], options) 
        on_card = codec[1].endswith(_CARDS)
        codec += ["-pix_fmt", "nv12" if on_card else "yuv420p"]
        if options["format"] in ("ts", "mpeg"):
            codec += ["-g", "25"]  # players can only jump to complete pictures there
        if options["codec"] == "h265" and options["format"] in ("mp4", "mov"):
            codec += ["-tag:v", "hvc1"]  # Apple players need it
        end = [*sound, *extra, "-t", _sec(length), str(target)]
        if options["mode"] == "size":
            self._sized(args, codec, end, options, len(plan.sounds), (whole or length * speed) / speed,
                        length, folder, step, quick=whole is not None)
        else:
            media.run([*args, *codec, *end], length, step, folder)

    @staticmethod
    def _sized(args: list[str], codec: list[str], end: list[str], options: dict[str, Any],
               sounds: int, total: float, length: float, folder: Path,
               step: Callable[[float], None], quick: bool) -> None:
        """Hit a file size. Two runs: the first one finds out which scenes need most data."""
        budget = options["megabytes"] * 8_000 * 0.98  # kilobits, a little is needed for the container
        kilobits = round(budget / total - sounds * options["audio_bitrate"])
        if kilobits < 40:
            raise ProcessingError(f"{options['megabytes']} MB are not enough for a video of "
                                  f"{round(total)} seconds")
        codec = [part for index, part in enumerate(codec)
                 if part not in _QUALITY and (index == 0 or codec[index - 1] not in _QUALITY)]
        if codec[1].endswith(_CARDS):
            # One run only, so the first result tells how far off the encoder is.
            def once(rate: int, part: Callable[[float], None]) -> None:
                media.run([*args, *codec, "-b:v", f"{rate}k", "-maxrate", f"{rate}k", "-bufsize", f"{rate}k", *end], length, part, folder)
            once(kilobits, step if quick else lambda done: step(done / 2))
            wanted = options["megabytes"] * 1_000_000
            made = (folder / end[-1]).stat().st_size
            if not quick and made > wanted:
                once(max(40, round(kilobits * wanted / made * 0.96)), lambda done: step(0.5 + done / 2))
            return
        codec += ["-b:v", f"{kilobits}k"]
        if quick or options["codec"] not in ("h264", "h265", "vp9"):
            media.run([*args, *codec, *end], length, step, folder)
            return
        for number in (1, 2):
            passes = (["-x265-params", f"pass={number}:stats=passes"] if options["codec"] == "h265"
                      else ["-pass", str(number), "-passlogfile", "passes"])
            media.run([*args, *codec, *passes, *(["-an", "-f", "null", "-"] if number == 1 else end)],
                      length, lambda done, n=number: step((done + n - 1) / 2), folder)

    # The parts of the filter graph --------------------------------------

    @staticmethod
    def _join(plan: _Plan, segments: list[Segment], canvas: media.Video,
              options: dict[str, Any]) -> None:
        """Every segment with the same size, frame rate and kind of sound, then one after another."""
        several = len(segments) > 1
        width, height = canvas.width, canvas.height
        rate = options["fps"] or canvas.fps or 30
        counts = {len(segment.facts.audio) for segment in segments}
        sounds = 0 if options["audio"] != "keep" else counts.pop() if len(counts) == 1 else 1
        for number, segment in enumerate(segments):
            video = segment.facts.video
            assert video
            chain = []
            if options["deinterlace"]:
                chain.append("bwdif=mode=send_frame")
            if video.hdr:  # bright colours would look grey on normal screens otherwise
                chain.append("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,"
                             "tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv")
            if (video.width, video.height) != (width, height):
                # As large as it fits, also when the pixels are not square.
                chain.append(f"scale='min({width},trunc(round({height}*dar)/2)*2)':'min({height},trunc(round({width}/dar)/2)*2)',"
                             f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2")
            elif not video.plain:
                chain.append(f"scale={width}:{height}")
            if several:
                chain.append(f"fps={rate:.5f}")
            chain.append("setsar=1,format=yuv420p,setpts=PTS-STARTPTS")
            plan.graph.append(f"[{number}:v:0]{segment.skip('trim')}{','.join(chain)}[v{number}]")
            for track in range(sounds):
                if track < len(segment.facts.audio):
                    # Sound that begins late or ends early must not move what follows.
                    plan.graph.append(
                        f"[{number}:a:{track}]aresample=48000:async=1:first_pts=0,"
                        f"{segment.skip('atrim')}asetpts=PTS-STARTPTS,"
                        f"aformat=sample_fmts=fltp:channel_layouts=stereo,"
                        f"apad,atrim=0:{_sec(segment.length)},asetpts=PTS-STARTPTS"
                        f"[a{number}_{track}]")
                else:
                    plan.graph.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{_sec(segment.length)}"
                                      f"[a{number}_{track}]")
        if several:
            streams = "".join(f"[v{n}]" + "".join(f"[a{n}_{t}]" for t in range(sounds))
                              for n in range(len(segments)))
            outputs = "[v]" + "".join(f"[a_{t}]" for t in range(sounds))
            plan.graph.append(f"{streams}concat=n={len(segments)}:v=1:a={sounds}{outputs}")
        plan.picture = "[v]" if several else "[v0]"
        plan.sounds = tuple(f"[a_{t}]" if several else f"[a0_{t}]" for t in range(sounds))

    @staticmethod
    def _picture(plan: _Plan, video: media.Video, options: dict[str, Any], folder: Path,
                 length: float, burned: Path | None) -> None:
        width, height, chain = video.width, video.height, []
        if options["crop"] != edits.FULL:
            left, top, right, bottom = options["crop"]
            box = _even((right - left) * width), _even((bottom - top) * height)
            box = min(box[0], width // 2 * 2), min(box[1], height // 2 * 2)
            chain.append(f"crop={box[0]}:{box[1]}:{min(round(left * width), width - box[0])}:"
                         f"{min(round(top * height), height - box[1])}")
            width, height = box
        if options["rotate"]:
            chain.append({90: "transpose=clock", 180: "hflip,vflip", 270: "transpose=cclock"}[options["rotate"]])
            if options["rotate"] != 180:
                width, height = height, width
        chain += [name for name, key in (("hflip", "flip_h"), ("vflip", "flip_v")) if options[key]]
        size = tuple(map(_even, edits.target_size((width, height), options)))
        if max(size) > 8192:
            raise ProcessingError("Videos can have at most 8192 pixels per side")
        if size != (width, height):
            chain.append(f"scale={size[0]}:{size[1]}:flags=lanczos,setsar=1")
        chain += _look(options, size)
        if options["speed"] != 100:
            chain.append(f"setpts=PTS*{100 / options['speed']:.6f}")
        if options["fps"] or options["speed"] != 100:
            chain.append(f"fps={options['fps'] or video.fps or 30:.5f}")
        if options["codec"] == "mpeg2":
            rate = options["fps"] or video.fps or 25
            chain.append(f"fps={min(_MPEG2_RATES, key=lambda allowed: abs(allowed - rate))}")
        if options["reverse"]:
            if length * (options["fps"] or video.fps or 30) * math.prod(size) * 1.5 > _REVERSE_LIMIT:
                raise ProcessingError("This video is too long or too large to be played backwards")
            chain.append("reverse")
        if burned:
            chain.append(f"subtitles=filename={burned.name}")
        picture = plan.picture
        if chain:
            plan.graph.append(f"{picture}{','.join(chain)}[look]")
            picture = "[look]"
        if options["watermark"]:
            picture = _watermark(plan, picture, size, options, folder)
        if options["text"]:
            edits.text_layer(size, options).save(folder / "text.png")
            index = plan.add(["-i", "text.png"])
            plan.graph.append(f"{picture}[{index}:v]overlay=alpha=premultiplied[text]")
            picture = "[text]"
        fades = _fades("fade", options, length)
        if phone.ACTIVE and (options["codec"] in ("h265", "av1") or plan.picture == "[v]"):
            # FFmpeg 7 on the phone forgets the frame rate on the way. These two reckon with it, and joined parts need one.
            fades = [*fades, f"fps={min(240, options['fps'] or video.fps or 30):.5f}"]
        plan.graph.append(f"{picture}{','.join([*fades, 'format=yuv420p'])}[picture]")
        plan.picture = "[picture]"

    @staticmethod
    def _sound(plan: _Plan, options: dict[str, Any], length: float) -> None:
        chain = []
        if options["audio"] == "file":
            file = Path(options["audio_file"])
            if not media.inspect(file).audio:
                raise ProcessingError(f"{file.name} contains no sound")
            index = plan.add(["-i", str(file)])
            plan.sounds = (f"[{index}:a:0]",)
            chain.append(f"aformat=sample_fmts=fltp:channel_layouts=stereo,"
                         f"apad,atrim=0:{_sec(length)}")
        else:
            if options["speed"] != 100:
                chain.append(timeline.tempo(options["speed"] / 100))
            if options["reverse"]:
                chain.append("areverse")
        if options["volume"] != 100:
            chain.append(f"volume={options['volume'] / 100}")
            if options["volume"] > 100:
                chain.append("alimiter=level=false:limit=0.97")
        chain = [*chain, *_fades("afade", options, length)] or ["anull"]
        for number, name in enumerate(plan.sounds):
            plan.graph.append(f"{name}{','.join(chain)}[sound{number}]")
        plan.sounds = tuple(f"[sound{number}]" for number in range(len(plan.sounds)))

    @staticmethod
    def _sound_codec(options: dict[str, Any]) -> list[str]:
        codec = CONTAINERS[options["format"]].audio
        most = {"mp2": 384, "libmp3lame": 320, "wmav2": 320, "libopus": 450}.get(codec, 512)
        bitrate = max(64 if codec == "mp2" else 32, min(most, options["audio_bitrate"]))
        if codec == "mp2":  # knows only certain steps
            bitrate = min((64, 96, 128, 160, 192, 224, 256, 320, 384), key=lambda b: abs(b - bitrate))
        return ["-c:a", codec, "-b:a", f"{bitrate}k"]

    # Subtitles ----------------------------------------------------------

    @staticmethod
    def _subtitles(segments: list[Segment], options: dict[str, Any], folder: Path
                   ) -> tuple[list[tuple[Path, str]], Path | None]:
        """Files for subtitle tracks with their languages, and the file to draw into the picture."""
        if options["subtitles"] == "remove":
            return [], None
        speed, shift = options["speed"] / 100, options["subtitle_shift"] / 1000
        places: list[tuple[Segment, subtitles.Span]] = []
        at = 0.0
        for segment in segments:
            places.append((segment, subtitles.Span(segment.start, segment.end, at, speed)))
            at += segment.length / speed
        simple = len(segments) == 1 and segments[0].whole and speed == 1 and not options["reverse"]

        def finish(cues: list[subtitles.Cue], name: str) -> Path:
            if options["reverse"]:
                cues = [replace(cue, start=at - cue.end, end=at - cue.start) for cue in reversed(cues)]
            subtitles.write(cues, folder / name)
            return folder / name

        if options["subtitles"] == "file":
            # The times of the file belong to the first video.
            file, first = Path(options["subtitle_file"]), segments[0].path
            if options["burn"] and simple and not shift and file.suffix.lower() in (".ass", ".ssa"):
                return [], subtitles.as_utf8(file, folder)  # keeps its fonts and colours
            cues = subtitles.remap(subtitles.read(file, folder),
                                   [span for segment, span in places if segment.path == first], shift)
            if not cues:
                raise ProcessingError("No subtitle falls into the chosen part of the video")
            made = finish(cues, "track0.srt")
            return ([], made) if options["burn"] else ([(made, "")], None)

        result = []
        tracks = {segment.path: [number for number, track in enumerate(segment.facts.subtitles)
                                 if track.text] for segment in segments}
        wanted = max(map(len, tracks.values()))
        if options["burn"]:
            wanted = min(wanted, 1)
        elif not CONTAINERS[options["format"]].subtitles:
            wanted = 0
        for number in range(wanted):
            cues, language = [], ""
            for path, available in tracks.items():
                if number < len(available):
                    spans = [span for segment, span in places if segment.path == path]
                    cues += subtitles.remap(subtitles.read(path, folder, available[number]), spans, shift)
                    language = language or next(segment.facts.subtitles[available[number]].language
                                                for segment in segments if segment.path == path)
            if cues:
                cues.sort(key=lambda cue: cue.start)
                result.append((finish(cues, f"track{number}.srt"), language))
        if options["burn"]:
            return [], result[0][0] if result else None
        return result, None

    @staticmethod
    def _about(segments: list[Segment], options: dict[str, Any]) -> list[str]:
        """Title, date and so on. Chapters only fit if nothing was moved."""
        untouched = len(segments) == 1 and segments[0].whole and options["speed"] == 100 \
            and not options["reverse"]
        return ["-map_metadata", "0" if options["metadata"] else "-1",
                "-map_chapters", "0" if untouched and options["metadata"] else "-1"]

    # Without conversion -------------------------------------------------

    def _copy(self, segments: list[Segment], options: dict[str, Any], target: Path, folder: Path,
              step: Callable[[float], None]) -> None:
        container, fmt = CONTAINERS[options["format"]], options["format"]
        length = sum(segment.length for segment in segments)
        if len(segments) == 1:
            source = segments[0].source(exact=False)
        else:
            if not all(segment.whole for segment in segments):
                raise ProcessingError("Several parts of a video can only be joined with a conversion. "
                                      "Choose a video format, or save the parts as separate files")
            kinds = {(s.facts.video, tuple((a.codec, a.rate, a.channels) for a in s.facts.audio))
                     for s in segments}
            if len(kinds) > 1:
                raise ProcessingError("These videos differ in size, frame rate or format, so they can "
                                      "only be joined with a conversion")
            quoted = (str(segment.path).replace("'", "'\\''") for segment in segments)
            (folder / "list.txt").write_text("".join(f"file '{path}'\n" for path in quoted), "utf-8")
            source = ["-f", "concat", "-safe", "0", "-i", "list.txt"]
        plan = _Plan([], [])
        plan.add(source)
        args = ["-map", "0:v:0", "-c", "copy"]
        if options["audio"] == "keep":
            args += ["-map", "0:a?"]
        elif options["audio"] == "file":
            index = plan.add(["-i", options["audio_file"]])
            args += ["-map", f"{index}:a:0", "-af", f"apad,atrim=0:{_sec(length)}",
                     *self._sound_codec(options)]
        if options["subtitles"] != "remove" and container.subtitles:
            tracks, _ = self._subtitles(segments, options, folder)
            for number, (file, language) in enumerate(tracks):
                args += ["-map", f"{plan.add(['-i', file.name])}:s"]
                if language:
                    args += [f"-metadata:s:s:{number}", f"language={language}"]
            args += ["-c:s", container.subtitles]
        if fmt in ("mp4", "mov", "m4v"):
            args += ["-movflags", "+faststart"]
            if segments[0].facts.video and segments[0].facts.video.codec == "hevc":
                args += ["-tag:v", "hvc1"]
        try:
            media.run([*plan.inputs, *args, *self._about(segments, options), "-t", _sec(length),
                       "-avoid_negative_ts", "make_zero", str(target)], length, step, folder)
        except ProcessingError as exc:
            raise ProcessingError(f"This video does not fit into a {fmt.upper()} file without "
                                  "conversion. MKV can hold almost everything") from exc


def _fades(name: str, options: dict[str, Any], length: float) -> list[str]:
    begin, end = options["fade_in"] / 1000, options["fade_out"] / 1000
    return ([f"{name}=t=in:st=0:d={min(begin, length)}"] if begin else []) + \
        ([f"{name}=t=out:st={_sec(max(0.0, length - end))}:d={min(end, length)}"] if end else [])


def _look(options: dict[str, Any], size: tuple[int, int]) -> list[str]:
    """The same changes as edits.look(), as ffmpeg filters."""
    chain = []
    if options["brightness"] != 100:
        factor = options["brightness"] / 100
        chain.append("format=gbrp,lutrgb=" + ":".join(f"{c}='clip(val*{factor},0,255)'" for c in "rgb"))
    if options["contrast"] != 100 or options["saturation"] != 100:
        chain.append(f"eq=contrast={options['contrast'] / 100}:saturation={options['saturation'] / 100}")
    if options["filter"] != "none":
        chain.append({"grayscale": "hue=s=0", "sepia": _SEPIA, "invert": "negate"}[options["filter"]])
    if options["blur"]:
        chain.append(f"gblur=sigma={options['blur'] / 100 * max(size) / 40:.3f}")
    if options["sharpen"]:
        chain.append(f"unsharp=5:5:{options['sharpen'] / 100 * 3:.2f}")
    return chain


def _watermark(plan: _Plan, picture: str, size: tuple[int, int], options: dict[str, Any],
               folder: Path) -> str:
    from tempestedit.core.detect import detect
    from tempestedit.operations.image_convert import open_image
    file = Path(options["watermark"])
    mark = open_image(detect(file)).convert("RGBA")
    factor = min(size[0] * options["watermark_size"] / 100 / mark.width, size[1] / mark.height)
    mark = mark.resize((max(1, round(mark.width * factor)), max(1, round(mark.height * factor))),
                       Image.Resampling.LANCZOS)
    mark.putalpha(mark.getchannel("A").point(lambda value: value * options["watermark_opacity"] / 100))
    mark.save(folder / "mark.png")
    index = plan.add(["-i", "mark.png"])
    margin = round(min(size) * 0.03)
    x, y = (text.format(m=margin) for text in _PLACES[options["watermark_place"]])
    plan.graph.append(f"{picture}[{index}:v]overlay={x}:{y}[marked]")
    return "[marked]"
