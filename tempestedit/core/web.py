"""Plain text formats (TXT, Markdown, HTML, CSV) and tables, without any other program."""

from __future__ import annotations

import base64
import csv
import datetime
import io
import mimetypes
import re
from html import escape
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import unquote, urlsplit

from bs4 import BeautifulSoup, Comment, Doctype, NavigableString, Tag
from PIL import Image

from tempestedit.core.errors import ProcessingError

PAPER = {"a4": "A4", "a3": "A3", "a5": "A5", "letter": "letter", "legal": "legal"}
_MAX_ROWS, _MAX_COLUMNS = 1_048_576, 16_384
_STYLE = """body { font-family: Calibri, "Segoe UI", Arial, sans-serif; font-size: 11pt; line-height: 1.45; color: #111; }
h1 { font-size: 20pt; } h2 { font-size: 16pt; } h3 { font-size: 13pt; }
pre, code { font-family: Consolas, "Courier New", monospace; font-size: 9.5pt; }
pre { background: #f4f4f4; padding: 6pt; white-space: pre-wrap; overflow-wrap: anywhere; }
blockquote { margin-left: 0; padding-left: 10pt; border-left: 3pt solid #ccc; color: #444; }
table { border-collapse: collapse; } th, td { border: 1px solid #999; padding: 2pt 5pt; text-align: left; vertical-align: top; }
thead { display: table-header-group; } tr { break-inside: avoid; } img { max-width: 100%; }
"""


def read_text(file: Path) -> str:
    data = file.read_bytes()
    for mark, encoding in ((b"\xef\xbb\xbf", "utf-8-sig"), (b"\xff\xfe", "utf-16"), (b"\xfe\xff", "utf-16")):
        if data.startswith(mark):
            return data.decode(encoding, "replace")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")


def _normal(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def page(title: str, body: str) -> str:
    return (f'<!DOCTYPE html>\n<html>\n<head>\n<meta charset="utf-8">\n<title>{escape(title)}</title>\n'
            f"<style>\n{_STYLE}</style>\n</head>\n<body>\n{body}\n</body>\n</html>\n")


# Tables -----------------------------------------------------------------


def read_csv(file: Path) -> tuple[list[list[str]], str]:
    """The rows and the sign between the cells."""
    text = _normal(read_text(file))
    first, _, rest = text.partition("\n")
    if marked := re.fullmatch(r"sep=(.)", first.strip("\ufeff ")):  # a hint for Excel
        text, delimiter = rest, marked[1]
    else:
        sample = text[:20_000]
        try:
            delimiter = csv.Sniffer().sniff(sample, ";,\t|").delimiter
        except csv.Error:
            delimiter = max(";,\t|", key=first.count)
            delimiter = delimiter if delimiter in first else ","
    limit = csv.field_size_limit(50_000_000)
    try:
        return list(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)), delimiter
    except csv.Error as exc:
        raise ProcessingError(f"This table is damaged: {exc}") from exc
    finally:
        csv.field_size_limit(limit)


def write_csv(rows: Iterable[Iterable[str]], target: Path, delimiter: str) -> None:
    # The mark at the beginning tells Excel that this is UTF-8.
    with target.open("w", encoding="utf-8-sig", newline="") as file:
        csv.writer(file, delimiter=delimiter).writerows(rows)


def table_html(rows: list[list[str]]) -> str:
    def line(row: list[str], tag: str) -> str:
        return "<tr>" + "".join(f"<{tag}>{escape(cell, quote=False)}</{tag}>".replace("\n", "<br>")
                                for cell in row) + "</tr>\n"
    if not rows:
        return ""
    return f"<table>\n<thead>\n{line(rows[0], 'th')}</thead>\n<tbody>\n" \
        + "".join(line(row, "td") for row in rows[1:]) + "</tbody>\n</table>"


def table_markdown(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    width = max(map(len, rows))

    def line(row: list[str]) -> str:
        cells = [cell.replace("\\", "\\\\").replace("|", "\\|").replace("\n", "<br>").strip() for cell in row]
        return "| " + " | ".join(cells + [""] * (width - len(cells))) + " |"
    return "\n".join([line(rows[0]), "|" + " --- |" * width, *map(line, rows[1:])]) + "\n"


def _typed(text: str, comma: bool) -> Any:
    """A number or date if the text surely is one. Codes like 007 stay text."""
    value = text.strip()
    if comma:
        plain = value.replace(".", "").replace(",", ".") if re.fullmatch(r"-?\d{1,3}(\.\d{3})+,\d+", value) \
            else value.replace(",", ".") if re.fullmatch(r"-?\d+,\d+", value) else value
    else:
        plain = value.replace(",", "") if re.fullmatch(r"-?\d{1,3}(,\d{3})+\.\d+", value) else value
    if re.fullmatch(r"-?(0|[1-9]\d*)(\.\d+)?", plain) and sum(map(str.isdigit, plain)) <= 15:
        return float(plain) if "." in plain else int(plain)
    if re.fullmatch(r"\d{4}-\d\d-\d\d", value):
        try:
            day = datetime.date.fromisoformat(value)
            return day if day.year >= 1900 else text
        except ValueError:
            pass
    return text


def write_xlsx(rows: list[list[str]], delimiter: str, title: str, target: Path) -> None:
    from openpyxl import Workbook
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.utils import get_column_letter
    if len(rows) > _MAX_ROWS or max(map(len, rows), default=0) > _MAX_COLUMNS:
        raise ProcessingError("This table is too large for Excel (1,048,576 rows, 16,384 columns)")
    book = Workbook()
    sheet = book.active
    sheet.title = re.sub(r"[\[\]*?:/\\]", " ", title).strip(" '")[:31] or "Sheet1"
    widths: dict[int, int] = {}
    for number, row in enumerate(rows, 1):
        for column, text in enumerate(row, 1):
            if not text:
                continue
            value = _typed(ILLEGAL_CHARACTERS_RE.sub("", text)[:32_767], delimiter == ";")
            cell = sheet.cell(number, column, value)
            if isinstance(value, str):
                cell.data_type = "s"  # never a formula, even if it starts with =
            if number <= 1000:
                widths[column] = max(widths.get(column, 0), max(map(len, text.split("\n"))))
    for column, width in widths.items():
        sheet.column_dimensions[get_column_letter(column)].width = min(60, max(9, width + 2))
    book.save(target)


def _shown(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value).upper()
    if isinstance(value, float):
        return f"{value:.15g}"
    if isinstance(value, datetime.datetime):
        return value.date().isoformat() if value.time() == datetime.time() else value.isoformat(" ", "seconds")
    return str(value)


def read_xlsx(file: Path) -> dict[str, list[list[str]]] | None:
    """All sheets with the results of their formulas. None if the file does not contain the results."""
    from openpyxl import load_workbook
    try:
        formulas = load_workbook(file, read_only=True)
        results = load_workbook(file, read_only=True, data_only=True)
    except Exception as exc:
        raise ProcessingError("This spreadsheet is damaged") from exc
    sheets = {}
    try:
        for sheet in results.worksheets:
            rows: list[list[str]] = []
            for row, originals in zip(sheet.iter_rows(), formulas[sheet.title].iter_rows()):
                cells = []
                for cell, original in zip(row, originals):
                    if cell.value is None and original.data_type == "f":
                        return None
                    cells.append(_shown(cell.value))
                while cells and not cells[-1]:
                    cells.pop()
                rows.append(cells)
            while rows and not rows[-1]:
                rows.pop()
            width = max(map(len, rows), default=0)
            sheets[sheet.title] = [row + [""] * (width - len(row)) for row in rows]
    finally:
        formulas.close()
        results.close()
    return sheets


# Markdown and HTML ------------------------------------------------------


def markdown_to_html(text: str) -> str:
    from markdown_it import MarkdownIt
    text = re.sub(r"\A---\n.*?\n---\n", "", _normal(text), flags=re.DOTALL)  # facts for website programs
    return MarkdownIt("commonmark", {"html": True}).enable(["table", "strikethrough"]).render(text)


def text_to_html(text: str) -> str:
    text = _normal(text).expandtabs(4)
    return f'<div style="white-space: pre-wrap; overflow-wrap: anywhere">{escape(text, quote=False)}</div>'


def as_web_page(file: Path, fmt: str) -> str:
    """Any of the plain formats as a complete web page."""
    if fmt == "csv":
        return page(file.stem, table_html(read_csv(file)[0]))
    text = read_text(file)
    if fmt == "html":
        data = file.read_bytes()
        declared = re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", data[:4096], re.IGNORECASE)
        if declared and not data.startswith((b"\xef\xbb\xbf", b"\xff\xfe", b"\xfe\xff")):
            try:
                text = data.decode(declared[1].decode("ascii"), "replace")
            except LookupError:
                pass
        return text
    return page(file.stem, markdown_to_html(text) if fmt == "md" else text_to_html(text))


def for_printing(html: str, folder: Path, paper: str, landscape: bool, margin: int) -> str:
    """Add the paper size in front of the styles of the page, which may overrule it."""
    sheet = f"{PAPER[paper]}{' landscape' if landscape else ''}"
    head = (f'<meta charset="utf-8"><base href="{escape(folder.as_uri())}/">'
            f"<style>@page {{ size: {sheet}; margin: {margin}mm; }}</style>")
    # A second declaration of another encoding would win over the one here.
    html = re.sub(r"<meta[^>]+charset=[^>]*>", "", html, flags=re.IGNORECASE)
    if found := re.search(r"<head\b[^>]*>", html, re.IGNORECASE):
        return html[:found.end()] + head + html[found.end():]
    if found := re.search(r"<html\b[^>]*>", html, re.IGNORECASE):
        return f"{html[:found.end()]}<head>{head}</head>{html[found.end():]}"
    return f"<!DOCTYPE html><html><head>{head}</head><body>{html}</body></html>"


def with_pictures(html: str, folder: Path) -> str:
    """Put pictures from this computer into the page. Those in the internet are left out."""
    soup = BeautifulSoup(html, "lxml")
    for image in soup.find_all("img"):
        source = str(image.get("src") or "")
        if source.startswith("data:"):
            continue
        data = _picture(source, folder)
        if data:
            image["src"] = data
        elif image.get("alt"):
            image.replace_with(str(image["alt"]))
        else:
            image.decompose()
    for entry in soup.find_all(["script", "noscript", "iframe", "object", "embed"]):
        entry.decompose()
    for entry in soup.find_all("link"):
        target = None if urlsplit(str(entry.get("href") or "")).scheme else _inside(str(entry.get("href") or ""), folder)
        if target and "stylesheet" in (entry.get("rel") or []):
            style = soup.new_tag("style")
            style.string = read_text(target)
            entry.replace_with(style)
        else:
            entry.decompose()
    return str(soup)


def fitting(html: str, width: int = 600, height: int = 860) -> str:
    """Give pictures that are larger than a page a size in pixels: LibreOffice does not know max-width."""
    soup = BeautifulSoup(html, "lxml")
    for image in soup.find_all("img"):
        try:
            data = base64.b64decode(str(image.get("src") or "").partition(";base64,")[2])
            with Image.open(io.BytesIO(data)) as opened:
                wide, high = opened.size
        except (OSError, ValueError, Image.DecompressionBombError):
            continue  # a drawing, or not a picture
        given = str(image.get("width") or "").removesuffix("px")
        if given.endswith("%"):
            continue
        if given.isdecimal() and int(given):
            wide, high = int(given), high * int(given) / wide
        scale = min(width / wide, height / high)
        if scale < 1:
            image["width"], image["height"] = str(max(1, round(wide * scale))), str(max(1, round(high * scale)))
            if image.get("style"):
                image["style"] = re.sub(r"(?<![-\w])(width|height)\s*:[^;]*;?", "", str(image["style"]))
    return str(soup)


def _inside(address: str, folder: Path) -> Path | None:
    place = unquote(urlsplit(address).path if not re.match(r"[a-zA-Z]:", address) else address)
    try:
        target = folder / place.removeprefix("file:///")
        return target if place and target.is_file() else None
    except (OSError, ValueError):
        return None


def _picture(address: str, folder: Path) -> str | None:
    if address.lower().startswith("file:///"):
        address = unquote(address[8:])
    elif urlsplit(address).scheme not in ("", *"abcdefghijklmnopqrstuvwxyz") or address.startswith(("//", "\\\\")):
        return None
    target = _inside(address, folder)
    mime = mimetypes.guess_type(target.name)[0] if target else None
    if not target or not mime or not mime.startswith("image/"):
        return None
    return f"data:{mime};base64,{base64.b64encode(target.read_bytes()).decode('ascii')}"


def html_to_markdown(html: str, pictures: Path | None = None, link: str = "") -> str:
    """Pictures inside the page are saved in the folder `pictures` and linked as `link`/name."""
    from markdownify import ATX, MarkdownConverter
    soup = BeautifulSoup(html, "lxml")
    for entry in soup.find_all(["script", "style", "noscript", "head", "template"]):
        entry.decompose()
    for entry in soup.find_all(string=lambda part: isinstance(part, (Comment, Doctype))):
        entry.extract()
    for number, image in enumerate(soup.find_all("img"), 1):
        source = re.fullmatch(r"data:image/([\w+.-]+);base64,(.*)", str(image.get("src") or ""), re.DOTALL)
        if source and source[2].strip() and pictures:
            pictures.mkdir(exist_ok=True)
            kind = {"jpeg": "jpg", "svg+xml": "svg"}.get(source[1], source[1])
            name = f"image {number:02}.{kind}".replace(" ", "-")
            (pictures / name).write_bytes(base64.b64decode(source[2]))
            image["src"] = f"{link}/{name}"
        elif source or not image.get("src"):
            image.decompose()
    for item in soup.find_all("li"):  # programs put paragraphs into list entries, which spreads the list
        for part in item.find_all("p", recursive=False):
            if len(item.find_all("p", recursive=False)) == 1:
                part.unwrap()
    for entry in soup.find_all(["td", "th"]):
        for text in entry.find_all(string=lambda part: "|" in part):
            text.replace_with(str(text).replace("|", "\\|"))
        for part in entry.find_all("p"):
            part.insert_after(" ")
            part.unwrap()
    for table in soup.find_all("table"):  # Markdown tables always have a header
        first = table.find("tr")
        for cell in first.find_all("td", recursive=False) if first else []:
            cell.name = "th"
    text = MarkdownConverter(heading_style=ATX, bullets="-", escape_misc=False).convert_soup(soup)
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+\n", "\n", text.replace("\xa0", " "))).strip() + "\n"


_BLOCKS = {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "table", "pre", "blockquote", "section", "article",
           "header", "footer", "main", "aside", "figure", "dl", "hr", "form", "nav", "address", "fieldset", "figcaption"}


def html_to_text(html: str) -> str:
    soup = BeautifulSoup(html, "lxml")
    out: list[str] = []

    def walk(node: Tag, kept: bool, depth: int) -> None:
        counter = 0
        for child in node.children:
            if isinstance(child, NavigableString):
                if type(child) is NavigableString:
                    out.append(str(child) if kept else re.sub(r"\s+", " ", str(child)))
                continue
            if not isinstance(child, Tag) or child.name in ("script", "style", "head", "noscript", "template"):
                continue
            if child.name == "br":
                out.append("\n")
                continue
            if child.name == "li":
                counter += 1
                out.append("\n" + "  " * depth + (f"{counter}. " if node.name == "ol" else "- "))
            elif child.name == "tr":
                out.append("\n")
            elif child.name in ("td", "th") and child.find_previous_sibling(["td", "th"]):
                out.append("\t")
            elif child.name in _BLOCKS and node.name not in ("li", "td", "th"):
                out.append("\n\n")
            walk(child, kept or child.name == "pre" or "pre-wrap" in str(child.get("style")),
                 depth + (child.name in ("ul", "ol") and node.name == "li"))
            if child.name in _BLOCKS and node.name not in ("li", "td", "th"):
                out.append("\n\n")

    walk(soup, False, 0)
    text = re.sub(r" *\n", "\n", "".join(out).replace("\xa0", " "))
    text = re.sub(r"\n (?=\S)", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"
