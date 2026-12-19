"""Exceptions and the translation of raw failures into readable ones."""

from __future__ import annotations

import errno


class ProcessingError(Exception):
    """A failure with a message that can be shown to the user as it is."""


class Cancelled(Exception):
    """The user stopped the job."""


def describe(exc: BaseException) -> str:
    if isinstance(exc, ProcessingError):
        return str(exc)
    if isinstance(exc, FileNotFoundError):
        return f"File not found: {exc.filename}" if exc.filename else str(exc)
    if isinstance(exc, PermissionError):
        return f"No permission to access {exc.filename or 'the file or folder'}"
    if isinstance(exc, OSError) and exc.errno == errno.ENOSPC:
        return "The target disk is full"
    if isinstance(exc, MemoryError):
        return "Not enough memory for this file"
    text = (str(exc).strip() or type(exc).__name__).splitlines()[0]
    return text if len(text) <= 180 else text[:177] + "..."
