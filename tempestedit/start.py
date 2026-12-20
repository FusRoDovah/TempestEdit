"""The way in: the normal start, and the one from the menu of Explorer."""

from __future__ import annotations

import sys

from tempestedit import handoff
from tempestedit.system import single_instance

PENDING = "--pending"  # started by a copy that was about to end when something new arrived


def main() -> None:
    arguments = sys.argv[1:]
    if arguments[:1] in (["--setup"], ["--cleanup"]):  # from the installer
        from tempestedit.system import setup
        setup.run(arguments)
        return
    action, files = handoff.parse(arguments)
    if PENDING not in arguments:
        handoff.send(action, files)
    if not single_instance.acquire():
        if handoff.is_loud(action):
            single_instance.bring_to_front()
        return
    from tempestedit import app
    app.main()
