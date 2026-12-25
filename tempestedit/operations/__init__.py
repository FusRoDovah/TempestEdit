"""All operations. A new module only has to be added here."""

from __future__ import annotations

from tempestedit.core.errors import ProcessingError
from tempestedit.operations.animation import Animation
from tempestedit.operations.archive import ArchiveConvert, ArchiveCreate, ArchiveExtract
from tempestedit.operations.audio import AudioConvert
from tempestedit.operations.base import Context, Operation
from tempestedit.operations.document import (DocumentCompress, DocumentConvert, DocumentMerge,
                                              DocumentMetadata, DocumentSplit)
from tempestedit.operations.ebook import EbookConvert, EbookExtract, EbookMetadata
from tempestedit.operations.image_convert import ImageConvert
from tempestedit.operations.image_info import ImageInfo
from tempestedit.operations.image_join import ImageJoin, ImageSplit
from tempestedit.operations.pdf_compare import PdfCompare
from tempestedit.operations.pdf_compress import PdfCompress
from tempestedit.operations.pdf_edit import PdfEdit
from tempestedit.operations.pdf_export import PdfExport
from tempestedit.operations.pdf_info import PdfForm, PdfInfo
from tempestedit.operations.pdf_ocr import PdfOcr
from tempestedit.operations.pdf_pages import PdfBuild, PdfSplit
from tempestedit.operations.pdf_protect import PdfProtect
from tempestedit.operations.pdf_stamp import PdfStamp
from tempestedit.operations.subtitle_convert import SubtitleConvert
from tempestedit.operations.video import VideoConvert
from tempestedit.system import phone

OPERATIONS: dict[str, Operation] = {op.id: op for op in (
    ImageConvert(), ImageJoin(), ImageSplit(), ImageInfo(), Animation(), PdfBuild(), PdfSplit(), PdfCompress(), PdfProtect(),
    PdfExport(), PdfEdit(), PdfStamp(), PdfForm(), PdfInfo(), PdfOcr(), PdfCompare(),
    VideoConvert(), AudioConvert(),
    SubtitleConvert(), DocumentConvert(), DocumentMerge(), DocumentSplit(), DocumentCompress(), DocumentMetadata(), EbookConvert(), EbookMetadata(), EbookExtract(),
    ArchiveCreate(), ArchiveExtract(), ArchiveConvert())
    if not phone.lacks(op.id)}


def find(operation_id: str) -> Operation:
    try:
        return OPERATIONS[operation_id]
    except KeyError:
        raise ProcessingError(f"Unknown operation: {operation_id}") from None


__all__ = ["OPERATIONS", "Context", "Operation", "find"]
