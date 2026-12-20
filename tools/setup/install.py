"""The installer: one window, for the current user, without administrator rights.

TempestEdit-x.y.z-setup.exe [--silent] [--dir=FOLDER] [--with=start_menu,desktop,menu_on,send_to,look_for_updates]
"""

from __future__ import annotations

import os
import shutil
import sys
import threading
from pathlib import Path
from typing import Callable

import files
import window

CHOICES = (("start_menu", "Entry in the start menu", True),
           ("desktop", "Icon on the desktop", False),
           ("menu_on", "Menu of the right mouse button in Explorer (convert, compress, extract, pack)", True),
           ("send_to", "Entry in the menu “Send to”", False),
           ("look_for_updates", "Tell me about new versions (asks GitHub once a day, sends nothing about you)", False))


def install(folder: Path, wishes: list[str], step: Callable[[float], None]) -> None:
    files.unpack(files.bundled("package.zip"), folder, step)
    shutil.copyfile(files.bundled(files.REMOVER), folder / files.REMOVER)
    files.register(folder, files.bundled("version.txt").read_text(encoding="utf-8").strip())
    files.ask_program(folder, "--setup", *wishes)


def main() -> int:
    given = dict(entry.lstrip("-").partition("=")[::2] for entry in sys.argv[1:])
    folder = Path(given.get("dir") or files.usual_place())
    wishes = given["with"].split(",") if "with" in given else [name for name, _, on in CHOICES if on]
    if "silent" not in given:
        Installer(folder).run()
        return 0
    if files.running() or files.problem_with(folder):
        return 1
    install(folder, wishes, lambda _: None)
    return 0


class Installer(window.Window):
    def __init__(self, folder: Path) -> None:
        self.update = files.installed() is not None
        super().__init__("Update TempestEdit" if self.update else "Install TempestEdit")
        self.folder = self.entry("Folder", str(folder), None if self.update else self.choose)
        # After an update everything stays as it was chosen before, so nothing is asked.
        self.boxes = {} if self.update else {name: self.box(text, on) for name, text, on in CHOICES}
        self.line = self.text("Only for your user account. Administrator rights are not needed.")
        self.bar = self.progress()
        self.button = self.action("Update" if self.update else "Install", self.begin)

    def begin(self) -> None:
        folder = Path(os.path.normpath(self.folder.get().strip()))
        problem = "TempestEdit is running. Please close it first." if files.running() else files.problem_with(folder)
        if problem:
            self.line["text"] = problem
            return
        wishes = [name for name, box in self.boxes.items() if box.get()]
        self.button["state"] = "disabled"
        self.line["text"] = "Installing…"
        self.busy = True
        threading.Thread(target=self.work, args=(folder, wishes), daemon=True).start()

    def work(self, folder: Path, wishes: list[str]) -> None:
        try:
            install(folder, wishes, lambda part: self.later(lambda: self.bar.configure(value=part * 100)))
        except Exception as exc:
            text = f"It did not work: {exc}"
            self.later(lambda: self.done(text, "Try Again", self.begin))
        else:
            self.later(lambda: self.done("TempestEdit is installed.", "Start TempestEdit", lambda: self.start(folder)))

    def start(self, folder: Path) -> None:
        files.start(folder)
        self.root.destroy()


if __name__ == "__main__":
    sys.exit(main())
