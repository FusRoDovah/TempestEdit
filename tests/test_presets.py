import sys

import pytest
from PIL import Image

from tempestedit import operations
from tempestedit.bridge import Bridge
from tempestedit.core import paths
from tempestedit.core.errors import ProcessingError
from tempestedit.core.presets import Presets
from tempestedit.operations import animation, video
from tempestedit.system import send_to


@pytest.fixture
def presets(tmp_path):
    return Presets(tmp_path / "presets.json")


def cleaned(operation, **options):
    return operations.find(operation).clean(options)


def test_kept_after_a_restart(tmp_path, presets):
    presets.add("  For   the web ", "image.convert", cleaned("image.convert", format="webp", quality=60))
    [entry] = Presets(tmp_path / "presets.json").views()
    assert entry["name"] == "For the web" and "WEBP" in entry["summary"].upper()
    assert presets.get(entry["id"])[1]["quality"] == 60


def test_same_name_replaces(presets):
    for quality in (50, 70):
        presets.add("Web", "image.convert", cleaned("image.convert", format="webp", quality=quality))
    [entry] = presets.views()
    assert presets.get(entry["id"])[1]["quality"] == 70
    assert presets.remove(entry["id"]) is None and presets.views() == []
    with pytest.raises(ProcessingError):
        presets.get(entry["id"])


def test_files_and_passwords_are_not_kept(tmp_path, presets):
    file = str(tmp_path / "a.mp4")
    presets.add("cut", "video.convert", cleaned("video.convert", clips=[file], segments=[[0, 1, 2]]))
    presets.add("gif", "animation", cleaned("animation", clips=[{"path": file}], frames=[[0, 0, 50]], speed=200))
    for entry in presets.views():
        operation, options = presets.get(entry["id"])
        assert file not in str(options)
        assert not operations.find(operation).clean(options).get("segments")
    with pytest.raises(ProcessingError, match="Passwords"):
        presets.add("x", "archive.extract", cleaned("archive.extract", password="secret"))
    with pytest.raises(ProcessingError):
        presets.add("x", "pdf.edit", {})
    with pytest.raises(ProcessingError):
        presets.add("  ", "image.convert", cleaned("image.convert"))


def test_damaged_store(tmp_path):
    (tmp_path / "presets.json").write_text('[1, {"operation": "gone"}, {"operation": "image.convert"}]')
    assert Presets(tmp_path / "presets.json").views() == []


def test_from_job_to_other_files(app, tmp_path, presets):
    for name in ("a.png", "b.png"):
        Image.new("RGB", (40, 20), "red").save(tmp_path / name)
    (tmp_path / "c.txt").write_text("text")
    bridge = Bridge(app.engine, app.settings, app.history, tmp_path / "preview", presets)
    job = app.engine.submit("image.convert", [tmp_path / "a.png"], {"format": "webp"})
    app.wait()
    [preset] = bridge.preset_save(job.id, "web")["data"]
    reply = bridge.preset_run(preset["id"], [str(tmp_path / "b.png"), str(tmp_path / "c.txt"), str(tmp_path / "gone.png")])
    assert reply["data"] == 1
    app.wait(2)
    assert (app.out / "b.webp").is_file()
    entry = app.history.search()[0]["id"]
    assert len(bridge.preset_from_history(entry, "again")["data"]) == 2


# Transitions


@pytest.mark.parametrize("transition", animation.TRANSITIONS)
def test_transitions_begin_and_end_right(transition):
    here, there = Image.new("RGB", (40, 30), "red"), Image.new("RGB", (40, 30), "blue")
    assert animation._between(here, there, 0.0, transition).getpixel((5, 5)) == (255, 0, 0)
    assert animation._between(here, there, 1.0, transition).getcolors() == [(1200, (0, 0, 255))]


@pytest.mark.parametrize("transition, new", [("push-left", (39, 15)), ("slide-right", (0, 15)), ("wipe-up", (20, 29)), ("wipe-down", (20, 0)),
                                             ("circle", (20, 15))])
def test_transitions_come_from_the_right_side(transition, new):
    here, there = Image.new("RGB", (40, 30), "red"), Image.new("RGB", (40, 30), "blue")
    half = animation._between(here, there, 0.5, transition)
    assert half.getpixel(new) == (0, 0, 255)
    assert half.getpixel((0, 0) if new != (0, 15) and new != (20, 0) else (39, 29)) == (255, 0, 0)


# Graphics card


def test_without_a_graphics_card_the_processor_does_it(monkeypatch):
    monkeypatch.setattr(video, "hardware", lambda codec: "")
    options = cleaned("video.convert", effort="hardware")
    assert "libx264" in video._codec_args("h264", options)
    monkeypatch.setattr(video, "hardware", lambda codec: "h264_nvenc")
    assert "h264_nvenc" in video._codec_args("h264", options)


# Places


def test_temporary_folder_of_the_user(tmp_path, monkeypatch):
    paths._chosen_temp.cache_clear()
    config = tmp_path / "config"
    monkeypatch.setattr(paths, "config_dir", lambda: config)
    paths.write_json(config / "settings.json", {"temp_dir": str(tmp_path / "big drive")})
    folder = paths.temp_dir()
    assert folder.is_dir() and folder.parent == tmp_path / "big drive"  # never the chosen folder itself: it gets emptied
    paths._chosen_temp.cache_clear()
    paths.write_json(config / "settings.json", {"temp_dir": ""})
    assert paths.temp_dir() == paths.local_dir() / "temp"
    paths._chosen_temp.cache_clear()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_send_to(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(send_to.paths, "local_dir", lambda: tmp_path / "local")
    send_to.add()
    link = tmp_path / "Microsoft" / "Windows" / "SendTo" / "TempestEdit.lnk"
    assert b"L\x00\x00\x00" == link.read_bytes()[:4]
    send_to.remove()
    assert not link.exists()
