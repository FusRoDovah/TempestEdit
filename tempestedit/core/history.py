"""The searchable processing history, stored in a small SQLite database."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

_COLUMNS = ("operation", "source", "output", "options", "in_format", "out_format",
            "finished", "before", "after", "status", "error")
_SEARCHED = ("source", "output", "operation", "in_format", "out_format", "status")


class History:
    def __init__(self, file: Path, limit: int = 5000) -> None:
        file.parent.mkdir(parents=True, exist_ok=True)
        self.limit = limit
        self._listeners: list[Callable[[], None]] = []
        self._lock = threading.Lock()
        self._db = sqlite3.connect(file, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._db:
            self._db.execute(
                "CREATE TABLE IF NOT EXISTS history (id INTEGER PRIMARY KEY AUTOINCREMENT,"
                " operation TEXT, source TEXT, output TEXT, options TEXT, in_format TEXT,"
                " out_format TEXT, finished REAL, before INTEGER, after INTEGER,"
                " status TEXT, error TEXT)")

    def add(self, *, operation: str, source: Path, output: Path | None, options: dict[str, Any],
            in_format: str, out_format: str, before: int, after: int | None, status: str,
            error: str = "") -> None:
        values = (operation, str(source), str(output or ""), json.dumps(options), in_format,
                  out_format, time.time(), before, after, status, error)
        with self._lock, self._db:
            self._db.execute(f"INSERT INTO history ({','.join(_COLUMNS)})"
                             f" VALUES ({','.join('?' * len(_COLUMNS))})", values)
            self._db.execute("DELETE FROM history WHERE id NOT IN"
                             " (SELECT id FROM history ORDER BY id DESC LIMIT ?)", (self.limit,))
        self._changed()

    def on_change(self, listener: Callable[[], None]) -> None:
        self._listeners.append(listener)

    def _changed(self) -> None:
        for listener in self._listeners:
            listener()

    def search(self, text: str = "", limit: int = 200) -> list[dict[str, Any]]:
        escaped = text.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        where = " OR ".join(f"{column} LIKE ? ESCAPE '\\'" for column in _SEARCHED)
        with self._lock:
            rows = self._db.execute(f"SELECT * FROM history WHERE {where} ORDER BY id DESC LIMIT ?",
                                    (*[f"%{escaped}%"] * len(_SEARCHED), limit)).fetchall()
        return [self._entry(row) for row in rows]

    def get(self, entry: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM history WHERE id = ?", (entry,)).fetchone()
        return self._entry(row) if row else None

    @staticmethod
    def _entry(row: sqlite3.Row) -> dict[str, Any]:
        return {**dict(row), "options": json.loads(row["options"])}

    def remove(self, entry: int) -> None:
        with self._lock, self._db:
            self._db.execute("DELETE FROM history WHERE id = ?", (entry,))
        self._changed()

    def clear(self) -> None:
        with self._lock, self._db:
            self._db.execute("DELETE FROM history")
        self._changed()
