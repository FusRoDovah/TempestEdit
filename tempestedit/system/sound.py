"""Records what the computer plays, or the microphone, through the sound interface of Windows (WASAPI).

Windows delivers nothing while nothing is played, so every piece is put where it belongs by its time.
"""

from __future__ import annotations

import ctypes
import logging
import threading
import time
import uuid
from ctypes import wintypes
from pathlib import Path
from typing import Any, BinaryIO

log = logging.getLogger(__name__)
RATE = 48000
FRAME = 4  # bytes: two channels with 16 bits
SYSTEM, MICROPHONE = "system", "microphone"
_FLOWS = {SYSTEM: 0, MICROPHONE: 1}

_LOOPBACK, _CONVERT = 0x00020000, 0x80000000 | 0x08000000  # Windows converts every device to our format
_SILENT, _NO_TIME = 2, 4  # flags of a piece
_DENIED, _IN_USE = 0x80070005, 0x8889000A
_BUFFER = 10_000_000  # one second, in units of 100 ns
_SLIP = RATE // 20  # smaller differences between the clocks are ignored
_PIECE = RATE  # frames of silence that are written at once

_ole32 = ctypes.WinDLL("ole32")


class _Format(ctypes.Structure):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [("tag", wintypes.WORD), ("channels", wintypes.WORD), ("rate", wintypes.DWORD), ("bytes", wintypes.DWORD),
                ("align", wintypes.WORD), ("bits", wintypes.WORD), ("extra", wintypes.WORD)]


class SoundError(Exception):
    def __init__(self, code: int) -> None:
        super().__init__(f"WASAPI 0x{code:08x}")
        self.denied, self.in_use = code == _DENIED, code == _IN_USE


def _guid(text: str) -> Any:
    return (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


_ENUMERATOR, _IENUMERATOR = _guid("BCDE0395-E52F-467C-8E3D-C4579291692E"), _guid("A95664D2-9614-4F35-A746-DE8DB63617E6")
_ICLIENT, _ICAPTURE = _guid("1CB9AD4C-DBFA-4C32-B178-C2F568A703B2"), _guid("C8ADBD64-E71E-48A0-A4DE-185C395CD317")


def _call(thing: ctypes.c_void_p, number: int, *arguments: Any) -> int:
    """Call a method of a COM object by its place in the table."""
    table = ctypes.cast(thing, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    kinds = [ctypes.c_void_p if isinstance(value, (ctypes._Pointer, ctypes.Array, type(ctypes.byref(ctypes.c_int())))) or value is None
             else type(value) for value in arguments]
    code = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *kinds)(table[number])(thing, *arguments) & 0xFFFFFFFF
    if code & 0x80000000:
        raise SoundError(code)
    return code


def _release(*things: ctypes.c_void_p) -> None:
    for thing in things:
        if thing:
            _call(thing, 2)


class _Com:
    def __enter__(self) -> None:
        self._mine = _ole32.CoInitializeEx(None, 0) in (0, 1)

    def __exit__(self, *_: Any) -> None:
        if self._mine:
            _ole32.CoUninitialize()


def _device(kind: str) -> ctypes.c_void_p:
    """The device that Windows uses at the moment."""
    enumerator, device = ctypes.c_void_p(), ctypes.c_void_p()
    code = _ole32.CoCreateInstance(_ENUMERATOR, None, 23, _IENUMERATOR, ctypes.byref(enumerator)) & 0xFFFFFFFF
    if code:
        raise SoundError(code)
    try:
        _call(enumerator, 4, ctypes.c_int(_FLOWS[kind]), ctypes.c_int(0), ctypes.byref(device))
    finally:
        _release(enumerator)
    return device


def _client(kind: str) -> ctypes.c_void_p:
    device, client = _device(kind), ctypes.c_void_p()
    try:
        _call(device, 3, _ICLIENT, wintypes.DWORD(23), None, ctypes.byref(client))
    finally:
        _release(device)
    return client


def available(kind: str) -> bool:
    with _Com():
        try:
            _release(_device(kind))
            return True
        except SoundError:
            return False


class Aligned:
    """A raw sound file in which everything is at the time it was heard."""

    def __init__(self, file: BinaryIO, begin: float) -> None:
        self._file = file
        self._begin = begin
        self._written = 0  # frames

    def add(self, moment: float, data: bytes) -> None:
        """`moment` is when the first frame of `data` was heard."""
        gap = round((moment - self._begin) * RATE) - self._written
        if gap > _SLIP:
            while gap:
                piece = min(gap, _PIECE)
                self._write(bytes(piece * FRAME))
                gap -= piece
        elif gap < -_SLIP:
            data = data[-gap * FRAME:]
        self._write(data)

    def _write(self, data: bytes) -> None:
        self._file.write(data)
        self._written += len(data) // FRAME


class Track:
    """One source of sound that is recorded until `stop`."""

    def __init__(self, kind: str, file: Path) -> None:
        self.kind = kind
        self.file = file
        self.begin = time.perf_counter()
        self.problem: SoundError | None = None  # why it could not begin
        self._end = threading.Event()
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        """Returns when it records. Raises SoundError if that is not possible."""
        self._thread.start()
        self._ready.wait(5)
        if self.problem:
            raise self.problem

    def stop(self) -> None:
        self._end.set()
        if self._thread.ident:
            self._thread.join(5)

    def _run(self) -> None:
        with _Com(), self.file.open("wb") as file:
            aligned = Aligned(file, self.begin)
            while not self._end.is_set():
                try:
                    self._listen(aligned)
                except SoundError as exc:
                    if not self._ready.is_set():
                        self.problem = exc
                        self._ready.set()
                        return
                    # The headphones were unplugged, for example. Go on with the device that is used now.
                    log.info("Sound of %s was interrupted: %s", self.kind, exc)
                    self._end.wait(0.5)
                except OSError:
                    log.exception("Sound of %s could not be written", self.kind)
                    return

    def _listen(self, aligned: Aligned) -> None:
        client, capture = _client(self.kind), ctypes.c_void_p()
        try:
            form = _Format(1, 2, RATE, RATE * FRAME, FRAME, 16, 0)
            flags = _CONVERT | (_LOOPBACK if self.kind == SYSTEM else 0)
            _call(client, 3, ctypes.c_int(0), wintypes.DWORD(flags), ctypes.c_longlong(_BUFFER), ctypes.c_longlong(0), ctypes.byref(form), None)
            _call(client, 14, _ICAPTURE, ctypes.byref(capture))
            _call(client, 10)
            self._ready.set()
            while not self._end.wait(0.02):
                self._take(capture, aligned)
            self._take(capture, aligned)
            _call(client, 11)
        finally:
            _release(capture, client)

    @staticmethod
    def _take(capture: ctypes.c_void_p, aligned: Aligned) -> None:
        waiting, frames, flags = wintypes.UINT(), wintypes.UINT(), wintypes.DWORD()
        data, position, ticks = ctypes.c_void_p(), ctypes.c_ulonglong(), ctypes.c_ulonglong()
        while not _call(capture, 5, ctypes.byref(waiting)) and waiting.value:
            _call(capture, 3, ctypes.byref(data), ctypes.byref(frames), ctypes.byref(flags), ctypes.byref(position), ctypes.byref(ticks))
            length = frames.value * FRAME
            sound = bytes(length) if flags.value & _SILENT or not data.value else ctypes.string_at(data.value, length)
            _call(capture, 4, frames)
            moment = time.perf_counter() - frames.value / RATE if flags.value & _NO_TIME else ticks.value / 10_000_000
            aligned.add(moment, sound)
