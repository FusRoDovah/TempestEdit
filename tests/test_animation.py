import io
import random
import shutil
import subprocess
import zipfile

import pytest
from PIL import Image, ImageChops, ImageDraw, ImageFilter

from tempestedit.core import media
from tempestedit.core.detect import detect
from tempestedit.core.errors import ProcessingError
from tempestedit.core.frames import Clip, FrameStore
from tempestedit.operations import Context, animation, animation_write, find
from tempestedit.system import tools

op = find("animation")
needs_ffmpeg = pytest.mark.skipif(not tools.find("ffmpeg"), reason="FFmpeg is missing")
DURATIONS = [50, 120, 200, 80]
COLORS = {"red": (255, 0, 0), "lime": (0, 255, 0), "blue": (0, 0, 255), "yellow": (255, 255, 0)}


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(animation, "store", FrameStore(tmp_path / "store"))
    return animation.store


def frame(color, transparent=False):
    image = Image.new("RGBA", (40, 30), (0, 0, 0, 0) if transparent else "white")
    ImageDraw.Draw(image).rectangle((10, 5, 25, 20), color)
    return image if transparent else image.convert("RGB")


def make(tmp_path, fmt, transparent=False, name="in"):
    frames = [frame(color, transparent) for color in COLORS]
    extra = {} if fmt == "avif" else {"loop": 0}
    if fmt == "gif" and transparent:
        extra["disposal"] = 2
    file = tmp_path / f"{name}.{'png' if fmt == 'apng' else fmt}"
    frames[0].save(file, "PNG" if fmt == "apng" else fmt, save_all=True, append_images=frames[1:],
                   duration=DURATIONS, **extra)
    return file


def run(file, tmp_path, **options):
    folder = tmp_path / "work"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir()
    return op.run(detect(file), op.clean(options), folder, Context())


def read(file):
    """All frames as RGBA with their durations."""
    result = []
    with Image.open(file) as image:
        for index in range(getattr(image, "n_frames", 1)):
            image.seek(index)
            pixels = image.convert("RGBA")
            result.append((pixels, image.info.get("duration")))
    return result


def close(pixel, expected, tolerance=40):
    return all(abs(a - b) <= tolerance for a, b in zip(pixel, expected))


@pytest.mark.parametrize("fmt", ["gif", "apng", "webp", "avif"])
def test_detects_animation(tmp_path, fmt):
    assert detect(make(tmp_path, fmt)).animated
    still = tmp_path / "still.png"
    Image.new("RGB", (5, 5)).save(still, "PNG" if fmt == "apng" else fmt)
    assert not detect(still).animated


@pytest.mark.parametrize("transparent", [False, True])
@pytest.mark.parametrize("source", ["gif", "apng", "webp", "avif"])
@pytest.mark.parametrize("target", ["gif", "apng", "webp", "avif"])
def test_converts_with_timing_colors_and_transparency(tmp_path, source, target, transparent):
    result = read(run(make(tmp_path, source, transparent), tmp_path, format=target, quality=95))
    assert [round(duration) for _, duration in result] == DURATIONS
    for (pixels, _), color in zip(result, COLORS.values()):
        assert close(pixels.getpixel((17, 12)), (*color, 255))
        assert (pixels.getpixel((2, 2))[3] < 20) == transparent
        assert transparent or close(pixels.getpixel((2, 2)), (255, 255, 255, 255))


def test_a_hole_does_not_show_the_previous_frame(tmp_path):
    frames = [frame("red", True), Image.new("RGBA", (40, 30)), frame("blue", True)]
    file = tmp_path / "in.png"
    frames[0].save(file, save_all=True, append_images=frames[1:], duration=100, loop=0, blend=0)
    for target in ("gif", "webp", "apng"):
        result = read(run(file, tmp_path, format=target))
        assert [pixels.getpixel((17, 12))[3] > 200 for pixels, _ in result] == [True, False, True]


def test_rounding_keeps_the_total_length():
    rounded = animation_write.rounded([33.3] * 30, 10, 20)
    assert set(rounded) == {30, 40} and abs(sum(rounded) - 999) <= 10


def test_time_changes(tmp_path, store):
    with store.open(Clip(make(tmp_path, "gif"))) as source:
        def line(**options):
            return [(int(f.stem), d) for f, d, _ in animation.timeline([source], op.clean(options))]
        assert line() == [(0, 50), (1, 120), (2, 200), (3, 80)]
        assert line(every=2) == [(0, 170), (2, 280)]
        assert line(reverse=True)[0] == (3, 80)
        assert [index for index, _ in line(boomerang=True)] == [0, 1, 2, 3, 2, 1]
        assert line(speed=200) == [(0, 25), (1, 60), (2, 100), (3, 40)]
        assert line(frames=[[0, 3, 500], [0, 3, 1]]) == [(3, 500), (3, 10)]
        with pytest.raises(ProcessingError, match="fewer"):
            line(frames=[[0, 9, 100]])


def test_combines_files_of_different_sizes(tmp_path):
    first, second = tmp_path / "1.png", tmp_path / "2.jpg"
    Image.new("RGB", (40, 20), "red").save(first)
    Image.new("RGB", (50, 100), "blue").save(second, quality=95)
    result = read(run(first, tmp_path, format="gif",
                      clips=[{}, {"path": str(second)}, {"path": str(make(tmp_path, "gif"))}],
                      frames=[[0, 0, 100], [1, 0, 200], [2, 1, 300]]))
    assert [duration for _, duration in result] == [100, 200, 300]
    assert all(pixels.size == (40, 20) for pixels, _ in result)
    assert close(result[1][0].getpixel((20, 10)), (0, 0, 255, 255))
    assert result[1][0].getpixel((1, 10))[3] == 0


def test_edits_apply_to_every_frame(tmp_path):
    result = read(run(make(tmp_path, "gif"), tmp_path, format="gif", crop=[0.25, 0.1, 0.65, 0.7],
                      rotate=90, resize="percent", percent=200, filter="invert"))
    assert len(result) == 4 and result[0][0].size == (36, 32)
    assert close(result[0][0].getpixel((18, 16)), (0, 255, 255, 255))


def test_fades(tmp_path):
    result = read(run(make(tmp_path, "gif"), tmp_path, format="apng", fade_in=100, fade_out=100,
                      background="#000000"))
    assert [pixels.getpixel((2, 2))[0] for pixels, _ in result] == pytest.approx([0, 128, 204, 0], abs=3)


@pytest.mark.parametrize("dither", [True, False])
@pytest.mark.parametrize("colors", [16, 255])
def test_gif_pixels_are_right_in_every_frame(tmp_path, colors, dither):
    """Only changes are stored, so a mistake would leave traces of earlier frames."""
    base = Image.linear_gradient("L").resize((120, 90)).convert("RGB")
    frames = []
    for number in range(12):
        frames.append(base.copy())
        draw = ImageDraw.Draw(frames[-1])
        draw.ellipse((number * 8, 20, number * 8 + 25, 45), ["red", "blue", "lime"][number % 3])
    file = tmp_path / "in.png"
    frames[0].save(file, save_all=True, append_images=frames[1:], duration=100, loop=0)
    result = read(run(file, tmp_path, format="gif", colors=colors, dither=dither))
    assert len(result) == 12
    for (pixels, _), expected in zip(result, frames):
        blurred = [i.convert("RGB").filter(ImageFilter.BoxBlur(3))
                   for i in (pixels, expected)]
        worst = max(high for _, high in ImageChops.difference(*blurred).getextrema())
        assert worst < (60 if colors == 16 else 25)


def test_optimizer_options_make_gifs_smaller(tmp_path):
    random.seed(1)
    base = Image.effect_mandelbrot((160, 120), (-2, -1, 1, 1), 60)
    frames = []
    for number in range(8):
        noise = Image.frombytes("L", (160, 120), random.randbytes(19200))
        frames.append(Image.blend(base, noise, 0.03).convert("RGB"))
        ImageDraw.Draw(frames[-1]).rectangle((number * 10, 40, number * 10 + 20, 60), "red")
    file = tmp_path / "noisy.png"
    frames[0].save(file, save_all=True, append_images=frames[1:], duration=100, loop=0)
    sizes = [run(file, tmp_path, format="gif", **options).stat().st_size for options in (
        {}, {"lossy": 30}, {"lossy": 30, "colors": 32}, {"lossy": 30, "every": 2})]
    assert sizes[1] < sizes[0] * 0.8
    assert sizes[2] < sizes[1]
    assert sizes[3] < sizes[1]


@pytest.mark.parametrize("forever", [True, False])
def test_loop(tmp_path, store, forever):
    file = make(tmp_path, "gif")
    for target in ("gif", "webp", "apng"):
        with store.open(Clip(run(file, tmp_path, format=target, forever=forever))) as frames:
            assert frames.forever == forever


@pytest.mark.parametrize("kind", ["png", "jpg"])
def test_frames_as_zip(tmp_path, kind):
    result = run(make(tmp_path, "gif", True), tmp_path, format=f"{kind}-zip")
    with zipfile.ZipFile(result) as archive:
        assert archive.namelist() == [f"frame_{n:04}.{kind}" for n in range(1, 5)]
        image = Image.open(io.BytesIO(archive.read(f"frame_0003.{kind}"))).convert("RGB")
        assert close(image.getpixel((17, 12)), (0, 0, 255))


def picture_times(file):
    output = subprocess.run([tools.find("ffprobe"), "-v", "error", "-select_streams", "v",
                             "-show_entries", "frame=pts_time", "-of", "csv=p=0", str(file)],
                            capture_output=True, text=True).stdout
    return [round(float(line.strip(",")) * 1000) for line in output.split()]


@needs_ffmpeg
@pytest.mark.parametrize("fmt", ["mp4", "webm"])
def test_video_out_and_in(tmp_path, store, fmt):
    result = run(make(tmp_path, "gif"), tmp_path, format=fmt, quality=95, resize="exact",
                 width=101, height=75)
    assert picture_times(result)[:4] == [0, 50, 170, 370]
    info = media.probe(result)
    assert abs(info.duration - 0.45) < 0.03 and (info.width, info.height) == (102, 76)
    with store.open(Clip(result, 0.05, 0.4, 20)) as frames:
        assert len(frames.durations) == 7 and frames.durations[0] == 50
        with Image.open(frames.file(0)) as image:
            assert close(image.getpixel((43, 30)), (0, 255, 0))


@needs_ffmpeg
def test_webm_keeps_transparency(tmp_path):
    result = run(make(tmp_path, "webp", True), tmp_path, format="webm")
    raw = subprocess.run([tools.find("ffmpeg"), "-v", "error", "-c:v", "libvpx-vp9", "-i", str(result),
                          "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgba", "-"],
                         capture_output=True).stdout
    assert raw[3] < 20 and raw[(12 * 40 + 17) * 4 + 3] > 230


@needs_ffmpeg
def test_wrong_parts_of_a_video(tmp_path):
    video = run(make(tmp_path, "gif"), tmp_path, format="mp4").rename(tmp_path / "in.mp4")
    for clip in ({"start": 5, "end": 4}, {"start": 50}, {"start": -1}):
        with pytest.raises(ProcessingError):
            run(video, tmp_path, clips=[clip])


def test_store_keeps_what_is_in_use_and_drops_the_rest(tmp_path, store):
    files = [make(tmp_path, "gif", name=f"f{number}") for number in range(10)]
    with store.open(Clip(files[0])) as used:
        for file in files[1:]:
            with store.open(Clip(file)):
                pass
        assert used.file(3).is_file()
    assert len(list((tmp_path / "store").iterdir())) <= 7


def test_stopping_halfway_leaves_no_half_result(tmp_path, store):
    file = make(tmp_path, "gif")

    def stop(part):
        if part > 0.4:
            raise InterruptedError
    with pytest.raises((InterruptedError, ProcessingError)), store.open(Clip(file), stop):
        pass
    with store.open(Clip(file)) as frames:
        assert len(frames.durations) == 4


@pytest.mark.parametrize("options", [
    {"frames": []}, {"frames": [[1, 0, 100]]}, {"format": "exe"}, {"crop": [0.5, 0, 0.5, 1]},
    {"speed": 0}, {"rotate": 45}, {"clips": [{"fps": 500}]}])
def test_bad_options(options):
    with pytest.raises(ProcessingError):
        op.clean(options)
