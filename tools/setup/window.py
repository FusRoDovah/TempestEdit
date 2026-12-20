"""The look of the installer and the uninstaller."""

from __future__ import annotations

import ctypes
import queue
import tkinter as tk
from tkinter import filedialog, ttk
from typing import Callable

import files

BACK, CARD, TEXT, SOFT, ACCENT = "#080f11", "#151d1f", "#dde4e6", "#9aa5a8", "#00e5ff"


class Window:
    def __init__(self, title: str) -> None:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        self.root = root = tk.Tk()
        self.busy = False
        self._waiting: queue.Queue[Callable[[], None]] = queue.Queue()  # only the main thread may touch the window
        root.title(title)
        root.configure(bg=BACK, padx=28, pady=24)
        root.resizable(False, False)
        root.iconbitmap(str(files.bundled("icon.ico")))
        root.protocol("WM_DELETE_WINDOW", lambda: None if self.busy else root.destroy())
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("TProgressbar", background=ACCENT, troughcolor=CARD, bordercolor=CARD, lightcolor=ACCENT, darkcolor=ACCENT)
        tk.Label(root, text=title, bg=BACK, fg=TEXT, font=("Segoe UI Semibold", 18), anchor="w").pack(fill="x", pady=(0, 14))

    def run(self) -> None:
        self._look()
        self.root.mainloop()

    def _look(self) -> None:
        while not self._waiting.empty():
            self._waiting.get()()
        self.root.after(50, self._look)

    def later(self, action: Callable[[], None]) -> None:
        self._waiting.put(action)

    def text(self, text: str) -> tk.Label:
        label = tk.Label(self.root, text=text, bg=BACK, fg=SOFT, font=("Segoe UI", 10), anchor="w", justify="left", wraplength=620)
        label.pack(fill="x", pady=4)
        return label

    def entry(self, text: str, value: str, choose: Callable[[], None] | None) -> tk.Entry:
        self.text(text)
        row = tk.Frame(self.root, bg=BACK)
        row.pack(fill="x", pady=(0, 10))
        field = tk.Entry(row, bg=CARD, fg=TEXT, insertbackground=TEXT, disabledbackground=CARD, disabledforeground=SOFT, relief="flat",
                         font=("Segoe UI", 10), width=62)
        field.insert(0, value)
        field.pack(side="left", fill="x", expand=True, ipady=7)
        if choose:
            self._button(row, "Choose…", choose, False).pack(side="left", padx=(8, 0))
        else:
            field["state"] = "disabled"
        return field

    def choose(self) -> None:
        chosen = filedialog.askdirectory(parent=self.root, title="Folder for TempestEdit")
        if chosen:
            self.folder.delete(0, "end")
            self.folder.insert(0, chosen.replace("/", "\\").rstrip("\\") + "\\" + files.NAME)

    def box(self, text: str, on: bool) -> tk.BooleanVar:
        value = tk.BooleanVar(self.root, on)
        tk.Checkbutton(self.root, text=text, variable=value, bg=BACK, fg=TEXT, selectcolor=CARD, activebackground=BACK, activeforeground=TEXT,
                       font=("Segoe UI", 10), anchor="w", bd=0, highlightthickness=0).pack(fill="x", pady=2)
        return value

    def progress(self) -> ttk.Progressbar:
        bar = ttk.Progressbar(self.root, maximum=100)
        bar.pack(fill="x", pady=10)
        return bar

    def _button(self, parent: tk.Misc, text: str, command: Callable[[], None], primary: bool) -> tk.Button:
        return tk.Button(parent, text=text, command=command, relief="flat", bd=0, padx=20, pady=7, cursor="hand2", font=("Segoe UI Semibold", 10),
                         bg=ACCENT if primary else CARD, fg=BACK if primary else TEXT, activebackground=ACCENT, activeforeground=BACK,
                         disabledforeground=SOFT)

    def action(self, text: str, command: Callable[[], None]) -> tk.Button:
        button = self._button(self.root, text, command, True)
        button.pack(anchor="e", pady=(8, 0))
        return button

    def done(self, text: str, button: str, command: Callable[[], None]) -> None:
        self.busy = False
        self.line["text"] = text
        self.button.configure(text=button, command=command, state="normal")
