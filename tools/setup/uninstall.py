"""Takes TempestEdit away again. Uninstall.exe [--silent] (silent keeps settings and history)"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import threading
from pathlib import Path

import files
import window


def uninstall(folder: Path, everything: bool) -> None:
    files.ask_program(folder, "--cleanup")
    files.delete_listed(folder, keep=files.REMOVER)
    files.forget()
    if everything:
        for place in files.data_folders():
            shutil.rmtree(place, ignore_errors=True)
    # A running program cannot be deleted, but moved. Windows tidies up the folder for temporary files.
    remover = folder / files.REMOVER
    try:
        os.replace(remover, Path(tempfile.mkdtemp(prefix="TempestEdit-removed-")) / files.REMOVER)
        folder.rmdir()
    except OSError:
        pass  # on another drive, or other files are in the folder: only this small file stays


def main() -> int:
    folder = Path(sys.executable).parent
    if not (folder / files.LIST).is_file():
        return 1
    if "--silent" not in sys.argv[1:]:
        Remover(folder).run()
        return 0
    if files.running():
        return 1
    uninstall(folder, False)
    return 0


class Remover(window.Window):
    def __init__(self, folder: Path) -> None:
        super().__init__("Uninstall TempestEdit")
        self.place = folder
        self.text("Files you made with TempestEdit are kept in any case.")
        self.everything = self.box("Also delete settings, presets, history and downloaded helper programs", False)
        self.line = self.text("")
        self.button = self.action("Uninstall", self.begin)

    def begin(self) -> None:
        if files.running():
            self.line["text"] = "TempestEdit is running. Please close it first."
            return
        self.button["state"] = "disabled"
        self.line["text"] = "Removing…"
        self.busy = True
        threading.Thread(target=self.work, args=(self.everything.get(),), daemon=True).start()

    def work(self, everything: bool) -> None:
        try:
            uninstall(self.place, everything)
        except Exception as exc:
            text = f"It did not work: {exc}"
            self.later(lambda: self.done(text, "Try Again", self.begin))
        else:
            self.later(lambda: self.done("TempestEdit was removed.", "Close", self.root.destroy))


if __name__ == "__main__":
    sys.exit(main())
