import pytest
from PIL import Image

from tempestedit.bridge import inspect
from tempestedit.core import previews
from tempestedit.core.errors import ProcessingError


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
        {"x.png": ["image.convert"], "y.txt": []}
    assert len(result["problems"]) == 1
