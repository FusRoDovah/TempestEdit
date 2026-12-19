"""What the player in the user interface needs: playable files, waveforms and samples of results."""

from __future__ import annotations

import base64
import shutil
import threading
import uuid
from pathlib import Path
from typing import Any

from tempestedit import operations
from tempestedit.core import media
from tempestedit.core.detect import detect
from tempestedit.core.errors import Cancelled
from tempestedit.system.media_server import MediaServer

_SIDE = 960
_WAVE = (1600, 160)


class Player:
    def __init__(self, temp: Path) -> None:
        self._temp = temp
        self._server = MediaServer()
        self._lock = threading.Lock()
        self._converted: dict[tuple[Any, ...], Path] = {}
        self._wanted: set[Path] = set()
        self._sample: Path | None = None

    def url(self, file: Path) -> str:
        return self._server.url(file)

    def _folder(self) -> Path:
        folder = self._temp / uuid.uuid4().hex[:12]
        folder.mkdir(parents=True)
        return folder

    def playable(self, file: Path) -> str:
        """A small copy of a file the player cannot read itself."""
        key = file, file.stat().st_mtime_ns
        self._wanted.add(file)
        if key not in self._converted:
            facts, folder = media.inspect(file), self._folder()

            def step(_: float) -> None:
                if file not in self._wanted:
                    raise Cancelled

            target = folder / ("copy.mp4" if facts.video else "copy.m4a")
            picture = ["-map", "0:v:0", "-vf", f"{media.fit(_SIDE)},pad=ceil(iw/2)*2:ceil(ih/2)*2,setsar=1",
                       "-c:v", "libx264", "-preset", "ultrafast", "-crf", "25", "-g", "25",
                       "-pix_fmt", "yuv420p"] if facts.video else []
            try:
                media.run(["-i", str(file), *picture, "-map", "0:a:0?", "-c:a", "aac", "-ac", "2",
                           "-movflags", "+faststart", str(target)], facts.duration, step)
            except BaseException:
                shutil.rmtree(folder, ignore_errors=True)
                raise
            self._converted[key] = target
        return self.url(self._converted[key])

    def release(self) -> None:
        """Nobody waits for copies any more."""
        self._wanted.clear()

    def wave(self, file: Path) -> str:
        """The waveform of a file as a picture."""
        folder = self._folder()
        try:
            target = folder / "wave.png"
            width, height = _WAVE
            media.run(["-i", str(file), "-filter_complex",
                       f"[0:a:0]aformat=channel_layouts=mono,showwavespic=s={width}x{height}:"
                       f"colors=#00B8CC:scale=sqrt[wave]", "-map", "[wave]", "-frames:v", "1", str(target)])
            return "data:image/png;base64," + base64.b64encode(target.read_bytes()).decode("ascii")
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def sample(self, operation_id: str, file: Path, options: dict[str, Any], clip: Path,
               position: float) -> dict[str, Any]:
        """A short piece of the real result."""
        operation = operations.find(operation_id)
        info = detect(file)
        operation.check(info)
        with self._lock:
            if self._sample:  # the one before is not shown any more
                shutil.rmtree(self._sample, ignore_errors=True)
            self._sample = self._folder()
            made, size = operation.sample(info, operation.clean(options), clip, position, self._sample)
        return {"path": str(made), "url": self.url(made), "size": size}
