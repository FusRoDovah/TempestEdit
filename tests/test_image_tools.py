"""Layers on images, combining, splitting, and metadata without saving the picture again."""

from pathlib import Path

import pytest
from PIL import Image, ImageChops, ImageDraw, PngImagePlugin
from test_pdf import run

from tempestedit import operations
from tempestedit.core import image_facts, previews
from tempestedit.core.detect import detect
from tempestedit.core.errors import ProcessingError
from tempestedit.operations.image_join import arrange

XMP = (b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
       b'<rdf:Description xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:exif="http://ns.adobe.com/exif/1.0/" '
       b'xmlns:xmp="http://ns.adobe.com/xap/1.0/" exif:GPSLatitude="48,12.0N" xmp:Rating="5">'
       b'<dc:creator><rdf:Seq><rdf:li>Old Author</rdf:li></rdf:Seq></dc:creator></rdf:Description></rdf:RDF></x:xmpmeta>')


def photo(path, size=(120, 80), **options):
    image = Image.new("RGB", size, "#3366cc")
    ImageDraw.Draw(image).rectangle((0, 0, size[0] // 2, size[1] // 2), "#ff8800")
    exif = Image.Exif()
    exif[0x010F], exif[0x0110], exif[0x0112], exif[0x013B] = "Tempest", "Tempest One", 6, "Jörg".encode()
    exif[0x9C9D] = "Old".encode("utf-16-le") + b"\0\0"
    block = exif.get_ifd(0x8769)
    block.update({0x829A: 0.004, 0x829D: 2.8, 0x8827: 400, 0x920A: 35.0, 0x9003: "2026:01:02 03:04:05", 0x927C: b"maker data"})
    exif.get_ifd(0x8825).update({1: "N", 2: (48.0, 12.0, 30.0), 3: "W", 4: (16.0, 22.0, 0.0)})
    image.save(path, exif=exif.tobytes(), **options)
    return path


def same_pixels(a, b):
    with Image.open(a) as first, Image.open(b) as second:
        return first.mode == second.mode and not ImageChops.difference(first.convert("RGB"), second.convert("RGB")).getbbox()


FILES = {"jpg": {"quality": 80, "xmp": XMP, "comment": "a comment"}, "webp": {"quality": 80, "xmp": XMP}, "png": {}}


def make(tmp_path, kind):
    options = dict(FILES[kind])
    if kind == "png":
        options["pnginfo"] = PngImagePlugin.PngInfo()
        options["pnginfo"].add_text("Author", "Old Author")
        options["pnginfo"].add_text("parameters", "a prompt")
        options["pnginfo"].add_itxt("XML:com.adobe.xmp", XMP.decode(), zip=True)
    return photo(tmp_path / f"a.{kind}", **options)


# Metadata

@pytest.mark.parametrize("kind", FILES)
def test_facts(tmp_path, kind):
    found = previews.image_details(make(tmp_path, kind))
    assert found["fields"] == {"title": "", "author": "Jörg", "copyright": "", "date": "2026:01:02 03:04:05"}
    assert dict(found["camera"]) == {"Camera": "Tempest One", "Exposure": "1/250 s", "Aperture": "f/2.8", "ISO": "400", "Focal length": "35 mm"}
    assert found["place"] == [48.208333, -16.366667] and found["editable"] and "EXIF" in found["kinds"] and "XMP" in found["kinds"]
    assert (found["width"], found["height"]) == (80, 120)  # the photo was turned by the camera
    assert found["texts"] == {"jpg": [["Comment", "a comment"]], "webp": [], "png": [["Author", "Old Author"], ["parameters", "a prompt"]]}[kind]


@pytest.mark.parametrize("kind", FILES)
def test_remove(tmp_path, kind):
    source = make(tmp_path, kind)
    result = run("image.info", source, tmp_path, mode="remove")
    assert same_pixels(source, result)
    data = result.read_bytes()
    for trace in (b"Author", b"Tempest", b"GPS", b"prompt", b"comment", b"maker", "J\u00f6rg".encode()):
        assert trace not in data, trace
    with Image.open(result) as image:
        assert dict(image.getexif()) == {0x0112: 6}  # still shown upright
    found = previews.image_details(result)
    assert not found["place"] and not found["camera"] and not any(found["fields"].values())


@pytest.mark.parametrize("kind", FILES)
def test_remove_only_the_place(tmp_path, kind):
    source = make(tmp_path, kind)
    result = run("image.info", source, tmp_path, mode="place")
    found = previews.image_details(result)
    assert same_pixels(source, result) and found["place"] is None and b"GPSLatitude" not in result.read_bytes()
    assert found["fields"]["author"] == "Jörg" and len(found["camera"]) == 5
    if kind != "png":
        assert b"Rating" in result.read_bytes()


@pytest.mark.parametrize("kind", FILES)
def test_edit(tmp_path, kind):
    source = make(tmp_path, kind)
    changes = {"title": "Grüße aus 東京", "author": "New Author", "copyright": "© 2026", "date": "2025-12-31T18:30"}
    result = run("image.info", source, tmp_path, mode="edit", changes=changes)
    found = previews.image_details(result)
    assert same_pixels(source, result)
    assert found["fields"] == {**changes, "date": "2025:12:31 18:30:00"}
    assert found["place"] and len(found["camera"]) == 5
    assert b"Old Author" not in result.read_bytes() and "Old".encode("utf-16-le") not in result.read_bytes()
    with Image.open(result) as image:
        assert image.getexif().get_ifd(0x8769)[0x927C] == b"maker data"
    again = run("image.info", result, tmp_path, mode="edit", changes={"title": "", "date": ""})
    assert previews.image_details(again)["fields"] == {"title": "", "author": "New Author", "copyright": "© 2026", "date": ""}


@pytest.mark.parametrize("kind", FILES)
def test_edit_without_any_metadata(tmp_path, kind):
    Image.new("RGBA" if kind != "jpg" else "RGB", (33, 21), "red").save(tmp_path / f"a.{kind}")
    result = run("image.info", tmp_path / f"a.{kind}", tmp_path, mode="edit", changes={"author": "Ä", "date": "2026-01-01"})
    assert previews.image_details(result)["fields"]["author"] == "Ä" and same_pixels(tmp_path / f"a.{kind}", result)
    clean = run("image.info", result, tmp_path, mode="remove")
    with Image.open(clean) as image:
        assert image.size == (33, 21) and not len(image.getexif())


def test_what_phones_hide_behind_the_picture(tmp_path):
    inner = photo(tmp_path / "inner.jpg").read_bytes()
    source = tmp_path / "a.jpg"
    source.write_bytes(photo(tmp_path / "outer.jpg", progressive=True).read_bytes() + inner + b"ftypmp42 a video with a place")
    for mode in ("remove", "place"):
        data = run("image.info", source, tmp_path, mode=mode).read_bytes()
        assert b"video" not in data and data.endswith(b"\xff\xd9") and data.count(b"\xff\xd8\xff") == 1
    assert b"video" in run("image.info", source, tmp_path, mode="edit", changes={"title": "x"}).read_bytes()


def test_impossible_changes(tmp_path):
    Image.new("RGB", (9, 9)).save(tmp_path / "a.bmp")
    with pytest.raises(ProcessingError, match="only be read"):
        run("image.info", tmp_path / "a.bmp", tmp_path, mode="remove")
    operation = operations.find("image.info")
    for options, text in (({"mode": "edit", "changes": {}}, "Nothing"), ({"mode": "edit", "changes": {"date": "soon"}}, "date like")):
        with pytest.raises(ProcessingError, match=text):
            operation.clean(options)
    broken = tmp_path / "b.jpg"
    broken.write_bytes(photo(tmp_path / "c.jpg").read_bytes()[:300])
    with pytest.raises(ProcessingError, match="cannot be changed"):
        run("image.info", broken, tmp_path, mode="remove")


def test_letters_survive_conversions(tmp_path):
    source = photo(tmp_path / "a.jpg")
    for target in ("jpg", "webp", "png", "tiff"):
        result = run("image.convert", source, tmp_path, format=target)
        found = previews.image_details(result)
        assert found["fields"]["author"] == "Jörg" and len(found["camera"]) == 5 and found["place"], target
        assert (found["width"], found["height"]) == (80, 120)
        back = previews.image_details(run("image.convert", result, tmp_path, format="jpg"))
        assert back["fields"]["author"] == "Jörg" and len(back["camera"]) == 5 and back["place"], target


# Colours

def test_colors(tmp_path):
    source = photo(tmp_path / "a.png")
    found = previews.image_details(source)["colors"]
    assert found[0][0] == "#3366cc" and found[1][0] == "#ff8800" and 70 < found[0][1] < 80
    assert previews.image_color(source, 0.9, 0.1) == "#ff8800" and previews.image_color(source, 0.1, 0.9) == "#3366cc"
    assert previews.image_color(source, 1.0, 1.0) == "#3366cc"
    Image.new("RGBA", (4, 4), (1, 2, 3, 128)).save(tmp_path / "b.png")
    assert previews.image_color(tmp_path / "b.png", 0.5, 0.5) == "#01020380"


def test_light_and_opacity(tmp_path):
    Image.new("RGB", (10, 10), (64, 64, 64)).save(tmp_path / "a.png")

    def pixel(**options):
        with Image.open(run("image.convert", tmp_path / "a.png", tmp_path, format="png", **options)) as image:
            return image.getpixel((5, 5))
    assert pixel(exposure=10)[0] == pytest.approx(64 * 2 ** (1 / 2.2), abs=1) and pixel(exposure=-10)[0] < 50
    assert pixel(gamma=200)[0] == pytest.approx(128, abs=1) and pixel(opacity=50) == (64, 64, 64, 128)


# Layers

def test_layers(tmp_path):
    Image.new("RGB", (200, 100), "white").save(tmp_path / "a.png")
    Image.new("RGBA", (50, 50), "red").save(tmp_path / "logo.png")
    layer = {"kind": "image", "path": str(tmp_path / "logo.png"), "x": 0.75, "y": 0.5, "size": 20}
    options = {"layers": [layer, {"kind": "text", "text": "Hi", "x": 0.2, "y": 0.5, "size": 40, "color": "#0000ff", "outline": 0},
                          {"kind": "area", "method": "solid", "box": [0, 0, 0.1, 0.1], "color": "#00ff00"}]}
    with Image.open(run("image.convert", tmp_path / "a.png", tmp_path, format="png", border=10, **options)) as image:
        assert image.size == (220, 120) and image.getpixel((160, 60))[:3] == (255, 0, 0) and image.getpixel((12, 12))[:3] == (0, 255, 0)
    stage = previews.image_stage(tmp_path / "a.png", {"format": "jpg", "border": 10, **options})
    assert (stage["width"], stage["height"]) == (200, 100) and stage["boxes"][0] == pytest.approx([0.65, 0.3, 0.85, 0.7])
    operation = operations.find("image.convert")
    cleaned = operation.clean(options)
    assert tmp_path / "logo.png" in operation.inputs(detect(tmp_path / "a.png"), cleaned) and "image on top" in operation.summary(cleaned)


# Combine and split

def colored(tmp_path, *sizes):
    result = []
    for number, size in enumerate(sizes):
        result.append(tmp_path / f"{number}.png")
        Image.new("RGB", size, ("red", "lime", "blue", "yellow", "cyan", "black")[number % 6]).save(result[-1])
    return [str(path) for path in result]


@pytest.mark.parametrize("options, size", [
    ({"layout": "row"}, (150, 50)), ({"layout": "row", "gap": 10, "margin": 5}, (170, 60)), ({"layout": "row", "equal": False}, (200, 100)),
    ({"layout": "column"}, (100, 150)), ({"layout": "column", "equal": False}, (100, 150)), ({"layout": "row", "width": 300}, (300, 100)),
    ({"layout": "grid", "columns": 2, "shape": "1:1"}, (200, 100)), ({"layout": "grid", "columns": 1}, (100, 100))])
def test_sizes_of_combined_images(tmp_path, options, size):
    files = colored(tmp_path, (100, 50), (100, 100))
    with Image.open(run("image.join", Path(files[0]), tmp_path, files=files, **options)) as image:
        assert image.size == size


def test_every_layout_fits(tmp_path):
    clean = operations.find("image.join").clean
    sizes = [(400, 300), (300, 400), (1000, 200), (640, 480), (250, 900), (333, 777), (801, 601)]
    for layout in ("row", "column", "grid", "collage"):
        for equal in (True, False):
            for gap, margin, width in ((0, 0, None), (7, 3, 999), (20, 50, 4000)):
                options = clean({"layout": layout, "equal": equal, "gap": gap, "margin": margin, "width": width})
                (wide, high), places = arrange(sizes, options)
                assert width in (None, wide) or layout == "column"  # otherwise it would be too high
                for number, a in enumerate(places):
                    assert a.left >= margin and a.top >= margin and a.left + a.width <= wide - margin and a.top + a.height <= high - margin
                    for b in places[:number]:
                        assert a.left >= b.left + b.width or b.left >= a.left + a.width or a.top >= b.top + b.height or b.top >= a.top + a.height
                if layout == "collage":  # every row is full, and no picture is cut or stretched
                    for top in {place.top for place in places}:
                        row = [place for place in places if place.top == top]
                        assert max(place.left + place.width for place in row) == wide - margin
                    for place, size in zip(places, sizes):
                        assert place.width / place.height == pytest.approx(size[0] / size[1], rel=0.08)


def test_collage(tmp_path):
    files = colored(tmp_path, (300, 200), (200, 300), (300, 300), (400, 200), (200, 200))
    with Image.open(run("image.join", Path(files[0]), tmp_path, files=files, layout="collage", gap=10, corners=20, background="#ffffff")) as image:
        assert image.mode == "RGB" and image.getpixel((0, 0)) == (255, 255, 255)
        assert {(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0), (0, 255, 255)} <= {color for _, color in image.getcolors(100_000)}
    shown = previews.image_joined({"files": files, "layout": "collage", "width": 9000})
    assert shown["width"] == 9000
    with pytest.raises(ProcessingError, match="at least two"):
        run("image.join", Path(files[0]), tmp_path, files=files[:1])


def test_large_results_are_made_smaller():
    options = operations.find("image.join").clean({"layout": "row"})
    (width, height), _ = arrange([(9000, 6000)] * 20, options)
    assert width <= 16_000 and width * height <= 120_000_000


def test_grid_with_whole_pictures(tmp_path):
    files = colored(tmp_path, (100, 100), (200, 100))
    with Image.open(run("image.join", Path(files[0]), tmp_path, files=files, layout="grid", columns=2, shape="1:1", fit="whole")) as image:
        assert image.mode == "RGBA" and image.getpixel((150, 5))[3] == 0 and image.getpixel((150, 50)) == (0, 255, 0, 255)


def test_split(tmp_path):
    source = tmp_path / "pic.png"
    image = Image.effect_noise((101, 50), 60).convert("RGB")
    image.save(source)
    parts = run("image.split", source, tmp_path, columns=3, rows=2)
    files = sorted(parts.iterdir())
    assert [file.name for file in files] == [f"pic {row}-{column}.png" for row in (1, 2) for column in (1, 2, 3)]
    again = Image.new("RGB", image.size)
    x = y = 0
    for number, file in enumerate(files):
        with Image.open(file) as part:
            again.paste(part, (x, y))
            x += part.width
            if number == 2:
                x, y = 0, part.height
    assert not ImageChops.difference(image, again).getbbox()
    sizes = [Image.open(file).size for file in sorted(run("image.split", source, tmp_path, mode="size", width=50, height=30).iterdir())]
    assert sizes == [(50, 30), (50, 30), (1, 30), (50, 20), (50, 20), (1, 20)]
    for options, text in (({"columns": 102}, "fewer pixels"), ({"mode": "size", "width": 1, "height": 1}, "At most")):
        with pytest.raises(ProcessingError, match=text):
            run("image.split", source, tmp_path, **options)


def test_short_texts_in_tiff(tmp_path):
    source = photo(tmp_path / "a.jpg")
    for name in ("Ä", "Äb", "Äbc"):
        edited = run("image.info", source, tmp_path, mode="edit", changes={"author": name})
        assert previews.image_details(run("image.convert", edited, tmp_path, format="tiff"))["fields"]["author"] == name


def test_exif_bytes_keep_other_letters():
    exif = Image.Exif()
    exif[0x013B] = "J\u00c3\u00b6rg"  # UTF-8 read as Latin-1
    again = Image.Exif()
    again.load(image_facts.exif_bytes(exif))
    assert image_facts.text(again[0x013B]) == "Jörg"
