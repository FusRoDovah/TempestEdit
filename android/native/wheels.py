"""Packs what build.sh has built as Python wheels: wheels.py <abi> <work folder> <ndk>."""

from __future__ import annotations

import base64
import hashlib
import io
import subprocess
import sys
import urllib.request
import tarfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "wheels"
PDFIUM = "pypdfium2", "5.15.2"  # PyPI has it for phones only; the emulator needs another one
PDFIUM_BUILD = "8152"  # nearest build that is offered


def versions() -> dict[str, str]:
    lines = (line.split() for line in (HERE / "versions.txt").read_text("utf-8").splitlines() if line and line[0] != "#")
    return {name: version for name, version, _ in lines}


def write(name: str, version: str, tag: str, files: dict[str, bytes], requires: tuple[str, ...] = ()) -> None:
    info = f"{name}-{version}.dist-info"
    files[f"{info}/METADATA"] = "\n".join(
        ["Metadata-Version: 2.1", f"Name: {name.replace('_', '-')}", f"Version: {version}", *(f"Requires-Dist: {r}" for r in requires), ""]).encode()
    files[f"{info}/WHEEL"] = f"Wheel-Version: 1.0\nGenerator: tempestedit\nRoot-Is-Purelib: false\nTag: {tag}\n".encode()
    record = "".join(f"{path},sha256={base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b'=').decode()},{len(data)}\n"
                     for path, data in files.items()) + f"{info}/RECORD,,\n"
    files[f"{info}/RECORD"] = record.encode()
    OUT.mkdir(exist_ok=True)
    target = OUT / f"{name}-{version}-{tag}.whl"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as wheel:
        for path, data in files.items():
            wheel.writestr(zipfile.ZipInfo(path, (2026, 1, 1, 0, 0, 0)), data, zipfile.ZIP_DEFLATED)
    print(f"{target.name}  {target.stat().st_size / 1e6:.1f} MB")


def main() -> None:
    abi, work, ndk = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
    known = versions()
    strip = next(ndk.glob("toolchains/llvm/prebuilt/*/bin/llvm-strip.exe"))
    platform = f"android_26_{abi.replace('-', '_')}"
    tag = f"cp313-cp313-{platform}"

    def built(file: str, folder: str) -> bytes:
        target = work / "build" / abi / f"stripped-{file}"
        source = next(entry for entry in (work / "build" / abi / folder).glob(f"{file}*") if entry.suffix in (".so", ".pyd"))
        subprocess.run([strip, "--strip-unneeded", "-o", target, source], check=True)
        return target.read_bytes()

    def package(folder: Path, name: str) -> dict[str, bytes]:
        return {f"{name}/{file.relative_to(folder).as_posix()}": file.read_bytes() for file in sorted(folder.rglob("*"))
                if file.is_file() and file.suffix in (".py", ".pyi", ".typed", ".json")}

    pillow = package(work / "src/pillow/src/PIL", "PIL")
    for part in ("_imaging", "_imagingft", "_imagingcms", "_imagingmath", "_imagingmorph", "_webp", "_avif"):
        pillow[f"PIL/{part}.so"] = built(part + ".", "modules")
    pillow["pillow-licenses/LICENSE"] = (work / "src/pillow/LICENSE").read_bytes()
    write("pillow", known["pillow"], tag, pillow)

    heif = package(work / "src/pillow_heif/pillow_heif", "pillow_heif")
    heif["_pillow_heif.so"] = built("_pillow_heif", "modules")
    write("pillow_heif", known["pillow_heif"], tag, heif, ("pillow",))

    pikepdf = package(work / "src/pikepdf/src/pikepdf", "pikepdf")
    pikepdf["pikepdf/_core.so"] = built("_core", "core")
    write("pikepdf", known["pikepdf"], tag, pikepdf, ("pillow", "lxml", "packaging"))

    if abi == "x86_64":
        phone = next((work / "dl").glob(f"{PDFIUM[0]}-{PDFIUM[1]}-*arm64_v8a.whl"))
        address = f"https://github.com/bblanchon/pdfium-binaries/releases/download/chromium%2F{PDFIUM_BUILD}/pdfium-android-x64.tgz"
        with tarfile.open(fileobj=io.BytesIO(urllib.request.urlopen(address).read())) as packed:
            library = packed.extractfile("lib/libpdfium.so").read()  # type: ignore[union-attr]
        with zipfile.ZipFile(phone) as wheel:
            files = {name: wheel.read(name) for name in wheel.namelist() if ".dist-info" not in name and not name.startswith("pypdfium2_cli/")}
        files["pypdfium2_raw/libpdfium.so"] = library
        write(*PDFIUM, f"py3-none-{platform}", files)


main()
