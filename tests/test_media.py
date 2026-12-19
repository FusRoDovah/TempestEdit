import subprocess

import pytest
from PIL import Image

from tempestedit import operations
from tempestedit.core import media, subtitles
from tempestedit.core.detect import detect
from tempestedit.core.errors import ProcessingError
from tempestedit.core.subtitles import Cue, Span
from tempestedit.system import tools

pytestmark = pytest.mark.skipif(not tools.find("ffmpeg"), reason="needs FFmpeg")
SRT = "1\n00:00:00,500 --> 00:00:01,000\nfirst\n\n2\n00:00:02,000 --> 00:00:02,800\nsecond\nline\n\n"


def ffmpeg(*args):
    media.run([str(arg) for arg in args])


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    """color.mp4: 3 s, each second another colour, with a tone in the middle second only."""
    folder = tmp_path_factory.mktemp("media")
    parts = [f"color={color}:s=320x180:r=25:d=1" for color in ("red", "lime", "blue")]
    (folder / "subs.srt").write_text(SRT)
    ffmpeg("-f", "lavfi", "-i", f"{parts[0]}[a];{parts[1]}[b];{parts[2]}[c];[a][b][c]concat=n=3",
           "-f", "lavfi", "-i", "sine=1000:r=44100:d=3,volume='between(t,1,2)':eval=frame",
           "-i", folder / "subs.srt", "-map", "0", "-map", "1", "-map", "2", "-metadata:s:s:0",
           "language=ger", "-pix_fmt", "yuv420p", "-c:s", "mov_text", "-metadata", "title=Colours",
           "-g", "5", folder / "color.mp4")
    ffmpeg("-f", "lavfi", "-i", "color=yellow:s=100x200:r=10:d=1", "-pix_fmt", "yuv420p",
           folder / "tall.mp4")
    ffmpeg("-f", "lavfi", "-i", "sine=440:r=44100:d=2", "-metadata", "title=Tone", "-metadata",
           "artist=Somebody", "-ac", "2", folder / "tone.flac")
    Image.new("RGB", (300, 300), "orange").save(folder / "cover.png")
    return folder


def run(operation_id, path, folder, **options):
    operation = operations.find(operation_id)
    work = folder / f"work{len(list(folder.iterdir()))}"
    work.mkdir()
    info = detect(path)
    operation.check(info)
    return operation.run(info, operation.clean(options), work, operations.Context())


def colour(file, at, spot=(0.5, 0.5)):
    """The main colour of one frame at a place, as the letters of its bright channels."""
    target = file.with_suffix(f".{at}.png")
    media.still(file, at, target, 4000)
    with Image.open(target) as image:
        pixel = image.convert("RGB").getpixel((int(spot[0] * image.width), int(spot[1] * image.height)))
    return "".join(name for name, value in zip("rgb", pixel) if value > 110)


def loudness(file, start, length):
    """Mean volume in dB."""
    output = media.run(["-ss", str(start), "-t", str(length), "-i", str(file), "-map", "0:a:0", "-af",
                        "volumedetect", "-f", "null", "-"])
    return float(output.split("mean_volume:")[1].split()[0])


# Video ------------------------------------------------------------------


@pytest.mark.parametrize("fmt, codec, expected", [
    ("mp4", "h264", "h264"), ("mp4", "h265", "hevc"), ("mp4", "av1", "av1"), ("mkv", "vp9", "vp9"),
    ("webm", "vp9", "vp9"), ("mov", "h265", "hevc"), ("m4v", "h264", "h264"), ("ts", "h264", "h264"),
    ("avi", "mpeg4", "mpeg4"), ("wmv", "wmv2", "wmv2"), ("flv", "h264", "h264"),
    ("mpeg", "mpeg2", "mpeg2video")])
def test_formats(files, tmp_path, fmt, codec, expected):
    result = run("video.convert", files / "color.mp4", tmp_path, format=fmt, codec=codec, effort="fast")
    facts = media.inspect(result)
    assert facts.video.codec == expected and (facts.video.width, facts.video.height) == (320, 180)
    assert facts.duration == pytest.approx(3, abs=0.25) and len(facts.audio) == 1
    assert detect(result).kind == "video"
    assert colour(result, 1.5) == "g"
    assert [track.language for track in facts.subtitles] == \
        (["ger"] if fmt in ("mp4", "mkv", "webm", "mov", "m4v") else [])


def test_cuts_and_joins(files, tmp_path):
    color, tall = str(files / "color.mp4"), str(files / "tall.mp4")
    result = run("video.convert", files / "color.mp4", tmp_path, clips=[color, tall],
                 segments=[[0, 2.0, None], [1, 0, None], [0, 0.5, 1.5]])
    facts = media.inspect(result)
    assert facts.duration == pytest.approx(3, abs=0.1) and facts.video.fps == 25
    assert (facts.video.width, facts.video.height) == (320, 180)
    assert [colour(result, at) for at in (0.5, 1.5, 2.2, 2.8)] == ["b", "rg", "r", "g"]
    assert colour(result, 1.5, (0.1, 0.5)) == ""  # black beside the tall video
    # The tone belongs to the green second only.
    assert loudness(result, 0.1, 2.2) < -50 and loudness(result, 2.6, 0.3) > -30
    cues = subtitles.read(result, tmp_path, 0)
    assert [(cue.text, round(cue.start, 2)) for cue in cues] == [("second\nline", 0.0), ("first", 2.0)]


@pytest.mark.parametrize("fmt", ["ts", "mpeg"])
def test_exact_cuts_in_streams(files, tmp_path, fmt):
    source = run("video.convert", files / "color.mp4", tmp_path, format=fmt, effort="fast")
    source = source.rename(tmp_path / f"source.{fmt}")
    result = run("video.convert", source, tmp_path, clips=[str(source)], segments=[[0, 1.1, 1.9], [0, 0.1, 0.9]])
    assert [colour(result, at) for at in (0.1, 0.7, 0.9, 1.5)] == ["g", "g", "r", "r"]
    assert loudness(result, 0.1, 0.6) > -30 and loudness(result, 1, 0.5) < -50


def test_separate_files(files, tmp_path):
    result = run("video.convert", files / "color.mp4", tmp_path, clips=[str(files / "color.mp4")],
                 segments=[[0, 0, 1], [0, 1, 3]], separate=True)
    assert {file.name: round(media.inspect(file).duration) for file in result.iterdir()
            if file.suffix == ".mp4"} == {"color 01.mp4": 1, "color 02.mp4": 2}
    assert len(list(result.iterdir())) == 2


def test_changes_the_picture(files, tmp_path):
    source = files / "color.mp4"
    result = run("video.convert", source, tmp_path, crop=[0, 0, 0.5, 1], rotate=90, resize="percent",
                 percent=50, filter="invert", fps=10)
    facts = media.inspect(result)
    assert (facts.video.width, facts.video.height, facts.video.fps) == (90, 80, 10)
    assert colour(result, 0.5) == "gb"
    Image.new("RGB", (50, 50), "white").save(tmp_path / "mark.png")
    result = run("video.convert", source, tmp_path, watermark=str(tmp_path / "mark.png"), text="MMMM",
                 text_place="top", text_size=20, text_color="#ffff00", watermark_opacity=100)
    assert colour(result, 2.5, (0.9, 0.88)) == "rgb" and colour(result, 2.5, (0.1, 0.5)) == "b"
    media.still(result, 2.5, tmp_path / "still.png", 4000)
    with Image.open(tmp_path / "still.png") as image:
        top = list(image.convert("RGB").crop((60, 5, 260, 50)).get_flattened_data())
    assert sum(r > 180 and g > 180 and b < 100 for r, g, b in top) > 400


def test_speed_reverse_and_fades(files, tmp_path):
    source = files / "color.mp4"
    result = run("video.convert", source, tmp_path, speed=200, reverse=True)
    assert media.inspect(result).duration == pytest.approx(1.5, abs=0.1)
    assert [colour(result, at) for at in (0.2, 0.7, 1.2)] == ["b", "g", "r"]
    assert [cue.text for cue in subtitles.read(result, tmp_path, 0)] == ["second\nline", "first"]
    result = run("video.convert", source, tmp_path, speed=40, fade_in=1000, subtitles="remove")
    assert media.inspect(result).duration == pytest.approx(7.5, abs=0.1)
    assert colour(result, 0.1) == "" and colour(result, 2) == "r"
    assert not media.inspect(result).subtitles


def test_sound_of_videos(files, tmp_path):
    source = files / "color.mp4"
    assert not media.inspect(run("video.convert", source, tmp_path, audio="remove")).audio
    result = run("video.convert", source, tmp_path, audio="file", audio_file=str(files / "tone.flac"))
    assert loudness(result, 0.2, 0.5) > -30 and loudness(result, 2.3, 0.5) < -50
    assert media.inspect(result).duration == pytest.approx(3, abs=0.1)
    silent = run("video.convert", files / "tall.mp4", tmp_path, volume=200)
    assert not media.inspect(silent).audio


def test_subtitles_in_the_picture(files, tmp_path):
    Image.new("RGB", (640, 360)).save(tmp_path / "black.png")
    ffmpeg("-loop", "1", "-t", "3", "-i", tmp_path / "black.png", "-pix_fmt", "yuv420p", tmp_path / "black.mp4")
    result = run("video.convert", tmp_path / "black.mp4", tmp_path, subtitles="file", burn=True,
                 subtitle_file=str(files / "subs.srt"), subtitle_shift=1000)
    assert not media.inspect(result).subtitles

    def brightest(at):
        media.still(result, at, tmp_path / "still.png", 4000)
        with Image.open(tmp_path / "still.png") as image:
            return image.convert("L").getextrema()[1]
    assert brightest(0.7) < 60 and brightest(1.7) > 200


def test_target_size(files, tmp_path):
    source = tmp_path / "noise.mp4"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=s=640x360:r=25:d=6,noise=alls=60:allf=t", "-pix_fmt", "yuv420p",
           "-crf", "10", source)
    for codec in ("h264", "h265"):
        result = run("video.convert", source, tmp_path, mode="size", megabytes=1, codec=codec, effort="fast")
        assert 0.75e6 < result.stat().st_size < 1.1e6
    with pytest.raises(ProcessingError, match="not enough"):
        run("video.convert", source, tmp_path, mode="size", megabytes=1, clips=[str(source)] * 1,
            segments=[[0, 0, None]] * 60)


def test_without_conversion(files, tmp_path):
    source = files / "color.mp4"
    result = run("video.convert", source, tmp_path, format="mkv", codec="copy", clips=[str(source)],
                 segments=[[0, 1, 2]])
    facts = media.inspect(result)
    assert facts.video.codec == "h264" and facts.duration == pytest.approx(1, abs=0.3)
    joined = run("video.convert", source, tmp_path, codec="copy", clips=[str(source)] * 2,
                 segments=[[0, 0, None], [1, 0, None]])
    assert media.inspect(joined).duration == pytest.approx(6, abs=0.2)
    assert colour(joined, 4.5) == "g"
    for options, message in (
            ({"codec": "copy", "rotate": 90}, "turned"),
            ({"codec": "copy", "format": "webm"}, "MKV"),
            ({"codec": "copy", "clips": [str(source)], "segments": [[0, 0, 1], [0, 2, 3]]}, "separate"),
            ({"codec": "copy", "clips": [str(source), str(files / "tall.mp4")],
              "segments": [[0, 0, None], [1, 0, None]]}, "differ"),
            ({"format": "webm", "codec": "h264"}, "cannot hold")):
        with pytest.raises(ProcessingError, match=message):
            run("video.convert", source, tmp_path, **options)


def test_turned_phone_videos_and_wide_pixels(files, tmp_path):
    ffmpeg("-display_rotation", "90", "-i", files / "color.mp4", "-c", "copy", "-map", "0:v", tmp_path / "phone.mp4")
    facts = media.inspect(tmp_path / "phone.mp4")
    assert (facts.video.width, facts.video.height) == (180, 320)
    result = media.inspect(run("video.convert", tmp_path / "phone.mp4", tmp_path))
    assert (result.video.width, result.video.height) == (180, 320)
    ffmpeg("-i", files / "color.mp4", "-vf", "setsar=2", "-map", "0:v", tmp_path / "dvd.mp4")
    result = media.inspect(run("video.convert", tmp_path / "dvd.mp4", tmp_path))
    assert (result.video.width, result.video.height, result.video.plain) == (640, 180, True)


def test_samples(files, tmp_path):
    for name, operation, options in (("color.mp4", "video.convert", {"speed": 50}),
                                     ("tone.flac", "audio.convert", {"normalize": True})):
        tool, info = operations.find(operation), detect(files / name)
        folder = tmp_path / operation
        folder.mkdir()
        file, size = tool.sample(info, tool.clean(options), files / name, 1.0, folder, 1.0)
        assert size > file.stat().st_size > 0
        assert media.inspect(file).duration == pytest.approx(2 if "speed" in options else 1, abs=0.15)


def test_sample_of_a_later_part_has_the_size_of_the_result(files, tmp_path):
    color, tall = files / "color.mp4", files / "tall.mp4"
    tool = operations.find("video.convert")
    options = tool.clean({"clips": [str(color), str(tall)], "segments": [[0, 0, None], [1, 0, None]]})
    made, _ = tool.sample(detect(color), options, tall, 0.5, tmp_path)
    video = media.inspect(made).video
    assert (video.width, video.height) == (320, 180)


# Subtitles --------------------------------------------------------------


def test_cues_follow_cuts():
    cues = [Cue(1, 3, "a"), Cue(5, 6, "b")]
    assert subtitles.remap(cues, [Span(5, 7, 0, 2), Span(2, 5.01, 1)]) == [Cue(0, 0.5, "b"), Cue(1, 2, "a")]
    assert subtitles.remap(cues, [Span(0, 10, 0)], -2) == [Cue(0, 1, "a"), Cue(3, 4, "b")]


def test_converts_subtitles(files, tmp_path):
    vtt = run("subtitles.convert", files / "subs.srt", tmp_path, format="vtt")
    assert vtt.read_text("utf-8").startswith("WEBVTT") and "second\nline" in vtt.read_text("utf-8")
    moved = run("subtitles.convert", files / "subs.srt", tmp_path, shift=-1500)
    assert [(cue.start, cue.end) for cue in subtitles.parse(moved.read_text("utf-8"))] == [(0.5, 1.3)]
    taken = run("subtitles.convert", files / "color.mp4", tmp_path, format="ass")
    assert "Dialogue" in taken.read_text("utf-8")
    with pytest.raises(ProcessingError, match="no subtitle"):
        run("subtitles.convert", files / "tall.mp4", tmp_path)
    (tmp_path / "old.srt").write_bytes(SRT.replace("first", "Käse").encode("cp1252"))
    assert subtitles.read(tmp_path / "old.srt", tmp_path)[0].text == "Käse"


# Audio ------------------------------------------------------------------


@pytest.mark.parametrize("fmt, codec, kind", [
    ("mp3", "mp3", "mp3"), ("m4a", "aac", "m4a"), ("ogg", "vorbis", "ogg"), ("opus", "opus", "opus"),
    ("aac", "aac", "aac"), ("wma", "wmav2", "wma"), ("flac", "flac", "flac"), ("wav", "pcm_s16le", "wav"),
    ("alac", "alac", "m4a"), ("aiff", "pcm_s16be", "aiff")])
def test_audio_formats(files, tmp_path, fmt, codec, kind):
    result = run("audio.convert", files / "tone.flac", tmp_path, format=fmt, tags={"album": "Ünïcode = \"1\""},
                 cover="file", cover_file=str(files / "cover.png"))
    facts = media.inspect(result)
    assert (facts.audio[0].codec, detect(result).format) == (codec, kind)
    assert facts.duration == pytest.approx(2, abs=0.35) and facts.video is None
    if fmt not in ("aac", "wav"):
        assert (facts.tags["title"], facts.tags["artist"], facts.tags["album"]) == \
            ("Tone", "Somebody", "Ünïcode = \"1\"")
    assert facts.cover == (fmt in ("mp3", "m4a", "flac", "alac", "aiff"))


def test_tags_without_conversion(files, tmp_path):
    source = run("audio.convert", files / "tone.flac", tmp_path, format="mp3", cover="file",
                 cover_file=str(files / "cover.png"))
    result = run("audio.convert", source, tmp_path, format="copy", tags={"title": "New", "track": "3/9"})
    facts = media.inspect(result)
    assert (facts.tags["title"], facts.tags["artist"], facts.tags["track"], facts.cover) == \
        ("New", "Somebody", "3/9", True)
    assert not media.inspect(run("audio.convert", source, tmp_path, format="copy", cover="remove")).cover
    bare = media.inspect(run("audio.convert", source, tmp_path, format="copy", metadata=False))
    assert "artist" not in bare.tags and not bare.cover
    taken = run("audio.convert", files / "color.mp4", tmp_path, format="copy")
    assert taken.suffix == ".m4a" and media.inspect(taken).video is None
    with pytest.raises(ProcessingError, match="volume"):
        run("audio.convert", source, tmp_path, format="copy", volume=3)


def test_audio_cuts_and_effects(files, tmp_path):
    tone, video = files / "tone.flac", files / "color.mp4"
    joined = run("audio.convert", tone, tmp_path, format="wav", clips=[str(tone), str(video)],
                 segments=[[0, 0, 1], [1, 0, 1], [1, 1, 2]])
    assert media.inspect(joined).duration == pytest.approx(3, abs=0.05)
    assert loudness(joined, 0.1, 0.8) > -30 > -60 > loudness(joined, 1.1, 0.8)
    quiet = run("audio.convert", tone, tmp_path, format="wav", volume=-20)
    assert loudness(quiet, 0, 2) == pytest.approx(loudness(tone, 0, 2) - 20, abs=0.5)
    short = run("audio.convert", joined, tmp_path, format="wav", silence=True, fade_out=300)
    assert media.inspect(short).duration == pytest.approx(2.4, abs=0.1)
    mono = media.inspect(run("audio.convert", tone, tmp_path, format="flac", channels=1, rate=48000,
                             bits=24, speed=400)).audio[0]
    assert (mono.channels, mono.rate, mono.bits) == (1, 48000, 24)
    everything = run("audio.convert", tone, tmp_path, denoise=50, bass=5, treble=-5, compress=True,
                     normalize=True, reverse=True, fade_in=100, fade_out=100, speed=90)
    assert media.inspect(everything).duration == pytest.approx(2 / 0.9, abs=0.1)


def test_normalizes(files, tmp_path):
    quiet = run("audio.convert", files / "tone.flac", tmp_path, format="wav", volume=-30)
    result = run("audio.convert", quiet, tmp_path, format="wav", normalize=True)
    output = media.run(["-i", str(result), "-af", "ebur128", "-f", "null", "-"])
    assert float(output.rsplit("I:", 1)[1].split()[0]) == pytest.approx(-16, abs=1)


def test_readable_errors(files, tmp_path):
    with pytest.raises(ProcessingError, match="no sound"):
        run("audio.convert", files / "tall.mp4", tmp_path)
    broken = tmp_path / "a.mp4"
    broken.write_bytes((files / "color.mp4").read_bytes()[:900])
    with pytest.raises(ProcessingError, match="damaged"):
        run("video.convert", broken, tmp_path)
    with pytest.raises(ProcessingError, match="behind the end"):
        run("video.convert", files / "tall.mp4", tmp_path, clips=[str(files / "tall.mp4")],
            segments=[[0, 5, None]])


# Player -----------------------------------------------------------------


def test_player(files, tmp_path):
    import urllib.error
    import urllib.request

    from tempestedit.core.player import Player
    player = Player(tmp_path / "preview")
    file = files / "color.mp4"
    data, url = file.read_bytes(), player.url(file)
    assert url.startswith("http://127.0.0.1:") and player.url(file) == url

    def get(wanted=None, address=url):
        request = urllib.request.Request(address, headers={"Range": wanted} if wanted else {})
        with urllib.request.urlopen(request, timeout=5) as reply:
            return reply.status, reply.headers.get("Content-Range"), reply.read()
    assert get() == (200, None, data)
    assert get("bytes=10-19") == (206, f"bytes 10-19/{len(data)}", data[10:20])
    assert get("bytes=-5")[2] == data[-5:] and get("bytes=100-")[2] == data[100:]
    for wanted, address, code in ((f"bytes={len(data)}-", url, 416),
                                  (None, url.rsplit("/", 1)[0] + "/../color.mp4", 404)):
        with pytest.raises(urllib.error.HTTPError) as caught:
            get(wanted, address)
        assert caught.value.code == code
    assert player.playable(files / "tone.flac") == player.playable(files / "tone.flac") != url
    assert player.wave(file).startswith("data:image/png;base64,")
    for _ in range(2):
        made = player.sample("video.convert", file, {}, file, 1)
    assert get(address=made["url"])[0] == 200 and made["size"] > 0
