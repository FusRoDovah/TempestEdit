"""Builds the parts of TempestEdit, connects them and opens the windows."""

from __future__ import annotations

import ctypes
import logging
import mimetypes
import subprocess
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from tempestedit import APP_NAME, handoff, menu
from tempestedit.bridge import Bridge, ProgressBridge, inspect
from tempestedit.core import media, paths
from tempestedit.core.errors import ProcessingError, describe
from tempestedit.core.history import History
from tempestedit.core.jobs import JobEngine
from tempestedit.core.presets import Presets
from tempestedit.core.settings import SettingsStore
from tempestedit.system import calibre, explorer, inpaint, office, sevenzip, shortcuts, single_instance
from tempestedit.system.shared import Shared

log = logging.getLogger("tempestedit")


def _setup_logging() -> None:
    folder = paths.config_dir()
    folder.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(folder / "tempestedit.log", maxBytes=1_000_000, backupCount=2,
                                  encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.WARNING, handlers=[handler])
    log.setLevel(logging.INFO)


class Desk:
    """The windows, and who gets what Explorer and other copies of the app ask for."""

    def __init__(self) -> None:
        self.settings = SettingsStore(paths.config_dir() / "settings.json")
        history = History(paths.config_dir() / "history.db", self.settings.get().history_limit)
        self.settings.subscribe(lambda current: setattr(history, "limit", current.history_limit))
        self.engine = JobEngine(self.settings, history, paths.temp_dir() / "jobs", on_settled=lambda job: self.bridge._job_settled(job))
        self.bridge = Bridge(self.engine, self.settings, history, paths.temp_dir() / "preview",
                             Presets(paths.config_dir() / "presets.json"))
        self.progress = ProgressBridge(self.engine, self.open_main)
        self._lock = threading.RLock()
        self._closing = threading.Event()
        self._history = history
        self._shared = Shared(self.bridge._themes.store.root)
        self._share_lock = threading.Lock()
        history.on_change(self.share)
        self.settings.subscribe(lambda _current: self.share())
        self.share()

    def share(self) -> None:
        """Brings what TempestHome may show up to date (system/shared.py)."""
        try:
            with self._share_lock:
                self._shared.write(self._shared.items(self._history), self.settings.get().home_share)
        except Exception:  # noqa: BLE001 - never stops the work itself
            log.warning("The file for TempestHome could not be updated", exc_info=True)

    def open_main(self) -> None:
        import webview
        with self._lock:
            window = self.bridge._window
            if window:
                window.restore()
                window.show()
                return
            window = webview.create_window(
                APP_NAME, str(paths.resource("ui", "index.html")), js_api=self.bridge,
                width=1440, height=960, min_size=(1060, 680), background_color="#080F11")
            self.bridge._attach(window)

    def _open_progress(self) -> None:
        import webview
        with self._lock:
            if not self.progress._window:
                self.progress._attach(webview.create_window(
                    f"{APP_NAME} · Progress", str(paths.resource("ui", "progress.html")), js_api=self.progress,
                    width=480, height=250, resizable=False, background_color="#080F11"))

    def handle(self, wishes: list[tuple[str, list[str]]]) -> None:
        for action, files in wishes:
            try:
                if handoff.is_loud(action):
                    self.open_main()
                    if files:
                        self.bridge._push("files", **inspect(files), page=action.partition(":")[2] or "home")
                    continue
                problems = menu.run(self.engine, action, files, self.settings.get().menu_output == "beside")
            except Exception as exc:
                log.info("%s failed", action, exc_info=True)
                problems = [describe(exc)]
            if self.bridge._window:
                for problem in problems:
                    self.bridge._push("error", text=problem)
            else:
                self.progress._problems += problems
                self._open_progress()

    def watch(self) -> None:
        """Wait for wishes of copies that were started later."""
        while not self._closing.wait(0.3):
            if handoff.waiting():
                wishes = handoff.take()
                if self._closing.is_set():  # too late: the next copy does it
                    for action, files in wishes:
                        handoff.send(action, files)
                    return
                self.handle(wishes)

    def close(self) -> None:
        self._closing.set()
        self.bridge._themes.close()
        self.bridge._recorder.close()
        self.engine.shutdown()


def _start_again() -> None:
    """Something new arrived while this copy was ending."""
    command = [sys.executable] if getattr(sys, "frozen", False) \
        else [sys.executable, str(Path(__file__).with_name("__main__.py"))]
    subprocess.Popen([*command, "--pending"])


def patient_server() -> None:
    """Lets more requests wait at the local server that pywebview shows the page with.

    The page loads about 60 files at once. With the standard of 5 waiting connections Windows
    refuses some of them on a cold start, and the window stays empty.
    """
    from wsgiref.simple_server import WSGIServer
    WSGIServer.request_queue_size = 128


def main() -> None:
    """Runs until the last window is closed. Only one copy may get here, see start.py."""
    _setup_logging()
    # Windowed programs have no console, but some libraries print anyway.
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open("NUL", "w", encoding="utf-8"))
    # The registry of some Windows systems maps .js to text/plain, which
    # browsers refuse for modules.
    mimetypes.add_type("text/javascript", ".js")
    mimetypes.add_type("font/woff2", ".woff2")
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_NAME)

    import webview

    from tempestedit.system.themes import prepare_page_files
    try:
        prepare_page_files(paths.resource("ui"))
    except OSError:
        log.warning("The theme files could not be copied next to the page", exc_info=True)
    desk = Desk()
    handoff.clear_old()
    desk.handle(handoff.take() or [(handoff.OPEN, [])])
    threading.Thread(target=_refresh_menu, args=(desk.settings,), daemon=True).start()
    watcher = threading.Thread(target=desk.watch, daemon=True)
    log.info("Started")
    patient_server()
    options: dict[str, Any] = {"icon": str(paths.resource("ui", "icon.ico")), "private_mode": True}
    webview.start(watcher.start, **options)
    desk.close()
    media.stop_all()
    office.stop_all()
    calibre.stop_all()
    inpaint.installer.close()
    sevenzip.stop_all()
    paths.clear_folder(paths.temp_dir())
    watcher.join(3)
    log.info("Closed")
    single_instance.release()
    if handoff.waiting():
        _start_again()


def _refresh_menu(settings: SettingsStore) -> None:
    """The entries in Explorer contain the place of the program, which may have been moved."""
    try:
        explorer.apply(settings.get())
        if settings.get().send_to:
            shortcuts.add(shortcuts.SEND_TO)
    except (OSError, ProcessingError, subprocess.SubprocessError):
        log.warning("The menu of Explorer could not be updated", exc_info=True)
