"""Application folders, output names and small file helpers."""

from __future__ import annotations

import json
import os
import shutil
import sys
from functools import cache
from pathlib import Path

from tempestedit import APP_NAME
from tempestedit.system import phone


def _root(variable: str) -> Path:
    override = os.environ.get("TEMPESTEDIT_HOME")
    if override:
        return Path(override)
    return Path(os.environ.get(variable) or Path.home()) / APP_NAME


def config_dir() -> Path:
    return _root("APPDATA")


def local_dir() -> Path:
    """For things that belong to this computer."""
    return _root("LOCALAPPDATA")


@cache
def _chosen_temp(config: Path) -> Path | None:
    """The folder for temporary files in the settings. A change counts from the next start, because files may be in use."""
    stored = read_json(config / "settings.json")
    given = stored.get("temp_dir") if isinstance(stored, dict) else None
    if not isinstance(given, str) or not given or not expand(given).is_absolute():
        return None
    # A folder of its own: everything in it is deleted when the program ends.
    folder = expand(given) / f"{APP_NAME} temporary files"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        return folder
    except OSError:
        return None  # the drive is not connected


def temp_dir() -> Path:
    return _chosen_temp(config_dir()) or local_dir() / "temp"


def resource(*parts: str) -> Path:
    """Path of a file shipped with the application."""
    base = Path(getattr(sys, "_MEIPASS", "")) / "tempestedit" if getattr(sys, "frozen", False) \
        else Path(__file__).resolve().parent.parent
    return base.joinpath(*parts)


def expand(path: str) -> Path:
    return Path(os.path.expandvars(os.path.expanduser(path.strip())))


def claim(folder: Path, stem: str, suffix: str) -> Path:
    """Reserve a free file name in `folder`, so that nothing is ever overwritten.

    The empty file created here keeps parallel jobs from picking the same name.
    """
    folder.mkdir(parents=True, exist_ok=True)
    number = 0
    while True:
        target = folder / (f"{stem} ({number}){suffix}" if number else f"{stem}{suffix}")
        try:
            target.open("xb").close()
            return target
        except FileExistsError:
            number += 1


def _carry(work: Path, target: Path) -> None:
    """Move a folder, also to another drive."""
    if not phone.ACTIVE:
        shutil.move(work, target)
        return
    # Android's shared storage refuses the times and rights that shutil.move also wants to copy.
    target.mkdir()
    for part in sorted(work.rglob("*")):
        place = target / part.relative_to(work)
        if part.is_dir():
            place.mkdir()
        else:
            shutil.copyfile(part, place)
    shutil.rmtree(work, ignore_errors=True)


def _publish_folder(work: Path, folder: Path, name: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    staged = folder / f".{work.parent.name}.part"
    try:
        _carry(work, staged)  # may cross drives, so it is not atomic
        number = 0
        while True:
            target = folder / (f"{name} ({number})" if number else name)
            number += 1
            if target.exists():
                continue
            try:
                return staged.rename(target)
            except OSError:
                if not target.exists():
                    raise
    except BaseException:
        shutil.rmtree(staged, ignore_errors=True)
        raise


def publish(work: Path, folder: Path, stem: str) -> Path:
    """Move a finished file or folder to its final place under a free name."""
    if work.is_dir():
        return _publish_folder(work, folder, stem)
    suffix = ".tar" * (Path(work.stem).suffix == ".tar") + work.suffix
    target = claim(folder, stem, suffix)
    staged = target.with_name(f".{work.parent.name}{suffix}.part")
    try:
        shutil.move(work, staged)  # may cross drives, so it is not atomic
        os.replace(staged, target)
    except BaseException:
        staged.unlink(missing_ok=True)
        target.unlink(missing_ok=True)
        raise
    return target


def size(path: Path) -> int:
    return folder_size(path) if path.is_dir() else path.stat().st_size


def folder_size(folder: Path) -> int:
    total = 0
    for file in folder.rglob("*"):
        try:
            total += file.stat().st_size if file.is_file() else 0
        except OSError:
            continue
    return total


def clear_folder(folder: Path) -> None:
    if folder.is_dir():
        for child in folder.iterdir():
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
            else:
                child.unlink(missing_ok=True)


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_suffix(".tmp")
    staged.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(staged, path)


def read_json(path: Path) -> object | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
