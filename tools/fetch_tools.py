"""Puts FFmpeg and 7-Zip into the `bin` folder of the project.

The app looks there first, and a finished build contains the same folder.
To update a tool, change its version and checksum. GitHub shows the checksum
(SHA-256) next to each file of a release.
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "bin"

FFMPEG = "9.1"
SEVEN_ZIP = "26.06"
# Address, checksum, and which files of the ZIP or MSI go where
DOWNLOADS = [
    (f"https://github.com/GyanD/codexffmpeg/releases/download/{FFMPEG}/"
     f"ffmpeg-{FFMPEG}-full_build-shared.zip",
     "d010a19b78d5eae62dca8d4c7f195acd56dae8ed6fb85f72821edd9437da2898",
     {"bin/ffmpeg.exe": "ffmpeg.exe", "bin/ffprobe.exe": "ffprobe.exe", "bin/*.dll": "",
      "LICENSE": "licenses/ffmpeg.txt", "README.txt": "licenses/ffmpeg-build.txt"}),
    (f"https://github.com/ip7z/7zip/releases/download/{SEVEN_ZIP}/7z{SEVEN_ZIP.replace('.', '')}-x64.msi",
     "6dc822569e777d9a3ecd5ffcbc22b55600af87e6c5d9810a64e8566cf5a4af9f",
     {"7z.exe": "7z.exe", "7z.dll": "7z.dll", "License.txt": "licenses/7-zip.txt"}),
]
NOTICE = f"""TempestEdit uses these programs. They are included unchanged.

FFmpeg {FFMPEG}, GNU General Public License 3, see ffmpeg.txt
  Windows build by Gyan Doshi: https://www.gyan.dev/ffmpeg/builds/
  Source code: https://ffmpeg.org/releases/ffmpeg-{FFMPEG}.tar.xz
  Included libraries and build options: see ffmpeg-build.txt

7-Zip {SEVEN_ZIP}, GNU Lesser General Public License with a restriction for RAR, see 7-zip.txt
  Source code: https://github.com/ip7z/7zip/releases/tag/{SEVEN_ZIP}
"""


def download(url: str, checksum: str, target: Path) -> None:
    print(f"      {url.rsplit('/', 1)[-1]}", flush=True)
    digest = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=60) as answer, target.open("wb") as file:
        while block := answer.read(1 << 20):
            digest.update(block)
            file.write(block)
    if digest.hexdigest() != checksum:
        raise RuntimeError(f"{url} is damaged or was changed (wrong checksum)")


def unpack(archive: Path, files: dict[str, str], folder: Path) -> None:
    missing = set(files)
    with zipfile.ZipFile(archive) as content:
        for name in content.namelist():
            path = PurePosixPath(name)
            for pattern, target in files.items():
                # FFmpeg has everything in one folder named after its version.
                depth = len(path.parts) - pattern.count("/") - 1
                if path.match(pattern) and depth <= 1:
                    place = folder / (target or path.name)
                    place.parent.mkdir(parents=True, exist_ok=True)
                    with content.open(name) as source, place.open("wb") as file:
                        shutil.copyfileobj(source, file)
                    missing.discard(pattern)
    if missing:
        raise RuntimeError(f"{archive.name} does not contain {', '.join(sorted(missing))}")


def unpack_msi(package: Path, files: dict[str, str], folder: Path) -> None:
    """Windows unpacks these itself; nothing is installed."""
    place = package.with_suffix("")
    command = f'msiexec /a "{package}" /qn TARGETDIR="{place}"'
    subprocess.run(command, check=True, timeout=300)
    for name, target in files.items():
        found = next(place.rglob(name), None)
        if not found:
            raise RuntimeError(f"{package.name} does not contain {name}")
        (folder / target).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(found, folder / target)


def main() -> None:
    notice = BIN / "licenses" / "README.txt"
    if notice.is_file() and notice.read_text(encoding="utf-8") == NOTICE:
        return  # written last, so everything is there
    print("      Downloading FFmpeg and 7-Zip, about 90 MB...", flush=True)
    with tempfile.TemporaryDirectory(dir=ROOT, prefix=".bin-") as temp:
        fresh = Path(temp) / "bin"
        for number, (url, checksum, files) in enumerate(DOWNLOADS):
            archive = Path(temp) / f"{number}{Path(url).suffix}"
            download(url, checksum, archive)
            (unpack_msi if archive.suffix == ".msi" else unpack)(archive, files, fresh)
        (fresh / "licenses" / "README.txt").write_text(NOTICE, encoding="utf-8")
        if BIN.exists():
            shutil.rmtree(BIN)
        fresh.rename(BIN)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit(f"FFmpeg and 7-Zip could not be prepared: {exc}")
