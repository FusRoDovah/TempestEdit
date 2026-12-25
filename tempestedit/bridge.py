"""The functions the user interface can call (window.pywebview.api.*)."""

from __future__ import annotations

import functools
import logging
import os
import subprocess
import threading
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Callable

from tempestedit import __version__, conversions, operations
from tempestedit.core import archives, documents, ebooks, gif_facts, media, paths, pdf, pdf_form, pdf_text, previews
from tempestedit.core.detect import detect
from tempestedit.core.errors import Cancelled, ProcessingError, describe
from tempestedit.core.history import History
from tempestedit.core.jobs import DONE, CANCELLED, Job, JobEngine
from tempestedit.core.player import Player
from tempestedit.core.presets import Presets
from tempestedit.operations import pdf_info, pdf_ocr, video
from tempestedit.core.settings import CHOICES, RANGES, SettingsStore
from tempestedit.system.themes import Themes
from tempestedit.system import calibre, fonts, inpaint, ocr, office, phone, sevenzip, update

if not phone.ACTIVE:
    from tempestedit.system import explorer, recorder, shortcuts, sound

log = logging.getLogger(__name__)

MAX_IMPORT = 5000
MAX_LISTED = 30_000
_ENGINES = {"office": office, "calibre": calibre, "lama": inpaint}
_TYPES = {
    "image": ("Images (*.png;*.jpg;*.jpeg;*.webp;*.bmp;*.tif;*.tiff;*.avif;*.gif;*.heic;*.heif;*.jxl;*.svg)", "All files (*.*)"),
    "audio": ("Sound and video (*.mp3;*.wav;*.flac;*.ogg;*.opus;*.m4a;*.aac;*.wma;*.aiff;*.mp4;*.mkv;"
              "*.mov;*.webm)", "All files (*.*)"),
    "font": ("Fonts (*.ttf;*.otf;*.ttc)",),
    "subtitle": ("Subtitles (*.srt;*.ass;*.ssa;*.vtt;*.sub)",),
}


def _reply(method: Callable[..., Any]) -> Callable[..., dict[str, Any]]:
    """Give every call the same answer: {ok, data} or {ok, error}."""
    @functools.wraps(method)
    def wrapper(*args: Any) -> dict[str, Any]:
        try:
            return {"ok": True, "data": method(*args)}
        except Cancelled:  # a preview nobody waits for any more
            return {"ok": False, "error": "Cancelled"}
        except Exception as exc:
            log.info("%s failed", method.__name__, exc_info=True)
            return {"ok": False, "error": describe(exc)}
    return wrapper


def _first(chosen: Any) -> str:
    return chosen if isinstance(chosen, str) else chosen[0]


def inspect(given: list[str]) -> dict[str, Any]:
    """Detect the given files; folders are searched with everything below them."""
    files: dict[Path, Path | None] = {}  # with the folder they came with
    for entry in map(Path, given):
        if entry.is_dir():
            for child in sorted(child for child in entry.rglob("*") if child.is_file()):
                files.setdefault(child, entry)
        else:
            files.setdefault(entry, None)
    found, problems = [], []
    for file, folder in list(files.items())[:MAX_IMPORT]:
        try:
            info = detect(file)
        except OSError as exc:
            problems.append(f"{file.name}: {describe(exc)}")
            continue
        found.append({"path": str(file), "name": file.name, "format": info.format,
                      "kind": info.kind, "size": info.size, "folder": str(folder) if folder else "", "mislabeled": info.mislabeled,
                      "animated": info.animated, "targets": conversions.targets(info),
                      "operations": [op.id for op in operations.OPERATIONS.values()
                                     if op.accepts(info)]})
    if len(files) > MAX_IMPORT:
        problems.append(f"Only the first {MAX_IMPORT} files were added")
    return {"files": found, "problems": problems}


class Bridge:
    # pywebview exposes every public attribute, so the rest is private.

    def __init__(self, engine: JobEngine, settings: SettingsStore, history: History,
                 preview_dir: Path, presets: Presets | None = None, themes: Themes | None = None) -> None:
        self._presets = presets
        self._themes = themes or Themes()
        # Theme changes made in TempestHome or any other Tempest app show up at once.
        self._themes.watch(lambda: self._window and self._window.evaluate_js(
            "window.tempestThemeChanged && window.tempestThemeChanged()"))
        self._engine = engine
        self._settings = settings
        self._history = history
        self._preview_dir = preview_dir
        self._compared = previews.Compared()
        self._compressed = previews.Compressed(preview_dir)
        self._documents = previews.Documents(preview_dir)
        self._player = Player(preview_dir)
        self._large = self._was_large = False  # the window fills the screen
        self._recorder: Any = None if phone.ACTIVE else recorder.Recorder(self._recorded)
        self._window: Any = None
        self._events: list[dict[str, Any]] = []
        self._events_lock = threading.Lock()

    def _attach(self, window: Any) -> None:
        self._window = window
        window.events.loaded += self._listen_for_drops
        window.events.closed += self._detach
        window.events.restored += self._back
        window.events.maximized += self._back
        window.events.maximized += lambda: setattr(self, "_large", True)
        window.events.restored += lambda: setattr(self, "_large", False)

    def _detach(self) -> None:
        self._window = None
        self._recorder.stop()

    def _back(self) -> None:
        self._recorder.stop()  # whoever looks at TempestEdit again is finished

    def _bring_back(self, large: bool) -> None:
        if self._window:
            self._window.maximize() if large else self._window.restore()

    def _listen_for_drops(self) -> None:
        # Only Python gets the full paths of dropped files.
        from webview.dom import DOMEventHandler
        self._window.dom.document.events.drop += DOMEventHandler(self._dropped, True, True)

    def _dropped(self, event: dict[str, Any]) -> None:
        files = (event.get("dataTransfer") or {}).get("files") or []
        given = [file["pywebviewFullPath"] for file in files if file.get("pywebviewFullPath")]
        if given:
            self._push("files", **inspect(given))

    def _push(self, kind: str, **data: Any) -> None:
        if not self._window:
            return  # nobody to tell
        with self._events_lock:
            self._events.append({"kind": kind, **data})

    def _job_settled(self, job: Job) -> None:
        if job.state == CANCELLED:
            return
        count = len(job.items)
        done = sum(item.state == DONE for item in job.items)
        name = job.items[0].source.name if count == 1 else f"{done} of {count} files"
        self._push("success" if done == count else "error",
                   text=f"{name} finished" if done else f"{name} failed"
                   if count == 1 else f"{name} finished", job=job.id)

    # Files --------------------------------------------------------------

    @_reply
    def choose_files(self) -> dict[str, Any] | None:
        import webview
        chosen = self._window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True)
        return inspect(list(chosen)) if chosen else None

    @_reply
    def choose_folder(self) -> dict[str, Any] | None:
        import webview
        chosen = self._window.create_file_dialog(webview.FileDialog.FOLDER)
        return inspect([_first(chosen)]) if chosen else None

    @_reply
    def picture(self, path: str) -> dict[str, Any]:
        return previews.picture(Path(path))

    @_reply
    def trial(self, operation: str, path: str, options: dict[str, Any]) -> dict[str, Any]:
        return previews.trial(operation, Path(path), options, self._preview_dir)

    @_reply
    def image_stage(self, path: str, options: dict[str, Any]) -> dict[str, Any]:
        return previews.image_stage(Path(path), options)

    @_reply
    def image_joined(self, options: dict[str, Any]) -> dict[str, Any]:
        return previews.image_joined(options)

    @_reply
    def image_details(self, path: str) -> dict[str, Any]:
        return previews.image_details(Path(path))

    @_reply
    def image_color(self, path: str, x: float, y: float) -> str:
        return previews.image_color(Path(path), x, y)

    @_reply
    def open_clip(self, clip: dict[str, Any]) -> dict[str, Any]:
        return previews.open_clip(clip)

    @_reply
    def frame_pictures(self, clip: dict[str, Any], first: int, count: int) -> list[str]:
        return previews.frame_pictures(clip, first, count)

    @_reply
    def video_info(self, path: str) -> dict[str, Any]:
        return asdict(media.probe(Path(path)))

    @_reply
    def video_still(self, path: str, position: float) -> str:
        return previews.video_still(Path(path), position, self._preview_dir)

    @_reply
    def animation_result(self, path: str, options: dict[str, Any]) -> dict[str, Any]:
        return previews.animation_result(Path(path), options, self._preview_dir)

    @_reply
    def animation_frame(self, path: str, options: dict[str, Any], position: int, around: bool) -> dict[str, Any]:
        return previews.animation_frame(Path(path), options, position, around)

    @_reply
    def gif_facts(self, path: str) -> dict[str, Any]:
        return gif_facts.read(Path(path))

    @_reply
    def fonts(self) -> list[str]:
        return list(fonts.installed())

    # Video and audio ----------------------------------------------------

    @_reply
    def choose_one(self, kind: str) -> str | None:
        """Let the user choose one file that is used by an option."""
        import webview
        chosen = self._window.create_file_dialog(webview.FileDialog.OPEN, file_types=_TYPES[kind])
        return _first(chosen) if chosen else None

    @_reply
    def media_facts(self, path: str) -> dict[str, Any]:
        return asdict(media.inspect(Path(path)))

    @_reply
    def media_url(self, path: str) -> str:
        return self._player.url(Path(path))

    @_reply
    def media_playable(self, path: str) -> str:
        return self._player.playable(Path(path))

    @_reply
    def media_wave(self, path: str) -> str:
        return self._player.wave(Path(path))

    @_reply
    def media_sample(self, operation: str, path: str, options: dict[str, Any], clip: str,
                     position: float) -> dict[str, Any]:
        return self._player.sample(operation, Path(path), options, Path(clip), position)

    @_reply
    def release_player(self) -> None:
        self._player.release()

    # PDF ----------------------------------------------------------------

    @_reply
    def pdf_info(self, path: str) -> dict[str, Any]:
        return previews.pdf_info(Path(path))

    @_reply
    def pdf_unlock(self, path: str, password: str) -> bool:
        return pdf.unlock(Path(path), password)

    @_reply
    def pdf_pictures(self, path: str, first: int, count: int) -> list[str]:
        return previews.pdf_pictures(Path(path), first, count)

    @_reply
    def pdf_page(self, path: str, index: int) -> str:
        return previews.pdf_page(Path(path), index)

    @_reply
    def pdf_compressed(self, path: str, options: dict[str, Any], index: int) -> dict[str, Any]:
        return self._compressed.page(Path(path), options, index)

    @_reply
    def pdf_edited(self, operation: str, path: str, options: dict[str, Any], index: int) -> dict[str, Any]:
        return previews.pdf_edited(operation, Path(path), options, index)

    @_reply
    def pdf_text(self, path: str, index: int) -> dict[str, Any]:
        with pdf.open_pdf(Path(path)):  # respects what the author allows
            return pdf_text.read(Path(path), index)

    @_reply
    def pdf_search(self, path: str, text: str) -> list[list[Any]]:
        return pdf_text.search(Path(path), text)

    @_reply
    def pdf_form(self, path: str) -> list[dict[str, Any]]:
        with pdf.open_pdf(Path(path), look=True) as opened:
            return pdf_form.describe(opened)

    @_reply
    def ocr_languages(self) -> dict[str, Any]:
        return {"languages": ocr.languages(), "standard": ocr.standard()}

    @_reply
    def ocr_settings(self) -> None:
        """Languages are added in the settings of Windows."""
        os.startfile("ms-settings:regionlanguage")

    @_reply
    def pdf_recognise(self, path: str, index: int, language: str) -> dict[str, Any]:
        return pdf_ocr.look(Path(path), index, language)

    @_reply
    def pdf_compare(self, first: str, second: str) -> dict[str, Any]:
        return self._compared.view(Path(first), Path(second))

    @_reply
    def pdf_facts(self, path: str) -> dict[str, Any]:
        return pdf_info.facts(Path(path))

    # Documents ----------------------------------------------------------

    @_reply
    def document_view(self, operation: str, path: str, options: dict[str, Any], side: str, index: int) -> dict[str, Any]:
        return self._documents.view(operation, Path(path), options, side, index)

    @_reply
    def document_stop(self) -> None:
        self._documents.stop()

    @_reply
    def document_facts(self, path: str) -> dict[str, Any]:
        return previews.document_facts(Path(path))

    @_reply
    def ebook_facts(self, path: str) -> dict[str, Any]:
        return previews.ebook_facts(Path(path), self._preview_dir)

    # Archives -----------------------------------------------------------

    @_reply
    def archive_list(self, path: str, password: str) -> dict[str, Any]:
        info = detect(Path(path))
        try:
            facts, entries = archives.read(info.path, info.format, password)
        except sevenzip.NeedsPassword as exc:
            return {"locked": str(exc)}
        files = [entry for entry in entries if not entry.folder]
        return {"method": facts.get("Method", ""), "comment": facts.get("Comment", ""), "files": len(files),
                "folders": len(entries) - len(files), "size": sum(entry.size or 0 for entry in files),
                "encrypted": any(entry.encrypted for entry in entries), "links": sum(entry.link is not None for entry in files),
                "entries": [[entry.path, entry.folder, entry.size, entry.modified, entry.encrypted]
                            for entry in entries[:MAX_LISTED]], "more": max(0, len(entries) - MAX_LISTED)}

    @_reply
    def archive_check(self, path: str, password: str) -> None:
        archives.check(Path(path), password)

    # File conversion ----------------------------------------------------

    @_reply
    def conversion_targets(self, path: str) -> list[str]:
        return conversions.possible(Path(path))

    @_reply
    def conversion_view(self, path: str, target: str, quality: str, side: str, index: int) -> dict[str, Any]:
        operation, options = conversions.resolve(detect(Path(path)), target, quality)
        return self._documents.view(operation, Path(path), options, side, index)

    @_reply
    def conversion_program(self, path: str, target: str) -> str:
        return conversions.program(detect(Path(path)), target)

    @_reply
    def convert(self, files: list[str], target: str, quality: str) -> None:
        """Files that need the same operation with the same options become one job."""
        groups: dict[str, tuple[str, dict[str, Any], list[Path]]] = {}
        for file in map(Path, files):
            operation, options = conversions.resolve(detect(file), target, quality)
            groups.setdefault(repr((operation, options)), (operation, options, []))[2].append(file)
        for operation, options, paths_ in groups.values():
            self._engine.submit(operation, paths_, options)

    # Programs that are downloaded when they are needed -------------------

    @_reply
    def engine_status(self, name: str) -> dict[str, Any]:
        return _ENGINES[name].installer.status()

    @_reply
    def engine_install(self, name: str) -> None:
        _ENGINES[name].installer.start()

    @_reply
    def engine_cancel(self, name: str) -> None:
        _ENGINES[name].installer.cancel()

    @_reply
    def engine_remove(self, name: str) -> None:
        if self._engine.busy:
            raise ProcessingError("Wait until all jobs are finished")
        module = _ENGINES[name]
        module.installer.remove() if module is calibre else module.remove()

    # Screen recorder ----------------------------------------------------

    @_reply
    def record_sources(self) -> dict[str, Any]:
        return {"screens": [{"width": box.width, "height": box.height} for box in recorder.screens()], "windows": recorder.windows(),
                "sound": {kind: sound.available(kind) for kind in (sound.SYSTEM, sound.MICROPHONE)}}

    @_reply
    def record_look(self, screen: int) -> dict[str, Any]:
        """A picture of a monitor without the window of TempestEdit."""
        large = self._large
        self._window.minimize()
        try:
            time.sleep(0.5)  # until it has disappeared
            return recorder.look(screen)
        finally:
            self._bring_back(large)

    @_reply
    def record_start(self, options: dict[str, Any]) -> None:
        recorder.area_of(options)  # says what is wrong before the window disappears
        self._was_large = self._large
        self._window.minimize()
        time.sleep(0.5)
        try:
            self._recorder.start(options, paths.expand(self._settings.get().output_dir))
        except Exception:
            self._bring_back(self._was_large)
            raise

    @_reply
    def record_stop(self) -> None:
        self._recorder.stop()

    @_reply
    def record_status(self) -> dict[str, Any]:
        return self._recorder.status()

    def _recorded(self, file: Path | None, problem: str) -> None:
        if file:
            self._push("recorded", path=str(file), **inspect([str(file)]))
        if problem:
            self._push("error", text=problem)
        self._bring_back(self._was_large)

    @_reply
    def show_file(self, path: str) -> None:
        self._show(Path(path))

    # New versions -------------------------------------------------------

    @_reply
    def update_look(self, now: bool) -> str:
        """The number of a newer version. Without `now` GitHub is only asked if the user wants that to happen by itself."""
        if now:
            return update.look()
        return update.known() if self._settings.get().look_for_updates else ""

    @_reply
    def update_page(self) -> None:
        os.startfile(update.PAGE)

    # Jobs ---------------------------------------------------------------

    @_reply
    def boot(self) -> dict[str, Any]:
        return {"version": __version__, "choices": CHOICES, "ranges": RANGES,
                "defaults": {key: operations.find(key).clean({}) for key in ("animation", "image.convert")},
                "targets": {fmt: documents.targets(fmt) for fmt in (
                    *documents.WRITER, *documents.PLAIN, *documents.SHEETS, *documents.SLIDES, "pdf")},
                "book_targets": {fmt: ebooks.targets(fmt) for fmt in ebooks.SOURCES},
                "archive_targets": archives.TARGETS,
                "conversions": {name: target._asdict() for name, target in conversions.CATALOG.items()},
                "settings": asdict(self._settings.get())}

    @_reply
    def snapshot(self) -> dict[str, Any]:
        with self._events_lock:
            events, self._events = self._events, []
        return {"jobs": self._engine.views(), "events": events}

    @_reply
    def submit(self, operation: str, files: list[str], options: dict[str, Any]) -> None:
        self._engine.submit(operation, [Path(file) for file in files], options)

    @_reply
    def cancel(self, job_id: str) -> None:
        self._engine.cancel(job_id)

    @_reply
    def retry(self, job_id: str) -> None:
        self._engine.retry(job_id)

    @_reply
    def remove(self, job_id: str) -> None:
        self._engine.remove(job_id)

    @_reply
    def clear_finished(self) -> None:
        self._engine.clear_finished()

    @_reply
    def show_output(self, job_id: str) -> None:
        self._show(self._engine.output_of(job_id))

    # Presets ------------------------------------------------------------

    @_reply
    def presets(self) -> list[dict[str, Any]]:
        return self._presets.views()

    @_reply
    def preset_save(self, job_id: str, name: str) -> list[dict[str, Any]]:
        self._presets.add(name, *self._engine.recipe_of(job_id))
        return self._presets.views()

    @_reply
    def preset_from_history(self, entry: int, name: str) -> list[dict[str, Any]]:
        found = self._entry(entry)
        operation = operations.find(found["operation"])
        self._presets.add(name, found["operation"], operation.clean(found["options"]))
        return self._presets.views()

    @_reply
    def preset_run(self, preset: str, files: list[str]) -> int:
        """Use a preset for all files that fit. Returns how many these are."""
        operation, options = self._presets.get(preset)
        fitting = [Path(file) for file in files if Path(file).is_file() and operations.find(operation).accepts(detect(Path(file)))]
        self._engine.submit(operation, fitting, options)
        return len(fitting)

    @_reply
    def preset_remove(self, preset: str) -> list[dict[str, Any]]:
        self._presets.remove(preset)
        return self._presets.views()

    @_reply
    def video_hardware(self) -> list[str]:
        """The kinds of video the graphics card can make."""
        return [codec for codec in ("h264", "h265", "av1") if video.hardware(codec)]

    # History ------------------------------------------------------------

    @_reply
    def history(self, text: str) -> list[dict[str, Any]]:
        entries = self._history.search(text)
        for entry in entries:
            operation = operations.OPERATIONS.get(entry["operation"])
            entry["title"] = operation.title if operation else entry["operation"]
            entry["reusable"] = bool(operation and operation.reusable)
            entry["summary"] = self._summary(operation, entry["options"]) if operation else ""
            del entry["options"]
        return entries

    @staticmethod
    def _summary(operation: operations.Operation, options: dict[str, Any]) -> str:
        try:
            # Entries of older versions lack options that were added later.
            return operation.summary(operation.clean(options))
        except ProcessingError:  # passwords are not stored
            return operation.summary(options)

    def _entry(self, entry: int) -> dict[str, Any]:
        found = self._history.get(entry)
        if not found:
            raise ProcessingError("This entry does not exist any more")
        return found

    @_reply
    def history_open(self, entry: int) -> None:
        output = Path(self._entry(entry)["output"])
        if not output.exists():
            raise ProcessingError("The output was moved or deleted")
        os.startfile(output)

    @_reply
    def history_show(self, entry: int) -> None:
        self._show(Path(self._entry(entry)["output"]))

    @_reply
    def history_repeat(self, entry: int) -> None:
        found = self._entry(entry)
        source = Path(found["source"])
        if not source.exists():
            raise ProcessingError("The original file was moved or deleted")
        operation = operations.find(found["operation"])
        if operation.secrets and found["options"].get("mode") == "protect":
            raise ProcessingError("Passwords are never stored. Please protect the file again in "
                                  "PDF Tools")
        self._engine.submit(found["operation"], [source], found["options"])

    @_reply
    def history_remove(self, entry: int) -> None:
        self._history.remove(entry)

    @_reply
    def history_clear(self) -> None:
        self._history.clear()

    # Settings and system ------------------------------------------------

    # Tempest themes, shared with every Tempest app ----------------------

    @_reply
    def theme_current(self) -> dict[str, Any]:
        return self._themes.current()

    @_reply
    def tempest_themes(self) -> dict[str, Any]:
        return self._themes.overview()

    @_reply
    def set_tempest_theme(self, theme: str | None) -> dict[str, Any]:
        """Edit's own theme, or None to follow the global Tempest theme."""
        return self._themes.choose(theme)

    @_reply
    def set_setting(self, key: str, value: Any) -> dict[str, Any]:
        current = self._settings.set(key, value)
        if key.startswith("menu_") and key != "menu_output":
            explorer.apply(current)
        if key == "send_to":
            (shortcuts.add if current.send_to else shortcuts.remove)(shortcuts.SEND_TO)
        return asdict(current)

    @_reply
    def choose_output(self) -> dict[str, Any] | None:
        import webview
        start = paths.expand(self._settings.get().output_dir)
        while not start.is_dir() and start != start.parent:
            start = start.parent
        chosen = self._window.create_file_dialog(webview.FileDialog.FOLDER, directory=str(start))
        return asdict(self._settings.set("output_dir", _first(chosen))) if chosen else None

    @_reply
    def choose_temp(self) -> dict[str, Any] | None:
        import webview
        chosen = self._window.create_file_dialog(webview.FileDialog.FOLDER)
        return asdict(self._settings.set("temp_dir", _first(chosen))) if chosen else None

    @_reply
    def open_output_dir(self) -> None:
        folder = paths.expand(self._settings.get().output_dir)
        folder.mkdir(parents=True, exist_ok=True)
        os.startfile(folder)

    @_reply
    def temp_size(self) -> int:
        return paths.folder_size(paths.temp_dir())

    @_reply
    def clear_temp(self) -> None:
        if self._engine.busy or self._recorder.running:
            raise ProcessingError("Wait until all jobs are finished")
        paths.clear_folder(paths.temp_dir())

    @staticmethod
    def _show(file: Path) -> None:
        """Show a file or folder selected in Explorer."""
        if not file.exists():
            raise ProcessingError("The output was moved or deleted")
        # Explorer has its own quoting rules, so the command is one string. Windows
        # file names cannot contain quotes.
        subprocess.Popen(f'explorer /select,"{file}"')


class ProgressBridge:
    """The small window for work that was started in the menu of Explorer."""

    def __init__(self, engine: JobEngine, open_main: Callable[[], None]) -> None:
        self._engine = engine
        self._open_main = open_main
        self._window: Any = None
        self._problems: list[str] = []

    def _attach(self, window: Any) -> None:
        self._window = window
        window.events.closed += self._detach

    def _detach(self) -> None:
        self._window = None
        self._problems = []

    @_reply
    def progress(self) -> dict[str, Any]:
        jobs = self._engine.views()
        installing = next((status for module in _ENGINES.values() if (status := module.installer.status())["running"]), None)
        return {"jobs": jobs, "problems": self._problems, "installing": installing}

    @_reply
    def cancel(self) -> None:
        for job in self._engine.views():
            self._engine.cancel(job["id"])

    @_reply
    def show(self, job_id: str) -> None:
        Bridge._show(self._engine.output_of(job_id))

    @_reply
    def open_app(self) -> None:
        self._open_main()

    @_reply
    def close(self) -> None:
        if self._window:
            self._window.destroy()
