"""Protect PDF files with passwords, and remove the protection again."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pikepdf

from tempestedit.core import pdf as pdfs
from tempestedit.core.detect import PDF, FileInfo
from tempestedit.core.errors import ProcessingError
from tempestedit.operations import edits
from tempestedit.operations.base import Context, Operation

_RIGHTS = {"print": "no printing", "copy": "no copying", "edit": "no editing"}


class PdfProtect(Operation):
    id = "pdf.protect"
    title = "Protect PDF"
    secrets = ("password", "owner")

    def accepts(self, info: FileInfo) -> bool:
        return info.kind == PDF

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        cleaned: dict[str, Any] = {
            "mode": edits.choice(options, "mode", ("protect", "unlock"), "protect"),
            **{right: bool(options.get(right, True)) for right in _RIGHTS}}
        if cleaned["mode"] == "unlock":
            return cleaned
        for key in self.secrets:
            cleaned[key] = str(options.get(key) or "")
            if len(cleaned[key].encode("utf-8")) > 127:
                raise ProcessingError("Passwords can have at most 127 characters")
        if not cleaned["password"] and not cleaned["owner"]:
            raise ProcessingError("Enter a password")
        if not all(cleaned[right] for right in _RIGHTS) \
                and cleaned["owner"] in ("", cleaned["password"]):
            raise ProcessingError("Restrictions need a different owner password, "
                                  "which is used to lift them again")
        return cleaned

    def summary(self, options: dict[str, Any]) -> str:
        if options["mode"] == "unlock":
            return "protection removed"
        return " · ".join(["AES-256", *(text for right, text in _RIGHTS.items()
                                        if not options[right])])

    def run(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        target = folder / "result.pdf"
        with pdfs.open_pdf(info.path) as pdf:
            context.step(0.3)
            if options["mode"] == "unlock":
                if not pdf.is_encrypted:
                    raise ProcessingError("This PDF is not protected")
                pdfs.save(pdf, target, encryption=False)
                return target
            edit, printing = options["edit"], options["print"]
            pdfs.save(pdf, target, encryption=pikepdf.Encryption(
                user=options["password"], owner=options["owner"] or options["password"], R=6,
                allow=pikepdf.Permissions(
                    accessibility=True, extract=options["copy"], modify_annotation=edit,
                    modify_assembly=edit, modify_form=edit, modify_other=edit,
                    print_lowres=printing, print_highres=printing)))
        return target
