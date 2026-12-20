import pytest
from PIL import Image, ImageDraw, ImageFont
from test_pdf import run
from test_pdf_edit import raw

from tempestedit import conversions, operations
from tempestedit.bridge import Bridge
from tempestedit.core import pdf, pdf_compare, pdf_text
from tempestedit.core.detect import detect
from tempestedit.core.errors import ProcessingError
from tempestedit.operations import pdf_ocr
from tempestedit.system import ocr


def known_languages():
    try:
        return ocr.languages()
    except ProcessingError:
        return []


reads = pytest.mark.skipif(not any(tag.startswith("en") for tag, _ in known_languages()), reason="Windows has no English text recognition here")
LINES = ["The quick brown fox jumps over the lazy dog", "Every morning they walk through the garden", "Nothing else matters in this short letter"]


def paper(turn=0):
    image = Image.new("RGB", (1240, 1754), "white")
    draw = ImageDraw.Draw(image)
    for number, line in enumerate(LINES):
        draw.text((120, 200 + 90 * number), line, "black", ImageFont.truetype("arial.ttf", 42))
    return image.rotate(-turn, expand=True)


def scan(path, *turns):
    first, *others = [paper(turn) for turn in turns]
    first.save(path, save_all=True, append_images=others, resolution=150)
    return path


# Without Windows: what is done with recognised words

def test_layer_is_invisible_and_at_the_right_place(tmp_path, monkeypatch):
    words = [ocr.Word("Hello", 124, 175, 372, 210), ocr.Word("Wörld\u4e2d", 400, 175, 620, 210)]
    monkeypatch.setattr(ocr, "read", lambda image, language="": ocr.Found([words]))
    monkeypatch.setattr(ocr, "largest", lambda: 1754)
    source = scan(tmp_path / "scan.pdf", 0)
    result = run("pdf.ocr", source, tmp_path, turn=False)
    with pdf.Pages(source) as before, pdf.Pages(result) as after:
        assert before.picture(0, side=600).tobytes() == after.picture(0, side=600).tobytes()
        found = pdf_text.words(after, 0)
    assert found[0][0] == "Hello" and found[1][0].startswith("Wörld")
    assert found[0][1] == pytest.approx(0.1, abs=0.01) and found[0][3] == pytest.approx(0.3, abs=0.015)
    assert 0.09 < (found[0][2] + found[0][4]) / 2 < 0.13


def test_pages_with_text_are_left_alone(tmp_path, monkeypatch):
    monkeypatch.setattr(ocr, "read", lambda *_: pytest.fail("not needed"))
    source = raw(tmp_path / "a.pdf", "BT /F1 12 Tf 20 300 Td (This page already has enough text to be found) Tj ET")
    with pytest.raises(ProcessingError, match="already have text"):
        run("pdf.ocr", source, tmp_path)
    assert run("pdf.ocr", source, tmp_path, format="txt").read_text("utf-8").startswith("This page already")


def test_nothing_recognised(tmp_path, monkeypatch):
    monkeypatch.setattr(ocr, "read", lambda *_: ocr.Found([]))
    monkeypatch.setattr(ocr, "largest", lambda: 2000)
    source = scan(tmp_path / "scan.pdf", 0)
    for kind in ("pdf", "txt"):
        with pytest.raises(ProcessingError, match="No text was recognised"):
            run("pdf.ocr", source, tmp_path, format=kind)


def test_doubtful():
    def found(text):
        return ocr.Found([[ocr.Word(word, 0, 0, 1, 1) for word in text.split()]])
    assert not found(" ".join(LINES)).doubtful
    assert found("•Ixou supeuouofi uot1AN Incltl! se sloqtuKs poltuouofi Klsn0!A0Jd fitl!tunsuoo '[011 0A!sso.1fi0J-mne s! ppotu CIOF").doubtful
    assert found("").doubtful


def test_pictures_can_become_text(tmp_path):
    paper().save(tmp_path / "a.png")
    info = detect(tmp_path / "a.png")
    assert "txt" in conversions.targets(info)
    assert conversions.resolve(info, "txt") == ("pdf.ocr", {"format": "txt"})


# With Windows

@reads
def test_all_directions(tmp_path):
    source = scan(tmp_path / "scan.pdf", 0, 90, 180, 270)
    result = run("pdf.ocr", source, tmp_path)
    with pdf.Pages(result) as pages:
        assert [pages.size(index)[0] < pages.size(index)[1] for index in range(4)] == [True] * 4
        for index in range(4):
            assert pages.text(index).split() == " ".join(LINES).split(), index
            first = pdf_text.words(pages, index)[0]
            assert first[1] == pytest.approx(120 / 1240, abs=0.02) and first[2] == pytest.approx(210 / 1754, abs=0.02)
    for index, turn in enumerate((0, 270, 180, 90)):
        found = pdf_ocr.look(source, index, "")
        assert found["turn"] == turn and found["text"].splitlines() == LINES
        assert all(0 <= side <= 1 for box in found["boxes"] for side in box)


@reads
def test_photo(tmp_path):
    paper().save(tmp_path / "photo.jpg", quality=90)
    with pdf.Pages(run("pdf.ocr", tmp_path / "photo.jpg", tmp_path)) as pages:
        assert pages.text(0).split()[:3] == ["The", "quick", "brown"]
    assert run("pdf.ocr", tmp_path / "photo.jpg", tmp_path, format="txt").read_text("utf-8").splitlines() == LINES


@reads
def test_bridge(app, tmp_path):
    bridge = Bridge(app.engine, app.settings, app.history, tmp_path)
    found = bridge.ocr_languages()["data"]
    assert found["standard"] in [tag for tag, _ in found["languages"]]
    with pytest.raises(ProcessingError, match="cannot read the language"):
        operations.find("pdf.ocr").clean({"language": "xx-XX"})


# Comparing

def pages(path, *contents):
    from pikepdf import Pdf
    with Pdf.new() as whole:
        for number, content in enumerate(contents):
            with Pdf.open(raw(path.with_name(f"{path.stem}{number}.pdf"), content)) as part:
                whole.pages.extend(part.pages)
        whole.save(path)
    return path


def write(*lines, extra=""):
    return " ".join(f"BT /F1 12 Tf 20 {350 - 30 * row} Td ({line}) Tj ET" for row, line in enumerate(lines)) + extra


def test_same(tmp_path):
    a, b = pages(tmp_path / "a.pdf", write(*LINES)), pages(tmp_path / "b.pdf", write(*LINES))
    found = pdf_compare.compare(a, b)
    assert found.changes == [] and found.pairs == [(0, 0)]
    with pytest.raises(ProcessingError, match="same content"):
        run("pdf.compare", a, tmp_path, other=str(b))
    with pytest.raises(ProcessingError, match="second PDF"):
        run("pdf.compare", a, tmp_path)


def test_changed_word(tmp_path):
    a = pages(tmp_path / "a.pdf", write(*LINES))
    b = pages(tmp_path / "b.pdf", write(LINES[0], LINES[1].replace("garden", "forest"), LINES[2]))
    found = pdf_compare.compare(a, b)
    assert [(change["old"], change["new"]) for change in found.changes] == [("garden", "forest")]
    box = found.old[0][0]
    assert box[0] > 0.5 and box[1] < 1 - 320 / 400 < box[3]


def test_text_at_another_position_in_the_file(tmp_path):
    a = pages(tmp_path / "a.pdf", write(*LINES))
    moved = write("", *LINES[1:]) + " BT /F1 12 Tf 20 350 Td (%s) Tj ET"
    assert pdf_compare.compare(a, pages(tmp_path / "b.pdf", moved % LINES[0])).changes == []
    found = pdf_compare.compare(a, pages(tmp_path / "c.pdf", moved % "Something new")).changes
    assert [(change["old"], change["new"]) for change in found] == [(LINES[0], "Something new")]


def test_pages_added_and_removed(tmp_path):
    one, two, three, four = (write(*(f"{word} {line}" for line in LINES)) for word in ("One", "Two", "Three", "Four"))
    found = pdf_compare.compare(pages(tmp_path / "a.pdf", one, two, three), pages(tmp_path / "b.pdf", one, three, four))
    assert found.pairs == [(0, 0), (1, None), (2, 1), (None, 2)]
    assert [(change["old"], change["new"]) for change in found.changes] == [("Page removed", ""), ("", "Page added")]


def test_looks_and_report(tmp_path):
    a = pages(tmp_path / "a.pdf", write(*LINES), write("Second page"))
    b = pages(tmp_path / "b.pdf", write(*LINES, extra=" 1 0 0 rg 200 100 50 50 re f"), write("Second page"))
    found = pdf_compare.compare(a, b)
    assert len(found.changes) == 1 and found.changes[0]["looks"] == 1
    assert found.new[0][0] == pytest.approx([200 / 300, 250 / 400, 250 / 300, 300 / 400], abs=0.03)
    for only, count in ((True, 1), (False, 2)):
        with pdf.Pages(run("pdf.compare", a, tmp_path, other=str(b), only_changes=only)) as report:
            assert len(report) == count
            assert report.size(0)[0] > 600 and "a.pdf" in report.text(0)
            assert report.text(0).count("quick brown") == 2


def test_compare_through_the_bridge(app, tmp_path):
    a, b = pages(tmp_path / "a.pdf", write("Old text here")), pages(tmp_path / "b.pdf", write("New text here"))
    found = Bridge(app.engine, app.settings, app.history, tmp_path).pdf_compare(str(a), str(b))["data"]
    assert found["count"] == 1 and found["old"]["0"] and found["pairs"] == [(0, 0)]
