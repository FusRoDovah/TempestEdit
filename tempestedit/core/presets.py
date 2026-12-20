"""Operations with their options that were saved under a name, to use them again for other files."""

from __future__ import annotations

import threading
import uuid
from pathlib import Path
from typing import Any

from tempestedit import operations
from tempestedit.core import paths
from tempestedit.core.errors import ProcessingError

_LONGEST = 60
_MOST = 200


class Presets:
    def __init__(self, file: Path) -> None:
        self._file = file
        self._lock = threading.Lock()
        stored = paths.read_json(file)
        self._entries: list[dict[str, Any]] = [
            entry for entry in (stored if isinstance(stored, list) else ())
            if isinstance(entry, dict) and entry.get("operation") in operations.OPERATIONS
            and isinstance(entry.get("options"), dict) and entry.get("id") and entry.get("name")]

    def views(self) -> list[dict[str, Any]]:
        result = []
        for entry in self._entries:
            operation = operations.find(entry["operation"])
            try:  # presets of older versions lack options that were added later
                summary = operation.summary(operation.clean(entry["options"]))
            except ProcessingError as exc:
                summary = str(exc)
            result.append({"id": entry["id"], "name": entry["name"], "operation": entry["operation"], "title": operation.title,
                           "summary": summary})
        return result

    def add(self, name: str, operation: str, options: dict[str, Any]) -> None:
        name = " ".join(name.split())[:_LONGEST]
        if not name:
            raise ProcessingError("Enter a name")
        entry = {"id": uuid.uuid4().hex[:12], "name": name, "operation": operation,
                 "options": operations.find(operation).reusable_options(options)}
        with self._lock:
            # The same name again replaces the old preset.
            kept = [other for other in self._entries if other["name"].lower() != name.lower()]
            if len(kept) >= _MOST:
                raise ProcessingError(f"At most {_MOST} presets are possible")
            self._save(sorted([*kept, entry], key=lambda other: other["name"].lower()))

    def remove(self, preset: str) -> None:
        with self._lock:
            self._save([entry for entry in self._entries if entry["id"] != preset])

    def get(self, preset: str) -> tuple[str, dict[str, Any]]:
        for entry in self._entries:
            if entry["id"] == preset:
                return entry["operation"], entry["options"]
        raise ProcessingError("This preset does not exist any more")

    def _save(self, entries: list[dict[str, Any]]) -> None:
        paths.write_json(self._file, entries)
        self._entries = entries
