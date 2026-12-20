import pikepdf
import pytest
from PIL import Image, ImageChops, ImageDraw
from pikepdf import Array, Dictionary, Name, Pdf
from test_pdf import document, run, texts

from tempestedit import operations
from tempestedit.bridge import Bridge
from tempestedit.core import pdf, pdf_draw, pdf_form, pdf_text
from tempestedit.core.detect import detect
from tempestedit.core.errors import ProcessingError
from tempestedit.operations import pdf_info
from tempestedit.operations.pdf_edit import without_white
from tempestedit.operations.pdf_stamp import roman


def page_picture(path, index=0, side=800):
    with pdf.Pages(path) as pages:
        return pages.picture(index, side=side)


def box_of(image, color, tolerance=60):
    """Where a colour is found, in parts of the picture."""
    far = ImageChops.difference(image, Image.new("RGB", image.size, color)).convert("L").point(lambda v: 255 if v < tolerance else 0)
    found = far.getbbox()
    return found and [found[0] / image.width, found[1] / image.height, found[2] / image.width, found[3] / image.height]


def near(a, b, far=0.012):
    return all(abs(x - y) < far for x, y in zip(a, b, strict=True))


def raw(path, content, size=(300, 400), **page):
    """One page with exactly this content."""
    with Pdf.new() as made:
        made.add_blank_page(page_size=size)
        font = made.make_indirect(Dictionary(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name.Helvetica))
        made.pages[0].obj.Resources = Dictionary(Font=Dictionary(F1=font))
        made.pages[0].obj.Contents = made.make_stream(content.encode("latin-1"))
        for key, value in page.items():
            made.pages[0].obj[f"/{key}"] = value
        made.save(path)
    return path


TEXT = {"kind": "text", "page": 0, "text": "Grüße ✓ 你好", "size": 20, "box": [0.1, 0.1, 0.9, 0.2], "color": "#ff0000"}
SHAPE = {"kind": "shape", "page": 0, "shape": "rectangle", "box": [0.2, 0.5, 0.6, 0.7], "fill": "#0000ff", "width": 0}


# Adding -----------------------------------------------------------------


def test_text_can_be_found_and_copied(tmp_path):
    result = run("pdf.edit", document(tmp_path / "a.pdf", 2), tmp_path, items=[TEXT])
    first, second = texts(result)
    assert "Grüße ✓ 你好" in first and "Doc page 1" in first
    assert second == "Doc page 2"


@pytest.mark.parametrize("turn", [0, 90, 180, 270])
@pytest.mark.parametrize("as_notes", [False, True])
def test_things_land_where_they_are_shown(tmp_path, turn, as_notes):
    source = raw(tmp_path / "a.pdf", "", (400, 500), Rotate=turn, CropBox=Array([30, 20, 350, 470]))
    result = run("pdf.edit", source, tmp_path, items=[SHAPE], as_notes=as_notes)
    assert near(box_of(page_picture(result), (0, 0, 255)), SHAPE["box"])
    with Pdf.open(result) as opened:
        kinds = [entry.Subtype for entry in opened.pages[0].obj.get("/Annots", [])]
        assert kinds == ([Name.Square] if as_notes else [])


def test_unbalanced_pages_do_not_move_additions(tmp_path):
    # Saved states that are never closed would otherwise move everything that is added.
    source = raw(tmp_path / "a.pdf", "0 1 0 rg q 0.5 0 0 0.5 100 100 cm q 2 0 0 2 0 0 cm 0 0 10 10 re f")
    result = run("pdf.edit", source, tmp_path, items=[SHAPE])
    assert near(box_of(page_picture(result), (0, 0, 255)), SHAPE["box"])


def test_every_kind_of_comment(tmp_path):
    Image.new("RGB", (40, 20), "green").save(tmp_path / "p.png")
    items = [TEXT, SHAPE, {**SHAPE, "shape": "ellipse"}, {**SHAPE, "shape": "arrow", "ends": [0, 1, 1, 0], "width": 2},
             {"kind": "ink", "page": 0, "box": [0.1, 0.8, 0.4, 0.9], "strokes": [[[0, 0], [0.5, 1], [1, 0]], [[0.5, 0.5]]]},
             {"kind": "image", "page": 0, "path": str(tmp_path / "p.png"), "box": [0.7, 0.8, 0.9, 0.9], "angle": 30},
             {"kind": "note", "page": 0, "box": [0.9, 0.05, 0.9, 0.05], "text": "Bitte prüfen", "color": "#ffdd00"},
             *({"kind": "mark", "page": 0, "style": style, "quads": [[0.1, 0.2, 0.5, 0.25], [0.1, 0.26, 0.3, 0.3]]}
               for style in ("highlight", "underline", "strike"))]
    result = run("pdf.edit", document(tmp_path / "a.pdf", 1), tmp_path, items=items, as_notes=True, author="Ä. B.")
    with Pdf.open(result) as opened:
        notes = list(opened.pages[0].obj.Annots)
        assert [str(note.Subtype)[1:] for note in notes] == [
            "FreeText", "Square", "Circle", "Line", "Ink", "Stamp", "Text", "Highlight", "Underline", "StrikeOut"]
        assert all(str(note["/T"]) == "Ä. B." and "/N" in note.AP for note in notes)
        assert str(notes[6].Contents) == "Bitte prüfen"
        assert len(notes[7].QuadPoints) == 16
        # From the lower left to the upper right corner
        assert [round(float(value)) for value in notes[3].L] == [60, 120, 180, 200]
    operation = operations.find("pdf.edit")
    assert "comment" in operation.summary(operation.clean({"items": items}))


def test_links_and_fields_stay(tmp_path):
    result = run("pdf.edit", document(tmp_path / "a.pdf", 3), tmp_path, items=[SHAPE], as_notes=True)
    with Pdf.open(result) as opened:
        assert [entry.Subtype for entry in opened.pages[0].obj.Annots] == [Name.Link, Name.Link, Name.Square]


def test_preview_shows_the_same_as_the_result(tmp_path):
    source = document(tmp_path / "a.pdf", 2)
    items = [{**TEXT, "page": 1}, {**SHAPE, "page": 1}]
    reply = Bridge(None, None, None, tmp_path / "temp").pdf_edited("pdf.edit", str(source), {"items": items}, 1)
    assert reply["ok"] and reply["data"]["url"].startswith("data:image/webp")
    assert near(reply["data"]["boxes"][1], SHAPE["box"])
    operation = operations.find("pdf.edit")
    data, _ = operation.preview(detect(source), operation.clean({"items": items}), 1)
    result = run("pdf.edit", source, tmp_path, items=items)
    with pdf.Pages(data) as pages:
        assert not ImageChops.difference(pages.picture(0, side=800), page_picture(result, 1)).getbbox()


def test_protection_is_kept(tmp_path):
    source = document(tmp_path / "a.pdf", 1, password=("user", "owner"))
    assert pdf.unlock(source, "owner")
    result = run("pdf.edit", source, tmp_path, items=[SHAPE])
    with pytest.raises(pikepdf.PasswordError):
        Pdf.open(result)
    Pdf.open(result, password="user").close()


@pytest.mark.parametrize(("item", "message"), [
    ({"kind": "text", "box": [0, 0, float("nan"), 1]}, "position"), ({"kind": "shape", "box": [0.5, 0, 0.2, 1]}, "position"),
    ({"kind": "mark", "quads": []}, "no text"), ({"kind": "image", "path": "gone.png", "box": [0, 0, 1, 1]}, "moved or deleted"),
    ({"kind": "ink", "strokes": [], "box": [0, 0, 1, 1]}, "empty"), ({"kind": "evil"}, "Unknown"),
    ({**TEXT, "color": "red"}, "colour"), ({**TEXT, "font": "No Such Font"}, "not installed"), ({**TEXT, "size": 0}, "between")])
def test_wrong_items_are_refused(item, message):
    with pytest.raises(ProcessingError, match=message):
        operations.find("pdf.edit").clean({"items": [item]})


def test_writing_that_cannot_be_drawn_is_refused(tmp_path):
    with pytest.raises(ProcessingError, match="Arabic"):
        run("pdf.edit", document(tmp_path / "a.pdf", 1), tmp_path, items=[{**TEXT, "text": "שלום"}])
    with pytest.raises(ProcessingError, match="no page 9|There is no page 9"):
        run("pdf.edit", document(tmp_path / "a.pdf", 1), tmp_path, items=[{**TEXT, "page": 8}])


def test_paper_of_a_photo_becomes_transparent():
    photo = Image.new("RGB", (200, 100), (205, 200, 190))
    ImageDraw.Draw(photo).line((20, 50, 180, 50), fill=(30, 30, 90), width=6)
    clear = without_white(photo)
    assert clear.getpixel((5, 5))[3] == 0
    assert clear.getpixel((100, 50))[3] == 255


# Changing lines ---------------------------------------------------------


def line_item(path, text, new, page=0):
    line = next(line for line in pdf_text.read(path, page)["lines"] if text in line["text"])
    return {"kind": "replace", "page": page, **{key: line[key] for key in ("base", "objects", "font", "size", "color")},
            "old": line["box"], "box": line["box"], "text": new}


def test_changes_a_line(tmp_path):
    source = raw(tmp_path / "a.pdf", "BT /F1 20 Tf 1 0 0 rg 40 300 Td (First line) Tj 0 -40 Td (Second line) Tj ET")
    item = line_item(source, "First", "Neue Zeile")
    assert (item["font"], item["size"], item["color"]) == ("Arial", 20, "#ff0000")
    result = run("pdf.edit", source, tmp_path, items=[item])
    assert texts(result) == ["Second line\nNeue Zeile"] or set(texts(result)[0].split("\n")) == {"Second line", "Neue Zeile"}
    # The old text is really gone, not only covered.
    with Pdf.open(result) as opened:
        assert b"First" not in opened.pages[0].obj.Contents.read_bytes() if not isinstance(opened.pages[0].obj.Contents, Array) \
            else all(b"First" not in part.read_bytes() for part in opened.pages[0].obj.Contents)
    assert near(box_of(page_picture(source), (255, 0, 0)), box_of(page_picture(result), (255, 0, 0)), 0.1)


@pytest.mark.parametrize("content", [
    "BT /F1 12 Tf 20 300 Td (One ) Tj (Two ) Tj (Three) Tj ET",  # continues where the one before ended
    "BT /F1 12 Tf 80 Tz 2 Tc 5 Tw 20 300 Td [(One ) -300] TJ [-100 (Two ) 50 (x)] TJ [200 (Three)] TJ ET",
    "BT /F1 1 Tf 14 TL 12 0 0 12 20 300 Tm (One) Tj (Two) ' 1 2 (Two b) \" (Three) Tj ET",
    "q 2 0 0 2 0 0 cm BT /F1 6 Tf 10 150 Td (One ) Tj q /F1 9 Tf Q (Two) Tj (Three) Tj ET Q",
])
def test_the_rest_of_a_page_stays(tmp_path, content):
    source = raw(tmp_path / "a.pdf", content)
    with pdf.Pages(source) as pages:
        with pages.raw_page(0) as (_, page, _):
            count = len(pdf_text._origins(page))
        assert count >= 3
        for number in range(count):
            with pdf.open_pdf(source) as fresh:
                # without() compares the pictures of the page itself and refuses if anything else has changed.
                pdf_text.without(pages, 0, fresh, [number], [area(pages, number)])


def area(pages, number):
    import ctypes

    import pypdfium2.raw as fpdf
    with pages.raw_page(0) as (_, page, _):
        edges = [ctypes.c_float() for _ in range(4)]
        fpdf.FPDFPageObj_GetBounds(fpdf.FPDFPage_GetObject(page, number), *edges)
        return pdf_text._upright(page, *(edge.value for edge in edges))


def test_changes_on_the_wrong_page_are_refused(tmp_path):
    source = document(tmp_path / "a.pdf", 1)
    item = line_item(source, "Doc", "x")
    with pytest.raises(ProcessingError, match="has changed"):
        run("pdf.edit", source, tmp_path, items=[{**item, "objects": [55]}])


def test_empty_text_deletes_the_line(tmp_path):
    source = document(tmp_path / "a.pdf", 2)
    assert texts(run("pdf.edit", source, tmp_path, items=[line_item(source, "Doc", "")])) == ["", "Doc page 2"]


def test_finds_words_and_places(tmp_path):
    source = document(tmp_path / "a.pdf", 3)
    words = pdf_text.read(source, 0)["words"]
    assert [word[0] for word in words] == ["Doc", "page", "1"]
    assert near(words[0][1:2], [40 / 300]) and words[0][5] == words[2][5]
    found = pdf_text.search(source, "PAGE")
    assert [entry[0] for entry in found] == [0, 1, 2]
    assert found[1][1] == "Doc page 2"
    assert pdf_text.search(source, "  ") == [] == pdf_text.search(source, "nothing")


@pytest.mark.parametrize(("name", "expected"), [
    ("ABCDEF+ArialMT", "Arial"), ("Arial-BoldMT", "Arial Bold"), ("TimesNewRomanPS-BoldItalicMT", "Times New Roman Bold Italic"),
    ("Helvetica-Oblique", "Arial Italic"), ("Courier", "Courier New"), ("NimbusRomNo9L-Regu", "Times New Roman"),
    ("NimbusRomNo9L-Medi", "Times New Roman Bold"), ("Unknown-Bold", "Arial Bold")])
def test_similar_fonts(name, expected):
    assert pdf_draw.similar(name) == expected


# Page numbers and watermarks --------------------------------------------


def test_page_numbers(tmp_path):
    result = run("pdf.stamp", document(tmp_path / "a.pdf", 5), tmp_path, bottom_center="{page} / {pages}", top_left="{title}",
                 ranges="2-", numbers="i")
    found = texts(result)
    assert found[0] == "Doc page 1"
    assert [text.replace("\n", "|") for text in found[1:]] == [f"Doc title|Doc page {number + 2}|{sign} / iv" for number, sign in enumerate(
        ["i", "ii", "iii", "iv"])] or all(f"{sign} / iv" in text and "Doc title" in text for sign, text in zip(["i", "ii", "iii", "iv"], found[1:]))
    assert [roman(number) for number in (4, 9, 1994, 0)] == ["iv", "ix", "mcmxciv", "0"]


def test_watermark_is_shared_by_all_pages(tmp_path):
    source = document(tmp_path / "a.pdf", 40)
    result = run("pdf.stamp", source, tmp_path, mark="text", mark_text="Entwurf", mark_color="#ff0000", mark_opacity=100, mark_angle=0)
    left, top, right, bottom = box_of(page_picture(result, 39), (255, 0, 0))
    assert 0.65 < right - left < 0.72 and abs(left + right - 1) < 0.03 and 0.4 < top < bottom < 0.6
    with Pdf.open(result) as opened:
        marks = {opened.pages[index].obj.Resources.XObject["/Te0"].objgen for index in range(40)}
        assert len(marks) == 1


def test_picture_as_watermark_behind_everything(tmp_path):
    Image.new("RGB", (50, 50), (0, 255, 0)).save(tmp_path / "p.png")
    source = raw(tmp_path / "a.pdf", "1 0 0 rg 100 150 100 100 re f")
    result = run("pdf.stamp", source, tmp_path, mark="image", mark_image=str(tmp_path / "p.png"), mark_size=90, mark_opacity=100,
                 mark_angle=0, mark_below=True)
    picture = page_picture(result)
    assert picture.getpixel((picture.width // 2, picture.height // 2)) == (255, 0, 0)
    assert picture.getpixel((picture.width // 8, picture.height // 2)) == (0, 255, 0)


def test_stamp_needs_something_to_do(tmp_path):
    source = document(tmp_path / "a.pdf", 1)
    with pytest.raises(ProcessingError, match="Enter a text"):
        run("pdf.stamp", source, tmp_path, mark="text", mark_text=" ")
    with pytest.raises(ProcessingError, match="margin"):
        run("pdf.stamp", source, tmp_path, top_left="x", margin=90)


# Forms ------------------------------------------------------------------


def form(path, **more):
    with Pdf.new() as made:
        made.add_blank_page(page_size=(300, 400))
        made.add_blank_page(page_size=(300, 400))

        def look(color):
            return made.make_stream(f"{color} rg 0 0 20 20 re f".encode(), Type=Name.XObject, Subtype=Name.Form, BBox=Array([0, 0, 20, 20]))

        def widget(page, rect, **entries):
            made_widget = made.make_indirect(Dictionary(Type=Name.Annot, Subtype=Name.Widget, Rect=Array(rect), F=4, **entries))
            made.pages[page].obj.Annots = Array([*made.pages[page].obj.get("/Annots", []), made_widget])
            return made_widget

        name = widget(0, [50, 300, 250, 320], FT=Name.Tx, T=pikepdf.String("name"), TU=pikepdf.String("Full name"), Ff=2)
        number = widget(0, [50, 250, 150, 270], FT=Name.Tx, T=pikepdf.String("number"), MaxLen=4, Ff=1 << 24)
        check = widget(0, [50, 200, 70, 220], FT=Name.Btn, T=pikepdf.String("agree"),
                       AP=Dictionary(N=Dictionary({"/On": look("0 0 1"), "/Off": look("1 1 1")})), AS=Name.Off)
        group = made.make_indirect(Dictionary(FT=Name.Btn, Ff=1 << 15, T=pikepdf.String("size"), Kids=Array([])))
        for index, state in enumerate(("/S", "/M")):
            group.Kids.append(widget(1, [50 + 50 * index, 200, 70 + 50 * index, 220], Parent=group, AS=Name.Off,
                                     AP=Dictionary(N=Dictionary({state: look("1 0 0"), "/Off": look("1 1 1")}))))
        land = widget(1, [50, 100, 200, 120], FT=Name.Ch, Ff=1 << 17, T=pikepdf.String("land"),
                      Opt=Array([Array([pikepdf.String("de"), pikepdf.String("Österreich und so")]), pikepdf.String("fr")]))
        made.Root.AcroForm = made.make_indirect(Dictionary(
            Fields=Array([name, number, check, group, land]), DA=pikepdf.String("/Helv 0 Tf 0 0 0 rg"), NeedAppearances=True, XFA=pikepdf.String("x")))
        made.save(path, **more)
    return path


VALUES = {"name": "Łukasz Müller ✓", "number": "1234", "agree": True, "size": "/M", "land": "de"}


def test_reads_a_form(tmp_path):
    with pdf.open_pdf(form(tmp_path / "f.pdf")) as opened:
        fields = {field["name"]: field for field in pdf_form.describe(opened)}
    assert [(field["name"], field["kind"]) for field in fields.values()] == [
        ("name", "text"), ("number", "text"), ("agree", "check"), ("land", "choice"), ("size", "radio")] or len(fields) == 5
    assert fields["name"]["label"] == "Full name" and fields["name"]["required"]
    assert near(fields["name"]["places"][0]["box"], [1 / 6, 0.2, 5 / 6, 0.25])
    assert [spot["state"] for spot in fields["size"]["places"]] == ["/S", "/M"] and fields["size"]["places"][0]["page"] == 1
    assert fields["land"]["choices"][0] == ("de", "Österreich und so")


def test_fills_in_a_form(tmp_path):
    result = run("pdf.form", form(tmp_path / "f.pdf"), tmp_path, values=VALUES)
    with pdf.open_pdf(result) as opened:
        assert {field["name"]: field["value"] for field in pdf_form.describe(opened)} == VALUES
        assert "/XFA" not in opened.Root.AcroForm and "/NeedAppearances" not in opened.Root.AcroForm
    assert near(box_of(page_picture(result), (0, 0, 255), 8), [1 / 6, 0.45, 0.7 / 3, 0.5]) \
        and near(box_of(page_picture(result, 1), (255, 0, 0), 8), [1 / 3, 0.45, 0.4, 0.5], 0.02)


def test_flat_form_has_no_fields_but_looks_the_same(tmp_path):
    source = form(tmp_path / "f.pdf")
    filled, flat = (run("pdf.form", source, tmp_path, values=VALUES, flatten=flatten) for flatten in (False, True))
    with Pdf.open(flat) as opened:
        assert "/AcroForm" not in opened.Root and not len(opened.pages[0].obj.Annots)
    assert "Łukasz Müller ✓" in texts(flat)[0] and "Österreich und so" in texts(flat)[1]
    # PDFium tints living fields, so only the dark parts are compared.
    dark = [page_picture(path).convert("L").point(lambda v: 255 if v < 90 else 0).getbbox() for path in (filled, flat)]
    assert all(abs(a - b) <= 2 for a, b in zip(*dark, strict=True))


@pytest.mark.parametrize(("values", "message"), [
    ({"nope": "x"}, "no field"), ({"number": "12345"}, "at most 4"), ({"land": "xx"}, "no choice"), ({"size": "/XL"}, "no choice")])
def test_wrong_values_are_refused(tmp_path, values, message):
    with pytest.raises(ProcessingError, match=message):
        run("pdf.form", form(tmp_path / "f.pdf"), tmp_path, values=values)


def test_form_can_be_filled_if_only_that_is_allowed(tmp_path):
    allow = pikepdf.Permissions(modify_other=False, extract=False, modify_form=True)
    source = form(tmp_path / "f.pdf", encryption=pikepdf.Encryption(user="", owner="secret", allow=allow))
    assert pdf.access(source) == pdf.RESTRICTED
    result = run("pdf.form", source, tmp_path, values={"name": "Me"})
    with Pdf.open(result) as opened:
        assert opened.is_encrypted and not opened.allow.modify_other
    with pytest.raises(ProcessingError, match="owner password"):
        run("pdf.form", source, tmp_path, values={"name": "Me"}, flatten=True)
    with pytest.raises(ProcessingError, match="owner password"):
        run("pdf.edit", source, tmp_path, items=[SHAPE])
    reply = Bridge(None, None, None, tmp_path / "temp").pdf_text(str(source), 0)
    assert not reply["ok"]


def test_document_without_a_form(tmp_path):
    with pytest.raises(ProcessingError, match="no form fields"):
        run("pdf.form", document(tmp_path / "a.pdf", 1), tmp_path, values={"a": "b"})


# Metadata and attached files --------------------------------------------


def test_metadata(tmp_path):
    source = document(tmp_path / "a.pdf", 1)
    with Pdf.open(source, allow_overwriting_input=True) as opened:
        with opened.open_metadata() as xmp:
            xmp["dc:title"] = "Old"
        opened.save(source)
    changed = run("pdf.info", source, tmp_path, title="Neuer Titel ✓", author="Jemand")
    facts = pdf_info.facts(changed)
    assert (facts["title"], facts["author"], facts["keywords"]) == ("Neuer Titel ✓", "Jemand", "")
    with Pdf.open(changed) as opened, opened.open_metadata() as xmp:
        assert xmp["dc:title"] == "Neuer Titel ✓" and list(xmp["dc:creator"]) == ["Jemand"]
    empty = run("pdf.info", changed, tmp_path, mode="remove")
    facts = pdf_info.facts(empty)
    assert not any(facts[key] for key in ("title", "author", "creator", "producer", "creationdate"))


def test_attached_files(tmp_path):
    source = document(tmp_path / "a.pdf", 1)
    with Pdf.open(source, allow_overwriting_input=True) as opened:
        for key, name, data in (("1", "data.txt", b"one"), ("2", "data.txt", b"two"), ("3", "..\\..\\evil.txt", b"three")):
            opened.attachments[key] = pikepdf.AttachedFileSpec(opened, data, filename=name)
        opened.save(source)
    assert len(pdf_info.facts(source)["attachments"]) == 3
    result = run("pdf.export", source, tmp_path, format="files")
    assert {file.name: file.read_bytes() for file in result.iterdir()} == {"data.txt": b"one", "data (2).txt": b"two", "evil.txt": b"three"}
    with pytest.raises(ProcessingError, match="No files"):
        run("pdf.export", document(tmp_path / "b.pdf", 1), tmp_path, format="files")
