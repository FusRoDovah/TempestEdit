"""The installer, the shortcuts and the look for new versions. Windows itself is never changed here."""

import io
import json
import sys
import time
import zipfile
from pathlib import Path

import pytest

from tempestedit import bridge
from tempestedit.core.errors import ProcessingError
from tempestedit.core.settings import SettingsStore
from tempestedit.system import explorer, setup, shortcuts, update

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "setup"))
import files  # noqa: E402


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("TEMPESTEDIT_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    monkeypatch.setattr(explorer, "apply", lambda settings: None)
    monkeypatch.setattr(explorer, "is_mine", lambda: False)
    return tmp_path


def package(folder, *names):
    file = folder / "package.zip"
    with zipfile.ZipFile(file, "w") as content:
        for name in names:
            content.writestr(name, name)
    return file


def names(folder):
    return sorted(file.relative_to(folder).as_posix() for file in folder.rglob("*") if file.is_file())


# Files


def test_install_update_and_remove(tmp_path):
    place, steps = tmp_path / "place", []
    files.unpack(package(tmp_path, "TempestEdit/TempestEdit.exe", "TempestEdit/_internal/old.dll"), place, steps.append)
    assert names(place) == ["TempestEdit.exe", "_internal/old.dll", files.LIST] and steps[-1] == 1
    (place / "mine.txt").write_text("not yours")
    files.unpack(package(tmp_path, "TempestEdit/TempestEdit.exe", "TempestEdit/bin/new.dll"), place, steps.append)
    assert names(place) == ["TempestEdit.exe", "bin/new.dll", files.LIST, "mine.txt"]
    files.delete_listed(place)
    assert names(place) == ["mine.txt"] and not (place / "bin").exists()


def test_nothing_outside_is_touched(tmp_path):
    place, other = tmp_path / "place", tmp_path / "other.txt"
    other.write_text("stays")
    with pytest.raises(ValueError):
        files.unpack(package(tmp_path, "TempestEdit/../../other.txt"), place, lambda _: None)
    (place / files.LIST).write_text(f"../other.txt\n{other}\n\n.\n", encoding="utf-8")
    files.delete_listed(place)
    assert other.read_text() == "stays" and place.is_dir()


def test_folders_with_other_files_are_refused(tmp_path):
    (tmp_path / "x.txt").write_text("x")
    assert files.problem_with(tmp_path) and files.problem_with(Path("relative"))
    assert not files.problem_with(tmp_path / "new")


# Windows


def test_wishes_of_the_installer(home, monkeypatch):
    made = []
    monkeypatch.setattr(shortcuts, "add", made.append)
    setup.run(["--setup", "menu_on", "desktop", "look_for_updates", "parallel"])
    settings = SettingsStore(home / "home" / "settings.json").get()
    assert settings.menu_on and settings.look_for_updates and not settings.send_to and settings.parallel == 3
    assert made == ["desktop"]


def test_shortcuts(home, monkeypatch):
    for kind in (shortcuts.START_MENU, shortcuts.SEND_TO):
        shortcuts.add(kind)
        assert shortcuts._link(kind).read_bytes()[:4] == b"L\0\0\0" and shortcuts.is_mine(kind)
    shortcuts._note(shortcuts.SEND_TO).write_text("C:\\other\\TempestEdit.exe ", encoding="utf-8")
    monkeypatch.setattr(shortcuts, "DESKTOP", "unused")
    setup.run(["--cleanup"])
    assert not shortcuts._link(shortcuts.START_MENU).exists()
    assert shortcuts._link(shortcuts.SEND_TO).exists()  # belongs to another copy


# New versions


@pytest.fixture
def github(home, monkeypatch):
    asked = []

    def answer(request, timeout):
        asked.append(request)
        if not answer.tag:
            raise OSError("no connection")
        return io.BytesIO(json.dumps({"tag_name": answer.tag}).encode())

    monkeypatch.setattr(update.urllib.request, "urlopen", answer)
    monkeypatch.setattr(update, "__version__", "1.9.0")
    answer.tag, answer.asked = "v1.10.0", asked
    return answer


def test_only_real_and_newer_versions(github):
    assert [update.newer(tag) for tag in ("v1.10.0", "v1.9.0", "v1.8.9", "v2.0.0-beta", "", None, "v1.9")] == ["1.10.0", "", "", "", "", "", ""]


def test_asks_once_a_day(github, monkeypatch):
    assert update.known() == update.known() == "1.10.0" and len(github.asked) == 1
    now = time.time()
    monkeypatch.setattr(update.time, "time", lambda: now + 2 * 24 * 3600)
    github.tag = ""
    with pytest.raises(ProcessingError):
        update.known()


def test_nobody_is_asked_without_permission(github, app, tmp_path):
    api = bridge.Bridge(app.engine, app.settings, app.history, tmp_path)
    assert api.update_look(False)["data"] == "" and not github.asked
    assert api.update_look(True)["data"] == "1.10.0"
