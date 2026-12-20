"""Make PDF files smaller: images with less resolution and quality, and a tidy structure."""

from __future__ import annotations

import logging
import math
import shutil
from pathlib import Path
from typing import Any

import pikepdf
from pikepdf import Array, Dictionary, Matrix, Name, Pdf, PdfImage
from PIL import Image

from tempestedit.core import pdf as pdfs
from tempestedit.core.detect import PDF, FileInfo
from tempestedit.operations import edits
from tempestedit.operations.base import Context, Operation

log = logging.getLogger(__name__)

KEEP = 0
_SMALLEST = 2048  # bytes; below that nothing can be won


def _shown_widths(pdf: Pdf, context: Context) -> dict[tuple[int, int], float]:
    """The largest width in points at which every image is shown, by object number."""
    widths: dict[tuple[int, int], float] = {}

    def walk(content: Any, resources: Any, matrix: Matrix, depth: int) -> None:
        objects = resources.get("/XObject") if resources is not None else None
        if objects is None or depth > 8:
            return
        stack = [matrix]
        for operands, operator in pikepdf.parse_content_stream(content, "q Q cm Do"):
            name = str(operator)
            if name == "q":
                stack.append(stack[-1])
            elif name == "Q":
                if len(stack) > 1:
                    stack.pop()
            elif name == "cm":
                stack[-1] = Matrix(*(float(value) for value in operands)) @ stack[-1]
            elif name == "Do":
                found = objects.get(str(operands[0]))
                if found is None:
                    continue
                if found.get("/Subtype") == Name.Image:
                    width = math.hypot(stack[-1].a, stack[-1].b)
                    widths[found.objgen] = max(widths.get(found.objgen, 0.01), width)
                elif found.get("/Subtype") == Name.Form:
                    inner = Matrix(*(float(value) for value
                                     in found.get("/Matrix", [1, 0, 0, 1, 0, 0])))
                    walk(found, found.get("/Resources", resources), inner @ stack[-1], depth + 1)

    for number, page in enumerate(pdf.pages):
        context.step(0.05 + 0.25 * number / len(pdf.pages))
        unit = float(page.obj.get("/UserUnit", 1))
        try:
            walk(page, page.resources, Matrix(unit, 0, 0, unit, 0, 0), 0)
        except (pikepdf.PdfError, TypeError, ValueError, AttributeError):
            log.info("Content of page %d could not be read", number + 1, exc_info=True)
    return widths


def _mode(image: Any) -> str | None:
    """The Pillow mode of an image, or None if its colours are too special for a JPEG."""
    space = image.get("/ColorSpace")
    if isinstance(space, Array) and len(space) > 1:
        if space[0] == Name.ICCBased:
            return {1: "L", 3: "RGB"}.get(int(space[1].get("/N", 0)))
        return {"/CalGray": "L", "/CalRGB": "RGB"}.get(str(space[0]))
    return {"/DeviceGray": "L", "/DeviceRGB": "RGB"}.get(str(space))


def _shrink(image: Any, width: float | None, options: dict[str, Any]) -> None:
    """Replace the data of one image if that makes it smaller."""
    before = len(image.read_raw_bytes())
    # Scans with one bit are small already. Colour masks and value tables need exact values.
    if before < _SMALLEST or image.get("/ImageMask", False) or "/Decode" in image \
            or int(image.get("/BitsPerComponent", 8)) != 8 or isinstance(image.get("/Mask"), Array):
        return
    mask, mode = image.get("/SMask"), _mode(image)
    if mode is None or (mask is not None and "/Matte" in mask):
        return
    picture = PdfImage(image).as_pil_image(apply_mask=False)
    if picture.mode != mode:
        return  # the data does not match its description
    if width and options["dpi"]:
        factor = options["dpi"] * width / 72 / picture.width
        if factor < 0.9:  # a tiny reduction only costs sharpness
            picture = picture.resize([max(1, round(side * factor)) for side in picture.size],
                                     Image.Resampling.LANCZOS)
    data = pdfs.jpeg_bytes(picture, options["quality"])
    if len(data) < before * 0.95:
        image.write(data, filter=Name.DCTDecode)
        image.Width, image.Height = picture.size
        image.BitsPerComponent = 8


def strip_metadata(pdf: Pdf) -> None:
    if "/Info" in pdf.trailer:
        del pdf.trailer["/Info"]
    for entry in pdf.objects:
        if isinstance(entry, (Dictionary, pikepdf.Stream)):
            for key in ("/Metadata", "/PieceInfo"):
                if key in entry:
                    del entry[key]


class PdfCompress(Operation):
    id = "pdf.compress"
    reusable = True
    title = "Compress PDF"

    def accepts(self, info: FileInfo) -> bool:
        return info.kind == PDF

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        return {"images": bool(options.get("images", True)),
                "dpi": edits.choice(options, "dpi", (72, 150, 300, KEEP), 150),
                "quality": edits.number(options, "quality", 10, 100, 75),
                "metadata": bool(options.get("metadata", True))}

    def summary(self, options: dict[str, Any]) -> str:
        parts = ["images unchanged"]
        if options["images"]:
            parts = [f"{options['dpi']} DPI"] if options["dpi"] else []
            parts.append(f"quality {options['quality']}%")
        return " · ".join(parts + ([] if options["metadata"] else ["no metadata"]))

    def run(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        target = folder / "result.pdf"
        with pdfs.open_pdf(info.path) as pdf:
            if options["images"]:
                self._images(pdf, options, context)
            context.step(0.8)
            if not options["metadata"]:
                strip_metadata(pdf)
            for page in pdf.pages:
                if "/Thumb" in page.obj:
                    del page.obj["/Thumb"]
            pdf.remove_unreferenced_resources()
            context.step(0.85)
            # A protected file stays protected with the same passwords.
            pdfs.save(pdf, target, recompress_flate=True, encryption=pdf.is_encrypted)
        if options["metadata"] and target.stat().st_size >= info.size:
            shutil.copyfile(info.path, target)  # it was as small as possible already
        return target

    @staticmethod
    def _images(pdf: Pdf, options: dict[str, Any], context: Context) -> None:
        widths = _shown_widths(pdf, context) if options["dpi"] else {}
        images = [entry for entry in pdf.objects if isinstance(entry, pikepdf.Stream)
                  and entry.get("/Subtype") == Name.Image]
        masks = {entry.SMask.objgen for entry in images if "/SMask" in entry}
        for number, image in enumerate(images):
            context.step(0.3 + 0.5 * number / len(images))
            if image.objgen in masks:
                continue
            try:
                _shrink(image, widths.get(image.objgen), options)
            except Exception:  # one unusual image must not stop the document
                log.info("Image %s stays as it is", image.objgen, exc_info=True)
