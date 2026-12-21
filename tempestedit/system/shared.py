"""What TempestEdit shares with TempestHome: the files it processed last.

TempestHome never opens Edit's history. Instead Edit keeps a small file in the shared Tempest folder up
to date, which Home only reads (the activity contract of TempestHome):

    %APPDATA%\\Tempest\\activity\\tempestedit.json
    {"activityFile": 1, "app": "tempestedit", "updatedAt": "…Z",
     "items": [{"kind": "file", "title": "holiday.webp", "subtitle": "Convert image · JPG → WEBP · 4.1 MB → 0.9 MB",
                "at": "…Z", "path": "C:\\\\Users\\\\…\\\\holiday.webp"}]}

The file stays on this computer. "Share with TempestHome" in the settings switches it off and removes
it; clearing the history empties it. Edit works the same without TempestHome.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

APP_ID = "tempestedit"
MOST = 30


def _size(count: int | None) -> str:
    if not count:
        return ""
    return f"{count / 1e6:.1f} MB" if count >= 100_000 else f"{max(1, round(count / 1e3))} KB"


def _title(operation: str) -> str:
    from tempestedit import operations

    try:
        return operations.find(operation).title
    except Exception:  # noqa: BLE001 - an operation of an older version
        return operation.replace("_", " ").replace(".", " ").capitalize()


def item(entry: dict[str, Any]) -> dict[str, Any] | None:
    status = entry.get("status")
    if status not in ("done", "failed"):
        return None  # cancelled work is no news
    source, output = Path(entry["source"]), Path(entry["output"]) if entry.get("output") else None
    parts = [_title(entry["operation"])]
    if status == "failed":
        parts.append("Failed")
    else:
        formats = [f.upper() for f in (entry.get("in_format"), entry.get("out_format")) if f]
        if len(formats) == 2 and formats[0] != formats[1]:
            parts.append(" → ".join(formats))
        sizes = [_size(entry.get("before")), _size(entry.get("after"))]
        if all(sizes):
            parts.append(" → ".join(sizes))
    shown = output if status == "done" and output else source
    at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(entry["finished"])) if entry.get("finished") else ""
    return {"kind": "file", "title": shown.name[:300], "subtitle": " · ".join(parts)[:300], "at": at,
            "path": str(shown) if shown.exists() else ""}


class Shared:
    def __init__(self, root: Path) -> None:
        self.file = Path(root) / "activity" / f"{APP_ID}.json"
        self._last: str | None = None

    def items(self, history: Any) -> list[dict[str, Any]]:
        found = [item(entry) for entry in history.search("", MOST * 2)]
        return [i for i in found if i][:MOST]

    def write(self, items: list[dict[str, Any]], on: bool) -> bool:
        """Brings the shared file up to date. True when it was written or removed."""
        if not on:
            self._last = None
            if self.file.exists():
                self.file.unlink(missing_ok=True)
                return True
            return False
        text = json.dumps(items, ensure_ascii=False, sort_keys=True)
        if text == self._last and self.file.exists():
            return False
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        data = {"activityFile": 1, "app": APP_ID, "updatedAt": stamp, "items": items}
        self.file.parent.mkdir(parents=True, exist_ok=True)
        part = self.file.with_name(f".{self.file.name}.{os.getpid()}.{id(self)}.tmp")
        part.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(part, self.file)
        self._last = text
        return True
