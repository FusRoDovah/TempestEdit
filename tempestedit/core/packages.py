"""Changes inside Office files (OOXML and OpenDocument), which are ZIP files full of XML.

Only the parts that have to change are written again, so nothing else in a document can get lost.
"""

from __future__ import annotations

import datetime
import io
import posixpath
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from lxml import etree
from PIL import Image

from tempestedit.core import pdf
from tempestedit.core.errors import ProcessingError

OOXML = ("docx", "xlsx", "pptx")
ODF = ("odt", "ods", "odp")
FIELDS = ("title", "author", "subject", "keywords", "description", "company")

_CP = "http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
_DC = "http://purl.org/dc/elements/1.1/"
_TERMS = "http://purl.org/dc/terms/"
_XSI = "http://www.w3.org/2001/XMLSchema-instance"
_APP = "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"
_RELATIONS = "http://schemas.openxmlformats.org/package/2006/relationships"
_TYPES = "http://schemas.openxmlformats.org/package/2006/content-types"
_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_OFFICE = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"
_META = "urn:oasis:names:tc:opendocument:xmlns:meta:1.0"
_TEXT = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
_MANIFEST = "urn:oasis:names:tc:opendocument:xmlns:manifest:1.0"
_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)

# Where each field is kept: name in the file
_CORE = {"title": f"{{{_DC}}}title", "author": f"{{{_DC}}}creator", "subject": f"{{{_DC}}}subject",
         "keywords": f"{{{_CP}}}keywords", "description": f"{{{_DC}}}description"}
_ODF_META = {"title": f"{{{_DC}}}title", "author": f"{{{_META}}}initial-creator", "subject": f"{{{_DC}}}subject",
             "description": f"{{{_DC}}}description"}
_PDF = {"title": "/Title", "author": "/Author", "subject": "/Subject", "keywords": "/Keywords"}


def fields_of(fmt: str) -> tuple[str, ...]:
    return FIELDS if fmt in OOXML else FIELDS[:5] if fmt in ODF else FIELDS[:4]


@dataclass
class Package:
    """The content of an Office file in memory."""
    parts: dict[str, bytes]
    order: list[str] = field(default_factory=list)

    @classmethod
    def read(cls, file: Path) -> Package:
        if not zipfile.is_zipfile(file):
            raise ProcessingError("This document is damaged or protected with a password. Save it without "
                                  "a password first")
        try:
            with zipfile.ZipFile(file) as archive:
                names = [entry.filename for entry in archive.infolist() if not entry.is_dir()]
                return cls({name: archive.read(name) for name in names}, names)
        except (zipfile.BadZipFile, RuntimeError, OSError) as exc:
            raise ProcessingError("This document is damaged") from exc

    def write(self, file: Path) -> Path:
        names = [name for name in dict.fromkeys([*self.order, *self.parts]) if name in self.parts]
        with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
            for name in names:
                # OpenDocument wants its type first and readable from outside.
                archive.writestr(name, self.parts[name],
                                 zipfile.ZIP_STORED if name == "mimetype" else zipfile.ZIP_DEFLATED)
        return file

    def xml(self, name: str) -> Any:
        try:
            return etree.fromstring(self.parts[name], _PARSER)
        except KeyError:
            return None
        except etree.XMLSyntaxError as exc:
            raise ProcessingError("This document is damaged") from exc

    def set_xml(self, name: str, root: Any) -> None:
        self.parts[name] = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)

    @property
    def encrypted(self) -> bool:
        return b"encryption-data" in self.parts.get("META-INF/manifest.xml", b"")


def open_package(file: Path) -> Package:
    package = Package.read(file)
    if package.encrypted:
        raise ProcessingError("This document is protected with a password. Save it without a password first")
    return package


# Metadata ---------------------------------------------------------------


def _part_of_type(package: Package, ending: str, usual: str) -> str:
    root = package.xml("_rels/.rels")
    for entry in root if root is not None else ():
        if str(entry.get("Type")).endswith(ending):
            return str(entry.get("Target")).lstrip("/")
    return usual


def _text(root: Any, tag: str) -> str:
    found = root.find(f".//{tag}") if root is not None else None
    return (found.text or "").strip() if found is not None else ""


def _set(root: Any, tag: str, value: str) -> None:
    for entry in root.findall(tag):
        root.remove(entry)
    if value:
        etree.SubElement(root, tag).text = value


def facts(file: Path, fmt: str) -> dict[str, Any]:
    """Metadata and numbers about a document, as far as it tells them."""
    if fmt == "pdf":
        with pdf.open_pdf(file) as opened:
            info = opened.docinfo
            return {"values": {name: str(info.get(key, "")) for name, key in _PDF.items()},
                    "numbers": {"pages": len(opened.pages)}, "program": str(info.get("/Creator", "")),
                    "created": "", "changed": "", "macros": False, "protected": False}
    package = Package.read(file)
    if package.encrypted:
        raise ProcessingError("This document is protected with a password")
    if fmt in OOXML:
        core = package.xml(_part_of_type(package, "/core-properties", "docProps/core.xml"))
        app = package.xml(_part_of_type(package, "/extended-properties", "docProps/app.xml"))
        values = {name: _text(core, tag) for name, tag in _CORE.items()}
        values["company"] = _text(app, f"{{{_APP}}}Company")
        numbers = {key: _text(app, f"{{{_APP}}}{name}") for key, name in
                   (("pages", "Pages"), ("words", "Words"), ("slides", "Slides"))}
        created, changed = (_text(core, f"{{{_TERMS}}}{name}") for name in ("created", "modified"))
        program = _text(app, f"{{{_APP}}}Application")
        if fmt == "xlsx":
            numbers["sheets"] = str(len(re.findall(rb"<(?:\w+:)?sheet\s", package.parts.get("xl/workbook.xml", b""))))
    else:
        meta = package.xml("meta.xml")
        values = {name: _text(meta, tag) for name, tag in _ODF_META.items()}
        values["author"] = values["author"] or _text(meta, f"{{{_DC}}}creator")
        values["keywords"] = ", ".join(entry.text or "" for entry in meta.iter(f"{{{_META}}}keyword")) \
            if meta is not None else ""
        statistic = meta.find(f".//{{{_META}}}document-statistic") if meta is not None else None
        numbers = {key: statistic.get(f"{{{_META}}}{name}", "") if statistic is not None else "" for key, name in
                   (("pages", "page-count"), ("words", "word-count"), ("sheets", "table-count"))}
        if fmt == "odt":
            numbers.pop("sheets")  # tables in the text
        created = _text(meta, f"{{{_META}}}creation-date")
        changed = _text(meta, f"{{{_DC}}}date")
        program = _text(meta, f"{{{_META}}}generator")
    program = re.sub(r"^(\w+)/([\d.]+)\$.*", r"\1 \2", program)  # LibreOffice/26.8.3.1$Windows_X86_64 ...
    return {"values": values, "numbers": {key: int(value) for key, value in numbers.items() if value.isdigit() and int(value)},
            "program": program, "created": created[:10], "changed": changed[:10],
            "macros": any(name.endswith("vbaProject.bin") or name.startswith("Basic/") for name in package.parts),
            "protected": False}


def _ensure_part(package: Package, name: str, root: Any, relation: str, content_type: str) -> None:
    """Announce a new part of an OOXML file."""
    package.set_xml(name, root)
    relations, types = package.xml("_rels/.rels"), package.xml("[Content_Types].xml")
    if relations is None or types is None:
        raise ProcessingError("This document is damaged")
    if not any(str(entry.get("Target")).lstrip("/") == name for entry in relations):
        taken = {entry.get("Id") for entry in relations}
        free = next(f"rId{number}" for number in range(1, 10_000) if f"rId{number}" not in taken)
        etree.SubElement(relations, f"{{{_RELATIONS}}}Relationship", Id=free, Type=relation, Target=name)
        package.set_xml("_rels/.rels", relations)
    if not any(entry.get("PartName") == f"/{name}" for entry in types):
        etree.SubElement(types, f"{{{_TYPES}}}Override", PartName=f"/{name}", ContentType=content_type)
        package.set_xml("[Content_Types].xml", types)


def _set_ooxml(package: Package, values: dict[str, str], strip: bool) -> None:
    name = _part_of_type(package, "/core-properties", "docProps/core.xml")
    root = package.xml(name)
    if root is None or strip:
        root = etree.Element(f"{{{_CP}}}coreProperties", nsmap={"cp": _CP, "dc": _DC, "dcterms": _TERMS, "xsi": _XSI})
    for key, tag in _CORE.items():
        if key in values:
            _set(root, tag, values[key])
    if not strip:
        changed = root.find(f"{{{_TERMS}}}modified")
        if changed is not None:
            changed.text = datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    _ensure_part(package, name, root, f"{_RELATIONS}/metadata/core-properties",
                 "application/vnd.openxmlformats-package.core-properties+xml")
    app_name = _part_of_type(package, "/extended-properties", "docProps/app.xml")
    app = package.xml(app_name)
    if strip and app is not None:
        for entry in list(app):
            if etree.QName(entry).localname in ("Company", "Manager", "HyperlinkBase", "Template", "TotalTime"):
                app.remove(entry)
    if "company" in values and (app is not None or values["company"]):
        if app is None:
            app = etree.Element(f"{{{_APP}}}Properties", nsmap={None: _APP})
            _ensure_part(package, app_name, app, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
                         "extended-properties", "application/vnd.openxmlformats-officedocument.extended-properties+xml")
        _set(app, f"{{{_APP}}}Company", values["company"])
    if app is not None:
        package.set_xml(app_name, app)
    custom = package.xml("docProps/custom.xml")
    if strip and custom is not None:
        for entry in list(custom):
            custom.remove(entry)
        package.set_xml("docProps/custom.xml", custom)


def _set_odf(package: Package, values: dict[str, str], strip: bool) -> None:
    root = package.xml("meta.xml")
    if root is None:
        raise ProcessingError("This document has no place for metadata")
    meta = root.find(f"{{{_OFFICE}}}meta")
    if meta is None:
        meta = etree.SubElement(root, f"{{{_OFFICE}}}meta")
    if strip:
        for entry in list(meta):
            if etree.QName(entry).localname != "document-statistic":
                meta.remove(entry)
    for key, tag in _ODF_META.items():
        if key in values:
            _set(meta, tag, values[key])
    if "author" in values:
        _set(meta, f"{{{_DC}}}creator", values["author"])
    if "keywords" in values:
        _set(meta, f"{{{_META}}}keyword", "")
        for word in filter(None, map(str.strip, re.split(r"[,;]", values["keywords"]))):
            etree.SubElement(meta, f"{{{_META}}}keyword").text = word
    package.set_xml("meta.xml", root)


def _set_pdf(file: Path, target: Path, values: dict[str, str], strip: bool) -> None:
    import pikepdf
    with pdf.open_pdf(file) as opened:
        if strip:
            if "/Info" in opened.trailer:
                del opened.trailer["/Info"]
            if "/Metadata" in opened.Root:
                del opened.Root["/Metadata"]
        for name, key in _PDF.items():
            if name in values:
                if values[name]:
                    opened.docinfo[key] = pikepdf.String(values[name])
                elif key in opened.docinfo:
                    del opened.docinfo[key]
        if "/Metadata" in opened.Root:  # newer PDFs say everything twice
            with opened.open_metadata(set_pikepdf_as_editor=False, update_docinfo=False) as data:
                for name, tag in (("title", "dc:title"), ("author", "dc:creator"), ("subject", "dc:description"),
                                  ("keywords", "pdf:Keywords")):
                    if name in values:
                        if values[name]:
                            data[tag] = [values[name]] if name == "author" else values[name]
                        elif tag in data:
                            del data[tag]
        pdf.save(opened, target, **({"encryption": True} if opened.is_encrypted else {}))


def set_metadata(file: Path, fmt: str, target: Path, values: dict[str, str], strip: bool) -> Path:
    """Only the fields in `values` change. `strip` removes everything else."""
    values = {key: value for key, value in values.items() if key in fields_of(fmt)}
    if fmt == "pdf":
        _set_pdf(file, target, values, strip)
        return target
    package = open_package(file)
    (_set_ooxml if fmt in OOXML else _set_odf)(package, values, strip)
    return package.write(target)


# Images -----------------------------------------------------------------


def _smaller(data: bytes, side: int, quality: int) -> tuple[bytes, str] | None:
    """The image again if that saves something, with its format."""
    with Image.open(io.BytesIO(data)) as image:
        kind = image.format
        if kind not in ("JPEG", "PNG", "BMP", "TIFF") or getattr(image, "n_frames", 1) > 1:
            return None
        image.load()
        profile = image.info.get("icc_profile")
        orientation = image.getexif().get(0x0112, 1)
        picture: Image.Image = image.copy()
    if kind == "JPEG" and (picture.mode not in ("L", "RGB") or orientation != 1):
        return None  # printing colours, or Office would turn it in another way
    if side and max(picture.size) > side:
        if picture.mode not in ("L", "RGB", "RGBA"):
            picture = picture.convert("RGBA" if "transparency" in image.info or picture.mode in ("LA", "PA") else "RGB")
        picture.thumbnail((side, side), Image.Resampling.LANCZOS)
    extra = {"icc_profile": profile} if profile else {}
    clear = "transparency" in image.info or "A" in picture.mode and picture.getchannel("A").getextrema()[0] < 255
    results: list[tuple[bytes, str]] = []
    if kind != "JPEG" and picture.mode in ("1", "L", "P", "RGB", "RGBA", "LA", "I;16"):
        buffer = io.BytesIO()
        picture.save(buffer, "PNG", optimize=True, **extra)
        results.append((buffer.getvalue(), "png"))
    if not clear:
        buffer = io.BytesIO()
        (picture if picture.mode in ("L", "RGB") else picture.convert("RGB")).save(
            buffer, "JPEG", quality=quality, optimize=True, progressive=True, **extra)
        # Drawings and screenshots stay sharp, unless a photo was saved as PNG.
        if not results or len(buffer.getvalue()) < 0.5 * len(results[0][0]):
            results.append((buffer.getvalue(), "jpg"))
    best = min(results, key=lambda entry: len(entry[0]), default=None)
    return best if best and len(best[0]) < 0.95 * len(data) else None


def _rename(package: Package, fmt: str, names: dict[str, str]) -> None:
    """Images got another format, so everything that points to them has to follow."""
    for old, new in names.items():
        package.parts[new] = package.parts.pop(old)
        package.order[package.order.index(old)] = new
    if fmt in ODF:
        for part in ("content.xml", "styles.xml", "META-INF/manifest.xml"):
            text = package.parts.get(part, b"")
            for old, new in names.items():
                text = text.replace(f'"{old}"'.encode(), f'"{new}"'.encode())
            if part.startswith("META"):
                for new in names.values():
                    text = re.sub(rb'(<manifest:file-entry[^>]*)' + re.escape(f'"{new}"'.encode()) + rb'[^>]*>',
                                  lambda found: re.sub(rb'media-type="[^"]*"', b'media-type="image/'
                                                       + (b"jpeg" if b'.jpg"' in found[0] else b"png") + b'"', found[0]), text)
            if text:
                package.parts[part] = text
        return
    for part in [name for name in package.parts if name.endswith(".rels")]:
        base = posixpath.dirname(posixpath.dirname(part))
        root, changed = package.xml(part), False
        for entry in root:
            given = str(entry.get("Target"))
            place = given.lstrip("/") if given.startswith("/") else posixpath.normpath(posixpath.join(base, given))
            if entry.get("TargetMode") != "External" and place in names:
                entry.set("Target", given[:-len(posixpath.basename(given))] + posixpath.basename(names[place]))
                changed = True
        if changed:
            package.set_xml(part, root)
    types = package.xml("[Content_Types].xml")
    for entry in list(types):
        if str(entry.get("PartName", "")).lstrip("/") in names:
            types.remove(entry)
    known = {str(entry.get("Extension", "")).lower() for entry in types}
    for ending, mime in (("jpg", "image/jpeg"), ("png", "image/png")):
        if ending not in known:
            types.insert(0, etree.Element(f"{{{_TYPES}}}Default", Extension=ending, ContentType=mime))
    package.set_xml("[Content_Types].xml", types)


def compress(file: Path, fmt: str, target: Path, side: int, quality: int, step: Callable[[float], None]) -> int:
    """Make the images of a document smaller. Returns how many changed."""
    package = open_package(file)
    images = [name for name in package.parts
              if (name.startswith("Pictures/") if fmt in ODF else "/media/" in name)
              and name.lower().endswith((".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff"))]
    names, changed = {}, 0
    for done, name in enumerate(images):
        step(done / len(images))
        try:
            found = _smaller(package.parts[name], side, quality)
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            continue  # damaged images stay as they are
        if not found:
            continue
        changed += 1
        package.parts[name], kind = found
        stem, _, ending = name.rpartition(".")
        if {"jpeg": "jpg"}.get(ending.lower(), ending.lower()) != kind:
            new, number = f"{stem}.{kind}", 1
            while new in package.parts or new in names.values():
                number += 1
                new = f"{stem}_{number}.{kind}"
            names[name] = new
    if names:
        _rename(package, fmt, names)
    package.write(target)
    return changed


# Splitting texts --------------------------------------------------------


def _docx_levels(package: Package) -> dict[str, int]:
    """Which paragraph styles are headings."""
    styles = package.xml("word/styles.xml")
    found: dict[str, tuple[str, int | None]] = {}
    for style in styles.findall(f"{{{_W}}}style") if styles is not None else ():
        level = style.find(f"{{{_W}}}pPr/{{{_W}}}outlineLvl")
        based = style.find(f"{{{_W}}}basedOn")
        found[style.get(f"{{{_W}}}styleId")] = (
            based.get(f"{{{_W}}}val") if based is not None else "",
            int(level.get(f"{{{_W}}}val")) if level is not None else None)

    def level_of(name: str, depth: int = 0) -> int | None:
        based, level = found.get(name, ("", None))
        return level if level is not None or not based or depth > 20 else level_of(based, depth + 1)
    return {name: level + 1 for name in found if (level := level_of(name)) is not None and level < 9}


def _groups(entries: list[Any], title_of: Callable[[Any], str | None]) -> list[tuple[str, list[Any]]]:
    groups: list[tuple[str, list[Any]]] = [("", [])]
    for entry in entries:
        title = title_of(entry)
        if title:
            groups.append((title, []))
        groups[-1][1].append(entry)
    if not any("".join(entry.itertext()).strip() for entry in groups[0][1]):
        # Nothing but empty lines or a picture before the first heading
        empty = groups.pop(0)[1]
        if groups:
            groups[0][1][:0] = empty
    return groups


def split_text(file: Path, fmt: str, level: int, folder: Path, step: Callable[[float], None]) -> list[str]:
    """One file for each heading up to `level`: 1.docx, 2.docx and so on. Returns the titles."""
    package = open_package(file)
    main = "word/document.xml" if fmt == "docx" else "content.xml"
    if main not in package.parts:
        raise ProcessingError("This document is damaged")
    levels = _docx_levels(package) if fmt == "docx" else {}

    def title_of(entry: Any) -> str | None:
        text = " ".join("".join(entry.itertext() if fmt == "odt" else
                                (part.text or "" for part in entry.iter(f"{{{_W}}}t"))).split())
        if fmt == "odt":
            wanted = entry.tag == f"{{{_TEXT}}}h" and int(entry.get(f"{{{_TEXT}}}outline-level", "1")) <= level
        else:
            style = entry.find(f"{{{_W}}}pPr/{{{_W}}}pStyle") if entry.tag == f"{{{_W}}}p" else None
            own = entry.find(f"{{{_W}}}pPr/{{{_W}}}outlineLvl") if entry.tag == f"{{{_W}}}p" else None
            found = int(own.get(f"{{{_W}}}val")) + 1 if own is not None else \
                levels.get(style.get(f"{{{_W}}}val"), 99) if style is not None else 99
            wanted = found <= level
        return text if wanted and text else None

    def body_of(root: Any) -> Any:
        return root.find(f"{{{_W}}}body") if fmt == "docx" else root.find(f"{{{_OFFICE}}}body/{{{_OFFICE}}}text")

    def movable(body: Any) -> list[Any]:
        fixed = (f"{{{_W}}}sectPr", f"{{{_TEXT}}}sequence-decls", f"{{{_TEXT}}}variable-decls",
                 f"{{{_TEXT}}}user-field-decls", f"{{{_OFFICE}}}forms", f"{{{_TEXT}}}tracked-changes")
        return [entry for entry in body if entry.tag not in fixed]

    groups = _groups(movable(body_of(package.xml(main))), title_of)
    if len(groups) < 2:
        raise ProcessingError("There are no headings to split at. Only texts formatted as headings count, not "
                              "those that are just large or bold")
    sizes = [len(entries) for _, entries in groups]
    start = 0
    for number, count in enumerate(sizes):
        step(number / len(sizes))
        root = package.xml(main)
        body = body_of(root)
        for index, entry in enumerate(movable(body)):
            if not start <= index < start + count:
                body.remove(entry)
        start += count
        part = Package(dict(package.parts), package.order)
        part.set_xml(main, root)
        _drop_unused_images(part, fmt)
        part.write(folder / f"{number + 1}.{fmt}")
    return [title for title, _ in groups]


def _drop_unused_images(package: Package, fmt: str) -> None:
    if fmt == "odt":
        used = package.parts["content.xml"] + package.parts.get("styles.xml", b"")
        gone = [name for name in package.parts if name.startswith("Pictures/") and name.encode() not in used]
        manifest = package.xml("META-INF/manifest.xml")
        for entry in list(manifest) if manifest is not None else ():
            if entry.get(f"{{{_MANIFEST}}}full-path") in gone:
                manifest.remove(entry)
        if manifest is not None:
            package.set_xml("META-INF/manifest.xml", manifest)
    else:
        relations = package.xml("word/_rels/document.xml.rels")
        if relations is None:
            return
        text = package.parts["word/document.xml"]
        for entry in list(relations):
            if str(entry.get("Type")).endswith("/image") and f'"{entry.get("Id")}"'.encode() not in text:
                relations.remove(entry)
        package.set_xml("word/_rels/document.xml.rels", relations)
        targets = b"".join(content for name, content in package.parts.items() if name.endswith(".rels"))
        gone = [name for name in package.parts if name.startswith("word/media/")
                and posixpath.basename(name).encode() not in targets]
    for name in gone:
        del package.parts[name]
