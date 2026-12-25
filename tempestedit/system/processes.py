"""Programs that start other programs: Windows ends all of them together."""

from __future__ import annotations

import ctypes
import subprocess
import sys
from typing import Any

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

if sys.platform == "win32":
    from ctypes import wintypes

    _KILL_ON_CLOSE = 0x2000
    _EXTENDED_LIMITS = 9

    class _Basic(ctypes.Structure):
        _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("flags", wintypes.DWORD),
                    ("c", ctypes.c_size_t), ("d", ctypes.c_size_t), ("e", wintypes.DWORD),
                    ("f", ctypes.c_size_t), ("g", wintypes.DWORD), ("h", wintypes.DWORD)]

    class _Extended(ctypes.Structure):
        _fields_ = [("basic", _Basic), ("io", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]

    _kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel.CreateJobObjectW.restype = wintypes.HANDLE
    _kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    _kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    _kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _kernel.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _kernel.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                                  ctypes.c_void_p]
    _kernel.CloseHandle.argtypes = [wintypes.HANDLE]

    class Family:
        """A process with everything it starts. Also ends when TempestEdit ends or crashes."""

        def __init__(self, command: list[str], **more: Any) -> None:
            self._group = _kernel.CreateJobObjectW(None, None)
            limits = _Extended()
            limits.basic.flags = _KILL_ON_CLOSE
            _kernel.SetInformationJobObject(self._group, _EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits))
            try:
                self.process = subprocess.Popen(command, creationflags=NO_WINDOW, **more)
            except BaseException:
                _kernel.CloseHandle(self._group)
                raise
            _kernel.AssignProcessToJobObject(self._group, int(self.process._handle))  # type: ignore[attr-defined]

        def alive(self) -> bool:
            """Whether any of them still runs. The first one may only have been a starter."""
            numbers = (ctypes.c_uint32 * 12)()  # JOBOBJECT_BASIC_ACCOUNTING_INFORMATION
            _kernel.QueryInformationJobObject(self._group, 1, numbers, ctypes.sizeof(numbers), None)
            return numbers[10] > 0

        def end(self) -> None:
            if self._group:
                _kernel.TerminateJobObject(self._group, 1)
                _kernel.CloseHandle(self._group)
                self._group = None
                self.process.wait()
else:
    class Family:
        """The Android app has none of the programs that need this."""

        def __init__(self, command: list[str], **more: Any) -> None:
            raise OSError("Only possible on Windows")
