"""Lets the player in the user interface read media files.

Only this computer can connect, and only files that were opened for the player can be read, each
under an address that cannot be guessed.
"""

from __future__ import annotations

import logging
import re
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

log = logging.getLogger(__name__)

_TYPES = {"mp4": "video/mp4", "m4v": "video/mp4", "mov": "video/mp4", "webm": "video/webm",
          "mkv": "video/webm", "mp3": "audio/mpeg", "m4a": "audio/mp4", "aac": "audio/aac",
          "ogg": "audio/ogg", "opus": "audio/ogg", "flac": "audio/flac", "wav": "audio/wav"}
_CHUNK = 256 * 1024


class MediaServer:
    def __init__(self) -> None:
        self._files: dict[str, Path] = {}
        self._lock = threading.Lock()
        self._server: ThreadingHTTPServer | None = None

    def url(self, file: Path) -> str:
        with self._lock:
            if not self._server:
                self._start()
            token = next((token for token, known in self._files.items() if known == file), None)
            if not token:
                token = secrets.token_urlsafe(24)
                self._files[token] = file
            assert self._server
            return f"http://127.0.0.1:{self._server.server_port}/{token}"

    def _start(self) -> None:
        files = self._files

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self) -> None:
                file = files.get(self.path.lstrip("/"))
                try:
                    if not file:
                        self.send_error(404)
                        return
                    with file.open("rb") as source:
                        self._send(file, source)
                except OSError:  # the player closed the connection, or the file is gone
                    self.close_connection = True

            def _send(self, file: Path, source) -> None:
                size = file.stat().st_size
                wanted = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
                first, last = 0, size - 1
                if wanted and (wanted[1] or wanted[2]):
                    if wanted[1]:
                        first = int(wanted[1])
                        last = min(last, int(wanted[2])) if wanted[2] else last
                    else:
                        first = max(0, size - int(wanted[2]))
                    if first > last:
                        self.send_response(416)
                        self.send_header("Content-Range", f"bytes */{size}")
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                self.send_response(206 if wanted else 200)
                self.send_header("Content-Type", _TYPES.get(file.suffix.lower()[1:],
                                                            "application/octet-stream"))
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(last - first + 1))
                if wanted:
                    self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
                self.end_headers()
                source.seek(first)
                left = last - first + 1
                while left > 0 and (data := source.read(min(_CHUNK, left))):
                    self.wfile.write(data)
                    left -= len(data)

            def log_message(self, *_: object) -> None:
                pass

        class Server(ThreadingHTTPServer):
            daemon_threads = True

            def handle_error(self, *_: object) -> None:
                log.debug("Connection to the player ended", exc_info=True)

        self._server = Server(("127.0.0.1", 0), Handler)
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
