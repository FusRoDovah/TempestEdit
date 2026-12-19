import pytest
from PIL import Image, ImageChops

from tempestedit.core.detect import detect
from tempestedit.operations import Context, edits, find


def sample():
    """Red top left, lime top right, blue bottom left, white bottom right."""
    image = Image.new("RGB", (40, 20), "white")
    image.paste("red", (0, 0, 20, 10))
    image.paste("lime", (20, 0, 40, 10))
    image.paste("blue", (0, 10, 20, 20))
    return image


@pytest.mark.parametrize("options, size, corner", [
    ({"rotate": 90}, (20, 40), (0, 0, 255)),
    ({"rotate": 180}, (40, 20), (255, 255, 255)),
    ({"rotate": 270}, (20, 40), (0, 255, 0)),
    ({"flip_h": True}, (40, 20), (0, 255, 0)),
    ({"flip_v": True}, (40, 20), (0, 0, 255)),
    ({"crop": [0.5, 0, 1, 0.5]}, (20, 10), (0, 255, 0)),
    ({"crop": [0.999, 0.999, 1, 1]}, (1, 1), (255, 255, 255)),
])
def test_turn(options, size, corner):
    result = edits.turn(sample(), edits.clean(options))
    assert result.size == size and result.getpixel((0, 0)) == corner


def test_colors_leave_transparency_alone():
    image = Image.new("RGBA", (10, 10), (200, 50, 50, 77))
    for options in ({"brightness": 0}, {"filter": "grayscale"}, {"filter": "sepia"},
                    {"filter": "invert"}, {"blur": 50}, {"sharpen": 50}, {"saturation": 0}):
        assert edits.look(image, edits.clean(options)).getpixel((5, 5))[3] == 77
    assert edits.look(image, edits.clean({"brightness": 0})).getpixel((5, 5))[:3] == (0, 0, 0)


@pytest.mark.parametrize("place, rows", [("top", (0, 40)), ("middle", (30, 70)), ("bottom", (60, 100))])
@pytest.mark.parametrize("text", ["Hi", "A very long line " * 3, "Unbreakable" * 4])
def test_text_stays_inside_the_picture(place, rows, text):
    image = Image.new("RGB", (200, 100), "green")
    result = edits.look(image, edits.clean({"text": text, "text_place": place}))
    left, top, right, bottom = ImageChops.difference(image, result).getbbox()
    assert 0 < left < right < 200 and 0 < top < bottom < 100
    assert len(text) > 2 or rows[0] <= top < bottom <= rows[1]
    assert image.getcolors() == [(20000, (0, 128, 0))]


def test_still_images_use_the_same_edits(tmp_path):
    file = tmp_path / "in.png"
    sample().save(file)
    op = find("image.convert")
    options = op.clean({"format": "png", "rotate": 90, "text": "x"})
    with Image.open(op.run(detect(file), options, tmp_path, Context())) as image:
        assert image.size == (20, 40)
    assert "turned" in op.summary(options)
