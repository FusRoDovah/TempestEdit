"""EPUB files: reading, checking, changing metadata and covers, and making new ones.

An EPUB is a ZIP file with web pages and a list of them, the OPF file.
"""

from __future__ import annotations

import base64
import datetime
import io
import posixpath
import re
import uuid
import warnings
from dataclasses import dataclass, field
from html import escape
from pathlib import Path
from typing import Any, Callable, Iterator
from urllib.parse import quote, unquote, urlsplit

from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning
from lxml import etree
from PIL import Image

from tempestedit.core.errors import ProcessingError
from tempestedit.core.packages import Package

# Pages of books are XML, but many contain mistakes that only HTML parsers forgive.
warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

FIELDS = ("title", "author", "series", "number", "publisher", "date", "language", "tags", "description")
DRM = "This book is protected against copying (DRM). TempestEdit does not remove such protection"

_OPF = "http://www.idpf.org/2007/opf"
_DC = "http://purl.org/dc/elements/1.1/"
_CONTAINER = "urn:oasis:names:tc:opendocument:xmlns:container"
_NCX = "http://www.daisy.org/z3986/2005/ncx/"
_XHTML = "http://www.w3.org/1999/xhtml"
_EPUB = "http://www.idpf.org/2007/ops"
_PAGES = ("application/xhtml+xml", "text/html")
_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True, recover=False)
_MIME = "application/epub+zip"
# These only hide fonts and can be read by everybody, so they are no copy protection.
_FONT_HIDING = ("http://www.idpf.org/2008/embedding", "http://ns.adobe.com/pdf/enc#RC")


@dataclass
class Item:
    id: str
    path: str  # inside the ZIP file
    mime: str
    properties: str
    entry: Any


@dataclass
class Chapter:
    title: str
    path: str  # may end with #place
    depth: int


@dataclass
class Book:
    package: Package
    opf_path: str
    opf: Any
    items: dict[str, Item] = field(default_factory=dict)
    spine: list[str] = field(default_factory=list)  # ids

    # Reading ------------------------------------------------------------

    @classmethod
    def read(cls, file: Path) -> Book:
        try:
            package = Package.read(file)
        except ProcessingError:
            raise ProcessingError("This book is damaged") from None
        _refuse_protected(package)
        container = _xml(package.parts.get("META-INF/container.xml"))
        root = container.find(f".//{{{_CONTAINER}}}rootfile") if container is not None else None
        path = unquote(str(root.get("full-path"))) if root is not None else \
            next((name for name in package.parts if name.lower().endswith(".opf")), "")
        opf = _xml(package.parts.get(path))
        if opf is None:
            raise ProcessingError("This book is damaged: its list of contents cannot be read")
        book = cls(package, path, opf)
        for entry in opf.iterfind(f"{{{_OPF}}}manifest/{{{_OPF}}}item"):
            place = book.resolve(path, str(entry.get("href") or ""))
            book.items.setdefault(str(entry.get("id")), Item(
                str(entry.get("id")), place, str(entry.get("media-type") or ""), str(entry.get("properties") or ""), entry))
        book.spine = [str(entry.get("idref")) for entry in opf.iterfind(f"{{{_OPF}}}spine/{{{_OPF}}}itemref")]
        return book

    @staticmethod
    def resolve(base: str, address: str) -> str:
        """The name inside the ZIP file that an address in the file `base` means."""
        place = unquote(urlsplit(address).path)
        return posixpath.normpath(posixpath.join(posixpath.dirname(base), place)) if place else base

    @property
    def pages(self) -> list[Item]:
        return [self.items[entry] for entry in self.spine
                if entry in self.items and self.items[entry].path in self.package.parts]

    def _metadata(self) -> Any:
        found = self.opf.find(f"{{{_OPF}}}metadata")
        if found is None:
            found = etree.Element(f"{{{_OPF}}}metadata", nsmap={"dc": _DC})
            self.opf.insert(0, found)
        inner = found.find(f"{{{_OPF}}}dc-metadata")  # very old books
        return inner if inner is not None else found

    def _meta(self, name: str) -> Any:
        return next((entry for entry in self.opf.iter(f"{{{_OPF}}}meta") if entry.get("name") == name), None)

    def values(self) -> dict[str, str]:
        meta = self._metadata()

        def every(tag: str) -> list[str]:
            return [" ".join("".join(entry.itertext()).split()) for entry in meta.iterfind(f"{{{_DC}}}{tag}")]
        description = next((" ".join(entry.split()) for entry in every("description")), "")
        if "<" in description:
            description = BeautifulSoup(description, "lxml").get_text(" ", strip=True)
        series, number = self._meta("calibre:series"), self._meta("calibre:series_index")
        result = {"title": next(iter(every("title")), ""), "author": "; ".join(filter(None, every("creator"))),
                  "series": series.get("content", "") if series is not None else "",
                  "number": number.get("content", "") if number is not None and series is not None else "",
                  "publisher": next(iter(every("publisher")), ""), "date": next(iter(every("date")), "")[:10],
                  "language": next(iter(every("language")), ""), "tags": ", ".join(filter(None, every("subject"))),
                  "description": description}
        if not result["series"]:
            collection = next((entry for entry in meta.iterfind(f"{{{_OPF}}}meta")
                               if entry.get("property") == "belongs-to-collection"), None)
            if collection is not None:
                result["series"] = (collection.text or "").strip()
                result["number"] = next(((entry.text or "").strip() for entry in meta.iterfind(f"{{{_OPF}}}meta")
                                         if entry.get("property") == "group-position"
                                         and entry.get("refines") == f"#{collection.get('id')}"), "")
        return result

    def cover(self) -> Item | None:
        """The picture that programs show for this book."""
        pictures = [item for item in self.items.values() if item.mime.startswith("image/") and item.path in self.package.parts]
        named = self._meta("cover")
        for item in pictures:
            if "cover-image" in item.properties.split() or named is not None and named.get("content") in (item.id, item.entry.get("href")):
                return item
        if self.pages:  # a first page with nothing but a picture
            page = self.pages[0]
            soup = BeautifulSoup(self.package.parts[page.path], "lxml")
            shown = soup.find_all(["img", "image"])
            if len(shown) == 1 and len((soup.body or soup).get_text(strip=True)) < 12:
                address = shown[0].get("src") or shown[0].get("xlink:href") or shown[0].get("href") or ""
                place = self.resolve(page.path, str(address))
                return next((item for item in pictures if item.path == place), None)
        return None

    def toc(self) -> list[Chapter]:
        nav = next((item for item in self.items.values() if "nav" in item.properties.split()), None)
        if nav and nav.path in self.package.parts:
            found = self._nav(nav.path)
            if found:
                return found
        ncx = next((item for item in self.items.values() if item.mime == "application/x-dtbncx+xml"), None)
        root = _xml(self.package.parts.get(ncx.path)) if ncx else None
        result: list[Chapter] = []

        def walk(node: Any, depth: int) -> None:
            for point in node.findall(f"{{{_NCX}}}navPoint"):
                text = point.find(f"{{{_NCX}}}navLabel/{{{_NCX}}}text")
                content = point.find(f"{{{_NCX}}}content")
                address = str(content.get("src")) if content is not None else ""
                result.append(Chapter(" ".join((text.text or "").split()) if text is not None else "",
                                      self._place(ncx.path, address), depth))  # type: ignore[union-attr]
                walk(point, depth + 1)
        navigation = root.find(f"{{{_NCX}}}navMap") if root is not None else None
        if navigation is not None:
            walk(navigation, 0)
        return result

    def _place(self, base: str, address: str) -> str:
        fragment = urlsplit(address).fragment
        return self.resolve(base, address) + (f"#{unquote(fragment)}" if fragment else "")

    def _nav(self, path: str) -> list[Chapter]:
        soup = BeautifulSoup(self.package.parts[path], "lxml")
        nav = next((entry for entry in soup.find_all("nav") if "toc" in str(entry.get("epub:type", "")).split()), None)
        result: list[Chapter] = []

        def walk(node: Any, depth: int) -> None:
            for entry in node.find_all("li", recursive=False):
                label = entry.find(["a", "span"], recursive=False)
                if label:
                    result.append(Chapter(label.get_text(" ", strip=True),
                                          self._place(path, str(label.get("href"))) if label.get("href") else "", depth))
                if below := entry.find("ol", recursive=False):
                    walk(below, depth + 1)
        if nav and (first := nav.find("ol")):
            walk(first, 0)
        return result

    # Changing -----------------------------------------------------------

    @property
    def modern(self) -> bool:
        return str(self.opf.get("version") or "2").startswith("3")

    def set_values(self, values: dict[str, str]) -> None:
        meta = self._metadata()

        def replace(tag: str, texts: list[str]) -> None:
            old = meta.findall(f"{{{_DC}}}{tag}")
            place = list(meta).index(old[0]) if old else 0
            # Facts that belong to the old entries, for example how an author is sorted.
            gone = {f"#{entry.get('id')}" for entry in old if entry.get("id")}
            for entry in [*old, *(note for note in meta.findall(f"{{{_OPF}}}meta") if note.get("refines") in gone)]:
                meta.remove(entry)
            for number, text in enumerate(texts):
                fresh = etree.Element(f"{{{_DC}}}{tag}")
                fresh.text = text
                meta.insert(place + number, fresh)

        for key, tag in (("title", "title"), ("publisher", "publisher"), ("date", "date"), ("language", "language"),
                         ("description", "description")):
            if key in values:
                replace(tag, [values[key]] if values[key] else [])
        if "author" in values:
            replace("creator", _several(values["author"], ";"))
        if "tags" in values:
            replace("subject", _several(values["tags"], ",;"))
        if "series" in values or "number" in values:
            now = {**self.values(), **values}
            for entry in meta.findall(f"{{{_OPF}}}meta"):
                if entry.get("name") in ("calibre:series", "calibre:series_index") \
                        or entry.get("property") in ("belongs-to-collection", "group-position", "collection-type"):
                    meta.remove(entry)
            if now["series"]:
                for name, value in (("calibre:series", now["series"]), ("calibre:series_index", now["number"] or "1")):
                    etree.SubElement(meta, f"{{{_OPF}}}meta", name=name, content=value)
                if self.modern:
                    etree.SubElement(meta, f"{{{_OPF}}}meta", property="belongs-to-collection", id="series").text = now["series"]
                    etree.SubElement(meta, f"{{{_OPF}}}meta", property="group-position", refines="#series").text = now["number"] or "1"
        if self.modern:
            for entry in meta.findall(f"{{{_OPF}}}meta"):
                if entry.get("property") == "dcterms:modified":
                    entry.text = _now()

    def set_cover(self, picture: Path) -> None:
        old = self.cover()
        kind = "PNG" if old and old.mime == "image/png" else "JPEG"
        data = cover_picture(picture, kind)
        if old and old.mime in ("image/png", "image/jpeg"):
            self.package.parts[old.path] = data  # so everything that shows it stays right
            self._mark_cover(old.entry)
            return
        folder = posixpath.dirname(self.opf_path)
        name = next(name for name in ("cover.jpg", *(f"cover-{n}.jpg" for n in range(1, 999)))
                    if posixpath.join(folder, name) not in self.package.parts)
        page_name = name.replace(".jpg", ".xhtml")
        manifest = self.opf.find(f"{{{_OPF}}}manifest")
        free = uuid.uuid4().hex[:8]
        entry = etree.SubElement(manifest, f"{{{_OPF}}}item", {"id": f"cover-{free}", "href": name, "media-type": "image/jpeg"})
        etree.SubElement(manifest, f"{{{_OPF}}}item", {"id": f"cover-page-{free}", "href": page_name, "media-type": _PAGES[0]})
        self.package.parts[posixpath.join(folder, name)] = data
        self.package.parts[posixpath.join(folder, page_name)] = _cover_page(name).encode()
        spine = self.opf.find(f"{{{_OPF}}}spine")
        if spine is not None:
            spine.insert(0, etree.Element(f"{{{_OPF}}}itemref", idref=f"cover-page-{free}"))
        self._mark_cover(entry)

    def _mark_cover(self, entry: Any) -> None:
        named = self._meta("cover")
        if named is None:
            named = etree.SubElement(self._metadata(), f"{{{_OPF}}}meta", name="cover")
        named.set("content", str(entry.get("id")))
        if self.modern:
            for other in self.opf.iterfind(f"{{{_OPF}}}manifest/{{{_OPF}}}item"):
                words = [word for word in str(other.get("properties") or "").split() if word != "cover-image"]
                if other is entry:
                    words.append("cover-image")
                if words:
                    other.set("properties", " ".join(words))
                elif "properties" in other.attrib:
                    del other.attrib["properties"]

    def write(self, target: Path) -> Path:
        self.package.set_xml(self.opf_path, self.opf)
        return _write(self.package, target)

    # One page -----------------------------------------------------------

    def unpack(self, folder: Path) -> None:
        for name, data in self.package.parts.items():
            if target := _safe(folder, name):
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)

    def as_page(self, step: Callable[[float], None] = lambda _: None, cover: bool = True) -> str:
        """The whole book as one web page. Its addresses start at the top folder of the book."""
        pages = self.pages
        if not pages:
            raise ProcessingError("This book contains no text")
        numbers = {page.path: number for number, page in enumerate(pages)}
        hidden = self._hidden_fonts()
        styles: dict[str, str] = {}
        body: list[str] = []

        def styled(text: str, base: str) -> str:
            def address(found: re.Match[str]) -> str:
                given = found[2].strip()
                if urlsplit(given).scheme or given.startswith("#"):
                    return found[0]
                place = self.resolve(base, given)
                return "none" if place in hidden else f'url("{quote(place)}")'
            text = re.sub(r"@import[^;]+;|@namespace[^;]+;|@charset[^;]+;", "", text)
            return re.sub(r"url\(\s*([\"']?)(.*?)\1\s*\)", address, text)

        for number, page in enumerate(pages):
            step(number / len(pages))
            soup = BeautifulSoup(self.package.parts[page.path], "lxml")
            for link in soup.find_all("link"):
                place = self.resolve(page.path, str(link.get("href") or ""))
                if "stylesheet" in " ".join(link.get("rel") or []) and place in self.package.parts:
                    styles.setdefault(place, styled(self.package.parts[place].decode("utf-8", "replace"), place))
            for style in soup.find_all("style"):
                text = styled(style.get_text(), page.path)
                styles.setdefault(text, text)
                style.decompose()
            content = soup.body
            if content is None:
                continue
            for entry in content.find_all(["script", "iframe", "object", "embed", "form"]):
                entry.decompose()
            for svg in content.find_all("svg"):  # the usual way to show a cover
                inner = svg.find_all("image")
                if len(inner) == 1 and not svg.find(["path", "text", "g"]):
                    image = soup.new_tag("img", src=str(inner[0].get("xlink:href") or inner[0].get("href") or ""))
                    svg.replace_with(image)
            for entry in content.find_all(True):
                if entry.get("id"):
                    entry["id"] = f"c{number}-{entry['id']}"
                if entry.name == "img" and entry.get("src") and not urlsplit(str(entry["src"])).scheme:
                    entry["src"] = quote(self.resolve(page.path, str(entry["src"])))
                if entry.name == "a" and entry.get("href"):
                    href = str(entry["href"])
                    place = self.resolve(page.path, href)
                    if not urlsplit(href).scheme and place in numbers:
                        part = unquote(urlsplit(href).fragment)
                        entry["href"] = f"#c{numbers[place]}" + (f"-{part}" if part else "")
                if entry.get("style"):
                    entry["style"] = styled(str(entry["style"]), page.path)
            content.name = "section"
            content["id"] = f"c{number}"
            content.attrs.pop("xmlns", None)
            if not cover and number == 0 and (shown := self.cover()) and len(content.get_text(strip=True)) < 12 \
                    and quote(shown.path) in str(content):
                continue
            body.append(str(content))
        title = self.values()["title"]
        rules = "\n".join(styles.values())
        language = escape(self.values()["language"] or "en", quote=True)
        return (f'<!DOCTYPE html>\n<html lang="{language}">\n<head>\n<meta charset="utf-8">\n<title>{escape(title)}</title>\n'
                f"<style>\n{rules}\nsection[id^=c] {{ break-before: page; }} section:first-of-type {{ break-before: auto; }}\n"
                "img { max-width: 100%; max-height: 95vh; }\n</style>\n</head>\n<body>\n" + "\n".join(body) + "\n</body>\n</html>\n")

    def _hidden_fonts(self) -> set[str]:
        root = _xml(self.package.parts.get("META-INF/encryption.xml"))
        if root is None:
            return set()
        return {unquote(str(entry.get("URI"))) for entry in root.iter() if isinstance(entry.tag, str)
                and entry.tag.endswith("}CipherReference")}

    # Checking -----------------------------------------------------------

    def check(self, file: Path) -> list[dict[str, str]]:
        """What does not fit the rules for EPUB files: errors can stop readers, warnings rarely do."""
        found: list[dict[str, str]] = []
        parts = self.package.parts

        def add(level: str, text: str, place: str = "") -> None:
            found.append({"level": level, "text": text, "place": place})

        import zipfile
        with zipfile.ZipFile(file) as archive:
            first = archive.infolist()[0]
            names = [entry.filename for entry in archive.infolist()]
        if "mimetype" not in parts:
            add("error", "The file “mimetype” is missing")
        else:
            if parts["mimetype"].strip() != _MIME.encode():
                add("error", "“mimetype” has the wrong content")
            if first.filename != "mimetype" or first.compress_type != zipfile.ZIP_STORED:
                add("error", "“mimetype” has to be the first file and must not be compressed")
        for name in sorted({name for name in names if names.count(name) > 1}):
            add("error", "This file is in the book twice", name)
        if "META-INF/container.xml" not in parts:
            add("error", "META-INF/container.xml is missing")
        values = self.values()
        for key in ("title", "language"):
            if not values[key]:
                add("error", f"The metadata contain no {key}")
        if not values["author"]:
            add("warning", "The metadata contain no author")
        if self._metadata().find(f"{{{_DC}}}identifier") is None:
            add("error", "The metadata contain no identifier")
        version = str(self.opf.get("version") or "")
        if version not in ("2.0", "3.0"):
            add("error", f"Unknown EPUB version “{version}”", self.opf_path)

        ids = [str(entry.get("id")) for entry in self.opf.iterfind(f"{{{_OPF}}}manifest/{{{_OPF}}}item")]
        for name in sorted({name for name in ids if ids.count(name) > 1}):
            add("error", f"The id “{name}” is used twice in the list of files", self.opf_path)
        listed = {item.path for item in self.items.values()}
        for item in self.items.values():
            if item.path not in parts and not urlsplit(str(item.entry.get("href"))).scheme:
                add("error", "The file is listed but missing", item.path)
        for name in parts:
            if name not in listed and name not in ("mimetype", self.opf_path) and not name.startswith("META-INF/"):
                add("warning", "The file is in the book but not listed", name)
        if not self.spine:
            add("error", "The reading order is empty", self.opf_path)
        for entry in self.spine:
            if entry not in self.items:
                add("error", f"The reading order contains the unknown id “{entry}”", self.opf_path)

        targets: dict[str, set[str]] = {}
        trees: dict[str, Any] = {}
        for item in self.items.values():
            if item.mime in _PAGES and item.path in parts:
                try:
                    trees[item.path] = etree.fromstring(_without_entities(parts[item.path]), _PARSER)
                    targets[item.path] = {str(entry.get("id")) for entry in trees[item.path].iter() if entry.get("id")}
                except etree.XMLSyntaxError as exc:
                    add("error", f"The page is not well-formed: {exc.msg}", item.path)
        seen: set[tuple[str, str]] = set()
        for path, root in trees.items():
            for entry in root.iter():
                if not isinstance(entry.tag, str):
                    continue
                for name in ("src", "href", "{http://www.w3.org/1999/xlink}href"):
                    address = entry.get(name)
                    if not address or urlsplit(address).scheme or address.startswith("//") or (path, address) in seen:
                        continue
                    seen.add((path, address))
                    place = self.resolve(path, address)
                    fragment = unquote(urlsplit(address).fragment)
                    if place not in parts:
                        add("error", f"Link to the missing file “{place}”", path)
                    elif fragment and place in targets and fragment not in targets[place]:
                        add("warning", f"Link to the missing place “#{fragment}” in {posixpath.basename(place)}", path)
        if not self.toc():
            add("error" if self.modern else "warning", "There is no table of contents")
        for chapter in self.toc():
            if chapter.path and chapter.path.split("#")[0] not in parts:
                add("error", f"The table of contents leads to the missing file “{chapter.path}”")
        if not self.cover():
            add("warning", "There is no cover")
        found.sort(key=lambda entry: entry["level"])
        return found


# Helpers ----------------------------------------------------------------


def _xml(data: bytes | None) -> Any:
    if not data:
        return None
    try:
        return etree.fromstring(data, _PARSER)
    except etree.XMLSyntaxError:
        return etree.fromstring(data, etree.XMLParser(resolve_entities=False, no_network=True, recover=True))


def _without_entities(data: bytes) -> bytes:
    """Names like &nbsp; are allowed in older books, but unknown to the parser."""
    return re.sub(rb"&(?!amp;|lt;|gt;|quot;|apos;|#)[A-Za-z][A-Za-z0-9]*;", b" ", data)


def _refuse_protected(package: Package) -> None:
    if "META-INF/rights.xml" in package.parts or any(name.endswith("sinf.xml") for name in package.parts):
        raise ProcessingError(DRM)
    root = _xml(package.parts.get("META-INF/encryption.xml"))
    for entry in root.iter() if root is not None else ():
        if isinstance(entry.tag, str) and entry.tag.endswith("}EncryptionMethod"):
            parent = entry.getparent()
            if parent is not None and parent.tag.endswith("}EncryptedData") \
                    and entry.get("Algorithm") not in _FONT_HIDING:
                raise ProcessingError(DRM)


def _several(text: str, signs: str) -> list[str]:
    return [part.strip() for part in re.split(f"[{signs}]", text) if part.strip()]


def _now() -> str:
    return datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _safe(folder: Path, name: str) -> Path | None:
    """Where a file of the book goes. Names that lead out of the folder are ignored."""
    parts = [re.sub(r'[<>:"|?*\x00-\x1f]', "_", part) for part in re.split(r"[/\\]", name) if part not in ("", ".")]
    if not parts or ".." in parts:
        return None
    return folder.joinpath(*parts)


def _write(package: Package, target: Path) -> Path:
    package.parts["mimetype"] = _MIME.encode()
    package.order = ["mimetype", *(name for name in package.order if name != "mimetype")]
    return package.write(target)


def cover_picture(picture: Path, kind: str) -> bytes:
    from PIL import ImageOps
    try:
        with Image.open(picture) as opened:
            image = ImageOps.exif_transpose(opened)
            image.thumbnail((2000, 2560), Image.Resampling.LANCZOS)
            buffer = io.BytesIO()
            if kind == "JPEG" and image.mode in ("RGBA", "LA", "P", "PA"):
                image = image.convert("RGBA")
                image = Image.alpha_composite(Image.new("RGBA", image.size, "white"), image)
            image.convert("RGB").save(buffer, kind, **({"quality": 90} if kind == "JPEG" else {}), optimize=True)
            return buffer.getvalue()
    except (OSError, ValueError, SyntaxError) as exc:
        raise ProcessingError("The picture for the cover cannot be read") from exc


def _cover_page(name: str) -> str:
    return _page("Cover", f'<div style="text-align: center; margin: 0"><img src="{quote(name)}" alt="Cover" '
                 'style="max-width: 100%; max-height: 100%"/></div>')


def _page(title: str, body: str, style: str = "", language: str = "") -> str:
    given = f' lang="{language}" xml:lang="{language}"' if language else ""
    return (f'<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n<html xmlns="{_XHTML}" xmlns:epub="{_EPUB}"{given}>\n'
            f"<head><title>{escape(title)}</title>{style}</head>\n<body>\n{body}\n</body>\n</html>\n")


# New books --------------------------------------------------------------

_STYLE = """body { line-height: 1.45; margin: 0 5%; }
h1, h2, h3 { line-height: 1.2; page-break-after: avoid; } h1 { margin: 2em 0 1em; }
p { margin: 0 0 0.7em; } img { max-width: 100%; }
table { border-collapse: collapse; } td, th { border: 1px solid #999; padding: 0.2em 0.5em; }
pre { white-space: pre-wrap; } blockquote { margin: 1em 2em; }
"""
# XHTML only allows known names; everything else is replaced by its content.
_KNOWN = set("""a abbr address article aside b bdi bdo blockquote br caption cite code col colgroup dd del dfn div dl dt em
    figcaption figure footer h1 h2 h3 h4 h5 h6 header hr i img ins kbd li main mark nav ol p pre q rp rt ruby s samp section
    small span strong sub sup table tbody td tfoot th thead time tr u ul var wbr""".split())


def build(html: str, target: Path, values: dict[str, str], cover: Path | None = None) -> Path:
    """Make an EPUB 3 out of a web page whose pictures are inside of it. Chapters start at the headings."""
    soup = BeautifulSoup(html, "lxml")
    body = soup.body
    if body is None or not (body.get_text(strip=True) or body.find("img")):
        raise ProcessingError("There is nothing to make a book of")
    package = Package({"mimetype": _MIME.encode()}, ["mimetype"])
    pictures = _take_pictures(body, package)
    _tidy(body)
    level = _chapter_level(body)
    chapters = list(_chapters(body, level))
    title = values.get("title") or "Untitled"
    language = values.get("language") or "und"
    contents: list[tuple[int, str, str]] = []
    files = []
    for number, (heading, parts) in enumerate(chapters, 1):
        name = f"chapter-{number:03}.xhtml"
        files.append(name)
        for place, entry in enumerate(entry for part in parts if hasattr(part, "find_all")
                                      for entry in ([part] if part.name in ("h1", "h2", "h3") else part.find_all(["h1", "h2", "h3"]))):
            text = entry.get_text(" ", strip=True)
            if text and int(entry.name[1]) <= max(level, 1) + 1:
                entry["id"] = entry.get("id") or f"h{place + 1}"
                contents.append((int(entry.name[1]), text, f"{name}#{entry['id']}"))
        if not contents:  # text before the first heading
            contents.insert(0, (max(level, 1), title, name))
        inner = "".join(_xhtml(part) for part in parts)
        package.parts[f"EPUB/{name}"] = _page(heading or title, inner, '<link rel="stylesheet" type="text/css" href="style.css"/>',
                                              language).encode()
    _relink(package, files)
    package.parts["EPUB/style.css"] = _STYLE.encode()
    tree = _nested(contents)
    package.parts["EPUB/nav.xhtml"] = _page("Contents", f'<nav epub:type="toc" id="toc"><h1>Contents</h1>{_nav_list(tree)}</nav>',
                                            language=language).encode()
    identifier = f"urn:uuid:{uuid.uuid4()}"
    package.parts["EPUB/toc.ncx"] = _ncx(tree, title, identifier).encode()
    items = [("nav", "nav.xhtml", _PAGES[0], ' properties="nav"'), ("ncx", "toc.ncx", "application/x-dtbncx+xml", ""),
             ("style", "style.css", "text/css", "")]
    items += [(f"c{number}", name, _PAGES[0], "") for number, name in enumerate(files, 1)]
    items += [(f"p{number}", name, mime, "") for number, (name, mime) in enumerate(pictures, 1)]
    manifest = "\n".join(f'    <item id="{key}" href="{name}" media-type="{mime}"{more}/>' for key, name, mime, more in items)
    spine = "\n".join(f'    <itemref idref="c{number}"/>' for number in range(1, len(files) + 1))
    package.parts["META-INF/container.xml"] = (
        f'<?xml version="1.0"?>\n<container version="1.0" xmlns="{_CONTAINER}"><rootfiles><rootfile full-path="EPUB/package.opf" '
        'media-type="application/oebps-package+xml"/></rootfiles></container>').encode()
    opf = (f'<package xmlns="{_OPF}" version="3.0" unique-identifier="id"><metadata xmlns:dc="{_DC}">'
           f'<dc:identifier id="id">{identifier}</dc:identifier><dc:title>{escape(title)}</dc:title>'
           f"<dc:language>{escape(language)}</dc:language><meta property=\"dcterms:modified\">{_now()}</meta></metadata>"
           f'<manifest>\n{manifest}\n</manifest><spine toc="ncx">\n{spine}\n</spine></package>')
    book = Book(package, "EPUB/package.opf", etree.fromstring(opf))
    book.set_values({key: value for key, value in values.items() if key in FIELDS and value and key != "language"})
    if cover:
        book.set_cover(cover)
    return book.write(target)


def _take_pictures(body: Any, package: Package) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    known: dict[str, str] = {}
    for image in body.find_all("img"):
        source = re.fullmatch(r"data:(image/(?:jpeg|png|gif|svg\+xml|webp));base64,(.+)", str(image.get("src") or ""), re.DOTALL)
        if not source:
            other = re.fullmatch(r"data:image/[\w+.-]+;base64,(.+)", str(image.get("src") or ""), re.DOTALL)
            try:  # formats that readers do not know
                with Image.open(io.BytesIO(base64.b64decode(other[1] if other else ""))) as opened:
                    buffer = io.BytesIO()
                    opened.convert("RGBA").save(buffer, "PNG")
                data, mime = buffer.getvalue(), "image/png"
            except (OSError, ValueError):
                image.decompose()
                continue
        else:
            data, mime = base64.b64decode(source[2]), source[1]
        address = str(image["src"])
        if address not in known:
            ending = {"image/jpeg": "jpg", "image/svg+xml": "svg"}.get(mime, mime.split("/")[1])
            known[address] = f"picture-{len(found) + 1:03}.{ending}"
            package.parts[f"EPUB/{known[address]}"] = data
            found.append((known[address], mime))
        image["src"] = known[address]
        image["alt"] = image.get("alt") or ""
    return found


def _tidy(body: Any) -> None:
    for entry in body.find_all(["script", "style", "head", "link", "meta", "title", "svg", "math", "input", "button", "select"]):
        entry.decompose()
    for entry in body.find_all(True):
        if entry.name not in _KNOWN:
            entry.unwrap()
            continue
        kept = {key: value for key, value in entry.attrs.items()
                if key in ("href", "src", "alt", "title", "colspan", "rowspan", "start", "value", "lang", "id")
                or key == "width" and entry.name == "img" and str(value).isdigit()}
        if "id" in kept and not re.fullmatch(r"[A-Za-z_][\w.-]*", str(kept["id"])):
            kept["id"] = "id-" + re.sub(r"[^\w.-]", "-", str(kept["id"]))
        if "href" in kept and str(kept["href"]).startswith("#"):
            name = unquote(str(kept["href"])[1:])
            kept["href"] = "#" + (name if re.fullmatch(r"[A-Za-z_][\w.-]*", name) else "id-" + re.sub(r"[^\w.-]", "-", name))
        entry.attrs = kept
    # Wrappers around everything would hide the headings.
    while len(children := [child for child in body.children if getattr(child, "name", None) or str(child).strip()]) == 1 \
            and getattr(children[0], "name", "") in ("div", "main", "article", "section"):
        children[0].unwrap()


def _chapter_level(body: Any) -> int:
    """The most important kind of heading that is there more than once. 0: no chapters."""
    counts = {level: len(body.find_all(f"h{level}", recursive=True)) for level in (1, 2, 3)}
    return next((level for level in (1, 2, 3) if counts[level] > 1), next((level for level in (1, 2, 3) if counts[level]), 0))


def _chapters(body: Any, level: int) -> Iterator[tuple[str, list[Any]]]:
    title, parts = "", []
    for child in list(body.children):
        if not getattr(child, "name", None) and not str(child).strip():
            continue
        starts = getattr(child, "name", "") in [f"h{number}" for number in range(1, level + 1)]
        if not starts and getattr(child, "name", "") in ("section", "article", "div"):
            first = next((entry for entry in child.children if getattr(entry, "name", None)), None)
            starts = first is not None and first.name in [f"h{number}" for number in range(1, level + 1)]
        if starts and any(getattr(part, "name", None) not in ("h1", "h2") for part in parts):
            yield title, parts
            title, parts = "", []
        if starts and not title:
            heading = child if child.name.startswith("h") else child.find(re.compile(r"^h[1-3]$"))
            title = heading.get_text(" ", strip=True)
        parts.append(child)
    if parts:
        yield title, parts


def _xhtml(part: Any) -> str:
    if getattr(part, "name", None) is None:
        return f"<p>{escape(str(part), quote=False)}</p>" if str(part).strip() else ""
    text = part.decode(formatter="minimal")
    inline = part.name in ("a", "b", "i", "em", "strong", "span", "img", "br", "u", "s", "small", "code", "sub", "sup", "q")
    return f"<p>{text}</p>\n" if inline else text + "\n"


def _relink(package: Package, files: list[str]) -> None:
    """Links inside the page now lead to other files."""
    places: dict[str, str] = {}
    for name in files:
        for found in re.findall(rb'\sid="([^"]+)"', package.parts[f"EPUB/{name}"]):
            places.setdefault(found.decode(), name)
    for name in files:
        package.parts[f"EPUB/{name}"] = re.sub(
            rb'href="#([^"]+)"', lambda found: f'href="{places.get(found[1].decode(), name)}#{found[1].decode()}"'.encode()
            if found[1].decode() in places else b"", package.parts[f"EPUB/{name}"])


def _nested(contents: list[tuple[int, str, str]]) -> list[tuple[str, str, list[Any]]]:
    top: list[tuple[str, str, list[Any]]] = []
    stack: list[tuple[int, list[Any]]] = [(0, top)]
    for level, title, place in contents:
        while stack[-1][0] >= level:
            stack.pop()
        entry: tuple[str, str, list[Any]] = (title, place, [])
        stack[-1][1].append(entry)
        stack.append((level, entry[2]))
    return top


def _nav_list(tree: list[tuple[str, str, list[Any]]]) -> str:
    return "<ol>" + "".join(f'<li><a href="{place}">{escape(title)}</a>{_nav_list(below) if below else ""}</li>\n'
                            for title, place, below in tree) + "</ol>"


def _ncx(tree: list[tuple[str, str, list[Any]]], title: str, identifier: str) -> str:
    count = 0

    def points(entries: list[tuple[str, str, list[Any]]]) -> str:
        nonlocal count
        result = ""
        for name, place, below in entries:
            count += 1
            result += (f'<navPoint id="n{count}" playOrder="{count}"><navLabel><text>{escape(name)}</text></navLabel>'
                       f'<content src="{place}"/>{points(below)}</navPoint>\n')
        return result
    inner = points(tree)
    return (f'<?xml version="1.0" encoding="utf-8"?>\n<ncx xmlns="{_NCX}" version="2005-1"><head><meta name="dtb:uid" content="{identifier}"/>'
            f"</head><docTitle><text>{escape(title)}</text></docTitle><navMap>{inner}</navMap></ncx>")


def text_as_html(text: str) -> str:
    """A book as plain text: paragraphs between empty lines, and chapters by their usual names."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\ufeff", "")
    blocks = re.split(r"\n[ \t]*\n+", text)
    if len(blocks) < text.count("\n") / 40:  # every line is a paragraph
        blocks = text.split("\n")
    named = re.compile(r"(chapter|kapitel|part|teil|book|buch|chapitre|capítulo|capitolo)\s+(\d+|[ivxlc]+|[a-zäöü]+)\b.{0,80}"
                       r"|prologue|prolog|epilogue|epilog|foreword|vorwort|preface|introduction|einleitung|nachwort", re.IGNORECASE)
    result = []
    for block in blocks:
        lines = [line.strip() for line in block.split("\n") if line.strip()]
        if not lines:
            continue
        joined = " ".join(lines)
        if len(joined) < 120 and named.fullmatch(joined.rstrip(".: ")):
            result.append(f"<h1>{escape(joined, quote=False)}</h1>")
        elif block.startswith(("    ", "\t")) and len(lines) > 1 or len(lines) > 1 and max(map(len, lines)) < 45:
            result.append("<p>" + "<br>".join(escape(line, quote=False) for line in lines) + "</p>")  # poems, addresses
        else:
            result.append(f"<p>{escape(joined, quote=False)}</p>")
    return "\n".join(result)
