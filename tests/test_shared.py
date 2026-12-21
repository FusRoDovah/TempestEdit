"""What TempestEdit shares with TempestHome."""

import json

from tempestedit.core.history import History
from tempestedit.system.shared import Shared


def test_recent_work_is_shared_and_follows_the_history(tmp_path):
    history = History(tmp_path / "history.db")
    picture = tmp_path / "holiday.jpg"
    picture.write_bytes(b"x")
    result = tmp_path / "holiday.webp"
    result.write_bytes(b"x")
    shared = Shared(tmp_path / "tempest")
    history.on_change(lambda: shared.write(shared.items(history), True))

    history.add(operation="image_convert", source=picture, output=result, options={}, in_format="jpg",
                out_format="webp", before=4_100_000, after=900_000, status="done")
    history.add(operation="no_longer_there", source=picture, output=None, options={}, in_format="jpg",
                out_format="", before=1, after=None, status="failed", error="broken")
    history.add(operation="image_convert", source=picture, output=None, options={}, in_format="jpg",
                out_format="", before=1, after=None, status="cancelled")
    items = json.loads(shared.file.read_text(encoding="utf-8"))["items"]
    assert [i["title"] for i in items] == ["holiday.jpg", "holiday.webp"]  # newest first, no cancelled work
    assert items[0]["subtitle"] == "No longer there · Failed"
    assert "JPG → WEBP · 4.1 MB → 0.9 MB" in items[1]["subtitle"]
    assert items[1]["path"] == str(result) and items[1]["at"].endswith("Z")

    history.clear()
    assert json.loads(shared.file.read_text(encoding="utf-8"))["items"] == []
    assert shared.write([], False) and not shared.file.exists()
