import zipfile

import pytest
from PIL import Image

from tempestedit.core.detect import detect


@pytest.mark.parametrize("name, data, expected", [
    ("a.pdf", b"%PDF-1.7\n", ("pdf", "pdf")),
    ("a.bin", b"\x1a\x45\xdf\xa3....webm", ("webm", "video")),
    ("a.mov", b"\0\0\0\x14ftypqt  ", ("mov", "video")),
    ("a.heic", b"\0\0\0\x18ftypheic", ("heic", "image")),
    ("a.mp3", b"ID3\x04\0", ("mp3", "audio")),
    ("b.mp3", b"\xff\xfb\x90\0", ("mp3", "audio")),
    ("a.aac", b"\xff\xf1\x50\x80", ("aac", "audio")),
    ("a.wav", b"RIFF\0\0\0\0WAVEfmt ", ("wav", "audio")),
    ("a.nef", b"MM\x00*rest", ("nef", "image")),
    ("a.svg", b"<?xml version='1.0'?><svg>", ("svg", "image")),
    ("BMW.txt", b"BMW is a car maker", ("txt", "document")),
    ("utf16.txt", "Grüße".encode("utf-16"), ("txt", "document")),
    ("page.htm", b"<p>hi <svg></svg></p>", ("html", "document")),
    ("empty", b"", ("unknown", "unknown")),
])
def test_signatures(tmp_path, name, data, expected):
    file = tmp_path / name
    file.write_bytes(data)
    info = detect(file)
    assert (info.format, info.kind) == expected


@pytest.mark.parametrize("entry, content, expected", [
    ("word/document.xml", "", ("docx", "document")),
    ("xl/workbook.xml", "", ("xlsx", "document")),
    ("mimetype", "application/epub+zip", ("epub", "ebook")),
    ("photo.txt", "", ("zip", "archive")),
])
def test_zip_based(tmp_path, entry, content, expected):
    file = tmp_path / "file.zip"
    with zipfile.ZipFile(file, "w") as archive:
        archive.writestr(entry, content)
    info = detect(file)
    assert (info.format, info.kind) == expected


def test_content_beats_extension(tmp_path):
    file = tmp_path / "photo.png"
    Image.new("RGB", (4, 4)).save(file, "JPEG")
    info = detect(file)
    assert info.format == "jpg" and info.mislabeled


@pytest.mark.parametrize("fmt", ["png", "jpeg", "webp", "bmp", "tiff", "avif", "ico", "gif"])
def test_real_images(tmp_path, fmt):
    file = tmp_path / f"a.{fmt}"
    Image.new("RGB", (32, 32), "red").save(file)
    info = detect(file)
    assert info.kind == "image" and not info.mislabeled
