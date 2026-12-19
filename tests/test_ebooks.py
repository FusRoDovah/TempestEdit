"""Ebooks. Tests with Calibre only run where it is installed or was downloaded by the app."""

import time
import zipfile

import pikepdf
import pytest
from PIL import Image

from tempestedit import operations
from tempestedit.core import ebooks, epub, pdf
from tempestedit.core.detect import EBOOK, detect
from tempestedit.core.errors import ProcessingError
from tempestedit.core.packages import Package
from tempestedit.operations.base import Context
from tempestedit.system import browser, calibre

pytestmark = pytest.mark.filterwarnings("ignore::bs4.XMLParsedAsHTMLWarning")
needs_calibre = pytest.mark.skipif(not calibre.find(), reason="no Calibre")
needs_edge = pytest.mark.skipif(not browser.find(), reason="no Edge")

STORY = """# The Story

Some **words** and a [jump](#end).

![A picture](pic.png)

## Chapter One

First text & more.

### Part A

Deeper.

## Chapter Two

<a id="end"></a>Last words.
"""


def run(operation, file, folder, **options):
    folder.mkdir(exist_ok=True, parents=True)
    op = operations.find(operation)
    info = detect(file)
    op.check(info)
    return op.run(info, op.clean(options), folder, Context())


def convert(file, folder, fmt, **options):
    return run("ebook.convert", file, folder / f"to {fmt} {time.monotonic_ns()}", format=fmt, **options)


def facts(file, folder):
    folder = folder / f"facts {time.monotonic_ns()}"
    folder.mkdir()
    return ebooks.facts(file, detect(file).format, operations.find("ebook.convert").clean({}), folder)


def rewrite(file, change):
    """Damage a book on purpose."""
    package = Package.read(file)
    change(package.parts)
    with zipfile.ZipFile(file, "w") as archive:
        for name, data in package.parts.items():
            archive.writestr(name, data)
    return file


@pytest.fixture
def book(tmp_path):
    Image.effect_noise((300, 200), 60).convert("RGB").save(tmp_path / "pic.png")
    (tmp_path / "story.md").write_text(STORY, encoding="utf-8")
    return convert(tmp_path / "story.md", tmp_path, "epub", title="Ä Story", author="Ann Author; Bo Writer", language="en")


def test_new_book_is_valid(tmp_path, book):
    assert detect(book).format == "epub"
    found = facts(book, tmp_path)
    assert [issue for issue in found["issues"] if issue["level"] == "error"] == []
    assert found["values"]["title"] == "Ä Story" and found["values"]["author"] == "Ann Author; Bo Writer"
    assert [(entry["title"], entry["depth"]) for entry in found["toc"]] == \
        [("The Story", 0), ("Chapter One", 1), ("Part A", 2), ("Chapter Two", 1)]
    assert found["pages"] == 3 and found["pictures"] == 1
    with zipfile.ZipFile(book) as archive:
        assert archive.infolist()[0].filename == "mimetype" and archive.infolist()[0].compress_type == zipfile.ZIP_STORED
        assert b'href="chapter-003.xhtml#end"' in archive.read("EPUB/chapter-001.xhtml")


def test_text_book_gets_chapters(tmp_path):
    file = tmp_path / "novel.txt"
    file.write_text("My Novel\n\nCHAPTER I. Down the Hole\n\nOne line\nand the next of this very long paragraph that goes on.\n\n"
                    "CHAPTER II\n\nMore <text>.\n", encoding="utf-8")
    made = convert(file, tmp_path, "epub")
    found = facts(made, tmp_path)
    assert [entry["title"] for entry in found["toc"]] == ["novel", "CHAPTER I. Down the Hole", "CHAPTER II"]
    page = Package.read(made).parts["EPUB/chapter-002.xhtml"].decode()
    assert "<p>One line and the next of this" in page
    assert "More &lt;text&gt;" in Package.read(made).parts["EPUB/chapter-003.xhtml"].decode()


def test_epub_to_plain_formats(tmp_path, book):
    text = convert(book, tmp_path, "txt").read_text("utf-8")
    assert "Chapter One\n\nFirst text & more." in text
    folder = convert(book, tmp_path, "md")
    assert "## Chapter One" in next(folder.glob("*.md")).read_text("utf-8") and list((folder / "images").iterdir())
    html = convert(book, tmp_path, "html").read_text("utf-8")
    assert "data:image/png" in html and 'href="#c2-end"' in html and 'id="c2-end"' in html


@needs_edge
def test_epub_to_pdf(tmp_path, book):
    made = convert(book, tmp_path, "pdf")
    with pdf.Pages(made) as pages:
        assert abs(pages.size(0)[0] - 420) < 2 and len(pages) == 3  # A5, every chapter on a new page
        assert "Last words" in pages.text(2)
    with pikepdf.open(made) as opened, opened.open_outline() as outline:
        assert str(opened.docinfo["/Title"]) == "Ä Story"
        assert "The Story" in [item.title for item in outline.root]


@needs_edge
def test_pdf_to_epub(tmp_path, book):
    back = convert(convert(book, tmp_path, "pdf", page_numbers=False), tmp_path, "epub")
    found = facts(back, tmp_path)
    assert found["values"]["title"] == "Ä Story" and found["cover"]
    assert "Chapter One" in [entry["title"] for entry in found["toc"]]
    assert not [issue for issue in found["issues"] if issue["level"] == "error"]


def test_metadata(tmp_path, book):
    values = {"title": "New & <good>", "author": "One", "series": "Saga", "number": "2", "publisher": "House",
              "tags": "a, b", "description": "Long\ntext", "date": "2024-05", "language": "de"}
    made = run("ebook.metadata", book, tmp_path / "m", values=values)
    found = facts(made, tmp_path)
    assert found["values"] == {**values, "description": "Long text"}
    assert not [issue for issue in found["issues"] if issue["level"] == "error"]
    again = facts(run("ebook.metadata", made, tmp_path / "n", values={"series": "", "tags": ""}), tmp_path)["values"]
    assert not again["series"] and not again["number"] and not again["tags"] and again["author"] == "One"


def test_cover_is_added_and_replaced(tmp_path, book):
    Image.new("RGB", (600, 900), "red").save(tmp_path / "red.png")
    Image.new("RGBA", (500, 700), "blue").save(tmp_path / "blue.png")
    one = run("ebook.metadata", book, tmp_path / "m", cover=str(tmp_path / "red.png"))
    two = run("ebook.metadata", one, tmp_path / "n", cover=str(tmp_path / "blue.png"))
    for file, size in ((one, (600, 900)), (two, (500, 700))):
        found = facts(file, tmp_path)
        assert not [issue for issue in found["issues"] if issue["level"] == "error"]
        with Image.open(found["cover"]) as image:
            assert image.size == size
        assert found["pages"] == 4 and found["pictures"] == 2
    taken = run("ebook.extract", two, tmp_path / "x", what="cover")
    assert Image.open(taken).size == (500, 700)


def test_bad_metadata_is_refused(tmp_path, book):
    for values, text in (({"title": ""}, "title"), ({"date": "May 5"}, "date"), ({}, "Nothing")):
        with pytest.raises(ProcessingError, match=text):
            run("ebook.metadata", book, tmp_path / "m" / text, values=values)


def test_extract(tmp_path, book):
    files = run("ebook.extract", book, tmp_path / "a", what="files")
    assert (files / "EPUB" / "nav.xhtml").is_file() and (files / "mimetype").is_file()
    assert [file.suffix for file in run("ebook.extract", book, tmp_path / "b", what="pictures").iterdir()] == [".png"]
    with pytest.raises(ProcessingError, match="no cover"):
        run("ebook.extract", book, tmp_path / "c", what="cover")


def test_names_cannot_leave_the_folder(tmp_path, book):
    rewrite(book, lambda parts: parts.update({"../../evil.txt": b"x", "EPUB/a:b.txt": b"y"}))
    files = run("ebook.extract", book, tmp_path / "deep" / "er", what="files")
    assert not list(tmp_path.rglob("evil.txt")) and (files / "EPUB" / "a_b.txt").is_file()


def test_problems_are_found(tmp_path, book):
    def damage(parts):
        del parts["EPUB/style.css"]
        parts["EPUB/chapter-002.xhtml"] = parts["EPUB/chapter-002.xhtml"].replace(b"</p>", b"", 1)
        parts["EPUB/extra.txt"] = b"x"
        parts["EPUB/package.opf"] = parts["EPUB/package.opf"].replace(b"<dc:language>en</dc:language>", b"")
    issues = facts(rewrite(book, damage), tmp_path)["issues"]
    texts = " ".join(f"{issue['text']} {issue['place']}" for issue in issues)
    for part in ("listed but missing EPUB/style.css", "not well-formed", "not listed EPUB/extra.txt", "no language",
                 "missing file “EPUB/style.css”", "no cover"):
        assert part in texts
    assert "text" in convert(book, tmp_path, "txt").read_text("utf-8")  # still readable


def test_protected_books_are_left_alone(tmp_path, book):
    locked = (b'<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container" xmlns:enc="http://www.w3.org/2001/04/xmlenc#">'
              b'<enc:EncryptedData><enc:EncryptionMethod Algorithm="%s"/></enc:EncryptedData></encryption>')
    rewrite(book, lambda parts: parts.update({"META-INF/encryption.xml": locked % b"http://www.idpf.org/2008/embedding"}))
    assert convert(book, tmp_path, "txt").is_file()  # only hides fonts
    rewrite(book, lambda parts: parts.update({"META-INF/encryption.xml": locked % b"http://www.w3.org/2001/04/xmlenc#aes128-cbc"}))
    for operation, options in (("ebook.convert", {"format": "txt"}), ("ebook.metadata", {"values": {"title": "x"}}),
                               ("ebook.extract", {"what": "files"})):
        with pytest.raises(ProcessingError, match="DRM"):
            run(operation, book, tmp_path / operation, **options)


def _mobi(file, encryption, version=6):
    head = bytearray(400)
    head[60:68] = b"BOOKMOBI"
    head[78:82] = (100).to_bytes(4, "big")
    head[112:114] = encryption.to_bytes(2, "big")
    head[136:140] = version.to_bytes(4, "big")
    file.write_bytes(head)
    return file


def test_kindle_files(tmp_path):
    assert detect(_mobi(tmp_path / "a.mobi", 0)).format == "mobi"
    assert detect(_mobi(tmp_path / "b.mobi", 0, 8)).format == "azw3"
    with pytest.raises(ProcessingError, match="DRM"):
        convert(_mobi(tmp_path / "c.azw3", 2, 8), tmp_path, "epub")


@needs_calibre
def test_calibre_formats(tmp_path, book):
    for fmt in ("azw3", "mobi", "fb2"):
        made = convert(book, tmp_path, fmt)
        assert detect(made).format == fmt and detect(made).kind == EBOOK
        found = facts(made, tmp_path)
        assert found["values"]["title"] == "Ä Story" and found["issues"] is None
        back = convert(made, tmp_path, "txt").read_text("utf-8")
        assert "First text & more." in back


@needs_calibre
def test_kindle_metadata(tmp_path, book):
    Image.new("RGB", (600, 900), "red").save(tmp_path / "red.png")
    made = run("ebook.metadata", convert(book, tmp_path, "azw3"), tmp_path / "m", cover=str(tmp_path / "red.png"),
               values={"title": "Other", "author": "A One; B Two", "tags": "x, y"})
    values = facts(made, tmp_path)["values"]
    assert values["title"] == "Other" and values["author"] == "A One; B Two" and values["tags"] == "x, y"


@needs_calibre
def test_damaged_kindle_book(tmp_path):
    with pytest.raises(ProcessingError, match="Calibre could not read"):
        convert(_mobi(tmp_path / "a.mobi", 0), tmp_path, "epub")
