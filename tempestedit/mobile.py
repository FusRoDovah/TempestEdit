"""What app.py is on the PC, for the Android app: the same functions, called by the page through a small local server.

`host` is the phone (android/app/src/main/python/tempest_android.py):
    choose(kinds, several) -> paths    the system's file chooser; what is chosen is copied into the app's folder
    open(path), share(paths), folder() show a result in another app, hand results on, show the output folder
    url(address)                       open a website
    tell(script)                       run a script in the page
    finished(paths)                    new files that the gallery should know

The address of the page contains a random key. Other apps and websites do not know it, and requests with a
foreign host name are refused.
"""

from __future__ import annotations

import inspect as signatures
import json
import logging
import secrets
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from tempestedit.bridge import Bridge, _reply, inspect
from tempestedit.core import paths
from tempestedit.core.errors import ProcessingError
from tempestedit.core.history import History
from tempestedit.core.jobs import DONE, Job, JobEngine
from tempestedit.core.presets import Presets
from tempestedit.core.settings import SettingsStore
from tempestedit.system import update
from tempestedit.system.phone import NO_PICTURES
from tempestedit.system.themes import PARTS

log = logging.getLogger(__name__)

# What the file chooser offers on each page
KINDS = {"image": ("image/*",), "gif": ("image/*", "video/*"), "video": ("video/*",), "audio": ("audio/*", "video/*"),
         "pdf": ("application/pdf", "image/*")}
ONE = {"image": ("image/*",), "audio": ("audio/*", "video/*"), "font": ("*/*",), "subtitle": ("*/*",)}
SHARED = 50  # files at once

_TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
          ".woff2": "font/woff2", ".ttf": "font/ttf", ".ico": "image/x-icon", ".svg": "image/svg+xml", ".png": "image/png"}
_POLICY = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self' data:; img-src 'self' data: blob:; "
           "media-src 'self' blob: http://127.0.0.1:*; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
_LARGEST = 50_000_000


class _Window:
    """Stands where the window of the PC is."""

    def __init__(self, host: Any) -> None:
        self.evaluate_js = host.tell


def _files(output: Path) -> list[Path]:
    """What a job has made: a file, or everything in a folder."""
    if not output.exists():
        raise ProcessingError("The output was moved or deleted")
    return sorted(file for file in output.rglob("*") if file.is_file()) if output.is_dir() else [output]


class PhoneBridge(Bridge):
    def __init__(self, host: Any, *parts: Any) -> None:
        super().__init__(*parts)
        self._host = host
        self._window = _Window(host)

    def _job_settled(self, job: Job) -> None:
        made = [item.output for item in job.items if item.state == DONE and item.output]
        self._host.finished([str(file) for output in made if output.exists() for file in _files(output)])
        super()._job_settled(job)

    def _outputs(self, job_id: str) -> list[Path]:
        return [file for output in self._engine.outputs_of(job_id) if output.exists() for file in _files(output)]

    @_reply
    def boot(self) -> dict[str, Any]:
        reply = super().boot()
        return {**reply["data"], "missing": NO_PICTURES}

    @_reply
    def choose_files(self, page: str = "") -> dict[str, Any] | None:
        chosen = self._host.choose(KINDS.get(page, ("*/*",)), True)
        return inspect(chosen) if chosen else None

    @_reply
    def choose_one(self, kind: str) -> str | None:
        chosen = self._host.choose(ONE[kind], False)
        return chosen[0] if chosen else None

    @_reply
    def show_output(self, job_id: str) -> None:
        self._show(self._outputs(job_id))

    @_reply
    def share_output(self, job_id: str) -> None:
        self._share(self._outputs(job_id))

    @_reply
    def history_open(self, entry: int) -> None:
        self._show(_files(Path(self._entry(entry)["output"])))

    @_reply
    def history_show(self, entry: int) -> None:
        self._share(_files(Path(self._entry(entry)["output"])))

    def _show(self, files: list[Path]) -> None:  # type: ignore[override]
        if len(files) == 1:
            self._host.open(str(files[0]))
        elif files:
            self._host.folder()
        else:
            raise ProcessingError("The output was moved or deleted")

    def _share(self, files: list[Path]) -> None:
        if not files:
            raise ProcessingError("The output was moved or deleted")
        if len(files) > SHARED:
            raise ProcessingError(f"Only {SHARED} files can be shared at once. All of them are in the output folder")
        self._host.share([str(file) for file in files])

    @_reply
    def open_output_dir(self) -> None:
        paths.expand(self._settings.get().output_dir).mkdir(parents=True, exist_ok=True)
        self._host.folder()

    @_reply
    def update_page(self) -> None:
        self._host.url(update.PAGE)

    @_reply
    def clear_temp(self) -> None:
        if self._engine.busy:
            raise ProcessingError("Wait until all jobs are finished")
        paths.clear_folder(paths.temp_dir())

    def _given(self, files: list[str]) -> None:
        """Files that another app has shared or opened with TempestEdit."""
        self._push("files", **inspect(files), page="home")


class Program:
    """Everything that runs behind the page."""

    def __init__(self, host: Any, output: Path) -> None:
        paths.clear_folder(paths.temp_dir())  # the phone ends apps without asking
        self.settings = SettingsStore(paths.config_dir() / "settings.json")
        if not (paths.config_dir() / "settings.json").exists():
            self.settings.set("parallel", 2)
            self.settings.set("home_share", False)
        self.settings.set("output_mode", "folder")
        self.settings.set("output_dir", str(output))
        history = History(paths.config_dir() / "history.db", self.settings.get().history_limit)
        self.settings.subscribe(lambda current: setattr(history, "limit", current.history_limit))
        self.engine = JobEngine(self.settings, history, paths.temp_dir() / "jobs", on_settled=lambda job: self.bridge._job_settled(job))
        self.bridge = PhoneBridge(host, self.engine, self.settings, history, paths.temp_dir() / "preview", Presets(paths.config_dir() / "presets.json"))

    def busy(self) -> str:
        """What is going on, for the notification; empty if nothing is."""
        jobs = [job for job in self.engine.views() if job["state"] in ("queued", "running")]
        return f"{jobs[0]['title']}, {round(100 * sum(job['progress'] for job in jobs) / len(jobs))}%" if jobs else ""


def call(bridge: Bridge, name: str, values: Any) -> dict[str, Any]:
    method = getattr(bridge, name, None) if not name.startswith("_") else None
    if not signatures.ismethod(method) or not isinstance(values, list):
        return {"ok": False, "error": "Unknown call"}
    return method(*values)


class Server:
    def __init__(self, bridge: Bridge, port: int = 0) -> None:
        from tempest_themes import data_dir

        self.key = secrets.token_urlsafe(24)
        outer, pages, themes = self, paths.resource("ui"), data_dir()
        page = (pages / "index.html").read_text("utf-8")
        for old, new in (('class="dark"', 'class="dark phone"'), ("initial-scale=1.0", "initial-scale=1.0, maximum-scale=1.0"),
                         ("</head>", '  <link rel="stylesheet" href="css/phone.css">\n  <script src="js/phone.js"></script>\n</head>')):
            assert old in page
            page = page.replace(old, new, 1)

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def _path(self) -> str | None:
                """The part after the key, or None if the request does not come from the program itself."""
                start, path = f"/{outer.key}/", self.path.split("?")[0]
                if self.headers.get("Host") != f"127.0.0.1:{outer.port}" or not secrets.compare_digest(path[:len(start)].encode(), start.encode()):
                    return None
                return path[len(start):]

            def _send(self, data: bytes, kind: str, status: int = 200, keep: bool = False) -> None:
                self.send_response(status)
                for name, value in (("Content-Type", kind), ("Content-Length", str(len(data))), ("Cache-Control", "max-age=86400" if keep else "no-store"),
                                    ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"), ("Content-Security-Policy", _POLICY)):
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:
                path = self._path()
                if path == "index.html":
                    self._send(page.encode(), _TYPES[".html"])
                    return
                # Font files of the themes have brackets in their names, like Inter[opsz,wght].ttf.
                parts = path.replace("%5B", "[").replace("%5D", "]").replace("%2C", ",").split("/") if path else []
                safe = parts and all(part and not part.startswith(".") and not set(part) & set("\\:%") for part in parts)
                root, rest = (themes, parts[1:]) if len(parts) > 2 and parts[0] == "tt" and parts[1] in PARTS else (pages, parts)
                file = root.joinpath(*rest) if safe else None
                if file and file.suffix in _TYPES and file.is_file():
                    self._send(file.read_bytes(), _TYPES[file.suffix], keep=file.suffix in (".woff2", ".ttf"))
                else:
                    self._send(b"Not found", "text/plain", 404)

            def do_POST(self) -> None:
                path, length = self._path(), int(self.headers.get("Content-Length") or 0)
                if path is None or not path.startswith("api/") or length > _LARGEST or self.headers.get("Origin") != f"http://127.0.0.1:{outer.port}":
                    self.close_connection = True
                    self._send(b"Not found", "text/plain", 404)
                    return
                try:
                    values = json.loads(self.rfile.read(length) or b"[]")
                except ValueError:
                    values = None
                try:
                    reply = call(bridge, path[4:], values)
                except Exception:  # noqa: BLE001 - wrong values
                    log.exception("%s failed", path[4:])
                    reply = {"ok": False, "error": "Something went wrong"}
                self._send(json.dumps(reply, ensure_ascii=False).encode(), "application/json; charset=utf-8")

            def log_message(self, *_: object) -> None:
                pass

        class Quiet(ThreadingHTTPServer):
            daemon_threads = True
            request_queue_size = 128
            allow_reuse_address = sys.platform != "win32"  # on Windows this would let another program take the port

            def handle_error(self, *_: object) -> None:
                log.debug("A connection ended early", exc_info=True)

        self._server = Quiet(("127.0.0.1", port), Handler)
        self.port = self._server.server_address[1]

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/{self.key}/index.html"

    def start(self) -> None:
        threading.Thread(target=self._server.serve_forever, daemon=True, name="server").start()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
