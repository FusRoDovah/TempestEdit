"""What every processing operation has in common.

An operation only turns one input file into a finished result inside a work folder. Queueing,
parallel runs, output names, history and error reporting are done by the job engine.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Callable

from tempestedit.core.detect import FileInfo
from tempestedit.core.errors import Cancelled, ProcessingError


class Context:
    """The line from a running operation back to its job."""

    def __init__(self, cancelled: Callable[[], bool] = lambda: False,
                 report: Callable[[float], None] = lambda _: None) -> None:
        self._cancelled = cancelled
        self._report = report

    def step(self, progress: float) -> None:
        """Report progress (0 to 1) and stop here if the user cancelled."""
        if self._cancelled():
            raise Cancelled
        self._report(progress)


class Operation(ABC):
    id: str
    title: str
    secrets: tuple[str, ...] = ()  # options that must never be written to disk
    reusable = False  # whether the options make sense for other files, so that they can be saved as a preset
    only_here: tuple[str, ...] = ()  # options that belong to the files of one job

    @abstractmethod
    def accepts(self, info: FileInfo) -> bool:
        """Whether this kind of file can be processed at all."""

    def check(self, info: FileInfo) -> None:
        if not self.accepts(info):
            raise ProcessingError("Animated files belong in GIF & Animation" if info.animated
                                  else f"{info.format.upper()} files are not supported here")

    @abstractmethod
    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        """Check the options and fill in defaults; raise ProcessingError if they make no sense."""

    @abstractmethod
    def summary(self, options: dict[str, Any]) -> str:
        """The cleaned options in a few words."""

    def reusable_options(self, options: dict[str, Any]) -> dict[str, Any]:
        """What a preset keeps of cleaned options."""
        if not self.reusable:
            raise ProcessingError("This work belongs to these files only, so it cannot be saved as a preset")
        if any(options.get(key) for key in self.secrets):
            raise ProcessingError("Passwords are never stored, so this cannot be saved as a preset")
        return {key: value for key, value in options.items() if key not in (*self.secrets, *self.only_here)}

    def name(self, info: FileInfo, options: dict[str, Any]) -> str:
        """The name of the result without its extension."""
        return info.path.stem

    def inputs(self, info: FileInfo, options: dict[str, Any]) -> list[Path]:
        """All files that go into the result."""
        return [info.path]

    @abstractmethod
    def run(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        """Write the result into `folder` and return it: a file, or a folder with several files."""
