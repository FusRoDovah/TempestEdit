"""Archives, with the real 7-Zip."""

import io
import os
import subprocess
import tarfile
import zipfile

import pytest

from tempestedit import bridge, operations
from tempestedit.core import archives, paths
from tempestedit.core.detect import detect
from tempestedit.core.errors import Cancelled, ProcessingError
from tempestedit.operations.base import Context
from tempestedit.system import tools

pytestmark = pytest.mark.skipif(not tools.find("7z"), reason="needs 7-Zip")
SECRET = 'pä ß"1 -x'


def run(operation, file, folder, context=None, **options):
    op = operations.find(operation)
    work = folder / "work" / os.urandom(4).hex()
    work.mkdir(parents=True)
    info = detect(file)
    op.check(info)
    options = op.clean(options)
    return paths.publish(op.run(info, options, work, context or Context()), folder / "out", op.name(info, options))


def tree(folder):
    return {str(file.relative_to(folder)).replace("\\", "/"): file.read_bytes() for file in folder.rglob("*") if file.is_file()}


@pytest.fixture
def files(tmp_path):
    folder = tmp_path / "in" / "Ördner 1"
    (folder / "leer").mkdir(parents=True)
    (folder / "日本 [x].txt").write_text("hello")
    (folder / "big.txt").write_text("long text " * 5000)
    (tmp_path / "in" / "one.txt").write_text("one")
    return tmp_path / "in"


@pytest.mark.parametrize("fmt", ["zip", "7z", "tar", "tar.gz", "tar.bz2", "tar.xz"])
def test_there_and_back(tmp_path, files, fmt):
    folder, one = files / "Ördner 1", files / "one.txt"
    made = run("archive.create", folder, tmp_path, format=fmt, sources=[str(folder), str(one)], name="my.pack")
    assert made.name == f"my.pack.{fmt}" and detect(made).format == fmt
    entries = [entry.path for entry in archives.read(made, fmt)[1]]
    assert "one.txt" in entries and "Ördner 1\\leer" in entries
    back = run("archive.extract", made, tmp_path)
    assert back.name == "my.pack" and tree(back) == tree(files) and (back / "Ördner 1" / "leer").is_dir()


@pytest.mark.parametrize("fmt", ["gz", "bz2", "xz"])
def test_single_files(tmp_path, files, fmt):
    made = run("archive.create", files / "one.txt", tmp_path, format=fmt)
    assert made.name == f"one.txt.{fmt}" and detect(made).format == fmt
    back = run("archive.extract", made, tmp_path)
    assert back.name == "one.txt" and back.read_text() == "one"
    assert tree(run("archive.extract", run("archive.convert", made, tmp_path, format="zip"), tmp_path)) == {"one.txt": b"one"}
    with pytest.raises(ProcessingError, match="single file"):
        run("archive.create", files / "Ördner 1", tmp_path, format=fmt)


@pytest.mark.parametrize(("fmt", "hidden"), [("zip", False), ("7z", False), ("7z", True)])
def test_passwords(tmp_path, files, fmt, hidden):
    secret = SECRET if fmt == "7z" else '"a b -x'
    made = run("archive.create", files / "Ördner 1", tmp_path, format=fmt, password=secret, hide_names=hidden)
    assert b"hello" not in made.read_bytes()
    with pytest.raises(ProcessingError, match="protected"):
        run("archive.extract", made, tmp_path)
    with pytest.raises(ProcessingError, match="wrong"):
        run("archive.extract", made, tmp_path, password="other")
    back = run("archive.extract", made, tmp_path, password=secret)
    assert back.name == "Ördner 1" and tree(back) == tree(files / "Ördner 1")  # not Ördner 1/Ördner 1
    if hidden:
        with pytest.raises(ProcessingError, match="protected"):
            archives.read(made, fmt)
    opened = run("archive.convert", made, tmp_path, format="tar.gz", password=secret)
    assert len(tree(run("archive.extract", opened, tmp_path))) == 2
    with pytest.raises(ProcessingError, match="wrong"):
        archives.check(made, "other")
    archives.check(made, secret)
    with pytest.raises(ProcessingError, match="ZIP"):
        run("archive.create", made, tmp_path, format="zip", password="ä")


def test_history_never_repeats_without_the_password(app, files):
    app.engine.submit("archive.create", [files / "one.txt"], {"format": "zip", "password": "x"})
    app.wait()
    stored = app.history.search()[0]["options"]
    assert "password" not in stored
    with pytest.raises(ProcessingError, match="never stored"):
        app.engine.submit("archive.create", [files / "one.txt"], stored)


def test_only_some_files(tmp_path, files):
    folder = files / "Ördner 1"
    made = run("archive.create", folder, tmp_path, without=[str(folder / "big.txt")])
    assert zipfile.ZipFile(made).testzip() is None
    assert not any("big" in entry.path for entry in archives.read(made, "zip")[1])
    made = run("archive.create", folder, tmp_path, sources=[str(folder), str(files / "one.txt")])
    assert made.stem == "in"
    assert list(tree(run("archive.extract", made, tmp_path, wanted=["one.txt"]))) == ["one.txt"]
    assert len(tree(run("archive.extract", made, tmp_path, wanted=["Ördner 1"]))) == 2
    with pytest.raises(ProcessingError, match="not in the archive"):
        run("archive.extract", made, tmp_path, wanted=["nothing"])


def test_same_names(tmp_path):
    given = []
    for name in "abc":
        (tmp_path / name / "x").mkdir(parents=True)
        (tmp_path / name / "cover.jpg").write_text(name)
        given.append(str(tmp_path / name / "cover.jpg"))
    made = run("archive.create", tmp_path / "a" / "cover.jpg", tmp_path, sources=given)
    assert tree(run("archive.extract", made, tmp_path)) == {"cover.jpg": b"a", "cover (2).jpg": b"b", "cover (3).jpg": b"c"}
    with pytest.raises(ProcessingError, match="Two folders"):
        run("archive.create", tmp_path / "a", tmp_path, sources=[str(tmp_path / "a" / "x"), str(tmp_path / "b" / "x")])


def test_parts(tmp_path):
    big = tmp_path / "big.bin"
    big.write_bytes(os.urandom(2_500_000))
    made = run("archive.create", big, tmp_path, format="7z", part=1)
    assert sorted(file.name for file in made.iterdir()) == ["big.7z.001", "big.7z.002", "big.7z.003"]
    back = run("archive.extract", made / "big.7z.001", tmp_path)
    assert back.name == "big (1)" and tree(back) == {"big.bin": big.read_bytes()}
    (made / "big.7z.002").unlink()
    with pytest.raises(ProcessingError, match="incomplete|damaged"):
        run("archive.extract", made / "big.7z.001", tmp_path)
    assert run("archive.create", big, tmp_path, part=50).name == "big.zip"


def test_evil_archives_stay_in_their_folder(tmp_path):
    with tarfile.open(tmp_path / "evil.tar.gz", "w:gz") as made:
        def add(name, data=b"", **more):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            for key, value in more.items():
                setattr(info, key, value)
            made.addfile(info, io.BytesIO(data))
        add("d/real.txt", b"real")
        add("d/link.txt", type=tarfile.SYMTYPE, linkname="real.txt")
        add("again.txt", type=tarfile.SYMTYPE, linkname="d/link.txt")
        add("windows", type=tarfile.SYMTYPE, linkname="C:/Windows")
        add("up", type=tarfile.SYMTYPE, linkname="../../../secret.txt")
        add("../../out.txt", b"1")
        add("C:/Windows/abs.txt", b"2")
        add("a.txt", b"small")
        add("A.txt", b"large")
    (tmp_path / "secret.txt").write_text("secret")
    back = run("archive.extract", tmp_path / "evil.tar.gz", tmp_path)
    found = tree(back)
    assert found["d/link.txt"] == found["again.txt"] == b"real"
    assert "up" not in found and "windows" not in found and b"secret" not in found.values()
    assert sorted(value for name, value in found.items() if name.lower().startswith("a") and name != "again.txt") == [b"large", b"small"]
    assert not any(file.is_symlink() for file in back.rglob("*"))
    assert {file.name for file in tmp_path.iterdir()} == {"evil.tar.gz", "secret.txt", "work", "out"}
    # From one TAR to another nothing is lost.
    other = run("archive.convert", tmp_path / "evil.tar.gz", tmp_path, format="tar.xz")
    with tarfile.open(other) as opened:
        assert opened.getmember("again.txt").issym()


def test_damaged_and_empty(tmp_path, files):
    made = run("archive.create", files / "Ördner 1", tmp_path, format="7z")
    data = bytearray(made.read_bytes())
    data[40] ^= 255
    made.write_bytes(data)
    with pytest.raises(ProcessingError, match="damaged"):
        run("archive.extract", made, tmp_path)
    with pytest.raises(ProcessingError, match="damaged"):
        archives.check(made)
    zipfile.ZipFile(tmp_path / "empty.zip", "w").close()
    with pytest.raises(ProcessingError, match="empty"):
        run("archive.extract", tmp_path / "empty.zip", tmp_path)


def test_too_large_is_refused_before(tmp_path, monkeypatch, files):
    made = run("archive.create", files / "Ördner 1", tmp_path)
    monkeypatch.setattr(archives.shutil, "disk_usage", lambda _: type("U", (), {"free": 1000}))
    with pytest.raises(ProcessingError, match="free"):
        run("archive.extract", made, tmp_path)


def test_cancel(tmp_path, files):
    with pytest.raises(Cancelled):
        run("archive.create", files / "one.txt", tmp_path, Context(lambda: True))


def test_locked_file_is_reported(tmp_path, files):
    import ctypes
    handle = ctypes.windll.kernel32.CreateFileW(str(files / "one.txt"), 0x80000000, 0, None, 3, 0, None)  # nobody else may read
    try:
        with pytest.raises(ProcessingError, match="one.txt"):
            run("archive.create", files / "Ördner 1", tmp_path, sources=[str(files / "one.txt"), str(files / "Ördner 1")])
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


def test_files_from_the_internet_stay_marked(tmp_path, files):
    made = run("archive.create", files / "one.txt", tmp_path)
    with open(f"{made}:Zone.Identifier", "w") as mark:
        mark.write("[ZoneTransfer]\nZoneId=3\n")
    back = run("archive.extract", made, tmp_path)
    assert "ZoneId=3" in open(f"{back / 'one.txt'}:Zone.Identifier").read()


def test_other_formats(tmp_path, files):
    subprocess.run(["makecab", "/D", "CompressionType=LZX", str(files / "one.txt"), str(tmp_path / "a.cab")], check=True, capture_output=True)
    assert detect(tmp_path / "a.cab").format == "cab"
    assert tree(run("archive.extract", tmp_path / "a.cab", tmp_path)) == {"one.txt": b"one"}


@pytest.mark.parametrize(("name", "title"), [("a.tar.gz", "a"), ("a.tgz", "a"), ("v1.2.zip", "v1.2"), ("a.7z.001", "a"),
                                             ("film.part01.rar", "film"), ("a.part2.zip", "a.part2"), ("none", "none")])
def test_titles(tmp_path, name, title):
    assert archives.title_of(tmp_path / name) == title


def test_listing_for_the_interface(app, tmp_path, files):
    api = bridge.Bridge(app.engine, app.settings, app.history, tmp_path)
    made = run("archive.create", files / "Ördner 1", tmp_path, format="7z", password="x", hide_names=True)
    assert "protected" in api.archive_list(str(made), "")["data"]["locked"]
    found = api.archive_list(str(made), "x")["data"]
    assert (found["files"], found["folders"], found["encrypted"], found["size"]) == (2, 2, True, 50_005)
    assert api.archive_check(str(made), "x")["ok"]
    folder = bridge.inspect([str(files)])["files"]
    assert {entry["folder"] for entry in folder} == {str(files)}


@pytest.mark.parametrize(("name", "first"), [("a.part1.rar", True), ("a.part01.rar", True), ("a.part2.rar", False), ("a.part010.rar", False), ("a.rar", True)])
def test_later_parts_belong_to_the_first(tmp_path, name, first):
    (tmp_path / name).write_bytes(b"Rar!\x1a\x07\x01\x00" + bytes(100))
    assert archives.usable(detect(tmp_path / name)) is first
