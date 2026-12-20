"""Records the screen, a window or a part of it as a video, with sound if wanted."""

from __future__ import annotations

import base64
import ctypes
import io
import logging
import re
import shutil
import subprocess
import tempfile
import threading
import time
from ctypes import wintypes
from pathlib import Path
from typing import Any, Callable, NamedTuple

from PIL import Image, ImageGrab

from tempestedit.core import media, paths
from tempestedit.core.errors import ProcessingError
from tempestedit.system import sound, tools
from tempestedit.system.processes import NO_WINDOW

log = logging.getLogger(__name__)
FPS = (5, 10, 15, 20, 25, 30, 60)
LONGEST = 3600  # seconds
_SMALLEST = 32  # pixels
_VIEW = 1600
_HOTKEY = 1
_WM_HOTKEY, _WM_QUIT = 0x0312, 0x0012
_CTRL_ALT, _NO_REPEAT = 0x0003, 0x4000

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_dwm = ctypes.WinDLL("dwmapi")
_kernel32 = ctypes.WinDLL("kernel32")
_MonitorProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)
_WindowProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
_user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p


class Box(NamedTuple):
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top


class _RealPixels:
    """Windows tells programs smaller numbers if the screen is magnified, unless they ask for the real ones."""

    def __enter__(self) -> None:
        self._before = _user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))

    def __exit__(self, *_: Any) -> None:
        if self._before:
            _user32.SetThreadDpiAwarenessContext(self._before)


def screens() -> list[Box]:
    """The places of all monitors on the desktop, the main one first."""
    found: list[Box] = []

    def add(_monitor: int, _context: int, area: Any, _data: int) -> bool:
        found.append(Box(area[0].left, area[0].top, area[0].right, area[0].bottom))
        return True

    with _RealPixels():
        _user32.EnumDisplayMonitors(None, None, _MonitorProc(add), 0)
    return sorted(found, key=lambda box: (box[:2] != (0, 0), box))


def windows() -> list[dict[str, Any]]:
    """Open windows that can be seen, the topmost first."""
    found: list[dict[str, Any]] = []
    own = _kernel32.GetCurrentProcessId()

    def add(window: int, _: int) -> bool:
        length = _user32.GetWindowTextLengthW(window)
        hidden, owner = wintypes.DWORD(), wintypes.DWORD()
        _dwm.DwmGetWindowAttribute(wintypes.HWND(window), 14, ctypes.byref(hidden), 4)  # on another desktop, or asleep
        _user32.GetWindowThreadProcessId(wintypes.HWND(window), ctypes.byref(owner))
        small_tool = _user32.GetWindowLongW(window, -20) & 0x80
        if length and _user32.IsWindowVisible(window) and not _user32.IsIconic(window) and not hidden.value and not small_tool \
                and owner.value != own:
            title = ctypes.create_unicode_buffer(length + 1)
            _user32.GetWindowTextW(window, title, length + 1)
            if (box := place(window)) and title.value != "Program Manager":
                found.append({"id": window, "title": title.value, "width": box.width, "height": box.height})
        return True

    with _RealPixels():
        _user32.EnumWindows(_WindowProc(add), 0)
    return found


def place(window: int) -> Box | None:
    """Where a window is, without its invisible borders."""
    area = wintypes.RECT()
    with _RealPixels():
        if _dwm.DwmGetWindowAttribute(wintypes.HWND(window), 9, ctypes.byref(area), ctypes.sizeof(area)):
            return None
    box = Box(area.left, area.top, area.right, area.bottom)
    return box if min(box.width, box.height) >= _SMALLEST else None


def look(screen: int) -> dict[str, Any]:
    """What is on a monitor right now, to choose a part of it."""
    box = _screen(screen)
    with _RealPixels():
        try:
            image: Image.Image = ImageGrab.grab(box, all_screens=True)
        except OSError:
            raise ProcessingError("Windows does not allow to look at the screen right now") from None
    image = image.convert("RGB")
    image.thumbnail((_VIEW, _VIEW), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, "WEBP", quality=85, method=1)
    return {"url": "data:image/webp;base64," + base64.b64encode(buffer.getvalue()).decode("ascii"), "width": box.width, "height": box.height}


def _screen(number: int) -> Box:
    found = screens()
    if not 0 <= number < len(found):
        raise ProcessingError("This monitor is not connected any more")
    return found[number]


def area_of(options: dict[str, Any]) -> tuple[Box, Box]:
    """What to record, and the monitor it is on. Both sides of videos have to be even numbers."""
    if options.get("what") == "window":
        wanted = place(int(options.get("window") or 0))
        if not wanted:
            raise ProcessingError("This window was closed or made invisible")
        middle = (wanted.left + wanted.right) / 2, (wanted.top + wanted.bottom) / 2
        screen = min(screens(), key=lambda box: max(box.left - middle[0], middle[0] - box.right, box.top - middle[1],
                                                    middle[1] - box.bottom))
    else:
        screen = wanted = _screen(int(options.get("screen") or 0))
        if options.get("what") == "area":
            left, top, right, bottom = (min(1.0, max(0.0, float(value))) for value in options["area"])
            wanted = Box(round(screen.left + left * screen.width), round(screen.top + top * screen.height),
                         round(screen.left + right * screen.width), round(screen.top + bottom * screen.height))
    left, top = max(wanted.left, screen.left), max(wanted.top, screen.top)
    width, height = (min(wanted.right, screen.right) - left) // 2 * 2, (min(wanted.bottom, screen.bottom) - top) // 2 * 2
    if min(width, height) < _SMALLEST:
        raise ProcessingError("This area is too small to be recorded")
    return Box(left, top, left + width, top + height), screen


def _listen_to(options: dict[str, Any], folder: Path) -> list[sound.Track]:
    """Begin with the wanted sounds. Returns those that work."""
    tracks: list[sound.Track] = []
    for kind in (sound.SYSTEM, sound.MICROPHONE):
        if not options.get(kind):
            continue
        track = sound.Track(kind, folder / f"{kind}.pcm")
        try:
            track.start()
            tracks.append(track)
        except sound.SoundError as exc:
            log.info("No sound of %s: %s", kind, exc)
            if kind == sound.MICROPHONE:
                for other in tracks:
                    other.stop()
                raise ProcessingError(
                    "Windows does not allow TempestEdit to use the microphone. Change this in the privacy settings of Windows" if exc.denied
                    else "Another program uses the microphone and does not share it" if exc.in_use else "No microphone was found") from None
    return tracks


def video_begin(notes: str, earliest: float, latest: float) -> float:
    """When FFmpeg took the first picture, in the time of `perf_counter`. It writes it down in the time of the clock."""
    if found := re.search(r"start: (\d+\.\d+)", notes):
        begin = float(found[1]) - time.time() + time.perf_counter()
        if earliest <= begin <= latest:
            return begin
    return earliest  # the clock was changed meanwhile


def add_sound(video: Path, tracks: list[tuple[Path, float]], target: Path) -> None:
    """`tracks` are raw sound files, and how many seconds they began before the video."""
    length = media.inspect(video).duration
    inputs = ["-i", str(video)]
    for file, early in tracks:
        inputs += ["-f", "s16le", "-ar", str(sound.RATE), "-ac", "2", "-ss", f"{max(0.0, early):.4f}", "-i", str(file)]
    mixed = "".join(f"[{number}:a]" for number in range(1, len(tracks) + 1))
    mixed += f"amix=inputs={len(tracks)}:normalize=0:duration=longest,alimiter=level=0," if len(tracks) > 1 else ""
    media.run([*inputs, "-filter_complex", f"{mixed}apad[sound]", "-map", "0:v", "-map", "[sound]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
               "-t", f"{length:.4f}", "-movflags", "+faststart", str(target)])


class Recorder:
    """One recording at a time. `on_end(file, problem)` is called when it is finished."""

    def __init__(self, on_end: Callable[[Path | None, str], None], temp: Callable[[], Path] = paths.temp_dir) -> None:
        self._folder = temp
        self._on_end = on_end
        self._lock = threading.Lock()
        self._process: subprocess.Popen[bytes] | None = None
        self._listener = 0
        self._started = 0.0
        self._stopping = False
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self._process is not None

    def status(self) -> dict[str, Any]:
        return {"running": self.running, "seconds": time.perf_counter() - self._started if self.running else 0}

    def start(self, options: dict[str, Any], folder: Path) -> None:
        box, _ = area_of(options)
        fps = int(options.get("fps") or 30)
        seconds = int(options.get("seconds") or 0) or LONGEST
        if fps not in FPS:
            raise ProcessingError("This number of frames per second is not possible")
        if not 1 <= seconds <= LONGEST:
            raise ProcessingError(f"A recording can be at most {LONGEST // 60} minutes long")
        program = tools.find("ffmpeg")
        if not program:
            raise ProcessingError("FFmpeg was not found. Run tools\\fetch_tools.py to download it")
        with self._lock:
            if self._process:
                raise ProcessingError("A recording is running already")
            work = Path(tempfile.mkdtemp(prefix="recording-", dir=self._temp()))
            try:
                tracks = _listen_to(options, work)
            except ProcessingError:
                shutil.rmtree(work, ignore_errors=True)
                raise
            target = paths.claim(folder, time.strftime("Screen %Y-%m-%d %H-%M-%S"), ".mp4")
            silent = work / "video.mp4" if tracks else target  # the sound is added at the end
            notes = tempfile.TemporaryFile()
            try:
                self._process = subprocess.Popen(
                    [program, "-hide_banner", "-nostats", "-y", "-f", "gdigrab", "-framerate", str(fps), "-draw_mouse",
                     "1" if options.get("mouse", True) else "0", "-offset_x", str(box.left), "-offset_y", str(box.top), "-video_size",
                     f"{box.width}x{box.height}", "-t", str(seconds), "-i", "desktop", "-vf",
                     "scale=out_color_matrix=bt709:out_range=tv", "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries",
                     "bt709", "-color_trc", "bt709", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
                     "-movflags", "+faststart", str(silent)],
                    stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=notes, creationflags=NO_WINDOW)
            except OSError:
                notes.close()
                target.unlink(missing_ok=True)
                for track in tracks:
                    track.stop()
                shutil.rmtree(work, ignore_errors=True)
                raise
            self._started, self._stopping = time.perf_counter(), False
            self._thread = threading.Thread(target=self._wait, args=(self._process, target, notes, work, tracks), daemon=True)
            self._thread.start()
            threading.Thread(target=self._listen, args=(self._process,), daemon=True).start()

    def _temp(self) -> Path:
        folder = self._folder()
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def stop(self) -> None:
        with self._lock:
            process = self._process
            if not process or self._stopping:
                return
            self._stopping = True
        try:
            assert process.stdin
            process.stdin.write(b"q")  # FFmpeg finishes the file then
            process.stdin.close()
        except OSError:
            pass  # it ended a moment ago

    def close(self) -> None:
        """Finish the recording, because the program ends."""
        self.stop()
        if self._thread:
            self._thread.join(60)  # the sound has to be added
        if process := self._process:
            process.kill()

    def _wait(self, process: subprocess.Popen[bytes], target: Path, notes: Any, work: Path,
              tracks: list[sound.Track]) -> None:
        code = process.wait()
        for track in tracks:
            track.stop()
        notes.seek(0)
        said = notes.read().decode("utf-8", "replace")
        notes.close()
        if self._listener:
            _user32.PostThreadMessageW(self._listener, _WM_QUIT, 0, 0)
        problem = ""
        if tracks and not code:
            problem = self._finish(work / "video.mp4", tracks, video_begin(said, self._started - 0.5, self._started + 10), target)
        self._process = None
        shutil.rmtree(work, ignore_errors=True)
        if code or not target.stat().st_size:
            log.warning("The recording failed (%s)\n%s", code, said)
            target.unlink(missing_ok=True)
            self._on_end(None, "The screen could not be recorded")
        else:
            self._on_end(target, problem)

    @staticmethod
    def _finish(video: Path, tracks: list[sound.Track], begin: float, target: Path) -> str:
        try:
            add_sound(video, [(track.file, begin - track.begin) for track in tracks], target)
            return ""
        except (ProcessingError, OSError):
            log.exception("The sound could not be added")
            shutil.copyfile(video, target)
            return "The sound could not be added. The recording was saved without it"

    def _listen(self, process: subprocess.Popen[bytes]) -> None:
        """Ctrl + Alt + R ends the recording from everywhere."""
        self._listener = _kernel32.GetCurrentThreadId()
        if not _user32.RegisterHotKey(None, _HOTKEY, _CTRL_ALT | _NO_REPEAT, ord("R")):
            log.info("Ctrl + Alt + R belongs to another program")
            self._listener = 0
            return
        message = wintypes.MSG()
        try:
            # A timer wakes the loop up, in case the recording ended before it began to wait.
            _user32.SetTimer(None, 0, 1000, None)
            while process.poll() is None and _user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                if message.message == _WM_HOTKEY:
                    self.stop()
        finally:
            _user32.UnregisterHotKey(None, _HOTKEY)
            self._listener = 0
