"""Keeps two copies from working with the same folders."""

from __future__ import annotations

import ctypes

from tempestedit import APP_NAME

_ALREADY_EXISTS = 183
_RESTORE = 9
_ANYONE = -1
_handle = None


def acquire() -> bool:
    """False if another copy runs already."""
    global _handle
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.restype = ctypes.c_void_p
    _handle = kernel.CreateMutexW(None, False, f"Local\\{APP_NAME}")
    return ctypes.get_last_error() != _ALREADY_EXISTS


def release() -> None:
    global _handle
    if _handle:
        ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(_handle))
        _handle = None


def bring_to_front() -> None:
    """Show the main window of the other copy, and allow it to come to the front by itself."""
    user = ctypes.windll.user32
    user.AllowSetForegroundWindow(_ANYONE)
    window = user.FindWindowW(None, APP_NAME)
    if window:
        if user.IsIconic(window):
            user.ShowWindow(window, _RESTORE)
        user.SetForegroundWindow(window)
