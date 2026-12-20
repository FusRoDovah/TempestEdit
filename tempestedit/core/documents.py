"""Document formats and the way from one to the other.

Plain formats are converted here, web pages are printed by Edge, and everything else is done by
LibreOffice. `office.Missing` is raised if that is needed, but not there yet.
"""

from __future__ import annotations

import re
import shutil
import zipfile
from pathlib import Path
from typing import Any, Callable

from tempestedit.core import pdf, pdf_flow, web
from tempestedit.core.detect import DOCUMENT, PDF, FileInfo
from tempestedit.core.errors import ProcessingError
from tempestedit.system import browser, office

Step = Callable[[float], None]
WRITER = ("docx", "doc", "odt", "rtf")
PLAIN = ("html", "md", "txt")
SHEETS = ("xlsx", "xls", "ods", "csv")
SLIDES = ("pptx", "ppt", "odp")
PICTURES = ("png", "jpg")

_FILTERS = {
    "writer": {"docx": "MS Word 2007 XML", "doc": "MS Word 97", "odt": "writer8", "rtf": "Rich Text Format",
               "html": "HTML (StarWriter)", "txt": "Text (encoded)", "pdf": "writer_pdf_Export"},
    "calc": {"xlsx": "Calc MS Excel 2007 XML", "xls": "MS Excel 97", "ods": "calc8", "html": "HTML (StarCalc)",
             "pdf": "calc_pdf_Export"},
    "impress": {"pptx": "Impress MS PowerPoint 2007 XML", "ppt": "MS PowerPoint 97", "odp": "impress8",
                "pdf": "impress_pdf_Export"},
}


def family(fmt: str) -> str:
    """Which part of LibreOffice a format belongs to."""
    return "calc" if fmt in SHEETS else "impress" if fmt in SLIDES else "writer"


def targets(fmt: str) -> tuple[str, ...]:
    if fmt == "pdf":
        return ("docx", "odt", "rtf", "html", "md", "txt", "pptx", "odp")
    if fmt in SHEETS:
        found = ("pdf", "xlsx", "ods", "xls", "csv", "html", "md", "txt")
    elif fmt in SLIDES:
        found = ("pdf", "pptx", "odp", "ppt", "txt", *PICTURES)
    elif fmt in WRITER + PLAIN:
        found = ("pdf", "docx", "odt", "doc", "rtf", "html", "md", "txt", *PICTURES)
    else:
        return ()
    return tuple(entry for entry in found if entry != fmt)


def usable(info: FileInfo) -> bool:
    return info.kind in (DOCUMENT, PDF) and bool(targets(info.format))


def filter_of(source: str, target: str) -> str:
    return _FILTERS[family(source)][target]


def _part(step: Step, start: float, end: float) -> Step:
    return lambda value: step(start + (end - start) * value)


def is_locked(file: Path, fmt: str) -> bool:
    """Encrypted new Office files are not ZIP files any more."""
    return fmt in ("docx", "xlsx", "pptx") and not zipfile.is_zipfile(file)


# The single ways --------------------------------------------------------


def _by_office(source: Path, fmt: str, target: Path, options: dict[str, Any], step: Step) -> Path:
    wanted = target.suffix[1:]
    task: dict[str, Any] = {"source": str(source), "target": str(target), "filter": filter_of(fmt, wanted),
                            "password": options["password"]}
    if wanted == "txt":
        task["options"] = "UTF8,CRLF"
    elif wanted == "html":
        task["options"] = "EmbedImages"
    elif wanted == "pdf":
        task["data"] = {"ExportBookmarks": True, "SelectPdfVersion": 2 if options["archive"] else 0,
                        "UseTaggedPDF": True, "Quality": 90, "ReduceImageResolution": options["dpi"] > 0,
                        "MaxImageResolution": options["dpi"] or 300}
    if fmt == "html":
        task["load"] = "HTML (StarWriter)"
    elif fmt == "txt":
        task.update(load="Text (encoded)", load_options="UTF8")
    elif fmt == "csv":
        raise AssertionError("CSV files are converted to XLSX first")
    office.run(step, task="convert", **task)
    if not target.is_file():
        raise ProcessingError("LibreOffice could not save this document")
    return target


def from_web(html: str, title: str, base: Path, target: Path, options: dict[str, Any], folder: Path,
              step: Step) -> Path:
    """Save a web page as something else. `base` is the folder its addresses start from."""
    wanted = target.suffix[1:]
    if wanted == "html":
        target.write_text(web.with_pictures(html, base), encoding="utf-8")
        return target
    if wanted == "txt":
        target.write_text(web.html_to_text(html), encoding="utf-8")
        return target
    if wanted == "md":
        return _markdown(web.with_pictures(html, base), target)
    if wanted == "pdf" and not options["archive"] and browser.find():
        page = folder / "print.html"
        page.write_text(web.for_printing(html, base, options["paper"], options["landscape"], options["margin"]),
                        encoding="utf-8")
        browser.print_pdf(page, target, folder, step, options["online"])
        with pdf.open_pdf(target) as made:
            made.docinfo["/Title"] = re.sub(r"\s+", " ", title)
            finished = target.with_name("titled.pdf")
            pdf.save(made, finished)
        return finished.replace(target)
    page = folder / "page.html"
    page.write_text(web.fitting(web.with_pictures(html, base)), encoding="utf-8")
    return _by_office(page, "html", target, options, step)


def _markdown(html: str, target: Path) -> Path:
    """A Markdown file, or a folder if there are pictures."""
    place = target.parent / "with pictures"
    place.mkdir()
    text = web.html_to_markdown(html, place / "images", "images")
    if (place / "images").is_dir():
        (place / target.name).write_text(text, encoding="utf-8")
        return place
    place.rmdir()
    target.write_text(text, encoding="utf-8")
    return target


def _tables(source: Path, fmt: str, options: dict[str, Any], folder: Path, step: Step) -> dict[str, list[list[str]]]:
    if fmt == "csv":
        return {source.stem: web.read_csv(source)[0]}
    found = web.read_xlsx(source) if fmt == "xlsx" and not is_locked(source, fmt) else None
    if found is None:  # LibreOffice opens other formats, and calculates formulas without results
        found = web.read_xlsx(_by_office(source, fmt, folder / "calculated.xlsx", options, step)) or {}
    return found


def _from_tables(source: Path, fmt: str, target: Path, options: dict[str, Any], folder: Path, step: Step) -> Path:
    wanted = target.suffix[1:]
    sheets = _tables(source, fmt, options, folder, step)
    filled = {name: rows for name, rows in sheets.items() if rows}
    if not filled:
        raise ProcessingError("This spreadsheet is empty")
    if wanted in ("md", "txt"):
        many = len(filled) > 1
        parts = [(f"{'## ' if wanted == 'md' else ''}{name}\n\n" if many else "")
                 + (web.table_markdown(rows) if wanted == "md" else "\n".join("\t".join(row) for row in rows) + "\n")
                 for name, rows in filled.items()]
        target.write_text("\n".join(parts), encoding="utf-8")
        return target
    if len(filled) == 1:
        web.write_csv(next(iter(filled.values())), target, options["delimiter"])
        return target
    place = folder / "sheets"
    place.mkdir()
    for number, (name, rows) in enumerate(filled.items(), 1):
        safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .") or "Sheet"
        web.write_csv(rows, place / f"{number:02} {safe}.csv", options["delimiter"])
    return place


def layout_view(source: Path, target: Path, step: Step) -> Path:
    """What a PDF looks like after it was taken apart into text boxes."""
    with pdf.open_pdf(source) as checked:
        checked.save(target.with_name("open.pdf"))
    office.run(step, task="convert", source=str(target.with_name("open.pdf")), target=str(target),
               filter=_FILTERS["writer"]["pdf"], load="writer_pdf_import")
    return target


def _from_pdf(source: Path, target: Path, options: dict[str, Any], folder: Path, step: Step) -> Path:
    wanted = target.suffix[1:]
    with pdf.open_pdf(source) as checked:  # also checks the restrictions of the author
        if wanted in SLIDES or (options["pdf_mode"] == "layout" and wanted in WRITER):
            plain = folder / "open.pdf"
            checked.save(plain)  # without a password
    if wanted in SLIDES or (options["pdf_mode"] == "layout" and wanted in WRITER):
        part = "impress" if wanted in SLIDES else "writer"
        office.run(step, task="convert", source=str(plain), target=str(target), filter=_FILTERS[part][wanted],
                   load=f"{part}_pdf_import")
        return target
    body = pdf_flow.to_html(source, _part(step, 0, 0.7), images=options["images"] and wanted != "txt")
    if not body:
        raise ProcessingError("There is no text in this PDF. Scans only contain pictures of it. Use Text Recognition in "
                              "PDF Tools first")
    return from_web(web.page(source.stem, body), source.stem, source.parent, target, options, folder,
                     _part(step, 0.7, 1))


# All of them ------------------------------------------------------------


def convert(source: Path, fmt: str, wanted: str, options: dict[str, Any], folder: Path,
            step: Step = lambda _: None) -> Path:
    """Returns a file, or a folder if the result consists of several files. `options` are those of
    DocumentConvert."""
    target = folder / f"{source.stem}.{wanted}"
    if fmt == "pdf":
        return _from_pdf(source, target, options, folder, step)
    if fmt in SHEETS and wanted in ("csv", "md", "txt"):
        return _from_tables(source, fmt, target, options, folder, step)
    if fmt == "csv":
        if wanted in ("html", "pdf") and not options["archive"]:
            return from_web(web.as_web_page(source, fmt), source.stem, source.parent, target, options, folder, step)
        rows, delimiter = web.read_csv(source)
        book = target if wanted == "xlsx" else folder / "table.xlsx"
        web.write_xlsx(rows, delimiter, source.stem, book)
        return book if wanted == "xlsx" else _by_office(book, "xlsx", target, options, step)
    if fmt in PLAIN:
        if fmt == "txt" and wanted in ("md", "txt"):
            target.write_text(web.read_text(source), encoding="utf-8")
            return target
        if fmt == "txt" and wanted in WRITER:
            plain = folder / "plain.txt"
            plain.write_text(web.read_text(source), encoding="utf-8")
            return _by_office(plain, "txt", target, options, step)
        return from_web(web.as_web_page(source, fmt), source.stem, source.parent, target, options, folder, step)
    if wanted == "md":
        page = _by_office(source, fmt, folder / "page.html", options, step)
        return _markdown(page.read_text("utf-8"), target)
    if fmt in SLIDES and wanted == "txt":
        made = _by_office(source, fmt, folder / "slides.pdf", options, step)
        with pdf.Pages(made) as pages:
            texts = [pages.text(index).strip() for index in range(len(pages))]
        if not any(texts):
            raise ProcessingError("There is no text in this presentation")
        target.write_text("\n\n".join(f"[{number}]\n{text}" for number, text in enumerate(texts, 1)) + "\n",
                          encoding="utf-8")
        return target
    made = _by_office(source, fmt, target, options, step)
    if wanted == "txt":
        target.write_text(made.read_text("utf-8-sig"), encoding="utf-8")
    return made


def to_pdf(source: Path, fmt: str, options: dict[str, Any], folder: Path, step: Step = lambda _: None) -> Path:
    if fmt == "pdf":
        return source
    return convert(source, fmt, "pdf", options, folder, step)


def same_kind(source: Path, fmt: str, wanted: str, options: dict[str, Any], folder: Path, step: Step) -> Path:
    """The file in this format, converted only if it has another one or a password."""
    if fmt == wanted and not is_locked(source, fmt):
        return source
    if fmt == wanted:
        return _by_office(source, fmt, folder / f"open.{wanted}", options, step)
    return convert(source, fmt, wanted, options, folder, step)


def copy_as(source: Path, target: Path) -> Path:
    return Path(shutil.copyfile(source, target))
