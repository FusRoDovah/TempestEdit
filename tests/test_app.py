"""The page of the app has to load completely, also when all its files are asked for at once."""

import time
from concurrent.futures import ThreadPoolExecutor
from urllib.error import URLError
from urllib.request import urlopen

from tempestedit.app import patient_server
from tempestedit.core import paths


def test_page_loads_with_many_requests_at_once():
    from webview.http import BottleServer, _get_random_port
    from wsgiref.simple_server import WSGIServer

    patient_server()
    assert WSGIServer.request_queue_size >= 100
    page = paths.resource("ui", "index.html")
    address, _, _ = BottleServer.start_server([str(page)], http_port=_get_random_port())
    for _ in range(50):  # it starts in a thread of its own
        try:
            urlopen(f"{address}index.html", timeout=5).close()
            break
        except URLError:
            time.sleep(0.1)
    files = [file.relative_to(page.parent).as_posix() for file in (page.parent / "js").rglob("*.js")]
    assert len(files) > 30
    with ThreadPoolExecutor(len(files)) as pool:
        answers = list(pool.map(lambda file: urlopen(f"{address}{file}", timeout=20).status, files))
    assert set(answers) == {200}
