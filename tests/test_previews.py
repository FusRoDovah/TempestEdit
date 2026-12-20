import pytest
from PIL import Image

from tempestedit.bridge import inspect
from tempestedit.core import previews
from tempestedit.core.errors import ProcessingError
from tempestedit.core.frames import FrameStore
from tempestedit.operations import animation


def test_shows_the_real_size_not_the_one_of_the_preview(tmp_path):
    file = tmp_path / "big.png"
    Image.new("RGB", (2400, 1500)).save(file)
    assert previews.picture(file)["width"] == 2400
    result = previews.trial("image.convert", file, {"format": "jpg", "resize": "percent",
                                                    "percent": 50}, tmp_path / "temp")
    assert (result["width"], result["height"], result["format"]) == (1200, 750, "jpg")
    assert not list((tmp_path / "temp").iterdir())


def test_damaged_file(tmp_path):
    file = tmp_path / "bad.png"
    file.write_bytes(b"\x89PNG\r\n\x1a\nrubbish")
    with pytest.raises(ProcessingError, match="damaged"):
        previews.picture(file)


def test_inspect_searches_folders_and_reports_missing_files(tmp_path):
    (tmp_path / "a" / "b").mkdir(parents=True)
    Image.new("RGB", (2, 2)).save(tmp_path / "a" / "b" / "x.png")
    (tmp_path / "a" / "y.txt").write_text("text")
    result = inspect([str(tmp_path / "a"), str(tmp_path / "gone.png")])
    assert {f["name"]: f["operations"] for f in result["files"]} == \
        {"x.png": ["image.convert", "image.join", "image.split", "image.info", "animation", "pdf.build", "pdf.ocr", "archive.create"], "y.txt": ["document.convert", "document.merge", "ebook.convert", "archive.create"]}
    assert len(result["problems"]) == 1


def test_frame_editor(tmp_path, monkeypatch):
    monkeypatch.setattr(animation, "store", FrameStore(tmp_path / "store"))
    file = tmp_path / "in.gif"
    frames = [Image.new("RGB", (900, 300), color) for color in ("red", "blue", "lime")]
    frames[0].save(file, save_all=True, append_images=frames[1:], duration=[100, 200, 300], loop=0)
    clip = {"path": str(file)}
    opened = previews.open_clip(clip)
    assert opened == {"durations": [100, 200, 300], "width": 900, "height": 300, "loops": 0, "damaged": False}
    pictures = previews.frame_pictures(clip, 1, 50)
    assert len(pictures) == 2 and pictures[0].startswith("data:image/webp;base64,")
    result = previews.animation_result(file, {"format": "webp", "clips": [clip],
                                              "frames": [[0, 2, 100], [0, 0, 100]]}, tmp_path / "temp")
    assert result["mime"] == "image/webp" and result["size"] > 0
    zipped = previews.animation_result(file, {"format": "png-zip"}, tmp_path / "temp")
    assert zipped["url"] == "" and zipped["size"] > 0
    assert not list((tmp_path / "temp").iterdir())
