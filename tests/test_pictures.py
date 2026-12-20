"""Photos of phones and cameras, drawings and icons."""

import gzip
import struct

import pytest
from PIL import Image, ImageDraw
from test_pdf import run

from tempestedit import conversions
from tempestedit.core import pdf, pictures, previews
from tempestedit.core.detect import RAW, detect
from tempestedit.core.errors import ProcessingError
from tempestedit.operations.image_convert import open_image

SVG = '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" {}>{}</svg>'
HALF = '<rect width="10" height="20" fill="#ff0000"/>'


def svg(path, head='viewBox="0 0 20 20"', body=HALF):
    path.write_text(SVG.format(head, body), encoding="utf-8")
    return path


def dng(path, width=64, height=48, turned=1):
    """A small RAW photo: the left half red, the right half blue."""
    pixels = b"".join(struct.pack("<H", 60_000 if (y % 2, x % 2) == ((0, 0) if x < width // 2 else (1, 1)) else 2_000)
                      for y in range(height) for x in range(width))
    entries = [(254, 4, [0]), (256, 4, [width]), (257, 4, [height]), (258, 3, [16]), (259, 3, [1]), (262, 3, [32803]),
               (271, 2, b"Tempest\0"), (272, 2, b"Testcam\0"), (273, 4, [None]), (274, 3, [turned]), (277, 3, [1]), (278, 4, [height]),
               (279, 4, [len(pixels)]), (306, 2, b"2026:01:02 03:04:05\0"), (33421, 3, [2, 2]), (33422, 1, bytes((0, 1, 1, 2))),
               (50706, 1, bytes((1, 4, 0, 0))), (50708, 2, b"Tempest Testcam\0"), (50717, 4, [65535]),
               (50721, 10, [1, 0, 0, 0, 1, 0, 0, 0, 1]), (50728, 5, [1, 1, 1]), (50778, 3, [21])]
    sizes = {3: "H", 4: "I"}
    end = 8 + 2 + 12 * len(entries) + 4
    extra, table = b"", b""
    data = []
    for tag, kind, values in entries:
        if isinstance(values, bytes):
            packed, count = values, len(values)
        elif kind in (5, 10):
            packed, count = b"".join(struct.pack("<iI", value, 1) for value in values), len(values)
        else:
            packed, count = b"".join(struct.pack("<" + sizes[kind], value or 0) for value in values), len(values)
        data.append((tag, kind, count, packed))
    start = end + sum(len(entry[3]) + len(entry[3]) % 2 for entry in data if len(entry[3]) > 4)
    for tag, kind, count, packed in data:
        if tag == 273:
            packed = struct.pack("<I", start)
        if len(packed) > 4:
            table += struct.pack("<HHII", tag, kind, count, end + len(extra))
            extra += packed + b"\0" * (len(packed) % 2)
        else:
            table += struct.pack("<HHI", tag, kind, count) + packed.ljust(4, b"\0")
    path.write_bytes(b"II*\0" + struct.pack("<IH", 8, len(entries)) + table + bytes(4) + extra + pixels)
    return path


# SVG

def test_drawing_stays_sharp(tmp_path):
    source = svg(tmp_path / "a.svg")
    assert detect(source).format == "svg"
    with Image.open(run("image.convert", source, tmp_path, format="png")) as image:
        assert image.size == (20, 20) and image.mode == "RGBA"
        assert image.getpixel((2, 2)) == (255, 0, 0, 255) and image.getpixel((15, 2))[3] == 0
    with Image.open(run("image.convert", source, tmp_path, format="png", resize="percent", percent=1000, crop=[0.25, 0, 0.75, 1], rotate=90)) as image:
        assert image.size == (200, 100)
        assert {image.getpixel((100, y))[3] for y in range(0, 100) if abs(y - 50) > 1} == {0, 255}  # no soft edge
    with Image.open(run("image.convert", source, tmp_path, format="jpg", resize="fit", width=500, height=500)) as image:
        assert image.size == (500, 500)


@pytest.mark.parametrize("head, size", [
    ('width="30" height="10"', (30, 10)), ('width="1in" height="25.4mm"', (96, 96)), ('width="40" viewBox="0 0 20 10"', (40, 20)),
    ('width="100%" height="100%" viewBox="0 0 20 10"', (20, 10)), ('viewBox="0,0,20,10"', (20, 10)), ('width="900000" height="900000"', (12_000, 12_000))])
def test_sizes_of_drawings(tmp_path, head, size):
    assert open_image(detect(svg(tmp_path / "a.svg", head))).size == size


def test_packed_and_damaged_drawings(tmp_path):
    packed = tmp_path / "a.svgz"
    packed.write_bytes(gzip.compress(svg(tmp_path / "a.svg").read_bytes()))
    assert detect(packed).format == "svg" and open_image(detect(packed)).size == (20, 20)
    broken = tmp_path / "b.svg"
    broken.write_text("<svg><rect", encoding="utf-8")
    with pytest.raises(ProcessingError, match="damaged"):
        open_image(detect(broken))
    bomb = tmp_path / "c.svg"
    entities = "".join(f'<!ENTITY a{n} "{f"&a{n - 1};" * 20}">' for n in range(1, 12))
    bomb.write_text(f'<!DOCTYPE svg [<!ENTITY a0 "aaaaaaaaaa">{entities}]><svg width="9" height="9"><text>&a11;</text></svg>', encoding="utf-8")
    with pytest.raises(ProcessingError, match="damaged"):
        open_image(detect(bomb))


def test_drawings_only_reach_their_own_folder(tmp_path):
    (tmp_path / "in" / "sub").mkdir(parents=True)
    for place in (tmp_path / "secret.png", tmp_path / "in" / "sub" / "near.png"):
        Image.new("RGB", (8, 8), "lime").save(place)
    secret = tmp_path / "secret.png"
    for target, seen in (("sub/near.png", True), ("sub%2Fnear.png", True), (secret, False), (secret.as_uri(), False), ("../secret.png", False),
                         ("..\\secret.png", False), ("%2e%2e/secret.png", False), ("//server/share/a.png", False), ("\\\\server\\a.png", False)):
        for name in ("href", "xlink:href"):
            source = svg(tmp_path / "in" / "a.svg", body=f'<image {name}="{target}" width="20" height="20"/>')
            assert (pictures.svg(source).convert("RGBA").getpixel((10, 10))[3] > 0) == seen, target


# HEIC

def test_heic(tmp_path):
    picture = Image.new("RGB", (80, 60), "white")
    ImageDraw.Draw(picture).rectangle((0, 0, 39, 59), "blue")
    exif = Image.Exif()
    exif[0x010F], exif[0x0112] = "Tempest", 1
    picture.save(tmp_path / "a.png", exif=exif)
    made = run("image.convert", tmp_path / "a.png", tmp_path, format="heic", quality=90)
    assert detect(made).format == "heic"
    back = open_image(detect(made))
    assert back.size == (80, 60) and back.getexif()[0x010F] == "Tempest"
    assert back.getpixel((10, 30))[2] > 200 > 60 > back.getpixel((10, 30))[0]
    clean = run("image.convert", made, tmp_path, format="jpg", metadata=False)
    with Image.open(clean) as image:
        assert not len(image.getexif())
    assert previews.picture(made)["format"] == "heic"
    with pdf.Pages(run("pdf.build", made, tmp_path)) as pages:
        assert len(pages) == 1


def test_quality_means_the_same_as_for_jpg(tmp_path):
    noise = Image.effect_noise((600, 400), 40).convert("RGB").resize((1200, 800), Image.Resampling.BICUBIC)
    noise.save(tmp_path / "a.png")
    sizes = {kind: [run("image.convert", tmp_path / "a.png", tmp_path, format=kind, quality=quality).stat().st_size for quality in (30, 60, 85)]
             for kind in ("heic", "jpg")}
    assert sizes["heic"] == sorted(sizes["heic"])
    assert all(heic < 1.5 * jpg for heic, jpg in zip(sizes["heic"], sizes["jpg"]))


def test_heic_with_transparency(tmp_path):
    Image.new("RGBA", (40, 40), (0, 200, 0, 0)).save(tmp_path / "a.png")
    assert open_image(detect(run("image.convert", tmp_path / "a.png", tmp_path, format="heic"))).getchannel("A").getextrema()[1] < 5


def test_brands(tmp_path):
    for brands, wanted in ((b"mif1\0\0\0\0mif1heic", "heic"), (b"mif1\0\0\0\0mif1avif", "avif"), (b"heix\0\0\0\0mif1", "heic")):
        file = tmp_path / "x.bin"
        file.write_bytes(struct.pack(">I", 8 + len(brands)) + b"ftyp" + brands + bytes(50) + b"avif")
        assert detect(file).format == wanted


# RAW

def test_raw(tmp_path):
    source = dng(tmp_path / "Ünï 写真.dng")
    info = detect(source)
    assert info.format == "dng" and info.format in RAW
    image = open_image(info)
    left, right = image.getpixel((14, 24)), image.getpixel((50, 24))
    assert left[0] > 2 * left[2] and right[2] > 2 * right[0]
    with Image.open(run("image.convert", source, tmp_path, format="jpg")) as result:
        exif = result.getexif()
        assert exif[0x0110] == "Testcam" and exif[0x0132] == "2026:01:02 03:04:05"
        assert 0x0112 not in exif and 273 not in exif
    with Image.open(run("image.convert", source, tmp_path, format="jpg", metadata=False)) as result:
        assert not len(result.getexif())


def test_raw_is_set_upright_and_read_again_after_changes(tmp_path):
    source = dng(tmp_path / "a.dng")
    wide = open_image(detect(source))
    wide.putpixel((0, 0), (1, 2, 3))
    assert open_image(detect(source)).getpixel((0, 0)) != (1, 2, 3)  # the kept picture is not touched
    tall = open_image(detect(dng(tmp_path / "a.dng", height=40, turned=6)))
    assert wide.width > wide.height and tall.width < tall.height


def test_damaged_raw(tmp_path):
    source = tmp_path / "a.nef"
    for data in (b"II*\0" + bytes(300), b"nothing at all", b""):
        source.write_bytes(data)
        assert detect(source).format == "nef"
        with pytest.raises(ProcessingError, match="damaged|not supported"):
            open_image(detect(source))


# Icons

def test_icon(tmp_path):
    Image.new("RGB", (600, 300), "red").save(tmp_path / "a.png")
    with Image.open(run("image.convert", tmp_path / "a.png", tmp_path, format="ico")) as icon:
        assert icon.info["sizes"] == {(size, size) for size in (16, 24, 32, 48, 64, 128, 256)}
        assert icon.convert("RGBA").getpixel((128, 10))[3] == 0 and icon.convert("RGBA").getpixel((128, 128)) == (255, 0, 0, 255)
    Image.new("RGB", (20, 20), "red").save(tmp_path / "b.png")
    with Image.open(run("image.convert", tmp_path / "b.png", tmp_path, format="ico")) as icon:
        assert icon.info["sizes"] == {(16, 16), (20, 20)}
    with Image.open(run("image.convert", svg(tmp_path / "c.svg"), tmp_path, format="ico")) as icon:
        assert (256, 256) in icon.info["sizes"]


def test_conversions(tmp_path):
    for source, missing in ((svg(tmp_path / "a.svg"), "svg"), (dng(tmp_path / "a.dng"), "dng")):
        offered = conversions.targets(detect(source))
        assert {"png", "jpg", "heic", "ico", "pdf", "gif"} <= set(offered) and missing not in offered
        for target in offered:
            if target == "txt":
                continue
            operation, options = conversions.resolve(detect(source), target)
            assert run(operation, source, tmp_path, **options).stat().st_size > 0, target
