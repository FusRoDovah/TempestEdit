"""Fill in PDF forms, change what a PDF says about itself, and take out attached files."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pikepdf
from pikepdf import Dictionary, Name, Pdf

from tempestedit.core import pdf as pdfs
from tempestedit.core import pdf_form
from tempestedit.core.detect import PDF, FileInfo
from tempestedit.core.errors import ProcessingError
from tempestedit.core.pdf_draw import Fonts
from tempestedit.operations import edits
from tempestedit.operations.base import Context, Operation
from tempestedit.operations.pdf_compress import strip_metadata

FIELDS = {"title": "/Title", "author": "/Author", "subject": "/Subject", "keywords": "/Keywords"}


class PdfForm(Operation):
    id = "pdf.form"
    title = "Fill In PDF Form"

    def accepts(self, info: FileInfo) -> bool:
        return info.kind == PDF

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        values = {}
        for name, value in (options.get("values") or {}).items():
            values[str(name)] = value if isinstance(value, bool) else [str(part) for part in value] \
                if isinstance(value, (list, tuple)) else str(value or "")
        return {"values": values, "flatten": bool(options.get("flatten"))}

    def summary(self, options: dict[str, Any]) -> str:
        count = len(options["values"])
        return f"{count} field{'' if count == 1 else 's'}" + (" · cannot be changed any more" if options["flatten"] else "")

    def run(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        if not options["values"] and not options["flatten"]:
            raise ProcessingError("Nothing was filled in yet")
        target = folder / "result.pdf"
        with pdfs.open_pdf(info.path, forms=not options["flatten"]) as pdf:
            self._apply(pdf, options)
            context.step(0.7)
            pdfs.save(pdf, target, encryption=pdf.is_encrypted)
        return target

    def preview(self, info: FileInfo, options: dict[str, Any], page: int) -> tuple[bytes, list[Any]]:
        with pdfs.open_pdf(info.path, forms=True) as pdf:
            self._apply(pdf, options)
            pdf_form.flatten_page(pdf, pdfs.page_of(pdf, page))
            return pdfs.alone(pdf.pages[page]), []

    @staticmethod
    def _apply(pdf: Pdf, options: dict[str, Any]) -> None:
        fonts = Fonts(pdf)
        if options["values"]:
            pdf_form.fill(pdf, options["values"], fonts)
            fonts.finish()
        if options["flatten"]:
            pdf_form.flatten(pdf)


class PdfInfo(Operation):
    id = "pdf.info"
    title = "PDF Metadata"

    def accepts(self, info: FileInfo) -> bool:
        return info.kind == PDF

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        mode = edits.choice(options, "mode", ("edit", "remove"), "edit")
        return {"mode": mode, **{key: str(options.get(key) or "").strip()[:5000] if mode == "edit" else "" for key in FIELDS}}

    def summary(self, options: dict[str, Any]) -> str:
        if options["mode"] == "remove":
            return "all metadata removed"
        return " · ".join(options[key] for key in ("title", "author") if options[key]) or "metadata changed"

    def run(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        target = folder / "result.pdf"
        with pdfs.open_pdf(info.path) as pdf:
            if options["mode"] == "remove":
                strip_metadata(pdf)
            else:
                _write(pdf, options)
            context.step(0.5)
            pdfs.save(pdf, target, encryption=pdf.is_encrypted)
        return target


def _write(pdf: Pdf, options: dict[str, Any]) -> None:
    for key, name in FIELDS.items():
        if options[key]:
            pdf.docinfo[name] = pikepdf.String(options[key])
        elif name in pdf.docinfo:
            del pdf.docinfo[name]
    if "/Metadata" not in pdf.Root:
        return
    try:  # the same facts once more as XML
        with pdf.open_metadata(set_pikepdf_as_editor=False, update_docinfo=False) as xmp:
            for name in ("dc:title", "dc:creator", "dc:description", "dc:subject", "pdf:Keywords"):
                if name in xmp:
                    del xmp[name]
            if options["title"]:
                xmp["dc:title"] = options["title"]
            if options["author"]:
                xmp["dc:creator"] = [options["author"]]
            if options["subject"]:
                xmp["dc:description"] = options["subject"]
            if options["keywords"]:
                xmp["pdf:Keywords"] = options["keywords"]
    except (ValueError, KeyError, TypeError, pikepdf.PdfError):
        del pdf.Root["/Metadata"]  # damaged, and would contradict the new facts


def facts(path: Path) -> dict[str, Any]:
    """Everything a PDF says about itself."""
    with pdfs.open_pdf(path, look=True) as pdf:
        about = {}
        for name in (*FIELDS.values(), "/Creator", "/Producer", "/CreationDate", "/ModDate"):
            value = pdf.docinfo.get(name) if "/Info" in pdf.trailer else None
            about[name[1:].lower()] = "" if value is None else str(value)[:5000]
        for key in ("creationdate", "moddate"):
            try:
                about[key] = pikepdf.models.metadata.decode_pdf_date(about[key]).strftime("%Y-%m-%d %H:%M") if about[key] else ""
            except ValueError:
                pass
        allow = pdf.allow
        comments = sum(1 for page in pdf.pages for entry in page.obj.get("/Annots", [])
                       if isinstance(entry, Dictionary) and entry.get("/Subtype") not in (Name.Link, Name.Widget, Name.Popup))
        return {**about, "version": pdf.pdf_version, "encrypted": pdf.is_encrypted, "comments": comments,
                "protection": f"{'AES' if pdf.encryption.stream_method.name.startswith('aes') else 'RC4'}-{pdf.encryption.bits}"
                if pdf.is_encrypted else "",
                "forbidden": [text for allowed, text in ((allow.print_highres, "printing"), (allow.extract, "copying"),
                                                         (allow.modify_other, "changes")) if not allowed]
                if pdf.is_encrypted and not pdf.owner_password_matched else [],
                "scripts": "/JavaScript" in (pdf.Root.get("/Names") or {}) or "/JS" in (_open_action(pdf) or {}),
                "fonts": _fonts(pdf),
                "attachments": [[name, _size(entry)] for name, entry in pdf.attachments.items()]}


def _open_action(pdf: Pdf) -> Any:
    action = pdf.Root.get("/OpenAction")
    return action if isinstance(action, Dictionary) else None


def _size(entry: pikepdf.AttachedFileSpec) -> int:
    try:
        return max(0, entry.get_file().size) or len(entry.get_file().read_bytes())
    except (ValueError, KeyError, pikepdf.PdfError):
        return 0


def _fonts(pdf: Pdf) -> list[list[Any]]:
    """[name, whether it is inside the file]"""
    found: dict[str, bool] = {}
    for entry in pdf.objects:
        if isinstance(entry, Dictionary) and entry.get("/Type") == Name.Font and "/BaseFont" in entry \
                and entry.get("/Subtype") not in (Name.CIDFontType0, Name.CIDFontType2):
            inner = entry.DescendantFonts[0] if "/DescendantFonts" in entry else entry
            descriptor = inner.get("/FontDescriptor")
            inside = descriptor is not None and any(key in descriptor for key in ("/FontFile", "/FontFile2", "/FontFile3"))
            name = str(entry.BaseFont).lstrip("/")
            name = name[7:] if name[6:7] == "+" else name
            found[name] = found.get(name, False) or inside
    return [[name, inside] for name, inside in sorted(found.items())][:200]
