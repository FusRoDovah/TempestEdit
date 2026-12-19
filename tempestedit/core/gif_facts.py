"""Looks into a GIF file and reports how it is built, without decoding the pictures."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from tempestedit.core.errors import ProcessingError

_DISPOSAL = {0: "Not specified", 1: "Keep", 2: "Restore to background", 3: "Restore to previous"}
_MAX_LISTED = 3000


def _colors(table: bytes) -> list[str]:
    return [f"#{table[i:i + 3].hex()}" for i in range(0, len(table) - 2, 3)]


def read(file: Path) -> dict[str, Any]:
    data = file.read_bytes()
    if data[:6] not in (b"GIF87a", b"GIF89a"):
        raise ProcessingError("This is not a GIF file")
    if len(data) < 13:
        raise ProcessingError("This file is damaged or incomplete")

    def short(at: int) -> int:
        return int.from_bytes(data[at:at + 2], "little")

    def blocks(at: int) -> tuple[int, int]:
        """The position after a chain of data blocks, and how many bytes they hold."""
        held = 0
        while data[at]:
            held += data[at]
            at += data[at] + 1
        return at + 1, held

    at = 13
    table = b""
    if data[10] & 0x80:
        table = data[13:13 + 3 * 2 ** ((data[10] & 7) + 1)]
        at += 3 * 2 ** ((data[10] & 7) + 1)
    facts: dict[str, Any] = {"version": data[3:6].decode(), "width": short(6), "height": short(8), "size": len(data),
                             "colors": _colors(table), "plays": 1, "comments": [], "frames": [], "damaged": True}
    control = {"ms": 0, "disposal": _DISPOSAL[0], "transparent": False}
    try:
        while data[at] != 0x3B:
            if data[at] == 0x21:
                label, start = data[at + 1], at + 2
                if label == 0xF9 and data[start] >= 4:
                    flags = data[start + 1]
                    control = {"ms": short(start + 2) * 10, "disposal": _DISPOSAL.get(flags >> 2 & 7, "Unknown"),
                               "transparent": bool(flags & 1)}
                elif label == 0xFF and data[start + 1:start + 12] in (b"NETSCAPE2.0", b"ANIMEXTS1.0") and data[start + 12] == 3:
                    loops = short(start + 14)
                    facts["plays"] = loops + 1 if loops else 0  # 0 means forever
                at, _ = blocks(start)
                if label == 0xFE:
                    text, place = b"", start
                    while data[place]:
                        text += data[place + 1:place + 1 + data[place]]
                        place += data[place] + 1
                    facts["comments"].append(text.decode("utf-8", "replace")[:1000])
            elif data[at] == 0x2C:
                flags, begin = data[at + 9], at
                box = [short(at + 1 + 2 * i) for i in range(4)]
                own = 2 ** ((flags & 7) + 1) if flags & 0x80 else 0
                after, _ = blocks(at + 10 + 3 * own + 1)
                facts["frames"].append({"x": box[0], "y": box[1], "width": box[2], "height": box[3], **control,
                                        "colors": own, "interlaced": bool(flags & 0x40), "size": after - begin})
                control = {"ms": 0, "disposal": _DISPOSAL[0], "transparent": False}
                at = after
            else:
                break
        else:
            facts["damaged"] = False
    except IndexError:
        pass  # the file ends too early; what was found is still of interest
    facts["count"] = len(facts["frames"])
    facts["length"] = sum(frame["ms"] for frame in facts["frames"])
    facts["frames"] = facts["frames"][:_MAX_LISTED]
    return facts
