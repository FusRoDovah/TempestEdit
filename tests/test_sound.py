"""The sound of screen recordings. Nothing is recorded here: the pieces that Windows would deliver are made up."""

import io
import math
import struct
import subprocess
import time

import pytest

from tempestedit.core import media
from tempestedit.core.errors import ProcessingError
from tempestedit.system import recorder, sound, tools

needs_ffmpeg = pytest.mark.skipif(not tools.find("ffmpeg"), reason="FFmpeg is missing")


def tone(seconds, level=8000):
    return b"".join(struct.pack("<hh", *[round(level * math.sin(index * 0.1))] * 2) for index in range(round(seconds * sound.RATE)))


def test_silence_fills_the_time_without_sound():
    file = io.BytesIO()
    aligned = sound.Aligned(file, 10.0)
    aligned.add(10.5, b"\1\1\1\1" * 480)
    aligned.add(10.51, b"\2\2\2\2" * 480)
    aligned.add(13.0, b"\3\3\3\3" * 480)
    data = file.getvalue()
    assert data.index(b"\1") == 24000 * 4 and data.index(b"\2") == 24480 * 4 and data.index(b"\3") == 144000 * 4


def test_small_differences_do_not_tear_the_sound():
    file = io.BytesIO()
    aligned = sound.Aligned(file, 0.0)
    for number in range(100):
        aligned.add(number * 0.01 + 0.004 * (-1) ** number, b"\1\1\1\1" * 480)
    assert file.getvalue() == b"\1\1\1\1" * 48000


def test_sound_from_before_the_beginning_is_dropped():
    file = io.BytesIO()
    sound.Aligned(file, 1.0).add(0.5, b"\1\1\1\1" * 24000 + b"\2\2\2\2" * 10)
    assert file.getvalue() == b"\2\2\2\2" * 10


def test_begin_of_the_video():
    now = time.perf_counter()
    text = f"Duration: N/A, start: {time.time() - 2:.6f}, bitrate"
    assert recorder.video_begin(text, now - 5, now) == pytest.approx(now - 2, abs=0.05)
    assert recorder.video_begin(text, now - 1, now) == now - 1  # impossible
    assert recorder.video_begin("", now, now) == now


class Broken:

    def __init__(self, kind, file):
        self.kind, self.file, self.stopped = kind, file, False

    def start(self):
        if self.kind in self.denied_kinds:
            raise sound.SoundError(0x80070005)

    def stop(self):
        self.stopped = True


def test_missing_devices(tmp_path, monkeypatch):
    monkeypatch.setattr(sound, "Track", Broken)
    Broken.denied_kinds = (sound.SYSTEM,)  # nobody asked for it explicitly, so the recording goes on
    assert [track.kind for track in recorder._listen_to({"system": True, "microphone": True}, tmp_path)] == ["microphone"]
    Broken.denied_kinds = (sound.MICROPHONE,)
    with pytest.raises(ProcessingError, match="privacy"):
        recorder._listen_to({"system": True, "microphone": True}, tmp_path)
    assert recorder._listen_to({}, tmp_path) == []


@needs_ffmpeg
@pytest.mark.parametrize("count", [1, 2])
def test_sound_is_added_at_the_right_time(tmp_path, count):
    video = tmp_path / "video.mp4"
    media.run(["-f", "lavfi", "-i", "color=s=64x64:r=10:d=3", "-pix_fmt", "yuv420p", str(video)])
    tracks = []
    for number in range(count):
        file = tmp_path / f"{number}.pcm"
        # It begins half a second before the video, and the tone comes after 1.5 seconds. It is shorter than the video.
        file.write_bytes(bytes(round(1.5 * sound.RATE) * 4) + tone(0.5))
        tracks.append((file, 0.5))
    target = tmp_path / "result.mp4"
    recorder.add_sound(video, tracks, target)
    facts = media.inspect(target)
    assert facts.duration == pytest.approx(3, abs=0.1) and len(facts.audio) == 1
    raw = subprocess.run([tools.find("ffmpeg"), "-v", "error", "-i", str(target), "-f", "s16le", "-ac", "1", "-ar", "8000", "-"], capture_output=True).stdout
    values = struct.unpack(f"<{len(raw) // 2}h", raw)
    loud = [index / 8000 for index, value in enumerate(values) if abs(value) > 1000]
    assert loud[0] == pytest.approx(1.0, abs=0.05) and loud[-1] == pytest.approx(1.5, abs=0.05)
