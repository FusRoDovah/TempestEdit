import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tempestedit.core.history import History
from tempestedit.core.jobs import JobEngine
from tempestedit.core.settings import SettingsStore


@pytest.fixture(autouse=True)
def shared_themes(tmp_path_factory, monkeypatch):
    """Tests never touch the real shared Tempest theme folder (%APPDATA%\\Tempest)."""
    folder = tmp_path_factory.mktemp("tempest")
    monkeypatch.setenv("TEMPEST_DIR", str(folder))
    return folder


class App:
    def __init__(self, folder):
        self.out = folder / "out"
        self.temp = folder / "temp"
        self.settled = []
        self.settings = SettingsStore(folder / "settings.json")
        self.settings.set("output_dir", str(self.out))
        self.history = History(folder / "history.db")
        self.engine = JobEngine(self.settings, self.history, self.temp, self.settled.append)

    def wait(self, jobs=1):
        deadline = time.monotonic() + 20
        while len(self.settled) < jobs:
            assert time.monotonic() < deadline, "job did not finish"
            time.sleep(0.01)
        return self.engine.views()


@pytest.fixture
def app(tmp_path):
    return App(tmp_path)
