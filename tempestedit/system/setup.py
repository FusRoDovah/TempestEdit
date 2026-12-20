"""What the installer and the uninstaller ask the program to do. No window is opened."""

from __future__ import annotations

import logging
import subprocess

from tempestedit.core import paths
from tempestedit.core.errors import ProcessingError
from tempestedit.core.settings import SettingsStore
from tempestedit.system import explorer, shortcuts

log = logging.getLogger(__name__)
INSTALL, CLEAN_UP = "--setup", "--cleanup"
_SETTINGS = ("menu_on", "send_to", "look_for_updates")


def install(wishes: list[str]) -> None:
    """Switch on what was chosen in the installer."""
    store = SettingsStore(paths.config_dir() / "settings.json")
    for wish in wishes:
        if wish in _SETTINGS:
            store.set(wish, True)
    explorer.apply(store.get())
    for kind in (shortcuts.START_MENU, shortcuts.DESKTOP, shortcuts.SEND_TO):
        if kind in wishes:
            shortcuts.add(kind)


def clean_up() -> None:
    """Take the entries out of Windows again. Those of another copy of TempestEdit stay."""
    if explorer.is_mine():
        explorer.remove()
    for kind in (shortcuts.START_MENU, shortcuts.DESKTOP, shortcuts.SEND_TO):
        if shortcuts.is_mine(kind):
            shortcuts.remove(kind)


def run(arguments: list[str]) -> None:
    try:
        install(arguments[1:]) if arguments[0] == INSTALL else clean_up()
    except (OSError, ProcessingError, subprocess.SubprocessError):
        log.exception("%s failed", arguments[0])  # the installer goes on; the settings offer the same
