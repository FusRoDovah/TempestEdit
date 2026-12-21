"""Builds the release: a folder with TempestEdit.exe that needs no Python, packed as a ZIP file,
and an installer.

Run from anywhere:  .venv\\Scripts\\python tools\\build.py
"""

from __future__ import annotations

import re
import shutil
import tempfile
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

import PyInstaller.__main__  # noqa: E402
from tempest_themes import data_dir  # noqa: E402

import fetch_tools  # noqa: E402
from tempestedit import __version__  # noqa: E402


def copy_licenses(folder: Path) -> None:
    """The licence texts of all Python packages that the program contains."""
    waiting = re.findall(r"^[\w.-]+", (ROOT / "requirements.txt").read_text(encoding="utf-8"), re.MULTILINE)
    done = {"pyinstaller"}
    for name in waiting:  # grows while it is walked through
        plain = re.sub(r"[-_.]+", "-", name).lower()
        if plain in done:
            continue
        done.add(plain)
        try:
            package = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            continue  # only needed on other systems
        waiting += [re.match(r"[\w.-]+", entry)[0] for entry in package.requires or [] if "extra ==" not in entry]
        for file in package.files or []:
            named = any(re.match(r"(.*licen[sc]es?|copying|notice|authors)", part, re.IGNORECASE) for part in file.parts)
            if named and file.suffix not in (".py", ".pyc"):
                target = folder / name / "-".join(file.parts[1:])
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(file.locate(), target)
    texts = [file for file in Path(sys.base_prefix).glob("LICENSE*") if file.is_file()]
    shutil.copy2(texts[0], folder / "Python.txt")


def build_installer(package: Path, icon: Path, dist: Path) -> None:
    """Two small programs: the uninstaller, and the installer that contains it and the ZIP file."""
    source = ROOT / "tools" / "setup"
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as temp:
        folder = Path(temp)

        def build(script: str, name: str, place: Path, *more: Path) -> None:
            data = [part for file in (icon, *more) for part in ("--add-data", f"{file};.")]
            PyInstaller.__main__.run([
                str(source / script), "--name", name, "--onefile", "--windowed", "--noconfirm", "--paths", str(source), "--icon", str(icon), *data,
                "--distpath", str(place), "--workpath", str(folder / "work"), "--specpath", str(folder)])

        build("uninstall.py", "Uninstall", folder)
        (folder / "version.txt").write_text(__version__, encoding="utf-8")
        shutil.copyfile(package, folder / "package.zip")
        name = f"TempestEdit-{__version__}-setup"
        build("install.py", name, dist, folder / "package.zip", folder / "Uninstall.exe", folder / "version.txt")
    print(f"{dist / name}.exe: {(dist / f'{name}.exe').stat().st_size / 1e6:.0f} MB")


def main() -> None:
    fetch_tools.main()
    dist = ROOT / "dist"
    start = ROOT / "build" / "start.py"
    start.parent.mkdir(exist_ok=True)
    start.write_text("from tempestedit.start import main\n\nmain()\n", encoding="utf-8")
    ui = ROOT / "tempestedit" / "ui"
    PyInstaller.__main__.run([
        str(start), "--name", "TempestEdit", "--windowed", "--noconfirm", "--clean",
        "--paths", str(ROOT), "--icon", str(ui / "icon.ico"), "--add-data", f"{ui};tempestedit/ui",
        *[part for name in ("web", "fonts", "motifs") for part in ("--add-data", f"{data_dir() / name};tempestedit/ui/tt/{name}")],
        "--collect-data", "tempest_themes",  # its built-in themes, for when no shared theme folder exists yet
        "--add-data", f"{ROOT / 'tempestedit' / 'system' / 'office_worker.py'};tempestedit/system",
        "--hidden-import", "tempestedit.app", "--collect-all", "pypdfium2_raw", "--collect-all", "pypdfium2", "--collect-submodules", "fontTools.ttLib.tables", "--collect-all", "winrt", "--collect-all", "rawpy", "--collect-all", "resvg_py", "--collect-all", "pillow_heif", "--collect-all", "pillow_jxl", "--exclude-module", "onnxruntime.transformers", "--exclude-module", "onnxruntime.quantization", "--exclude-module", "onnxruntime.tools", "--exclude-module", "sympy", "--exclude-module", "tkinter",
        "--distpath", str(dist), "--workpath", str(ROOT / "build"), "--specpath", str(ROOT / "build")])
    folder = dist / "TempestEdit"
    shutil.copytree(ROOT / "bin", folder / "bin")
    copy_licenses(folder / "licenses")
    for name in ("LICENSE", "README.md"):
        shutil.copy2(ROOT / name, folder / name)
    target = dist / f"TempestEdit-{__version__}-windows-x64"
    shutil.make_archive(str(target), "zip", dist, "TempestEdit")
    print(f"{target}.zip: {target.with_name(target.name + '.zip').stat().st_size / 1e6:.0f} MB")
    build_installer(target.with_name(target.name + ".zip"), ui / "icon.ico", dist)


if __name__ == "__main__":
    main()
