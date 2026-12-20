"""Installs the finished build, updates it, starts it and removes it again. Only for the empty computers of GitHub Actions."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import winreg
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools" / "setup")]

import files  # noqa: E402
from tempestedit import __version__  # noqa: E402

SETUP = ROOT / "dist" / f"TempestEdit-{__version__}-setup.exe"
MENU = "Software\\Classes\\*\\shell\\TempestEdit"
DATA = Path(os.environ["APPDATA"])
LINKS = [DATA / "Microsoft/Windows/SendTo/TempestEdit.lnk", DATA / "Microsoft/Windows/Start Menu/Programs/TempestEdit.lnk"]


def exists(key: str) -> bool:
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CURRENT_USER, key))
        return True
    except OSError:
        return False


def run(program: Path, *arguments: str, code: int = 0) -> None:
    began = time.monotonic()
    result = subprocess.run([str(program), *arguments], timeout=600).returncode
    print(f"{program.name} {' '.join(arguments)}: {result}, {time.monotonic() - began:.0f} s", flush=True)
    assert result == code


def main() -> None:
    if os.environ.get("CI") != "true":
        sys.exit("This would change the menus of your own computer")
    place = files.usual_place()
    other = place / "mine.txt"
    run(SETUP, "--silent", "--with=start_menu,menu_on,send_to")
    assert files.installed() == place and exists(MENU) and all(link.is_file() for link in LINKS)
    assert str(place) in winreg.QueryValue(winreg.HKEY_CURRENT_USER, "Software\\Classes\\TempestEdit.Menu")
    other.write_text("not part of TempestEdit")

    run(SETUP, "--silent", "--with=")  # an update
    assert json.loads((DATA / "TempestEdit" / "settings.json").read_text(encoding="utf-8"))["menu_on"] and exists(MENU)

    program = subprocess.Popen([str(place / files.PROGRAM)])
    try:
        until = time.monotonic() + 60
        while not files.running() and time.monotonic() < until:
            time.sleep(0.5)
        time.sleep(5)
        assert program.poll() is None and files.running()
        run(SETUP, "--silent", code=1)  # not while it is running
        run(place / files.REMOVER, "--silent", code=1)
    finally:
        program.kill()
        program.wait(30)
    time.sleep(2)

    run(place / files.REMOVER, "--silent")
    time.sleep(2)
    assert not exists(MENU) and not exists("Software\\Classes\\TempestEdit.Menu") and not exists(files.KEY)
    assert not any(link.exists() for link in LINKS)
    left = [file for file in place.rglob("*")]
    assert left == [other], left
    assert (DATA / "TempestEdit" / "settings.json").is_file()  # only deleted if the user wants it
    print("The installer works")


if __name__ == "__main__":
    main()
