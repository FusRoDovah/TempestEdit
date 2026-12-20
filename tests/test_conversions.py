"""Every conversion that is offered has to work: all kinds of files into all of their targets."""

import os
import subprocess
import zipfile

import openpyxl
import pytest
from PIL import Image

from tempestedit import bridge, conversions, operations
from tempestedit.core import documents, ebooks, media
from tempestedit.core.detect import detect
from tempestedit.core.errors import ProcessingError
from tempestedit.core.frames import FrameStore
from tempestedit.operations import animation
from tempestedit.operations.base import Context
from tempestedit.system import browser, calibre, office, tools

pytestmark = [pytest.mark.skipif(not (tools.find("ffmpeg") and browser.find()), reason="needs FFmpeg and Edge"),
              pytest.mark.filterwarnings("ignore::bs4.XMLParsedAsHTMLWarning")]
# What detect() says about the result, where it is not the name of the target
RESULT = {"webp-moving": "webp", "apng": "png", "avif-moving": "avif", "frames": "zip", "alac": "m4a", "m4v": "m4v", "sound": "m4a"}


@pytest.fixture(scope="module")
def sources(tmp_path_factory):
    folder = tmp_path_factory.mktemp("sources")
    Image.new("RGB", (64, 48), "red").save(folder / "still.png")
    frames = [Image.new("RGB", (64, 48), color) for color in ("red", "blue", "green")]
    frames[0].save(folder / "moving.gif", save_all=True, append_images=frames[1:], duration=200)
    (folder / "lines.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nHello\n")
    subprocess.run([tools.find("ffmpeg"), "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=640x360:r=25:d=1", "-f", "lavfi", "-i",
                    "sine=d=1", "-i", str(folder / "lines.srt"), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-c:s", "srt",
                    str(folder / "film.mkv")], check=True)
    subprocess.run([tools.find("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "sine=d=1", str(folder / "tone.wav")], check=True)
    (folder / "text.md").write_text("# Chapter\n\nSome **text**.\n\n# Next\n\nMore.\n", encoding="utf-8")
    (folder / "table.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    book = openpyxl.Workbook()
    book.active.append(["a", 1])
    book.save(folder / "sheet.xlsx")
    with zipfile.ZipFile(folder / "pack.zip", "w") as made:
        made.writestr("a.txt", "a")
    for name, target in (("text.pdf", "pdf"), ("text.epub", "epub")):
        (folder / target).mkdir()
        convert(folder / "text.md", target, folder / target).replace(folder / name)
    return folder


def convert(file, target, folder, quality="normal"):
    info = detect(file)
    operation, options = conversions.resolve(info, target, quality)
    operation = operations.find(operation)
    operation.check(info)
    return operation.run(info, operation.clean(options), folder, Context())


@pytest.mark.parametrize("name", ["still.png", "moving.gif", "film.mkv", "tone.wav", "lines.srt", "text.md", "table.csv", "sheet.xlsx",
                                  "pack.zip", "text.pdf", "text.epub"])
def test_everything_offered_works(sources, tmp_path, monkeypatch, name):
    monkeypatch.setattr(animation, "store", FrameStore(tmp_path / "frames"))
    info = detect(sources / name)
    offered = conversions.targets(info)
    assert len(offered) >= 2 and offered == conversions.possible(sources / name)
    for number, target in enumerate(offered):
        program = conversions.program(info, target)
        if program and not {"office": office, "calibre": calibre}[program].find():
            continue
        work = tmp_path / str(number)
        work.mkdir()
        if (name, target) == ("still.png", "txt"):  # there is none in this picture
            with pytest.raises(ProcessingError, match="text"):
                convert(sources / name, target, work)
            continue
        result = convert(sources / name, target, work)
        if target == "folder":
            assert result.is_dir()
            continue
        file = result if result.is_file() else next(result.iterdir())
        assert detect(file).format == RESULT.get(target, target), target
        assert detect(file).animated == (target in ("gif", "webp-moving", "apng", "avif-moving") and name != "still.png"), target


@pytest.mark.parametrize("missing", ["office", "calibre"])
def test_says_which_program_is_needed(sources, tmp_path, monkeypatch, missing):
    """Without the program, exactly the conversions that announce it must fail."""
    office._office._end()  # it may still run from another test
    monkeypatch.setenv(f"TEMPESTEDIT_{missing.upper()}", str(tmp_path / "nothing"))
    for name in ("text.md", "table.csv", "sheet.xlsx", "text.pdf", "text.epub"):
        info = detect(sources / name)
        for number, target in enumerate(conversions.targets(info)):
            operation, options = conversions.resolve(info, target)
            operation = operations.find(operation)
            if not hasattr(operation, "work"):
                continue
            if (said := conversions.program(info, target)) not in ("", missing):
                continue
            work = tmp_path / f"{name} {number}"
            work.mkdir()
            try:
                operation.work(info, operation.clean(options), work, Context())
                needed = ""
            except bridge.previews.Missing:
                needed = missing
            assert needed == said, (name, target)


def test_only_what_is_possible(sources, tmp_path):
    silent = tmp_path / "silent.mp4"
    subprocess.run([tools.find("ffmpeg"), "-v", "error", "-i", str(sources / "film.mkv"), "-an", "-sn", "-c", "copy", str(silent)], check=True)
    found = conversions.possible(silent)
    assert "mkv" in found and "gif" in found and not {"mp3", "srt", "mp4", "sound"} & set(found)
    with pytest.raises(ProcessingError, match="cannot become"):
        conversions.resolve(detect(sources / "still.png"), "mp3")
    (tmp_path / "x.bin").write_bytes(b"\x00\x01\x02")
    assert conversions.targets(detect(tmp_path / "x.bin")) == []
    assert "gz" not in conversions.targets(detect(sources / "pack.zip"))


def test_quality_changes_the_size(sources, tmp_path):
    noise = tmp_path / "noise.png"
    Image.frombytes("RGB", (200, 200), os.urandom(120_000)).save(noise)
    sizes = []
    for quality in conversions.QUALITIES:
        work = tmp_path / quality
        work.mkdir()
        sizes.append(convert(noise, "jpg", work, quality).stat().st_size)
        if quality == "small":
            assert media.probe(convert(sources / "film.mkv", "gif", work, quality)).width == 320
    assert sizes == sorted(sizes) and sizes[0] < sizes[2]


def test_one_job_for_every_kind_of_work(app, sources, tmp_path):
    api = bridge.Bridge(app.engine, app.settings, app.history, tmp_path)
    still = [tmp_path / f"{n}.png" for n in range(2)]
    for file in still:
        Image.new("RGB", (20, 20)).save(file)
    assert api.convert([*map(str, still), str(sources / "text.md")], "pdf", "normal")["ok"]
    jobs = app.wait(2)
    assert sorted((job["state"], job["done"]) for job in jobs) == [("done", 1), ("done", 2)]


def test_preview(app, sources, tmp_path):
    api = bridge.Bridge(app.engine, app.settings, app.history, tmp_path)
    for name, target in (("still.png", "webp"), ("moving.gif", "gif"), ("moving.gif", "webp-moving"), ("text.pdf", "png"), ("still.png", "pdf")):
        if name == "moving.gif" and target == "gif":
            continue
        for side in ("original", "result"):
            shown = api.conversion_view(str(sources / name), target, "normal", side, 0)
            assert shown["ok"] and shown["data"]["url"].startswith("data:image/"), (name, target, side, shown)
    assert "Chapter" in api.conversion_view(str(sources / "text.md"), "txt", "normal", "result", 0)["data"]["text"]


def test_summary_of_animations_with_a_fixed_length():
    operation = operations.find("animation")
    assert "2 s long" in operation.summary(operation.clean({"total_ms": 2000}))
