"""All operations. A new module only has to be added here."""

from __future__ import annotations

from tempestedit.core.errors import ProcessingError
from tempestedit.operations.animation import Animation
from tempestedit.operations.base import Context, Operation
from tempestedit.operations.image_convert import ImageConvert

OPERATIONS: dict[str, Operation] = {op.id: op for op in (ImageConvert(), Animation())}


def find(operation_id: str) -> Operation:
    try:
        return OPERATIONS[operation_id]
    except KeyError:
        raise ProcessingError(f"Unknown operation: {operation_id}") from None


__all__ = ["OPERATIONS", "Context", "Operation", "find"]
