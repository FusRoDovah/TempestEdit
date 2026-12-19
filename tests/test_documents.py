"""Documents. Tests with LibreOffice only run where it is installed or was downloaded by the app."""

import base64
import io
import re
import time
import zipfile

import openpyxl
import pikepdf
import pytest
from bs4 import BeautifulSoup
from PIL import Image

from tempestedit import operations
from tempestedit.core import documents, packages, pdf, pdf_flow, web
from tempestedit.core.detect import detect
from tempestedit.core.errors import Cancelled, ProcessingError
from tempestedit.operations.base import Context
from tempestedit.system import browser, downloads, office

needs_office = pytest.mark.skipif(not office.find(), reason="no LibreOffice")
needs_edge = pytest.mark.skipif(not browser.find(), reason="no Edge")

PAGE = """<html><head><title>T</title><style>h1{color:#c00}</style></head><body><h1>Überschrift</h1>
<p>Hello <b>bold</b> <a href="https://example.org/">link</a><img src="red.png"></p><h2>Second</h2>
<ul><li>one</li><li>two<ul><li>deep</li></ul></li></ul>
<table><tr><td>A</td><td>B</td></tr><tr><td>1</td><td>2|3</td></tr></table>
<h1>End</h1><p>Last words</p><script>bad()</script></body></html>"""


def run(operation, file, folder, **options):
    folder.mkdir(exist_ok=True, parents=True)
    op = operations.find(operation)
    info = detect(file)
    op.check(info)
    return op.run(info, op.clean(options), folder, Context())


def convert(file, folder, fmt, **options):
    return run("document.convert", file, folder / f"to {fmt} {time.monotonic_ns()}", format=fmt, **options)


@pytest.fixture
def page(tmp_path):
    Image.effect_noise((300, 200), 60).convert("RGB").save(tmp_path / "red.png")
    file = tmp_path / "page.html"
    file.write_text(PAGE, encoding="utf-8")
    return file


@pytest.fixture
def book(tmp_path):
    book = openpyxl.Workbook()
    one, two = book.active, book.create_sheet("Zwei")
    one.title = "Eins"
    one["A1"], one["A2"], one["B1"] = 5, "=A1*2", "text"
    two["A1"], two["B1"] = "=Eins!A2+1", "=A1+1"
    file = tmp_path / "book.xlsx"
    book.save(file)
    return file


@pytest.fixture
def word(tmp_path, page):
    return convert(page, tmp_path, "docx")


# Plain formats ----------------------------------------------------------


def test_html_to_markdown_takes_pictures_along(tmp_path, page):
    result = convert(page, tmp_path, "md")
    assert result.is_dir()
    text = (result / "page.md").read_text("utf-8")
    assert "# Überschrift" in text and "**bold**" in text and "bad()" not in text
    assert "[link](https://example.org/)" in text
    assert "- two\n  - deep" in text
    assert "| A | B |\n| --- | --- |\n| 1 | 2\\|3 |" in text
    name = re.search(r"\]\((images/[^)]+)\)", text)[1]
    assert (result / name).is_file()


def test_html_to_text(tmp_path, page):
    text = convert(page, tmp_path, "txt").read_text("utf-8")
    assert "Überschrift\n\nHello bold link" in text
    assert "- one\n- two\n  - deep" in text and "A\tB\n1\t2|3" in text and "bad" not in text


def test_markdown_to_html(tmp_path):
    file = tmp_path / "a.md"
    file.write_text("---\ntitle: x\n---\n# Hi\n\n| a | b |\n|---|---|\n| 1 | 2 |\n", encoding="utf-8")
    html = convert(file, tmp_path, "html").read_text("utf-8")
    assert "<h1>Hi</h1>" in html and "<td>1</td>" in html and "title: x" not in html


def test_remote_pictures_are_left_out(tmp_path):
    html = web.with_pictures('<img src="https://x.y/a.png" alt="A"><img src="//x.y/b.png"><script src="q.js"></script>', tmp_path)
    assert "x.y" not in html and "script" not in html and "A" in html


def test_large_pictures_fit_on_a_page(tmp_path):
    Image.new("RGB", (2400, 1200)).save(tmp_path / "wide.png")
    Image.new("RGB", (50, 40)).save(tmp_path / "small.png")
    html = web.with_pictures('<img src="wide.png" style="width: 2400px; color: red"><img src="small.png"><img src="wide.png" width="300">', tmp_path)
    wide, small, given = BeautifulSoup(web.fitting(html), "lxml").find_all("img")
    assert (wide["width"], wide["height"], wide["style"].strip()) == ("600", "300", "color: red")
    assert "width" not in small.attrs and given["width"] == "300"


def test_csv_to_xlsx_types(tmp_path):
    file = tmp_path / "t.csv"
    file.write_bytes("Name;Wert;Code;Tag\nMüller;1,5;007;2024-02-03\n=1+1;1.234,50;12345678901234567890;x\n".encode("cp1252"))
    sheet = openpyxl.load_workbook(convert(file, tmp_path, "xlsx")).active
    rows = [[cell.value for cell in row] for row in sheet.rows]
    assert rows[1][:3] == ["Müller", 1.5, "007"] and rows[1][3].year == 2024
    assert rows[2] == ["=1+1", 1234.5, "12345678901234567890", "x"]
    assert sheet["A3"].data_type == "s"


def test_csv_delimiters(tmp_path):
    for sign in ",;\t|":
        file = tmp_path / "t.csv"
        file.write_text(f'a{sign}"b{sign}x"{sign}c\n1{sign}2{sign}3\n', encoding="utf-8")
        rows, found = web.read_csv(file)
        assert found == sign and rows[0] == ["a", f"b{sign}x", "c"]
    file.write_text("only\none\n", encoding="utf-8")
    assert web.read_csv(file)[0] == [["only"], ["one"]]


def test_xlsx_to_csv_and_text_without_formulas(tmp_path):
    book = openpyxl.Workbook()
    book.active.append(["a", 1.1, None, True])
    book.active.append(["b;c", 0.1 + 0.2])
    book.save(tmp_path / "b.xlsx")
    result = convert(tmp_path / "b.xlsx", tmp_path, "csv", delimiter="semicolon")
    assert result.read_text("utf-8-sig").splitlines() == ["a;1.1;;TRUE", '"b;c";0.3;;']
    assert "| b;c | 0.3 |" in convert(tmp_path / "b.xlsx", tmp_path, "md").read_text("utf-8")


def test_impossible_targets_are_explained(tmp_path, page, book):
    with pytest.raises(ProcessingError, match="XLSX files cannot become"):
        convert(book, tmp_path, "docx")
    with pytest.raises(ProcessingError, match="already an HTML|already a HTML"):
        convert(page, tmp_path, "html")


def test_without_office_the_need_is_reported(tmp_path, monkeypatch):
    monkeypatch.setenv("TEMPESTEDIT_OFFICE", str(tmp_path / "nothing"))
    office._office._end()
    with pytest.raises(office.Missing):
        documents.convert(_docx(tmp_path), "docx", "pdf", operations.find("document.convert").clean({}), tmp_path)


# Edge -------------------------------------------------------------------


@needs_edge
def test_web_page_to_pdf(tmp_path, page):
    result = convert(page, tmp_path, "pdf", paper="a5", landscape=True)
    with pdf.Pages(result) as pages:
        width, height = pages.size(0)
        assert width > height and abs(width - 595) < 2
        assert "Überschrift" in pages.text(0)
    with pikepdf.open(result) as opened:
        assert str(opened.docinfo["/Title"]) == "page"
        assert any(entry.Subtype == "/Image" for entry in opened.pages[0].resources.XObject.as_dict().values())


# PDF to text ------------------------------------------------------------


@needs_edge
def test_pdf_becomes_flowing_text(tmp_path):
    words = " ".join(["many words make a long paragraph"] * 12)
    html = f"<h1>Big Title</h1><p>{words}</p><p>Another <b>strong</b> one.</p><p>• first</p><p>• second</p>" \
        "<table style='border-spacing:40px 4px'><tr><td>Name</td><td>Value</td></tr><tr><td>x</td><td>42</td></tr></table>"
    file = tmp_path / "in.html"
    file.write_text(html, encoding="utf-8")
    made = convert(file, tmp_path, "pdf")
    found = pdf_flow.to_html(made)
    assert "<h1>Big Title</h1>" in found and f"<p>{words}</p>" in found
    assert "<b>strong</b>" in found and "<li>first</li>" in found
    assert "<td>x</td><td>42</td>" in found
    text = convert(made, tmp_path, "md").read_text("utf-8")
    assert "# Big Title" in text and "- second" in text


def test_pictures_of_a_pdf_keep_their_pixels(tmp_path):
    Image.effect_noise((900, 600), 60).convert("RGB").save(tmp_path / "p.jpg", dpi=(300, 300))
    made = run("pdf.build", tmp_path / "p.jpg", tmp_path / "pdf")
    with pdf.Pages(made) as pages, pages.raw_page(0) as (document, page, _):
        picture = pdf_flow._image(document, page, pdf_flow.raw.FPDFPage_GetObject(page, 0))
    with Image.open(io.BytesIO(base64.b64decode(picture.url.split(",")[1]))) as image:
        assert abs(image.width - 900) <= 2
    with pytest.raises(ProcessingError, match="no text"):
        convert(made, tmp_path, "txt")


# Inside of Office files -------------------------------------------------


def _docx(folder, image=None):
    """A small valid document with headings."""
    w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    r = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'

    def p(text, style=""):
        return f'<w:p>{f"""<w:pPr><w:pStyle w:val="{style}"/></w:pPr>""" if style else ""}<w:r><w:t>{text}</w:t></w:r></w:p>'
    body = p("Intro") + p("One", "H1") + p("text 1") + p("Deep", "H2") + p("Two/Zwei", "Child") + p("text 2")
    if image:
        body += '<w:p><w:r><w:t r:embed="rId9">pic</w:t></w:r></w:p>'
    relation = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    file = folder / "word.docx"
    with zipfile.ZipFile(file, "w") as archive:
        archive.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                         '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                         '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
                         '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.'
                         'wordprocessingml.document.main+xml"/><Override PartName="/word/styles.xml" ContentType="application/'
                         'vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>')
        rels = '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{}</Relationships>'
        archive.writestr("_rels/.rels", rels.format(f'<Relationship Id="rId1" Type="{relation}/officeDocument" Target="word/document.xml"/>'))
        archive.writestr("word/document.xml", f"<w:document {w} {r}><w:body>{body}<w:sectPr/></w:body></w:document>")
        archive.writestr("word/styles.xml", f'<w:styles {w}>'
                         '<w:style w:type="paragraph" w:styleId="H1"><w:name w:val="heading 1"/><w:pPr><w:outlineLvl w:val="0"/></w:pPr></w:style>'
                         '<w:style w:type="paragraph" w:styleId="H2"><w:name w:val="heading 2"/><w:pPr><w:outlineLvl w:val="1"/></w:pPr></w:style>'
                         '<w:style w:type="paragraph" w:styleId="Child"><w:name w:val="mine"/><w:basedOn w:val="H1"/></w:style></w:styles>')
        archive.writestr("word/_rels/document.xml.rels", rels.format(
            f'<Relationship Id="rId1" Type="{relation}/styles" Target="styles.xml"/>'
            + (f'<Relationship Id="rId9" Type="{relation}/image" Target="media/image1.png"/>' if image else "")))
        if image:
            archive.writestr("word/media/image1.png", image)
    return file


def _photo(folder):
    """A PNG that is much smaller as JPEG."""
    Image.effect_noise((2400, 1600), 25).convert("RGB").save(folder / "photo.png")
    return (folder / "photo.png").read_bytes()


def test_metadata_of_a_document_without_any(tmp_path):
    file = _docx(tmp_path)
    result = run("document.metadata", file, tmp_path / "m", values={"title": "Ä & <B>", "author": "Me", "company": "C"})
    values = packages.facts(result, "docx")["values"]
    assert (values["title"], values["author"], values["company"]) == ("Ä & <B>", "Me", "C")
    again = run("document.metadata", result, tmp_path / "n", strip=True, values={"title": "New"})
    values = packages.facts(again, "docx")["values"]
    assert values["title"] == "New" and not values["author"] and not values["company"]


def test_metadata_of_a_pdf(tmp_path):
    file = tmp_path / "a.pdf"
    with pikepdf.new() as made:
        made.add_blank_page()
        with made.open_metadata() as data:
            data["dc:title"] = "Old"
        made.docinfo["/Author"] = "Somebody"
        made.save(file)
    result = run("document.metadata", file, tmp_path / "m", values={"title": "New"})
    assert packages.facts(result, "pdf")["values"]["title"] == "New"
    assert packages.facts(result, "pdf")["values"]["author"] == "Somebody"
    with pikepdf.open(result) as opened, opened.open_metadata() as data:
        assert data["dc:title"] == "New"
    empty = run("document.metadata", file, tmp_path / "n", strip=True)
    assert not any(packages.facts(empty, "pdf")["values"].values())


def test_nothing_to_change_is_an_error(tmp_path):
    with pytest.raises(ProcessingError, match="Nothing"):
        run("document.metadata", _docx(tmp_path), tmp_path / "m")


def test_compress_turns_photos_into_jpeg(tmp_path):
    file = _docx(tmp_path, _photo(tmp_path))
    result = run("document.compress", file, tmp_path / "c", side=1000)
    assert result.stat().st_size < file.stat().st_size / 5
    with zipfile.ZipFile(result) as archive:
        assert "word/media/image1.jpg" in archive.namelist() and "word/media/image1.png" not in archive.namelist()
        assert b"media/image1.jpg" in archive.read("word/_rels/document.xml.rels")
        assert b'Extension="jpg"' in archive.read("[Content_Types].xml")
        with Image.open(archive.open("word/media/image1.jpg")) as image:
            assert max(image.size) == 1000


def test_compress_without_images_says_so(tmp_path):
    file = _docx(tmp_path)
    smaller = run("document.compress", file, tmp_path / "c")  # the test file is stored without compression
    with pytest.raises(ProcessingError, match="smaller"):
        run("document.compress", smaller, tmp_path / "d")


def test_split_at_headings(tmp_path):
    result = run("document.split", _docx(tmp_path, _photo(tmp_path)), tmp_path / "s")
    files = sorted(result.iterdir())
    assert [file.name for file in files] == ["01 word.docx", "02 One.docx", "03 Two_Zwei.docx"]
    texts = [zipfile.ZipFile(file).read("word/document.xml").decode() for file in files]
    assert "Intro" in texts[0] and "Deep" in texts[1] and "text 2" in texts[2] and "text 1" not in texts[2]
    assert all("sectPr" in text for text in texts)
    assert "word/media/image1.png" not in zipfile.ZipFile(files[0]).namelist()
    assert "word/media/image1.png" in zipfile.ZipFile(files[2]).namelist()
    assert len(list(run("document.split", tmp_path / "word.docx", tmp_path / "t", level=2).iterdir())) == 4


def test_merge_needs_more_than_one(tmp_path, page):
    with pytest.raises(ProcessingError, match="two"):
        run("document.merge", page, tmp_path / "m")


def test_password_is_secret():
    assert operations.find("document.convert").secrets == ("password",)


# Download ---------------------------------------------------------------


def _installer():
    return downloads.Installer(office._SOURCE, office._complete, lambda: None, office._trim)


def _wait(installer):
    deadline = time.monotonic() + 10
    while installer.running:
        assert time.monotonic() < deadline
        time.sleep(0.01)


def test_damaged_download_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("TEMPESTEDIT_HOME", str(tmp_path))
    monkeypatch.setenv("TEMPESTEDIT_OFFICE", str(tmp_path / "nothing"))
    monkeypatch.setattr(downloads.Installer, "_fetch", lambda self, address, part: part.write_bytes(b"something else"))
    installer = _installer()
    with pytest.raises(ProcessingError, match="damaged"):
        installer.ensure(lambda _: None)
    assert not list((tmp_path / "office").iterdir())


def test_download_goes_on_with_the_second_address(tmp_path, monkeypatch):
    monkeypatch.setenv("TEMPESTEDIT_HOME", str(tmp_path))
    monkeypatch.setenv("TEMPESTEDIT_OFFICE", str(tmp_path / "nothing"))
    asked = []

    def fetch(self, address, part):
        asked.append(address)
        raise OSError("offline")
    monkeypatch.setattr(downloads.Installer, "_fetch", fetch)
    installer = _installer()
    installer.start()
    _wait(installer)
    assert len(asked) == 2 and "internet" in installer.status()["error"]


def test_cancelled_download_stops(tmp_path, monkeypatch):
    monkeypatch.setenv("TEMPESTEDIT_HOME", str(tmp_path))
    monkeypatch.setenv("TEMPESTEDIT_OFFICE", str(tmp_path / "nothing"))

    def fetch(self, address, part):
        while True:
            self._check()
            time.sleep(0.01)
    monkeypatch.setattr(downloads.Installer, "_fetch", fetch)
    installer = _installer()
    calls = []

    def step(_):
        calls.append(1)
        if len(calls) > 1:
            raise Cancelled
    with pytest.raises(Cancelled):
        installer.ensure(step)
    _wait(installer)
    assert installer.status()["error"] == ""


def test_a_job_gets_libreoffice_by_itself(tmp_path, monkeypatch):
    op, calls = operations.find("document.convert"), []

    def work(info, options, folder, context):
        calls.append(folder.name)
        if len(calls) == 1:
            raise office.Missing(office.installer)
        return folder
    monkeypatch.setattr(op, "work", work)
    monkeypatch.setattr(office.installer, "ensure", lambda step: calls.append("download"))
    run("document.convert", _docx(tmp_path), tmp_path / "x")
    assert calls == ["try 1", "download", "try 2"]


# LibreOffice ------------------------------------------------------------


@needs_office
@pytest.mark.parametrize("fmt", ["pdf", "odt", "doc", "rtf", "html", "txt", "md"])
def test_word_document_to_everything(tmp_path, word, fmt):
    result = convert(word, tmp_path, fmt)
    if fmt == "pdf":
        with pdf.Pages(result) as pages:
            assert "Überschrift" in pages.text(0)
    elif fmt == "html":
        assert "Überschrift" in result.read_text("utf-8") and "data:image/" in result.read_text("utf-8")
    elif fmt == "txt":
        assert result.read_text("utf-8").startswith("Überschrift")
    elif fmt == "md":
        text = (result / f"{word.stem}.md").read_text("utf-8")
        assert "# Überschrift" in text and "**bold**" in text and "![" in text and "| A | B |" in text
    else:
        assert detect(result).format == fmt


@needs_office
def test_pictures_are_inside_the_word_document(word):
    assert any(name.startswith("word/media/") for name in zipfile.ZipFile(word).namelist())


@needs_office
def test_sheets(tmp_path, book):
    # openpyxl saves no results, so LibreOffice has to calculate them.
    folder = convert(book, tmp_path, "csv")
    assert [file.name for file in sorted(folder.iterdir())] == ["01 Eins.csv", "02 Zwei.csv"]
    assert (folder / "02 Zwei.csv").read_text("utf-8-sig").strip() == "11,12"
    for fmt in ("ods", "xls", "pdf", "html"):
        assert convert(book, tmp_path, fmt).stat().st_size > 500
    parts = run("document.split", book, tmp_path / "split")
    sheet = openpyxl.load_workbook(sorted(parts.iterdir())[1])
    assert sheet.sheetnames == ["Zwei"] and sheet.active["A1"].value == 11 and sheet.active["B1"].value == "=A1+1"


@needs_office
def test_merge(tmp_path, page, word, book):
    (tmp_path / "n.csv").write_text("x,y\n1,2\n", encoding="utf-8")
    sheets = run("document.merge", book, tmp_path / "a", format="xlsx", sources=[str(book), str(tmp_path / "n.csv"), str(book)])
    assert openpyxl.load_workbook(sheets).sheetnames == ["Eins", "Zwei", "n", "Eins (2)", "Zwei (2)"]
    both = run("document.merge", word, tmp_path / "b", format="docx", sources=[str(word), str(page)])
    assert zipfile.ZipFile(both).read("word/document.xml").decode().count("Last words") == 2
    every = run("document.merge", word, tmp_path / "c", sources=[str(word), str(book), str(page)], name="All")
    with pikepdf.open(every) as opened:
        assert len(opened.pages) == 4
    with pytest.raises(ProcessingError, match="cannot become a part"):
        run("document.merge", word, tmp_path / "d", format="docx", sources=[str(word), str(book)])


@needs_office
def test_pdf_to_office(tmp_path, word):
    made = convert(word, tmp_path, "pdf")
    for fmt, mode in (("docx", "flow"), ("docx", "layout"), ("odt", "flow"), ("pptx", "flow")):
        result = convert(made, tmp_path, fmt, pdf_mode=mode)
        assert detect(result).format == fmt
        assert "berschrift" in convert(result, tmp_path, "txt").read_text("utf-8")


@needs_office
def test_slides(tmp_path, word):
    slides = convert(convert(word, tmp_path, "pdf"), tmp_path, "pptx")
    assert convert(slides, tmp_path, "png").suffix == ".png"
    assert convert(slides, tmp_path, "odp").stat().st_size > 500
    with pytest.raises(ProcessingError, match="only one part"):
        run("document.split", slides, tmp_path / "s")


@needs_office
def test_archive_pdf(tmp_path, page):
    with pikepdf.open(convert(page, tmp_path, "pdf", archive=True)) as opened, opened.open_metadata() as data:
        assert data.pdfa_status.startswith("2")


@needs_office
def test_damaged_document_does_not_stop_the_next(tmp_path, word):
    broken = tmp_path / "broken.doc"
    broken.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"nonsense" * 200)
    try:
        convert(broken, tmp_path, "pdf")
    except ProcessingError as exc:
        assert "damaged" in str(exc) or "stopped" in str(exc)
    assert convert(word, tmp_path, "odt").is_file()


@needs_office
def test_cancel_ends_libreoffice(tmp_path, word):
    op = operations.find("document.convert")
    with pytest.raises(Cancelled):
        op.run(detect(word), op.clean({"format": "odt"}), tmp_path, Context(lambda: True))
    assert convert(word, tmp_path, "rtf").is_file()
