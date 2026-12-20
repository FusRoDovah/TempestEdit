"""A report that shows two versions of a PDF next to each other with their differences marked."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pikepdf import Pdf, Rectangle

from tempestedit.core import pdf as pdfs
from tempestedit.core import pdf_compare, pdf_draw, pdf_form
from tempestedit.core.detect import PDF, FileInfo
from tempestedit.core.errors import ProcessingError
from tempestedit.core.pdf_draw import Drawing, Fonts, Sheet
from tempestedit.operations.base import Context, Operation

_HEAD, _GAP = 26.0, 18.0  # points
OLD, NEW = "#ff8a8a", "#7fe08f"


class PdfCompare(Operation):
    id = "pdf.compare"
    title = "Compare PDFs"

    def accepts(self, info: FileInfo) -> bool:
        return info.kind == PDF

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        other = str(options.get("other") or "")
        if other and not Path(other).is_file():
            raise ProcessingError("The second PDF was moved or deleted")
        return {"other": other, "only_changes": bool(options.get("only_changes", True))}

    def summary(self, options: dict[str, Any]) -> str:
        return f"compared with {Path(options['other']).name}" if options["other"] else "differences"

    def name(self, info: FileInfo, options: dict[str, Any]) -> str:
        return f"{info.path.stem} - differences"

    def inputs(self, info: FileInfo, options: dict[str, Any]) -> list[Path]:
        return [info.path, *([Path(options["other"])] if options["other"] else [])]

    def run(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        if not options["other"]:
            raise ProcessingError("Choose a second PDF to compare with")
        other = Path(options["other"])
        found = pdf_compare.compare(info.path, other, lambda part: context.step(0.6 * part))
        if not found.changes:
            raise ProcessingError("Both documents have the same content")
        pairs = [(a, b) for a, b in found.pairs if not options["only_changes"] or a is None or b is None or a in found.old or b in found.new]
        target = folder / "result.pdf"
        with Pdf.new() as report, pdfs.open_pdf(info.path) as old, pdfs.open_pdf(other) as new:
            fonts = Fonts(report, strict=False)
            for done, pair in enumerate(pairs):
                context.step(0.6 + 0.35 * done / len(pairs))
                self._page(report, fonts, [(old, info.path, pair[0], found.old, OLD), (new, other, pair[1], found.new, NEW)])
            fonts.finish()
            report.docinfo["/Title"] = f"{info.path.stem} - {other.stem}"
            pdfs.save(report, target)
        return target

    @staticmethod
    def _page(report: Pdf, fonts: Fonts, sides: list[tuple[Pdf, Path, int | None, dict[int, Any], str]]) -> None:
        sheets = [None if index is None else Sheet(pdf, pdf.pages[index]) for pdf, _, index, _, _ in sides]
        known = next(sheet for sheet in sheets if sheet)
        sizes = [(sheet or known).width for sheet in sheets]
        height = max((sheet or known).height for sheet in sheets)
        report.add_blank_page(page_size=(sum(sizes) + 3 * _GAP, height + _HEAD + _GAP))
        page = report.pages[-1]
        whole = Sheet(report, page)
        font = pdf_draw.locate("")
        left = _GAP
        for (pdf, path, index, marks, color), sheet, width in zip(sides, sheets, sizes):
            text = f"{path.name} · page {index + 1}" if index is not None else f"{path.name} · no such page"
            label = Drawing(report, fonts)
            label.text(text, left, height + _GAP + 8, font, 9)
            whole.place([label.as_form((0, 0, whole.width, whole.height))])
            if sheet:
                bottom = _GAP + height - sheet.height
                pdf_form.flatten_page(pdf, pdf.pages[index])
                form = report.copy_foreign(pdf.pages[index].as_form_xobject())
                name = page.add_resource(form, "/XObject")
                box = (left, bottom, left + sheet.width, bottom + sheet.height)
                page.contents_add(page.calc_form_xobject_placement(
                    form, name, Rectangle(*box), allow_shrink=False, allow_expand=False))
                over = Drawing(report, fonts)
                over.add("0.7 G 0.5 w")
                over.rectangle(box, "S")
                over.opacity(100, multiply=True)
                over.fill_color(color)
                for part in marks.get(index, []):
                    inner = sheet.box(part)
                    over.rectangle((left + inner[0] - 1, bottom + inner[1] - 1, left + inner[2] + 1, bottom + inner[3] + 1), "f")
                whole.place([over.as_form((0, 0, whole.width, whole.height))])
            left += width + _GAP
