"""The program behind the Android app. Its pages reach it through a small server on the phone itself."""

import http.client
import json
import os
import subprocess
import sys
import time

import pytest
from PIL import Image

from tempestedit.mobile import Program, Server


class Host:
    """The phone."""

    def __init__(self):
        self.chosen, self.calls = [], []

    def choose(self, kinds, several):
        return self.chosen

    def __getattr__(self, name):
        return lambda *values: self.calls.append((name, *values))


@pytest.fixture
def phone(tmp_path, monkeypatch):
    monkeypatch.setenv("TEMPESTEDIT_HOME", str(tmp_path / "home"))
    host = Host()
    program = Program(host, tmp_path / "Download" / "TempestEdit")
    server = Server(program.bridge)
    server.start()

    def ask(method, path, body=None, **headers):
        line = http.client.HTTPConnection("127.0.0.1", server.port, timeout=10)
        given = {"Host": f"127.0.0.1:{server.port}", "Origin": f"http://127.0.0.1:{server.port}", **headers}
        line.request(method, path, body, {name: value for name, value in given.items() if value})
        reply = line.getresponse()
        data = reply.read()
        line.close()
        return reply.status, data, reply.headers

    def api(name, *values):
        status, data, _ = ask("POST", f"/{server.key}/api/{name}", json.dumps(values))
        assert status == 200
        return json.loads(data)

    ask.host, ask.api, ask.key, ask.program = host, api, server.key, program
    yield ask
    server.close()


def test_pages(phone):
    status, page, headers = phone("GET", f"/{phone.key}/index.html")
    assert status == 200 and b'class="dark phone"' in page and b"js/phone.js" in page
    assert "default-src" in headers["Content-Security-Policy"]
    for file in ("js/main.js", "css/phone.css", "css/app.css"):
        assert phone("GET", f"/{phone.key}/{file}")[0] == 200, file


@pytest.mark.parametrize("path", ["index.html", "../index.html", "../../bridge.py", "%2e%2e/bridge.py", "..%5cbridge.py", "js/../../bridge.py",
                                  "C:/Windows/win.ini", "/etc/hosts", "tt/../../bridge.py", ".hidden.js", "js//main.js"])
def test_other_files_stay_closed(phone, path):
    assert phone("GET", f"/{phone.key}/{path}")[0] == (200 if path == "index.html" else 404)
    assert phone("GET", f"/wrong/{path}")[0] == 404
    assert phone("GET", f"/{path}")[0] == 404


def test_other_apps_and_pages_cannot_call_it(phone):
    path = f"/{phone.key}/api/boot"
    assert phone("POST", path, "[]")[0] == 200
    assert phone("POST", "/wrong/api/boot", "[]")[0] == 404
    assert phone("POST", path, "[]", Origin="https://example.com")[0] == 404
    assert phone("POST", path, "[]", Origin=None)[0] == 404
    assert phone("POST", path, "[]", Host="example.com")[0] == 404


def test_only_public_calls(phone):
    for name in ("_given", "__init__", "_show", "nothing", "_engine", ""):
        assert not phone.api(name)["ok"], name
    assert not phone.api("boot", 1, 2, 3)["ok"]
    assert not json.loads(phone("POST", f"/{phone.key}/api/boot", "{no json")[1])["ok"]


def test_choose_convert_open_and_share(phone, tmp_path):
    Image.new("RGB", (40, 30), "red").save(tmp_path / "a.png")
    phone.host.chosen = [str(tmp_path / "a.png")]
    phone.api("choose_files")
    events = phone.api("snapshot")["data"]["events"]
    assert "a.png" in json.dumps(events) or phone.api("image_details", str(tmp_path / "a.png"))["ok"]
    assert phone.api("submit", "image.convert", [str(tmp_path / "a.png")], {"format": "webp"})["ok"]
    end = time.monotonic() + 20
    while (job := phone.api("snapshot")["data"]["jobs"][0])["state"] != "done":
        assert time.monotonic() < end and job["state"] != "failed", job
        time.sleep(0.05)
    result = tmp_path / "Download" / "TempestEdit" / "a.webp"
    assert result.is_file() and not phone.program.busy()
    assert phone.api("show_output", job["id"])["ok"] and phone.api("share_output", job["id"])["ok"]
    assert ("open", str(result)) in phone.host.calls and ("share", [str(result)]) in phone.host.calls
    result.unlink()
    assert not phone.api("show_output", job["id"])["ok"]


def test_only_what_works_on_a_phone(tmp_path):
    """Office documents, ebooks, archives and a few formats need programs that only exist for PCs."""
    code = """
import json, sys
from pathlib import Path
from PIL import Image
from tempestedit import conversions, operations, mobile
from tempestedit.core import paths
from tempestedit.core.detect import detect
home = Path(sys.argv[1])
Image.new("RGB", (9, 9)).save(home / "a.png")
work = home / "job" / "result"
(work / "more").mkdir(parents=True)
(work / "more" / "x.txt").write_text("x")
moved = paths.publish(work, home / "out", "pages")
print(json.dumps([list(operations.OPERATIONS), conversions.targets(detect(home / "a.png")), (moved / "more" / "x.txt").read_text(), work.exists(),
                  [name for name in sys.modules if name.startswith("tempestedit.system.")]]))
"""
    environment = {**os.environ, "TEMPESTEDIT_PHONE": "1", "TEMPESTEDIT_HOME": str(tmp_path / "home"), "TEMPEST_DIR": str(tmp_path / "tempest")}
    done = subprocess.run([sys.executable, "-c", code, str(tmp_path)], env=environment, capture_output=True, text=True, check=True, timeout=60)
    offered, targets, text, left, modules = json.loads(done.stdout)
    assert {"image.convert", "animation", "pdf.build", "pdf.edit", "video.convert", "audio.convert"} <= set(offered)
    assert not [name for name in offered if name.startswith(("document.", "ebook.", "archive.", "pdf.ocr"))]
    assert "webp" in targets and not {"heic", "jxl", "txt"} & set(targets)
    assert text == "x" and not left
    assert not {"tempestedit.system.explorer", "tempestedit.system.recorder", "tempestedit.system.shortcuts"} & set(modules)
