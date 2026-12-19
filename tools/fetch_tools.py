"""Puts FFmpeg into the `bin` folder of the project.

The app looks there first, and a finished build contains the same folder.
To update a tool, change its version and checksum. GitHub shows the checksum
(SHA-256) next to each file of a release.
"""

from __future__ import annotations

import hashlib
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "bin"

FFMPEG = "9.1"
# Address, checksum, and which files of the ZIP go where
DOWNLOADS = [
    (f"https://github.com/GyanD/codexffmpeg/releases/download/{FFMPEG}/"
     f"ffmpeg-{FFMPEG}-full_build-shared.zip",
     "d010a19b78d5eae62dca8d4c7f195acd56dae8ed6fb85f72821edd9437da2898",
     {"bin/ffmpeg.exe": "ffmpeg.exe", "bin/ffprobe.exe": "ffprobe.exe", "bin/*.dll": "",
      "LICENSE": "licenses/ffmpeg.txt", "README.txt": "licenses/ffmpeg-build.txt"}),
]
NOTICE = f"""TempestEdit uses this program. It is included unchanged.

FFmpeg {FFMPEG}, GNU General Public License 3, see ffmpeg.txt
  Windows build by Gyan Doshi: https://www.gyan.dev/ffmpeg/builds/
  Source code: https://ffmpeg.org/releases/ffmpeg-{FFMPEG}.tar.xz
  Included libraries and build options: see ffmpeg-build.txt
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


def main() -> None:
    notice = BIN / "licenses" / "README.txt"
    if notice.is_file() and notice.read_text(encoding="utf-8") == NOTICE:
        return  # written last, so everything is there
    print("      Downloading FFmpeg, about 90 MB...", flush=True)
    with tempfile.TemporaryDirectory(dir=ROOT, prefix=".bin-") as temp:
        fresh = Path(temp) / "bin"
        for number, (url, checksum, files) in enumerate(DOWNLOADS):
            archive = Path(temp) / f"{number}.zip"
            download(url, checksum, archive)
            unpack(archive, files, fresh)
        (fresh / "licenses" / "README.txt").write_text(NOTICE, encoding="utf-8")
        if BIN.exists():
            shutil.rmtree(BIN)
        fresh.rename(BIN)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit(f"FFmpeg could not be prepared: {exc}")
