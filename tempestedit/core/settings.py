"""User settings: defaults, validation and persistence."""

from __future__ import annotations

import threading
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path
from typing import Any, Callable

from tempestedit.core import paths

CHOICES: dict[str, tuple[str, ...]] = {
    "output_mode": ("folder", "beside"),
    "menu_output": ("beside", "folder"),
    "image_format": ("webp", "png", "jpg", "avif"),
    "look": ("classic", "tempest"),
}
RANGES = {"parallel": (1, 8), "image_quality": (10, 100), "history_limit": (100, 50_000)}


@dataclass(frozen=True)
class Settings:
    output_dir: str = "~/Documents/TempestEdit"
    output_mode: str = "folder"
    parallel: int = 3
    image_format: str = "webp"
    image_quality: int = 85
    keep_metadata: bool = True
    history_limit: int = 5000
    temp_dir: str = ""  # empty: the usual place
    look_for_updates: bool = False  # asks GitHub once a day
    send_to: bool = False  # an entry in the menu "Send to" of Windows
    # The menu of Windows Explorer
    menu_on: bool = False
    menu_output: str = "beside"
    menu_convert: bool = True
    menu_compress: bool = True
    menu_tools: bool = True
    menu_archive: bool = True
    look: str = "classic"  # or "tempest": the shared Tempest theme
    theme_art: bool = True  # the Tempest theme's animated background art, when it has one
    home_share: bool = True  # recent file work for TempestHome (system/shared.py)


def validate(key: str, value: Any) -> Any:
    """Return the cleaned value or raise ValueError."""
    if key not in {f.name for f in fields(Settings)}:
        raise ValueError(f"Unknown setting: {key}")
    if isinstance(getattr(Settings(), key), bool):
        if not isinstance(value, bool):
            raise ValueError(f"{key} must be on or off")
        return value
    if key in RANGES:
        low, high = RANGES[key]
        return max(low, min(high, int(value)))
    if key in CHOICES:
        if value not in CHOICES[key]:
            raise ValueError(f"Unsupported value for {key}: {value}")
        return value
    value = str(value).strip()
    if key == "temp_dir" and not value:
        return value
    if not paths.expand(value).is_absolute():
        raise ValueError("Please enter a full folder path")
    return value


class SettingsStore:
    """Thread-safe settings holder that saves every change."""

    def __init__(self, file: Path) -> None:
        self._file = file
        self._lock = threading.Lock()
        self._listeners: list[Callable[[Settings], None]] = []
        current: dict[str, Any] = {}
        stored = paths.read_json(file)
        for key, value in (stored.items() if isinstance(stored, dict) else ()):
            try:
                current[key] = validate(key, value)
            except (ValueError, TypeError):
                continue  # an outdated or damaged entry falls back to its default
        self._current = Settings(**current)

    def get(self) -> Settings:
        return self._current

    def set(self, key: str, value: Any) -> Settings:
        value = validate(key, value)
        with self._lock:
            self._current = replace(self._current, **{key: value})
            paths.write_json(self._file, asdict(self._current))
        for listener in self._listeners:
            listener(self._current)
        return self._current

    def subscribe(self, listener: Callable[[Settings], None]) -> None:
        self._listeners.append(listener)
