"""The menu of Explorer: registry, hand-over between copies, and what the entries do."""

import os
import subprocess
import sys
import winreg
from pathlib import Path

import pytest
from PIL import Image

from tempestedit import bridge, conversions, handoff, menu
from tempestedit.core.detect import detect
from tempestedit.core.settings import Settings, SettingsStore
from tempestedit.system import explorer, tools

ROOT = Path(__file__).resolve().parents[1]
ALL = {"convert": True, "compress": True, "tools": True, "archive": True}


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("TEMPESTEDIT_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(handoff.time, "sleep", lambda _: None)


@pytest.fixture
def registry(monkeypatch):
    monkeypatch.setattr(explorer, "BASE", "Software\\TempestEditTest")
    monkeypatch.setattr(explorer, "_announce", lambda: None)
    yield
    for name in explorer._children(""):
        explorer._delete(name)
    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, "Software\\TempestEditTest")


def value(path, name=""):
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, f"{explorer.BASE}\\{path}") as key:
        return winreg.QueryValueEx(key, name)[0]


def test_menu_is_written_and_removed_without_a_trace(registry):
    # Something of another program at the same place has to stay.
    explorer._write("SystemFileAssociations\\.png\\shell\\Other", MUIVerb="Other")
    explorer.apply(Settings())
    assert explorer._children("") == ["SystemFileAssociations"]  # off at first
    explorer.apply(Settings(menu_on=True))
    menu_name = value("SystemFileAssociations\\.png\\shell\\TempestEdit", "ExtendedSubCommandsKey")
    assert value(f"{menu_name}\\shell\\01", "MUIVerb") == "Convert to"
    command = value(f"{menu_name}.01\\shell\\01\\command")
    assert command.endswith('--menu convert:jpg "%1"') and "__main__.py" in command
    assert value("*\\shell\\TempestEdit", "MUIVerb") == "TempestEdit" and "Directory" in explorer._children("")
    assert explorer.is_current(ALL) and not explorer.is_current({**ALL, "tools": False})
    explorer.apply(Settings(menu_on=True, menu_convert=False))
    assert value(f"{menu_name}\\shell\\01", "MUIVerb") == "Compress"
    explorer.apply(Settings())
    assert not any("TempestEdit" in name for name in explorer._children(""))
    assert explorer._children("SystemFileAssociations") == [".png"]
    assert explorer._children("SystemFileAssociations\\.png\\shell") == ["Other"]


def test_every_entry_is_known():
    for _, kind, ending in explorer._places():
        for title, action in explorer.entries(kind, ending, ALL):
            assert title
            if isinstance(action, list):
                assert action and all(entry[1].split(":")[1] in conversions.CATALOG for entry in action), ending
            else:
                assert action.split(":")[0] in ("compress", "extract", "open", "pack")
    assert [title for title, _ in explorer.entries("", "", ALL)] == ["Pack as ZIP", "Pack as 7Z", "Open with TempestEdit"]
    assert "JPG" not in [title for title, _ in explorer.entries("image", "jpeg", ALL)[0][1]]


def test_selection_arrives_together(home):
    for name in ("a", "b", "a"):
        handoff.send("pack:zip", [f"C:\\{name}.txt"])
    handoff.send("open", [])
    assert handoff.waiting()
    assert handoff.take() == [("pack:zip", ["C:\\a.txt", "C:\\b.txt"]), ("open", [])]
    assert not handoff.waiting() and handoff.take() == []


def test_old_and_broken_wishes(home):
    handoff.send("open", ["x"])
    old, = handoff._wishes()
    os.utime(old, (0, 0))
    handoff.clear_old()
    assert not handoff.waiting()
    (handoff._folder() / "1.json").write_text("{")
    assert handoff.take() == [] and not handoff.waiting()


def test_arguments():
    assert handoff.parse([]) == ("open", []) and handoff.parse(["a.png"]) == ("open", ["a.png"])
    assert handoff.parse(["--menu", "convert:png", "a b.jpg"]) == ("convert:png", ["a b.jpg"])
    assert handoff.parse(["--pending"]) == ("open", [])
    assert handoff.is_loud("open:gif") and not handoff.is_loud("pack:zip")


def test_light_start():
    """Explorer starts this once per file, so it must not load the whole app."""
    code = "import sys; import tempestedit.start; print([m for m in ('PIL', 'numpy', 'webview', 'tempestedit.bridge') if m in sys.modules])"
    assert subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True).stdout.strip() == "[]"


@pytest.mark.skipif(not tools.find("7z"), reason="needs 7-Zip")
def test_actions(app, tmp_path):
    files = []
    for number in range(3):
        files.append(tmp_path / f"{number}.png")
        Image.new("RGB", (40, 40), (number, 0, 0)).save(files[-1])
    (tmp_path / "x.bin").write_bytes(b"\0\1")
    problems = menu.run(app.engine, "convert:jpg", [*map(str, files), str(tmp_path / "x.bin"), str(tmp_path / "gone.png")], True)
    assert len(problems) == 2 and problems[0].startswith("x.bin")
    assert menu.run(app.engine, "pack:zip", [*map(str, files)], True) == []
    assert menu.run(app.engine, "compress", [str(files[0])], False) == []
    app.wait(3)
    assert sorted(file.name for file in tmp_path.glob("*.jpg")) == ["0.jpg", "1.jpg", "2.jpg"]
    packed = next(tmp_path.glob("*.zip"))
    assert [file.name for file in app.out.iterdir()] == ["0.png"]
    menu.run(app.engine, "extract", [str(packed)], True)
    app.wait(4)
    assert len(list((tmp_path / packed.stem).iterdir())) == 3


def test_compress_fits_the_kind_of_file(tmp_path):
    Image.new("RGB", (9, 9)).save(tmp_path / "a.bmp")
    assert menu.compress(detect(tmp_path / "a.bmp"))[1]["format"] == "webp"
    (tmp_path / "a.txt").write_text("a")
    with pytest.raises(Exception, match="smaller"):
        menu.compress(detect(tmp_path / "a.txt"))


def test_settings_are_kept(tmp_path):
    store = SettingsStore(tmp_path / "s.json")
    store.set("menu_compress", False)
    again = SettingsStore(tmp_path / "s.json").get()
    assert not again.menu_compress and not again.menu_on and again.menu_output == "beside"


def test_switch_in_the_settings(app, registry, tmp_path):
    api = bridge.Bridge(app.engine, app.settings, app.history, tmp_path)
    assert api.set_setting("menu_on", True)["data"]["menu_on"]
    assert "*" in explorer._children("")
    assert api.set_setting("menu_on", False)["ok"]
    assert not any("TempestEdit" in name for name in explorer._children(""))
    explorer._write("Other", default="x")  # so that the fixture finds its key
