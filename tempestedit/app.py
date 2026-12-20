"""Starts TempestEdit: builds the parts, connects them and opens the window."""

from __future__ import annotations

import ctypes
import logging
import mimetypes
import sys
from logging.handlers import RotatingFileHandler

from tempestedit import APP_NAME
from tempestedit.core import media, paths
from tempestedit.system import calibre, office, sevenzip

log = logging.getLogger("tempestedit")


def _setup_logging() -> None:
    folder = paths.config_dir()
    folder.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(folder / "tempestedit.log", maxBytes=1_000_000, backupCount=2,
                                  encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.WARNING, handlers=[handler])
    log.setLevel(logging.INFO)


def main() -> None:
    from tempestedit.system import single_instance
    if not single_instance.acquire():
        return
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

    from tempestedit.bridge import Bridge
    from tempestedit.core.history import History
    from tempestedit.core.jobs import JobEngine
    from tempestedit.core.settings import SettingsStore

    settings = SettingsStore(paths.config_dir() / "settings.json")
    history = History(paths.config_dir() / "history.db", settings.get().history_limit)
    settings.subscribe(lambda current: setattr(history, "limit", current.history_limit))
    engine = JobEngine(settings, history, paths.temp_dir() / "jobs",
                       on_settled=lambda job: bridge._job_settled(job))
    bridge = Bridge(engine, settings, history, paths.temp_dir() / "preview")
    window = webview.create_window(
        APP_NAME, str(paths.resource("ui", "index.html")), js_api=bridge,
        width=1440, height=960, min_size=(1060, 680), background_color="#080F11",
    )
    bridge._attach(window)
    log.info("Started")
    webview.start(icon=str(paths.resource("ui", "icon.ico")), private_mode=True)
    engine.shutdown()
    media.stop_all()
    office.stop_all()
    calibre.stop_all()
    sevenzip.stop_all()
    paths.clear_folder(paths.temp_dir())
    log.info("Closed")
