import pikepdf
import pytest
from PIL import Image
from pikepdf import Array, Dictionary, Name, OutlineItem, Pdf

from tempestedit import operations
from tempestedit.bridge import Bridge
from tempestedit.core import paths, pdf
from tempestedit.core.detect import detect
from tempestedit.core.errors import ProcessingError
from tempestedit.core.previews import Compressed


@pytest.fixture(autouse=True)
def forget_passwords():
    pdf._passwords.clear()


def document(path, count=5, name="Doc", password=None, **permissions):
    """Pages with the text "<name> page <n>", bookmarks, and a link from page 1 to page 3."""
    made = Pdf.new()
    font = made.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1,
                                         BaseFont=Name.Helvetica))
    for number in range(1, count + 1):
        made.add_blank_page(page_size=(300, 400))
        page = made.pages[-1]
        page.obj.Resources = Dictionary(Font=Dictionary(F1=font))
        page.obj.Contents = made.make_stream(
            f"BT /F1 20 Tf 40 300 Td ({name} page {number}) Tj ET".encode())
    if count >= 3:
        made.pages[0].obj.Annots = Array([
            made.make_indirect(Dictionary(Type=Name.Annot, Subtype=Name.Link,
                                          Rect=[0, 0, 50, 50], Dest=Array([target, Name.Fit])))
            for target in (made.pages[2].obj, made.pages[1].obj)])
    with made.open_outline() as outline:
        outline.root.extend(OutlineItem(f"{name} {number + 1}", number) for number in range(count))
    made.docinfo["/Title"] = f"{name} title"
    options = {}
    if password:
        options["encryption"] = pikepdf.Encryption(
            user=password[0], owner=password[1], allow=pikepdf.Permissions(**permissions))
    made.save(path, **options)
    return path


def run(operation_id, path, folder, **options):
    operation = operations.find(operation_id)
    work = folder / f"work{len(list(folder.iterdir()))}"
    work.mkdir()
    info = detect(path)
    operation.check(info)
    return operation.run(info, operation.clean(options), work, operations.Context())


def texts(path, password=None):
    with pdf.Pages(path, password) as pages:
        return [pages.text(index).strip() for index in range(len(pages))]


def titles(path):
    with Pdf.open(path) as opened, opened.open_outline() as outline:
        return [(item.title, [child.title for child in item.children]) for item in outline.root]


# Pages ------------------------------------------------------------------


def test_merges_and_reorders(tmp_path):
    one, two = document(tmp_path / "one.pdf", name="One"), document(tmp_path / "two.pdf", 2, "Two")
    result = run("pdf.build", one, tmp_path, sources=[str(one), str(two)],
                 pages=[[1, 1, 0], [0, 0, 90], [0, 2, 0], [-1, 200, 100], [1, 1, 0], [0, 2, 270]])
    assert texts(result) == ["Two page 2", "One page 1", "One page 3", "", "Two page 2",
                             "One page 3"]
    with Pdf.open(result) as opened:
        assert [page.obj.get("/Rotate", 0) for page in opened.pages] == [0, 90, 0, 0, 0, 270]
        assert list(opened.pages[3].mediabox) == [0, 0, 200, 100]
        # The link to page 3 leads to its first copy, the one to the missing page 2 nowhere.
        first, second = opened.pages[1].obj.Annots
        assert first.Dest[0].objgen == opened.pages[2].objgen
        assert "/Dest" not in second and "/A" not in second
    assert titles(result) == [("two", ["Two 2"]), ("one", ["One 1", "One 3"])]


def test_removed_pages_are_really_gone(tmp_path):
    source = document(tmp_path / "a.pdf")
    for result in (run("pdf.split", source, tmp_path, mode="remove", ranges="3"),
                   run("pdf.build", source, tmp_path, sources=[str(source)], pages=[[0, 0, 0]])):
        with Pdf.open(result) as opened:
            for entry in opened.objects:
                assert not (isinstance(entry, pikepdf.Stream)
                            and b"page 3" in entry.read_bytes())


def test_named_links_and_bookmarks(tmp_path):
    source = document(tmp_path / "a.pdf", 3)
    with Pdf.open(source, allow_overwriting_input=True) as opened:
        opened.Root.Names = Dictionary(Dests=opened.make_indirect(Dictionary(Names=Array([
            pikepdf.String("goal"), Dictionary(D=Array([opened.pages[2].obj, Name.Fit]))]))))
        link = opened.pages[0].obj.Annots[0]
        del link["/Dest"]
        link.A = Dictionary(S=Name.GoTo, D=pikepdf.String("goal"))
        opened.pages[0].obj.Annots[1].Dest = pikepdf.String("unknown")
        opened.save()
    result = run("pdf.build", source, tmp_path, sources=[str(source)],
                 pages=[[0, 2, 0], [0, 0, 0]])
    with Pdf.open(result) as opened:
        first, second = opened.pages[1].obj.Annots
        assert first.Dest[0].objgen == opened.pages[0].objgen and "/A" not in first
        assert "/Dest" not in second


def test_form_fields_survive(tmp_path):
    files = []
    for name in ("one", "two"):
        made = Pdf.new()
        made.add_blank_page(page_size=(300, 400))
        widget = made.make_indirect(Dictionary(
            Type=Name.Annot, Subtype=Name.Widget, FT=Name.Tx, T=pikepdf.String("field"),
            V=pikepdf.String(name), Rect=[10, 10, 100, 30], F=4))
        made.pages[0].obj.Annots = Array([widget])
        made.Root.AcroForm = Dictionary(Fields=Array([widget]), DR=Dictionary(),
                                        DA=pikepdf.String("/Helv 10 Tf"))
        files.append(tmp_path / f"{name}.pdf")
        made.save(files[-1])
    result = run("pdf.build", files[0], tmp_path, sources=list(map(str, files)),
                 pages=[[0, 0, 0], [1, 0, 0]])
    with Pdf.open(result) as opened:
        fields = list(opened.Root.AcroForm.Fields)
        assert [str(field.V) for field in fields] == ["one", "two"]
        assert len({str(field.T) for field in fields}) == 2


def test_hidden_layers_stay_hidden(tmp_path):
    source = document(tmp_path / "a.pdf", 2)
    with Pdf.open(source, allow_overwriting_input=True) as opened:
        group = opened.make_indirect(Dictionary(Type=Name.OCG, Name=pikepdf.String("Secret")))
        opened.pages[0].obj.Resources.Properties = Dictionary(L0=group)
        opened.Root.OCProperties = Dictionary(OCGs=Array([group]),
                                              D=Dictionary(OFF=Array([group])))
        opened.save()
    result = run("pdf.split", source, tmp_path, mode="extract", ranges="1")
    with Pdf.open(result) as opened:
        group = opened.pages[0].obj.Resources.Properties.L0
        assert [entry.objgen for entry in opened.Root.OCProperties.D.OFF] == [group.objgen]


def test_images_become_pages(tmp_path):
    photo, logo = tmp_path / "photo.jpg", tmp_path / "logo.png"
    Image.new("RGB", (400, 200), "#cc2200").save(photo, dpi=(144, 144))
    Image.new("RGBA", (100, 100), (0, 0, 255, 128)).save(logo)
    sources = [str(photo), str(logo)]
    result = run("pdf.build", photo, tmp_path, sources=sources, pages=[[0, 0, 0], [1, 0, 90]],
                 image_page="image")
    with pdf.Pages(result) as pages:
        assert pages.size(0) == pytest.approx((200, 100))
        assert pages.picture(0, dpi=72).getpixel((100, 50)) == pytest.approx((204, 34, 0), abs=3)
        assert pages.picture(1, dpi=72).getpixel((30, 30)) == pytest.approx((127, 127, 255), abs=2)
    with Pdf.open(result) as opened:
        assert opened.pages[0].obj.Resources.XObject.Im0.read_raw_bytes() == photo.read_bytes()
    alone = run("pdf.build", photo, tmp_path)
    with pdf.Pages(alone) as pages:
        assert pages.size(0) == pytest.approx((841.89, 595.28), abs=0.1)
        assert pages.picture(0, side=800).getpixel((400, 5)) == (255, 255, 255)


@pytest.mark.parametrize("options, names", [
    ({"mode": "every", "every": 2}, {"a 1-2": 2, "a 3-4": 2, "a 5": 1}),
    ({"mode": "every"}, {f"a {n}": 1 for n in range(1, 6)}),
    ({"mode": "ranges", "ranges": "1-2, 4-, 4-"}, {"a 1-2": 2, "a 4-5": 2, "a 4-5 (2)": 2}),
])
def test_splits_into_files(tmp_path, options, names):
    result = run("pdf.split", document(tmp_path / "a.pdf"), tmp_path, **options)
    assert {file.stem: len(texts(file)) for file in result.iterdir()} == names


def test_extracts(tmp_path):
    source = document(tmp_path / "a.pdf")
    result = run("pdf.split", source, tmp_path, mode="extract", ranges="4-2; 1")
    assert texts(result) == [f"Doc page {n}" for n in (4, 3, 2, 1)]
    with Pdf.open(result) as opened:
        assert str(opened.docinfo["/Title"]) == "Doc title"
    with pytest.raises(ProcessingError, match="has 5 pages"):
        run("pdf.split", source, tmp_path, mode="extract", ranges="6")


@pytest.mark.parametrize("text, expected", [
    ("1-3, 5", [[0, 1, 2], [4]]), ("8 – 10", [[7, 8, 9]]), ("-2", [[0, 1]]), ("9-", [[8, 9]]),
    ("3-1", [[2, 1, 0]]), ("2 4", [[1], [3]])])
def test_page_ranges(text, expected):
    assert pdf.parse_ranges(text, 10) == expected


@pytest.mark.parametrize("text", ["", "a", "1-2-3", "-", "0", "11", "0-3", "99999999"])
def test_bad_page_ranges(text):
    with pytest.raises(ProcessingError):
        pdf.parse_ranges(text, 10)


# Compression ------------------------------------------------------------


def photo_document(path):
    """A photo with 400 x 300 pixels on 2 x 1.5 inches, so 200 DPI, once inside a form."""
    photo = Image.effect_mandelbrot((400, 300), (-2, -1, 1, 1), 60).convert("RGB")
    made = Pdf.new()
    mask = made.make_stream(Image.linear_gradient("L").resize((400, 300)).tobytes(),
                            Type=Name.XObject, Subtype=Name.Image, Width=400, Height=300,
                            BitsPerComponent=8, ColorSpace=Name.DeviceGray)
    image = made.make_stream(photo.tobytes(), Type=Name.XObject, Subtype=Name.Image, Width=400,
                             Height=300, BitsPerComponent=8, ColorSpace=Name.DeviceRGB, SMask=mask)
    form = made.make_stream(b"q 72 0 0 54 0 0 cm /Im0 Do Q", Type=Name.XObject, Subtype=Name.Form,
                            BBox=[0, 0, 72, 54], Matrix=[2, 0, 0, 2, 0, 0],
                            Resources=Dictionary(XObject=Dictionary(Im0=image)))
    made.add_blank_page(page_size=(300, 300))
    made.pages[0].obj.Resources = Dictionary(XObject=Dictionary(Fm0=form))
    made.pages[0].obj.Contents = made.make_stream(b"q 1 0 0 1 20 20 cm /Fm0 Do Q")
    made.docinfo["/Author"] = "Somebody"
    made.save(path, compress_streams=False)
    return path


def image_of(path):
    with Pdf.open(path) as opened:
        image = opened.pages[0].obj.Resources.XObject.Fm0.Resources.XObject.Im0
        return int(image.Width), str(image.get("/Filter")), "/SMask" in image


def test_compresses_images(tmp_path):
    source = photo_document(tmp_path / "a.pdf")
    small = run("pdf.compress", source, tmp_path, dpi=72)
    assert image_of(small) == (144, "/DCTDecode", True)
    assert small.stat().st_size < source.stat().st_size / 5
    assert image_of(run("pdf.compress", source, tmp_path, dpi=300))[0] == 400
    assert image_of(run("pdf.compress", source, tmp_path, dpi=0))[0] == 400
    untouched = run("pdf.compress", source, tmp_path, images=False, metadata=False)
    assert image_of(untouched) == (400, "/FlateDecode", True)
    with Pdf.open(untouched) as opened:
        assert "/Info" not in opened.trailer
    with pdf.Pages(source) as before, pdf.Pages(small) as after:
        first, second = before.picture(0, dpi=72), after.picture(0, dpi=72)
        for spot in ((60, 200), (100, 230), (140, 250)):
            assert first.getpixel(spot) == pytest.approx(second.getpixel(spot), abs=30)


def test_never_gets_larger(tmp_path):
    source = document(tmp_path / "a.pdf")
    once = run("pdf.compress", source, tmp_path)
    twice = run("pdf.compress", once, tmp_path)
    assert twice.stat().st_size <= once.stat().st_size <= source.stat().st_size


def test_compressed_preview_and_protection(tmp_path):
    source = document(tmp_path / "a.pdf", password=("u", "o"))
    assert pdf.unlock(source, "o")
    preview = Compressed(tmp_path / "preview")
    shown = [preview.page(source, {}, index) for index in (0, 1)]
    assert shown[0]["url"] != shown[1]["url"] and shown[0]["size"] == shown[1]["size"]
    assert len(list((tmp_path / "preview").iterdir())) == 1
    with pytest.raises(pikepdf.PasswordError):
        Pdf.open(run("pdf.compress", source, tmp_path))


# Protection -------------------------------------------------------------


def test_protects_and_unlocks(tmp_path):
    source = document(tmp_path / "a.pdf")
    locked = run("pdf.protect", source, tmp_path, password="käse", owner="boss", copy=False)
    with Pdf.open(locked, password="käse") as opened:
        assert (opened.encryption.R, opened.encryption.bits) == (6, 256)
        assert not opened.allow.extract and opened.allow.print_highres
    assert pdf.info(locked)["access"] == "password"
    with pytest.raises(ProcessingError, match="password"):
        run("pdf.protect", locked, tmp_path, mode="unlock")
    assert not pdf.unlock(locked, "wrong")
    # The user password opens the file, but does not lift what its author restricted.
    assert pdf.unlock(locked, "käse")
    assert pdf.info(locked)["access"] == "restricted" and len(pdf.info(locked)["pages"]) == 5
    for operation, options in (("pdf.protect", {"mode": "unlock"}), ("pdf.export", {}),
                               ("pdf.split", {"mode": "every"}), ("pdf.build", {}),
                               ("pdf.compress", {})):
        with pytest.raises(ProcessingError, match="owner password"):
            run(operation, locked, tmp_path, **options)
    assert not pdf.unlock(locked, "käse")
    assert pdf.unlock(locked, "boss")
    free = run("pdf.protect", locked, tmp_path, mode="unlock")
    with Pdf.open(free) as opened:
        assert not opened.is_encrypted


def test_restrictions_without_a_password_to_open(tmp_path):
    source = document(tmp_path / "a.pdf", password=("", "boss"), modify_other=False)
    assert pdf.info(source)["access"] == "restricted"
    with pytest.raises(ProcessingError, match="owner password"):
        run("pdf.protect", source, tmp_path, mode="unlock")
    assert not pdf.unlock(source, "guess")
    assert pdf.unlock(source, "boss") and pdf.info(source)["access"] == "open"


@pytest.mark.parametrize("options", [{}, {"password": "x" * 128}, {"password": "a", "edit": False},
                                     {"password": "a", "owner": "a", "print": False}])
def test_impossible_protection(options):
    with pytest.raises(ProcessingError):
        operations.find("pdf.protect").clean(options)


def test_passwords_never_reach_the_disk(app, tmp_path):
    source = document(tmp_path / "a.pdf")
    app.engine.submit("pdf.protect", [source], {"password": "Geheim!", "owner": "Chef!!"})
    app.wait()
    bridge = Bridge(app.engine, app.settings, app.history, tmp_path / "preview")
    entry, = bridge.history("")["data"]
    assert (entry["status"], entry["summary"]) == ("done", "AES-256")
    assert "never stored" in bridge.history_repeat(entry["id"])["error"]
    for file in tmp_path.rglob("*"):
        if file.is_file():
            data = file.read_bytes()
            assert b"Geheim!" not in data and b"Chef!!" not in data, file


# Export -----------------------------------------------------------------


def test_exports_pictures(tmp_path):
    source = document(tmp_path / "a.pdf", 11)
    result = run("pdf.export", source, tmp_path, format="jpg", dpi=72)
    assert sorted(file.name for file in result.iterdir())[:2] == ["a 01.jpg", "a 02.jpg"]
    single = run("pdf.export", source, tmp_path, format="png", dpi=144, ranges="2")
    with Image.open(single) as image:
        assert image.size == (600, 800) and image.info["dpi"] == pytest.approx((144, 144), abs=1)
    tiff = run("pdf.export", source, tmp_path, format="tiff", dpi=36, ranges="1-3")
    with Image.open(tiff) as image:
        assert image.n_frames == 3


def test_exports_text_and_images(tmp_path):
    source = document(tmp_path / "a.pdf", 3)
    text = run("pdf.export", source, tmp_path, format="txt", ranges="3,1")
    assert text.read_text("utf-8") == "Doc page 3\n\nDoc page 1\n"
    with pytest.raises(ProcessingError, match="no images"):
        run("pdf.export", source, tmp_path, format="images")
    photo = photo_document(tmp_path / "photo.pdf")
    with Image.open(run("pdf.export", photo, tmp_path, format="images")) as image:
        assert image.size == (400, 300)
    with pytest.raises(ProcessingError, match="no text"):
        run("pdf.export", photo, tmp_path, format="txt")


# Around it --------------------------------------------------------------


def test_jobs_with_folders_names_and_several_inputs(app, tmp_path):
    source = document(tmp_path / "report v1.2.pdf")
    for jobs in (1, 2):
        app.engine.submit("pdf.split", [source], {"mode": "every", "every": 3})
        app.wait(jobs)
    assert sorted(entry.name for entry in app.out.iterdir()) == \
        ["report v1.2", "report v1.2 (1)"]
    job = app.engine.views()[0]
    assert job["after"] == paths.folder_size(app.out / "report v1.2 (1)") > 0
    assert app.history.search()[0]["out_format"] == "pdf"
    other = document(tmp_path / "other.pdf")
    app.engine.submit("pdf.build", [source], {
        "sources": [str(source), str(other)], "pages": [[0, 0, 0], [1, 0, 0]], "name": "Both: 1.pdf"})
    app.wait(3)
    assert (app.out / "Both_ 1.pdf").is_file()
    assert app.engine.views()[0]["before"] == source.stat().st_size + other.stat().st_size


def test_damaged_files(tmp_path):
    broken = tmp_path / "a.pdf"
    broken.write_bytes(b"%PDF-1.7\nnothing")
    for call in (lambda: pdf.info(broken), lambda: run("pdf.compress", broken, tmp_path)):
        with pytest.raises(ProcessingError, match="damaged|no pages"):
            call()


def test_info(tmp_path):
    given = pdf.info(document(tmp_path / "a.pdf", 2))
    assert given["pages"] == [(300, 400), (300, 400)]
    assert (given["title"], given["access"], given["encrypted"], given["signed"]) == \
        ("Doc title", "open", False, False)
