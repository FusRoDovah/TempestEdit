"""Change or remove the metadata of images without touching the picture."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from tempestedit.core import image_facts
from tempestedit.core.detect import IMAGE, FileInfo
from tempestedit.core.errors import ProcessingError
from tempestedit.operations import edits
from tempestedit.operations.base import Context, Operation

_FIELDS = (*image_facts.FIELDS, "date")


class ImageInfo(Operation):
    """`changes` only has the entries that are new. An empty text removes one."""

    id = "image.info"
    reusable = True
    title = "Image Metadata"

    def accepts(self, info: FileInfo) -> bool:
        return info.kind == IMAGE and info.format in image_facts.LOSSLESS

    def check(self, info: FileInfo) -> None:
        if info.kind == IMAGE and not self.accepts(info):
            raise ProcessingError(f"The metadata of {info.format.upper()} files can only be read")
        super().check(info)

    def clean(self, options: dict[str, Any]) -> dict[str, Any]:
        mode = edits.choice(options, "mode", ("edit", "place", "remove"), "remove")
        given = options.get("changes") or {}
        changes = {name: str(given[name] or "").strip()[:2000] for name in _FIELDS if name in given} if mode == "edit" else {}
        if "date" in changes:
            changes["date"] = image_facts.clean_date(changes["date"])
        if mode == "edit" and options and not changes:
            raise ProcessingError("Nothing was changed")
        return {"mode": mode, "changes": changes}

    def summary(self, options: dict[str, Any]) -> str:
        if options["mode"] == "edit":
            return "changed: " + ", ".join(options["changes"])
        return "without location" if options["mode"] == "place" else "without metadata"

    def run(self, info: FileInfo, options: dict[str, Any], folder: Path, context: Context) -> Path:
        context.step(0.1)
        target = folder / f"result.{info.format}"
        image_facts.rewrite(info.path, info.format, target, options["changes"], place=options["mode"] != "place",
                            strip=options["mode"] == "remove")
        return target
