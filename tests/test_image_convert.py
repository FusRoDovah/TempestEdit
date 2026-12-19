import pytest
from PIL import Image, ImageCms

from tempestedit.core.detect import detect
from tempestedit.core.errors import ProcessingError
from tempestedit.operations import Context, find

op = find("image.convert")


def convert(file, tmp_path, **options):
    folder = tmp_path / "work"
    folder.mkdir(exist_ok=True)
    result = op.run(detect(file), op.clean(options), folder, Context())
    with Image.open(result) as image:
        image.load()
        return image


def save(tmp_path, image, name, **options):
    file = tmp_path / name
    image.save(file, **options)
    return file


@pytest.mark.parametrize("target", ["webp", "png", "jpg", "avif", "tiff", "bmp"])
@pytest.mark.parametrize("mode", ["RGB", "RGBA", "L", "LA", "P", "1", "I;16"])
def test_every_mode_to_every_format(tmp_path, mode, target):
    file = save(tmp_path, Image.new(mode, (20, 10)), "in.png")
    assert convert(file, tmp_path, format=target).size == (20, 10)


def test_cmyk_jpeg(tmp_path):
    file = save(tmp_path, Image.new("CMYK", (20, 10), (0, 255, 255, 0)), "in.jpg")
    red, green, _ = convert(file, tmp_path, format="png").getpixel((5, 5))
    assert red > 200 and green < 60


def test_grey_16_bit_is_scaled(tmp_path):
    file = save(tmp_path, Image.new("I;16", (8, 8), 32768), "in.png")
    assert abs(convert(file, tmp_path, format="bmp").getpixel((0, 0))[0] - 128) < 3


def test_transparency(tmp_path):
    file = save(tmp_path, Image.new("RGBA", (8, 8), (0, 0, 0, 0)), "in.png")
    assert convert(file, tmp_path, format="webp").getpixel((0, 0))[3] == 0
    assert convert(file, tmp_path, format="png", palette=True).convert("RGBA").getpixel((0, 0))[3] == 0
    pixel = convert(file, tmp_path, format="jpg", background="#ff0000").getpixel((0, 0))
    assert pixel[0] > 250 and pixel[1] < 5


@pytest.mark.parametrize("options, size", [
    ({"resize": "percent", "percent": 50}, (100, 50)),
    ({"resize": "fit", "width": 50}, (50, 25)),
    ({"resize": "fit", "width": 50, "height": 10}, (20, 10)),
    ({"resize": "exact", "width": 30, "height": 30}, (30, 30)),
])
def test_resize(tmp_path, options, size):
    file = save(tmp_path, Image.new("RGB", (200, 100)), "in.png")
    assert convert(file, tmp_path, format="webp", **options).size == size


@pytest.mark.parametrize("target", ["jpg", "webp", "avif", "png", "tiff"])
def test_metadata(tmp_path, target):
    exif = Image.Exif()
    exif[0x010F] = "Camera"
    exif[0x0112] = 6  # turned by 90 degrees
    file = save(tmp_path, Image.new("RGB", (40, 20)), "in.jpg", exif=exif, comment=b"private")
    kept = convert(file, tmp_path, format=target, metadata=True)
    assert kept.size == (20, 40)
    assert kept.getexif().get(0x010F) == "Camera"
    assert kept.getexif().get(0x0112, 1) == 1
    clean = convert(file, tmp_path, format=target, metadata=False)
    assert clean.size == (20, 40)
    assert 0x010F not in clean.getexif() and "comment" not in clean.info


def test_color_profile_survives(tmp_path):
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    file = save(tmp_path, Image.new("RGB", (8, 8)), "in.png", icc_profile=profile)
    for target in ("jpg", "webp", "avif", "png", "tiff"):
        assert convert(file, tmp_path, format=target, metadata=False).info["icc_profile"] == profile


def test_animation_is_refused(tmp_path):
    frames = [Image.new("RGB", (8, 8), color) for color in ("red", "blue")]
    file = save(tmp_path, frames[0], "in.gif", save_all=True, append_images=frames[1:])
    with pytest.raises(ProcessingError, match="several frames"):
        convert(file, tmp_path, format="png")


@pytest.mark.parametrize("options", [
    {"format": "exe"}, {"resize": "fit"}, {"resize": "exact", "width": 5},
    {"resize": "percent", "percent": 0}, {"quality": "much"}, {"background": "red"}])
def test_bad_options(options):
    with pytest.raises(ProcessingError):
        op.clean(options)


def test_too_large_for_format(tmp_path):
    file = save(tmp_path, Image.new("RGB", (20, 1)), "in.png")
    with pytest.raises(ProcessingError, match="16383"):
        convert(file, tmp_path, format="webp", resize="exact", width=20000, height=1)
