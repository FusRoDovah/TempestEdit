"""The ways between ebook formats. EPUB is in the middle: Calibre reads and writes the formats of
Kindle and FB2, everything else is made here and by the document tools.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable

from tempestedit.core import documents, epub, pdf, pdf_flow, web
from tempestedit.core.detect import DOCUMENT, EBOOK, PDF, FileInfo
from tempestedit.core.errors import ProcessingError
from tempestedit.system import calibre

Step = Callable[[float], None]
KINDLE = ("azw3", "mobi", "fb2")
BOOKS = ("epub", *KINDLE)
SOURCES = (*BOOKS, "pdf", "docx", "odt", "html", "md", "txt")
TARGETS = (*BOOKS, "pdf", "docx", "odt", "html", "md", "txt")
_BY_CALIBRE = (*KINDLE, "docx", "odt")  # what it has to read


def usable(info: FileInfo) -> bool:
    return info.kind in (EBOOK, PDF, DOCUMENT) and info.format in SOURCES


def targets(fmt: str) -> tuple[str, ...]:
    if fmt in BOOKS:
        return tuple(entry for entry in TARGETS if entry != fmt)
    return BOOKS if fmt in SOURCES else ()


def check_protection(file: Path, fmt: str) -> None:
    """Protected books are left alone."""
    if fmt not in ("mobi", "azw3"):
        return  # EPUB files are checked while they are opened
    with file.open("rb") as opened:
        head = opened.read(82)
        opened.seek(int.from_bytes(head[78:82], "big") + 12)
        if opened.read(2) not in (b"\0\0", b""):
            raise ProcessingError(epub.DRM)


def _calibre(source: Path, target: Path, folder: Path, step: Step, *more: str) -> Path:
    calibre.run("ebook-convert", [str(source), str(target), *more], folder, step)
    if not target.is_file():
        raise ProcessingError("Calibre could not save this book")
    return target


def _part(step: Step, start: float, end: float) -> Step:
    return lambda value: step(start + (end - start) * value)


def _first_page(source: Path, folder: Path) -> Path:
    with pdf.Pages(source) as pages:
        picture = pages.picture(0, side=1600)
    target = folder / "first page.jpg"
    picture.save(target, quality=90)
    return target


def to_epub(source: Path, fmt: str, options: dict[str, Any], folder: Path, step: Step = lambda _: None) -> Path:
    """The book as an EPUB file, whatever it was."""
    if fmt == "epub":
        return source
    check_protection(source, fmt)
    target = folder / "book.epub"
    if fmt in _BY_CALIBRE:
        # A name with the right ending, because that is what Calibre goes by.
        given = source if source.suffix.lower() == f".{fmt}" else documents.copy_as(source, folder / f"source.{fmt}")
        return _calibre(given, target, folder, step)
    values = {"title": options["title"], "author": options["author"], "language": options["language"]}
    cover = None
    if fmt == "pdf":
        with pdf.open_pdf(source) as opened:
            for key, name in (("title", "/Title"), ("author", "/Author")):
                if not values[key] and name in opened.docinfo:
                    values[key] = str(opened.docinfo[name]).strip()
        html = pdf_flow.to_html(source, step, images=options["images"])
        if not html:
            raise ProcessingError("There is no text in this PDF. Scans only contain pictures of it. Use Text Recognition "
                                  "in PDF Tools first")
        cover = _first_page(source, folder) if options["first_page"] else None
    elif fmt == "txt":
        html = epub.text_as_html(web.read_text(source))
    else:
        html = web.with_pictures(web.as_web_page(source, fmt), source.parent)
        if fmt == "html" and not values["title"]:
            found = re.search(r"<title[^>]*>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
            values["title"] = " ".join(web.html_to_text(found[1]).split()) if found else ""
    values["title"] = values["title"] or source.stem
    return epub.build(html, target, values, cover)


def convert(source: Path, fmt: str, wanted: str, options: dict[str, Any], folder: Path,
            step: Step = lambda _: None) -> Path:
    """Returns a file, or a folder if the result consists of several. `options` are those of EbookConvert."""
    if wanted not in targets(fmt):
        raise ProcessingError(f"This is already an {fmt.upper()} file" if fmt == wanted
                              else f"{fmt.upper()} files cannot become {wanted.upper()} here")
    target = folder / f"{source.stem}.{wanted}"
    if wanted == "epub":
        made = to_epub(source, fmt, options, folder, step)
        return made.replace(target) if made != target else made
    if fmt in _BY_CALIBRE and wanted in KINDLE:
        check_protection(source, fmt)
        given = source if source.suffix.lower() == f".{fmt}" else documents.copy_as(source, folder / f"source.{fmt}")
        return _calibre(given, target, folder, step)
    hub = to_epub(source, fmt, options, folder, _part(step, 0, 0.4))
    book = epub.Book.read(hub)  # also refuses protected books
    if wanted in KINDLE:
        return _calibre(hub, target, folder, _part(step, 0.4, 1))
    place = folder / "unpacked"
    place.mkdir()
    book.unpack(place)
    page = book.as_page(_part(step, 0.4, 0.6))
    if wanted == "pdf" and options["page_numbers"]:
        page = page.replace("<style>", "<style>\n@page { @bottom-center { content: counter(page); font-size: 8pt; } }\n", 1)
    return documents.from_web(page, book.values()["title"] or source.stem, place, target, options, folder,
                              _part(step, 0.6, 1))


# Facts and metadata -----------------------------------------------------


def facts(source: Path, fmt: str, options: dict[str, Any], folder: Path, step: Step = lambda _: None) -> dict[str, Any]:
    """Metadata, cover and contents. The cover is an image in `folder`."""
    hub = to_epub(source, fmt, options, folder, step)
    book = epub.Book.read(hub)
    cover = None
    if found := book.cover():
        cover = folder / f"cover{Path(found.path).suffix}"
        cover.write_bytes(book.package.parts[found.path])
    return {"values": book.values(), "cover": cover,
            "toc": [{"title": chapter.title, "depth": chapter.depth} for chapter in book.toc()],
            "issues": book.check(hub) if fmt == "epub" else None,
            "version": str(book.opf.get("version") or "") if fmt == "epub" else "",
            "pictures": sum(item.mime.startswith("image/") for item in book.items.values()),
            "pages": len(book.pages)}


def set_metadata(source: Path, fmt: str, target: Path, values: dict[str, str], cover: str, folder: Path,
                 step: Step) -> Path:
    if fmt == "epub":
        book = epub.Book.read(source)
        book.set_values(values)
        if cover:
            book.set_cover(Path(cover))
        return book.write(target)
    check_protection(source, fmt)
    documents.copy_as(source, target)
    args = [str(target)]
    names = {"title": "--title", "author": "--authors", "series": "--series", "number": "--index", "publisher": "--publisher",
             "date": "--date", "language": "--language", "tags": "--tags", "description": "--comments"}
    for key, value in values.items():
        if key == "author":
            value = " & ".join(filter(None, map(str.strip, value.split(";"))))
        if key == "number":
            value = value.replace(",", ".") if re.fullmatch(r"\d+([.,]\d+)?", value) else "1"
        if value or key not in ("date", "language"):  # Calibre cannot remove these
            args.append(f"{names[key]}={value}")
    if cover:
        picture = folder / "cover.jpg"
        picture.write_bytes(epub.cover_picture(Path(cover), "JPEG"))
        args.append(f"--cover={picture}")
    calibre.run("ebook-meta", args, folder, step)
    return target


def extract(source: Path, fmt: str, what: str, options: dict[str, Any], folder: Path, step: Step) -> Path:
    """Take something out of a book: a file, or a folder with several."""
    book = epub.Book.read(to_epub(source, fmt, options, folder, step))
    output = folder / "result"
    output.mkdir()
    if what == "cover":
        found = book.cover()
        if not found:
            raise ProcessingError("This book has no cover")
        target = folder / f"cover{Path(found.path).suffix.lower()}"
        target.write_bytes(book.package.parts[found.path])
        return target
    if what == "files":
        book.unpack(output)
        return output
    pictures = [item for item in book.items.values() if item.mime.startswith("image/") and item.path in book.package.parts]
    if not pictures:
        raise ProcessingError("There are no pictures in this book")
    taken: set[str] = set()
    for item in pictures:
        name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", Path(item.path).name) or "picture"
        stem, ending, number = Path(name).stem, Path(name).suffix, 1
        while name.lower() in taken:
            number += 1
            name = f"{stem} ({number}){ending}"
        taken.add(name.lower())
        (output / name).write_bytes(book.package.parts[item.path])
    return output
