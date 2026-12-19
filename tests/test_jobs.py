import threading

import pytest
from PIL import Image

from tempestedit import operations
from tempestedit.core.errors import ProcessingError
from tempestedit.core.settings import SettingsStore


def images(folder, count):
    folder.mkdir(exist_ok=True)
    files = []
    for number in range(count):
        files.append(folder / f"photo {number}.png")
        Image.new("RGB", (30, 20), (number, 0, 0)).save(files[-1])
    return files


def test_batch(app, tmp_path):
    files = images(tmp_path / "in", 6)
    original = files[0].read_bytes()
    app.engine.submit("image.convert", files, {"format": "webp"})
    job, = app.wait()
    assert (job["state"], job["done"], job["progress"]) == ("done", 6, 1.0)
    assert sorted(f.name for f in app.out.iterdir()) == [f"photo {n}.webp" for n in range(6)]
    assert files[0].read_bytes() == original
    assert not list(app.temp.iterdir())
    assert len(app.history.search()) == 6
    assert len(app.settled) == 1


def test_never_overwrites_even_in_parallel(app, tmp_path):
    files = [images(tmp_path / f"folder{n}", 1)[0] for n in range(5)]
    app.engine.submit("image.convert", files, {"format": "png"})
    app.wait()
    assert sorted(f.name for f in app.out.iterdir()) == \
        ["photo 0 (1).png", "photo 0 (2).png", "photo 0 (3).png", "photo 0 (4).png", "photo 0.png"]


def test_beside_the_original_keeps_it(app, tmp_path):
    app.settings.set("output_mode", "beside")
    file, = images(tmp_path / "in", 1)
    app.engine.submit("image.convert", [file], {"format": "png"})
    app.wait()
    assert sorted(f.name for f in file.parent.iterdir()) == ["photo 0 (1).png", "photo 0.png"]


def test_one_bad_file_does_not_stop_the_rest_and_can_be_retried(app, tmp_path):
    good, bad = images(tmp_path / "in", 2)
    intact = bad.read_bytes()
    bad.write_bytes(intact[:40])
    app.engine.submit("image.convert", [good, bad, tmp_path / "gone.png"], {"format": "jpg"})
    job, = app.wait()
    assert (job["state"], job["done"], job["failed"]) == ("failed", 1, 2)
    assert all(item["error"] for item in job["items"][1:])
    assert [f.name for f in app.out.iterdir()] == ["photo 0.jpg"]
    bad.write_bytes(intact)
    app.engine.retry(job["id"])
    job, = app.wait(2)
    assert (job["done"], job["failed"]) == (2, 1)


class Slow(operations.Operation):
    id, title = "test.slow", "Slow"

    def __init__(self):
        self.go = threading.Event()
        self.running = self.most = 0
        self.started = threading.Semaphore(0)
        self.lock = threading.Lock()

    def accepts(self, info):
        return True

    def clean(self, options):
        return options

    def summary(self, options):
        return ""

    def run(self, info, options, folder, context):
        with self.lock:
            self.running += 1
            self.most = max(self.most, self.running)
        self.started.release()
        self.go.wait(10)
        with self.lock:
            self.running -= 1
        context.step(0.5)
        target = folder / "result.txt"
        target.write_text("x")
        return target


@pytest.fixture
def slow(monkeypatch):
    operation = Slow()
    monkeypatch.setitem(operations.OPERATIONS, operation.id, operation)
    yield operation
    operation.go.set()


def test_parallel_limit(app, tmp_path, slow):
    app.settings.set("parallel", 2)
    app.engine.submit("test.slow", images(tmp_path / "in", 5), {})
    slow.started.acquire(timeout=5)
    slow.started.acquire(timeout=5)
    slow.go.set()
    app.wait()
    assert slow.most == 2


def test_cancel(app, tmp_path, slow):
    app.settings.set("parallel", 1)
    job = app.engine.submit("test.slow", images(tmp_path / "in", 3), {})
    slow.started.acquire(timeout=5)
    with pytest.raises(ProcessingError):
        app.engine.remove(job.id)
    app.engine.cancel(job.id)
    slow.go.set()
    view, = app.wait()
    assert view["state"] == "cancelled"
    assert not app.out.exists() and not app.history.search()
    app.engine.remove(job.id)
    assert app.engine.views() == []


def test_history_search_limit_and_removal(app, tmp_path):
    app.history.limit = 3
    app.engine.submit("image.convert", images(tmp_path / "in", 5), {"format": "webp"})
    app.wait()
    assert len(app.history.search()) == 3
    app.history.limit = 100
    app.engine.submit("image.convert", images(tmp_path / "100%", 1), {"format": "webp"})
    app.wait(2)
    entry, = app.history.search("100%")
    assert app.history.get(entry["id"])["options"]["format"] == "webp"
    app.history.remove(entry["id"])
    assert not app.history.search("100%")


def test_settings_survive_damage(tmp_path):
    file = tmp_path / "settings.json"
    store = SettingsStore(file)
    store.set("parallel", 99)
    assert SettingsStore(file).get().parallel == 8
    with pytest.raises(ValueError):
        store.set("output_dir", "relative")
    file.write_text('{"parallel": "x", "image_quality": 40, "old": 1}')
    assert (SettingsStore(file).get().parallel, SettingsStore(file).get().image_quality) == (3, 40)
