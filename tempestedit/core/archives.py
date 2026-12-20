"""Archives: look inside, unpack, pack and convert."""

from __future__ import annotations

import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Callable, Iterable

from tempestedit.core.detect import ARCHIVE, SINGLE, TARS, FileInfo
from tempestedit.core.errors import ProcessingError
from tempestedit.system import sevenzip

Step = Callable[[float], None]
SOURCES = ("zip", "7z", "rar", "tar", *TARS, *SINGLE, "cab", "iso", "wim", "arj", "lzh")
TARGETS = ("zip", "7z", "tar", "tar.gz", "tar.bz2", "tar.xz", "gz", "bz2", "xz")  # what can be written
ONE_FILE = ("gz", "bz2", "xz")  # these contain a single file without a folder
PROTECTED = ("zip", "7z")
LEVELS = {"store": 0, "fast": 1, "normal": 5, "best": 9}
_TYPES = {"gz": "gzip", "bz2": "bzip2", "xz": "xz", "zip": "zip", "7z": "7z", "tar": "tar"}


@dataclass(frozen=True)
class Entry:
    path: str  # as 7-Zip writes it, with backslashes
    folder: bool
    size: int | None
    packed: int | None
    modified: str
    encrypted: bool
    link: str | None  # None: no link; empty: the target is unknown


def usable(info: FileInfo) -> bool:
    # The later parts of a split RAR are read together with the first one.
    later = re.search(r"\.part0*([2-9]|[1-9]\d+)\.rar$", info.path.name, re.IGNORECASE)
    return info.kind == ARCHIVE and info.format in SOURCES and not later


def title_of(file: Path) -> str:
    """The name of an archive without .tar.gz, .7z.001 or .part1.rar."""
    return re.sub(r"(\.(zip|7z|rar)(?=\.\d+$)|\.tar(?=\.\w+$)|\.part0*1(?=\.rar$))?\.[^.]*$", "", file.name,
                  flags=re.IGNORECASE) or file.name


def _part(step: Step, start: float, end: float) -> Step:
    return lambda value: step(start + (end - start) * value)


# Reading ----------------------------------------------------------------


def _number(text: str) -> int | None:
    return int(text) if text.isdecimal() else None


def _entries(output: str) -> tuple[dict[str, str], list[Entry]]:
    head, _, body = output.replace("\r\n", "\n").partition("\n----------\n")
    facts = dict(line.split(" = ", 1) for line in head.splitlines() if " = " in line)
    entries = []
    for block in re.split(r"\n\n(?=Path = )", body):
        values = dict(line.split(" = ", 1) if " = " in line else (line.removesuffix(" ="), "")
                      for line in block.splitlines() if " =" in line)
        if "Path" not in values:
            continue
        attributes = values.get("Attributes", "")
        link = values.get("Symbolic Link") or None
        if link is None and re.search(r"(^|\s)l[rwxsStT-]{9}|\bL\b", f"{attributes} {values.get('Mode', '')}"):
            link = ""
        entries.append(Entry(values["Path"], values.get("Folder") == "+" or attributes.startswith("D"),
                             _number(values.get("Size", "")), _number(values.get("Packed Size", "")),
                             values.get("Modified", "")[:16], values.get("Encrypted") == "+", link))
    return facts, entries


def read(source: Path, fmt: str, password: str = "", step: Step = lambda _: None) -> tuple[dict[str, str], list[Entry]]:
    """What is in an archive: facts about the archive, and its entries."""
    if fmt in TARS:
        return _entries(sevenzip.run(["l", "-slt", "-si", "-ttar"], step, source=["x", "-spd", str(source)]))
    return _entries(sevenzip.run(["l", "-slt", "-spd", str(source)], step, password))


def check(source: Path, password: str = "", step: Step = lambda _: None) -> None:
    """Read everything once and compare the checksums."""
    sevenzip.run(["t", "-spd", "-bso0", str(source)], step, password)


# Unpacking --------------------------------------------------------------


def _list_file(folder: Path, name: str, paths: Iterable[str]) -> Path:
    file = folder / name
    file.write_text("\n".join(paths) + "\n", encoding="utf-8")
    return file


def _copy_links(target: Path, links: list[Entry]) -> None:
    """Windows only lets administrators create links, so a linked file becomes a copy of it."""
    root = target.resolve()
    waiting = [entry for entry in links if entry.link]
    while waiting:
        left = []
        for entry in waiting:
            place = target.joinpath(*_safe_parts(entry.path))
            linked = Path(os.path.normpath(place.parent / (entry.link or "")))
            if linked.is_relative_to(target) and linked.resolve().is_relative_to(root) and linked.is_file():
                if not place.exists():
                    place.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(linked, place)
            else:
                left.append(entry)  # perhaps a link to a link
        if len(left) == len(waiting):
            return
        waiting = left


def _safe_parts(path: str) -> list[str]:
    return [re.sub(r'[<>:"|?*\x00-\x1f]', "_", part) for part in re.split(r"[\\/]", path) if part not in ("", ".", "..")]


def _unpack(source: Path, target: Path, folder: Path, step: Step, password: str, wanted: list[str]) -> None:
    entries = read(source, "", password)[1]
    if wanted:
        chosen = {path.replace("/", "\\") for path in wanted}
        entries = [entry for entry in entries if _inside(entry.path.replace("/", "\\"), chosen)]
        if not entries:
            raise ProcessingError("These files are not in the archive")
    needed = sum(entry.size or 0 for entry in entries)
    free = shutil.disk_usage(folder).free
    if needed > free:
        raise ProcessingError(f"Unpacked this needs {needed / 1e9:.1f} GB, but only {free / 1e9:.1f} GB are free")
    links = [entry for entry in entries if entry.link is not None]
    # -aou: names that only differ in capitals do not overwrite each other. -snz1: files from the internet stay marked.
    args = ["x", "-spd", "-aou", "-snz1", "-bso0", f"-o{target}", str(source)]
    if links:
        args.append(f"-x@{_list_file(folder, 'links.txt', (entry.path for entry in links))}")
    if wanted:
        args.append(f"@{_list_file(folder, 'wanted.txt', wanted)}")
    target.mkdir(exist_ok=True)
    sevenzip.run(args, step, password, space=folder)
    _copy_links(target, links)


def _inside(path: str, chosen: set[str]) -> bool:
    while path:
        if path in chosen:
            return True
        path = path.rpartition("\\")[0]
    return False


def _open_layer(source: Path, target: Path, folder: Path, step: Step) -> None:
    """Write the single file inside of a GZ, BZ2, XZ or ZST file to `target`."""
    place = folder / "layer"
    sevenzip.run(["x", "-spd", "-bso0", f"-o{place}", str(source)], step, space=folder)
    files = [file for file in place.rglob("*") if file.is_file()]
    if len(files) != 1:
        raise ProcessingError("The archive is damaged")
    files[0].replace(target)
    shutil.rmtree(place)


def unpack(source: Path, fmt: str, folder: Path, step: Step = lambda _: None, password: str = "",
           wanted: list[str] | None = None) -> Path:
    """Unpack into `folder` and return the result: a folder, or one file from formats that only contain one."""
    target = folder / "result"
    if fmt in SINGLE:
        target = folder / f"result{Path(source.stem).suffix}"
        _open_layer(source, target, folder, step)
        return target
    if fmt in TARS:
        inner = folder / "inner.tar"
        _open_layer(source, inner, folder, _part(step, 0, 0.5))
        _unpack(inner, target, folder, _part(step, 0.5, 1), "", wanted or [])
        inner.unlink()
    else:
        _unpack(source, target, folder, step, password, wanted or [])
    return target


def without_double_folder(result: Path, name: str) -> Path:
    """photos.zip often only contains a folder "photos". One of the two is enough."""
    if result.is_dir():
        children = list(result.iterdir())
        if len(children) == 1 and children[0].is_dir() and children[0].name.casefold() == name.casefold():
            return children[0]
    return result


# Packing ----------------------------------------------------------------


def contents(sources: list[Path], without: list[Path]) -> list[Path]:
    """All files that go into an archive."""
    left = set(without)
    files = []
    for source in sources:
        found = (file for file in source.rglob("*") if file.is_file()) if source.is_dir() else (source,)
        files += [file for file in found if file not in left]
    return files


def _different_names(sources: list[Path], folder: Path) -> list[Path]:
    """Files from different folders can have the same name; inside of an archive they need another one."""
    taken = {source.name.casefold() for source in sources}
    seen: set[str] = set()
    result = []
    for number, source in enumerate(sources):
        if source.name.casefold() not in seen:
            seen.add(source.name.casefold())
            result.append(source)
            continue
        if source.is_dir():
            raise ProcessingError(f"Two folders are called {source.name}. Pack them separately, or rename one")
        count = 2
        while (name := f"{source.stem} ({count}){source.suffix}").casefold() in taken:
            count += 1
        taken.add(name.casefold())
        place = folder / f"same {number}"
        place.mkdir()
        result.append(Path(shutil.copy2(source, place / name)))
    return result


def pack(sources: list[Path], fmt: str, folder: Path, name: str, step: Step = lambda _: None, level: str = "normal",
         password: str = "", hide_names: bool = False, part_size: int = 0, without: list[Path] | None = None) -> Path:
    """Write an archive into `folder`. Returns a folder if it has several parts. `part_size` is in bytes."""
    for source in sources:
        if not source.exists():
            raise ProcessingError(f"{source.name} was moved or deleted")
    if fmt in ONE_FILE:
        if len(sources) != 1 or sources[0].is_dir():
            raise ProcessingError(f"{fmt.upper()} can only contain a single file. Choose TAR.{fmt.upper()} instead")
        target = folder / f"result.{fmt}"
        _add(target, sources, folder, step, level)
        return target
    sources = _different_names(sources, folder)
    if fmt not in PROTECTED:
        inner = folder / "result.tar"
        _add(inner, sources, folder, _part(step, 0, 1 if fmt == "tar" else 0.4), level, without=without or [])
        return inner if fmt == "tar" else compress_tar(inner, fmt, folder, _part(step, 0.4, 1), level)
    if not part_size:
        target = folder / f"result.{fmt}"
        _add(target, sources, folder, step, level, password, hide_names, without=without or [])
        return target
    output = folder / "parts"
    output.mkdir()
    _add(output / f"{name}.{fmt}", sources, folder, step, level, password, hide_names, part_size, without or [])
    parts = list(output.iterdir())
    if len(parts) > 1:
        return output
    return parts[0].replace(folder / f"result.{fmt}")  # it was small enough


def compress_tar(source: Path, fmt: str, folder: Path, step: Step, level: str) -> Path:
    target = folder / f"packed.{fmt}"
    _add(target, [source], folder, step, level)
    source.unlink()
    return target


def _add(target: Path, sources: list[Path], folder: Path, step: Step, level: str, password: str = "",
         hide_names: bool = False, part_size: int = 0, without: list[Path] | None = None) -> None:
    kind = target.suffix[1:]
    args = ["a", f"-t{_TYPES[kind]}", "-spd", "-ssw", "-bso0"]
    if kind != "tar":
        args.append(f"-mx={LEVELS[level]}")
    if kind == "zip":
        args.append("-mcu=on")
    if password:
        args.append("-p")
        args += ["-mem=AES256"] if kind == "zip" else ["-mhe=on"] if hide_names else []
    if part_size:
        args.append(f"-v{part_size}b")
    left = [str(file.relative_to(source.parent)) for file in without or []
            for source in sources if source.is_dir() and file.is_relative_to(source)]
    if left:
        args.append(f"-x@{_list_file(folder, 'left out.txt', left)}")
    args += [str(target), f"@{_list_file(folder, 'sources.txt', map(str, sources))}"]
    sevenzip.run(args, step, password, twice=True, space=folder, strict=True)


def convert(source: Path, fmt: str, wanted: str, folder: Path, step: Step, level: str, password: str, new_password: str,
            hide_names: bool) -> Path:
    if fmt in TARS and wanted in (*TARS, "tar"):  # keeps links and permissions
        inner = folder / "result.tar"
        _open_layer(source, inner, folder, _part(step, 0, 0.4))
        return inner if wanted == "tar" else compress_tar(inner, wanted, folder, _part(step, 0.4, 1), level)
    if fmt == "tar" and wanted in TARS:
        target = folder / f"packed.{wanted}"
        _add(target, [source], folder, step, level)
        return target
    place = folder / "unpacked"
    place.mkdir()
    result = unpack(source, fmt, place, _part(step, 0, 0.4), password)
    if result.is_file():
        named = place / "file" / PurePosixPath(source.stem).name
        named.parent.mkdir()
        sources = [result.replace(named)]
    else:
        sources = sorted(result.iterdir())
    if not sources:
        raise ProcessingError("This archive is empty")
    return pack(sources, wanted, folder, "", _part(step, 0.4, 1), level, new_password, hide_names)
