"""Painted areas, removing objects, Riemersma dithering, JPEG XL and the screen recorder."""

import numpy as np
import pytest
from PIL import Image, ImageDraw
from test_pdf import run

from tempestedit import conversions, operations
from tempestedit.core import media
from tempestedit.core.detect import detect
from tempestedit.core.errors import ProcessingError
from tempestedit.operations import animation, animation_write, brush, effects, layers
from tempestedit.operations.base import Context
from tempestedit.operations.image_convert import open_image
from tempestedit.system import inpaint, recorder


@pytest.fixture(autouse=True)
def no_model(monkeypatch):
    monkeypatch.setattr(inpaint, "ready", lambda: False)


def spotted(size=(200, 100)):
    """A colour gradient with a black spot in the middle."""
    data = np.zeros((size[1], size[0], 3), np.uint8)
    data[..., 0], data[..., 1] = np.linspace(40, 200, size[0]).astype(np.uint8)[None], 120
    image = Image.fromarray(data)
    ImageDraw.Draw(image).rectangle((90, 40, 110, 60), "black")
    return image


# Painting -------------------------------------------------------------------


def test_strokes_become_a_mask_of_the_same_shape_at_every_size():
    strokes = brush.clean([[0.1, 0.2, 0.5, 0.8, 0.5], [0.05, 0.5, 0.1]])
    for size in ((200, 100), (1000, 500)):
        mask = np.asarray(brush.mask(strokes, size)) / 255
        assert mask.mean() == pytest.approx(0.1 * 0.6 * 2 + 0.016 + 0.004, abs=0.01)
        assert mask[size[1] // 2, size[0] // 2] and not mask[-1].any()


@pytest.mark.parametrize("strokes", [[[0, 0.5, 0.5]], [[0.1, 0.5]], [[0.1, 0.5, 0.5, 0.5]], [["a", 1, 1]], 5, [[0.1, 0.5, 0.5]] * 501])
def test_bad_strokes_are_refused(strokes):
    with pytest.raises(ProcessingError):
        brush.clean(strokes)


def paint(**more):
    return layers.clean({"layers": [{"kind": "paint", "strokes": [[0.16, 0.45, 0.5, 0.55, 0.5]], **more}]})


def test_removed_object_is_replaced_by_its_surroundings():
    image = spotted()
    clean = np.asarray(spotted()).copy().astype(int)
    clean[..., 0] = np.linspace(40, 200, 200).astype(np.uint8)[None]
    clean[..., 1:] = (120, 0)
    for method in ("remove", "erase"):
        result = np.asarray(layers.draw(image, paint(method=method))).astype(int)
        assert abs(result - clean).max() < 25
        assert (result[:10] == clean[:10]).all()


def test_painted_areas_can_be_covered_and_pixelated():
    image = spotted()
    covered = layers.draw(image, paint(method="solid", color="#ffffff"))
    assert covered.getpixel((100, 50)) == (255, 255, 255) and covered.getpixel((100, 20)) == image.getpixel((100, 20))
    assert layers.draw(image, paint(method="pixelate", strength=100)).getpixel((100, 50)) != (0, 0, 0)
    assert layers.draw(image, paint(method="remove", strokes=[])).tobytes() == image.tobytes()
    assert layers.boxes(image.size, paint()) == [None]


def test_transparency_is_filled_too():
    image = spotted().convert("RGBA")
    ImageDraw.Draw(image).rectangle((90, 40, 110, 60), (0, 0, 0, 0))
    assert layers.draw(image, paint()).getpixel((100, 50))[3] > 250


def test_summary_counts_removed_objects():
    assert layers.summary(paint()) == ["object removed"]
    assert layers.summary(paint() + paint() + paint(method="blur")) == ["hidden area", "2 objects removed"]


def test_the_model_is_only_loaded_if_it_has_something_to_do(monkeypatch):
    asked = []
    monkeypatch.setattr(inpaint.installer, "ensure", lambda step: asked.append(1))
    layers.prepare(paint(method="blur"), lambda _: None)
    layers.prepare(paint(strokes=[]), lambda _: None)
    assert not asked
    layers.prepare(paint(), lambda _: None)
    layers.prepare(layers.clean({"layers": [{"kind": "area", "method": "remove"}]}), lambda _: None)
    assert len(asked) == 2


class FakeNetwork:
    """Answers with red, and remembers what it was asked."""
    asked = []

    def get_inputs(self):
        return [type("Entry", (), {"name": name}) for name in ("image", "mask")]

    def run(self, _, given):
        self.asked.append(given)
        return [np.broadcast_to(np.array([255, 0, 0], np.float32)[None, :, None, None], (1, 3, 512, 512))]


@pytest.mark.parametrize("size", [(900, 300), (120, 700), (60, 50), (1500, 1400)])
def test_model_gets_squares_and_only_the_hole_changes(monkeypatch, tmp_path, size):
    network = FakeNetwork()
    network.asked.clear()
    inpaint._done.clear()
    monkeypatch.setattr(inpaint, "ready", lambda: True)
    monkeypatch.setattr(inpaint.installer, "find", lambda: tmp_path)
    monkeypatch.setattr(inpaint, "_network", lambda _: network)
    image = Image.effect_noise(size, 60).convert("RGB")
    hole = Image.new("L", size)
    draw = ImageDraw.Draw(hole)
    draw.ellipse((size[0] * 0.1, size[1] * 0.1, size[0] * 0.2, size[1] * 0.2), 255)
    draw.ellipse((size[0] * 0.8, size[1] * 0.8, size[0] * 0.98, size[1] * 0.98), 255)
    result = np.asarray(inpaint.fill(image, hole)).astype(int)
    inside = np.asarray(hole) > 0
    assert (result[inside] == (255, 0, 0)).mean() > 0.99
    far = np.asarray(hole.resize(size).filter(inpaint.ImageFilter.MaxFilter(21 if min(size) > 60 else 13))) == 0
    assert (result[far] == np.asarray(image)[far]).all()
    assert len(network.asked) == 2
    for given in network.asked:
        assert given["image"].shape == (1, 3, 512, 512) and 0.0005 < given["mask"].mean() < 0.5
    inpaint.fill(image, hole)
    assert len(network.asked) == 2  # known already


# Background -------------------------------------------------------------------


def test_painted_places_stay_when_the_background_goes(tmp_path):
    image = Image.new("RGB", (200, 100), "white")
    ImageDraw.Draw(image).rectangle((0, 0, 20, 20), "red")
    image.save(tmp_path / "a.png")
    options = {"format": "png", "key": "all", "key_color": "#ffffff", "key_keep": [[0.1, 0.75, 0.5]]}
    with Image.open(run("image.convert", tmp_path / "a.png", tmp_path, **options)) as result:
        assert [result.getpixel(at)[3] for at in ((150, 50), (50, 50), (5, 5))] == [255, 0, 255]
    # It was painted on the original picture, so it turns with it.
    with Image.open(run("image.convert", tmp_path / "a.png", tmp_path, **options, rotate=90, resize="percent", percent=50)) as result:
        assert result.size == (50, 100)
        assert [result.getpixel(at)[3] for at in ((25, 75), (25, 25))] == [255, 0]
    with Image.open(run("animation", tmp_path / "a.png", tmp_path, **{**options, "format": "webp"}, flip_h=True)) as result:
        assert [result.convert("RGBA").getpixel(at)[3] for at in ((50, 50), (150, 50))] == [255, 0]


def test_background_is_found_if_the_corners_have_two_colours():
    image = Image.new("RGB", (100, 100), "white")
    ImageDraw.Draw(image).rectangle((0, 70, 100, 100), "#50a040")
    assert effects.corner_color(image) == (255, 255, 255)


# Dithering --------------------------------------------------------------------


def test_curve_visits_every_pixel_and_never_jumps():
    x, y = animation_write._curve()
    assert len(set(zip(x.tolist(), y.tolist()))) == 64 * 64
    assert (abs(np.diff(x)) + abs(np.diff(y))).max() == 1


def test_riemersma_keeps_the_average_colour():
    grey = Image.new("L", (150, 90), 77)
    dots = animation_write._greys(grey, 2)
    assert dots.shape == (90, 150) and dots.mean() * 255 == pytest.approx(77, abs=4)
    pattern = dots[:64, :64]
    assert (pattern != dots[:64, 64:128]).any()  # tiles must not look the same


def test_riemersma_gif(tmp_path):
    spotted().save(tmp_path / "a.png")
    result = run("animation", tmp_path / "a.png", tmp_path, format="gif", colors=8, dither="riemersma")
    with Image.open(result) as image:
        shown = np.asarray(image.convert("RGB")).astype(float)
    assert len(np.unique(shown.reshape(-1, 3), axis=0)) <= 8
    assert abs(shown[:40].mean((0, 1)) - np.asarray(spotted())[:40].mean((0, 1))).max() < 6


@pytest.mark.parametrize("bitmap", ["mono", "gray"])
def test_riemersma_for_displays(tmp_path, bitmap):
    spotted((48, 32)).save(tmp_path / "a.png")
    assert "PROGMEM" in run("animation", tmp_path / "a.png", tmp_path, format="c-array", bitmap=bitmap, dither="riemersma").read_text()


# JPEG XL ----------------------------------------------------------------------


def test_jxl_both_ways(tmp_path):
    exif = Image.Exif()
    exif[0x0112], exif[0x013B] = 6, "Jörg".encode()
    spotted().save(tmp_path / "a.jpg", quality=95, exif=exif.tobytes())
    small = run("image.convert", tmp_path / "a.jpg", tmp_path, format="jxl", quality=85)
    info = detect(small)
    assert (info.format, info.kind, info.animated) == ("jxl", "image", False)
    image = open_image(info)
    assert image.size == (100, 200) and image.getexif()[0x013B].encode("latin-1", "replace").decode("utf-8", "replace") in ("Jörg", "J�rg") \
        or image.getexif()[0x013B] == "Jörg"
    back = run("image.convert", small, tmp_path, format="png")
    with Image.open(back) as image:
        assert image.size == (100, 200) and abs(image.getpixel((50, 100))[0]) < 12


def test_jxl_without_loss_and_with_transparency(tmp_path):
    image = spotted().convert("RGBA")
    image.putalpha(Image.linear_gradient("L").resize(image.size))
    image.save(tmp_path / "a.png")
    result = open_image(detect(run("image.convert", tmp_path / "a.png", tmp_path, format="jxl", quality=100)))
    assert np.array_equal(np.asarray(result), np.asarray(image))


def test_jxl_made_from_a_jpg_is_turned_once(tmp_path):
    exif = Image.Exif()
    exif[0x0112] = 6
    spotted().save(tmp_path / "a.jpg", exif=exif.tobytes())
    with Image.open(tmp_path / "a.jpg") as image:  # keeps the data of the JPG, so it has to be read in another way
        image.save(tmp_path / "a.jxl", lossless_jpeg=True)
    assert open_image(detect(tmp_path / "a.jxl")).size == (100, 200)


def test_animated_jxl(tmp_path):
    frames = [Image.new("RGBA", (64, 48), color) for color in ("red", "lime", (0, 0, 255, 0))]
    frames[0].save(tmp_path / "a.png", save_all=True, append_images=frames[1:], duration=[200, 200, 200])
    media.run(["-f", "apng", "-i", str(tmp_path / "a.png"), "-c:v", "libjxl_anim", "-pix_fmt", "rgba", "-f", "rawvideo", str(tmp_path / "a.jxl")])
    info = detect(tmp_path / "a.jxl")
    assert info.animated and operations.find("animation").accepts(info) and not operations.find("image.convert").accepts(info)
    with animation.store.open(animation.Clip(info.path)) as opened:
        assert opened.size == (64, 48) and opened.durations == pytest.approx([200] * 3, abs=1)
        with Image.open(opened.file(1)) as image:
            assert image.mode == "RGB" and image.getpixel((5, 5))[1] > 240
        with Image.open(opened.file(2)) as image:
            assert image.mode == "RGBA" and image.getpixel((5, 5))[3] == 0
    assert "gif" in conversions.targets(info)


def test_damaged_jxl(tmp_path):
    for number, data in enumerate((b"\xff\x0a", b"\xff\x0a" + bytes(50), b"\0\0\0\x0cJXL \r\n\x87\n" + b"\0\0\0\x01jxlc", b"\0\0\0\x0cJXL \r\n\x87\n")):
        (tmp_path / f"{number}.jxl").write_bytes(data)
        info = detect(tmp_path / f"{number}.jxl")
        assert info.format == "jxl"
        with pytest.raises(ProcessingError):
            open_image(info)


# Screen recorder ----------------------------------------------------------------


@pytest.fixture
def two_screens(monkeypatch):
    monkeypatch.setattr(recorder, "screens", lambda: [recorder.Box(0, 0, 1920, 1080), recorder.Box(-1281, 100, 0, 901)])


def test_recorded_area_is_on_the_monitor_and_even(two_screens, monkeypatch):
    assert recorder.area_of({"what": "screen", "screen": 1})[0] == (-1281, 100, -1, 900)
    box, screen = recorder.area_of({"what": "area", "area": [0.1, 0.1, 0.3003, 0.5]})
    assert box == (192, 108, 576, 540) and screen[:2] == (0, 0)
    monkeypatch.setattr(recorder, "place", lambda _: recorder.Box(-1300, 50, -200, 600))
    assert recorder.area_of({"what": "window", "window": 5})[0] == (-1281, 100, -201, 600)


def test_what_cannot_be_recorded(two_screens, monkeypatch):
    monkeypatch.setattr(recorder, "place", lambda _: None)
    for options in ({"screen": 7}, {"what": "window", "window": 5}, {"what": "area", "area": [0.1, 0.1, 0.101, 0.9]}):
        with pytest.raises(ProcessingError):
            recorder.area_of(options)


def test_context_step_is_called_while_the_model_loads(monkeypatch, tmp_path):
    spotted().save(tmp_path / "a.png")
    seen = []
    monkeypatch.setattr(inpaint.installer, "ensure", lambda step: step(0.5))
    operation = operations.find("image.convert")
    (tmp_path / "work").mkdir()
    operation.run(detect(tmp_path / "a.png"), operation.clean({"layers": [{"kind": "area", "method": "remove"}]}), tmp_path / "work",
                  Context(report=seen.append))
    assert seen[1] == pytest.approx(0.15)
