"""Everything in GIF & Animation beyond the basic editor: effects, layers, motions, combining, sheets."""

import re
import zipfile

import numpy as np
import pytest
from PIL import Image, ImageDraw

from tempestedit.core import gif_facts
from tempestedit.core.errors import ProcessingError
from tempestedit.core.frames import Clip
from tempestedit.core.previews import animation_frame
from tempestedit.operations import effects, layers, motion
from tempestedit.operations.animation_write import DITHERS
from test_animation import DURATIONS, close, make, needs_ffmpeg, op, read, run, store  # noqa: F401


def photo(size=(120, 80), mode="RGB"):
    image = Image.radial_gradient("L").resize(size)
    image = Image.merge("RGB", (image, image.transpose(Image.Transpose.FLIP_LEFT_RIGHT), Image.linear_gradient("L").resize(size)))
    if mode == "RGBA":
        image.putalpha(Image.linear_gradient("L").resize(size).rotate(180))
    return image


def differs(a, b):
    return np.abs(np.asarray(a.convert("RGBA"), int) - np.asarray(b.convert("RGBA"), int)).max() > 3


def total(frames):
    return sum(duration for _, duration in frames)


# Effects --------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["RGB", "RGBA"])
@pytest.mark.parametrize("options", [
    {"hue": 90}, {"lightness": 150}, {"lightness": 40}, {"tint": 60},
    *({"preset": name} for name in effects.PRESETS[1:]), *({"art": name} for name in effects.ARTS[1:]),
    *({"art": "pixelart", "art_palette": name, "art_dither": True} for name in ("8", *effects.PALETTES)),
    *({"noise": name} for name in effects.NOISES[1:]), {"swirl": 200}, {"implode": 60}, {"implode": -60},
    {"wave": 30}, {"vignette": 70},
])
def test_effects_change_the_picture_but_not_its_size(mode, options):
    image = photo(mode=mode)
    result = effects.paint(image, effects.clean(options))
    assert result.mode == mode and result.size == image.size and differs(image, result)
    if mode == "RGBA" and not {"swirl", "implode", "wave"} & set(options):
        assert result.getchannel("A").tobytes() == image.getchannel("A").tobytes()


@pytest.mark.parametrize("options, size", [
    ({"border": 5}, (130, 90)), ({"corners": 20}, (120, 80)), ({"fuzzy": 20}, (120, 80)), ({"camera": True}, (120, 80)),
    ({"reflect": "bottom", "reflect_size": 50, "reflect_gap": 3}, (120, 123)), ({"reflect": "top", "reflect_size": 50}, (120, 122)),
    ({"reflect": "left", "reflect_size": 50}, (182, 80)), ({"reflect": "right", "reflect_size": 50}, (182, 80)),
    ({"polaroid": True}, None), ({"caption": "Hi reddit!"}, None), ({"caption": "Hi", "caption_place": "bottom"}, None),
])
def test_things_around_the_picture(options, size):
    image = photo()
    result = effects.frame(image, effects.clean(options))
    assert differs(result.resize(image.size), image)
    assert result.size == size if size else result.height > image.height


def test_reflection_mirrors_the_side_it_touches():
    image = Image.new("RGB", (20, 20), "red")
    image.paste("blue", (0, 10, 20, 20))
    result = effects.frame(image, effects.clean({"reflect": "bottom", "reflect_gap": 0, "reflect_opacity": 100, "reflect_size": 100}))
    assert result.getpixel((5, 20))[:3] == (0, 0, 255) and result.getpixel((5, 35))[:3] == (255, 0, 0)
    assert result.getpixel((5, 39))[3] < 20


def test_canvas_in_every_corner():
    image = Image.new("RGB", (10, 10), "red")
    for place, corner in (("top-left", (0, 0)), ("bottom-right", (29, 19)), ("center", (15, 10))):
        result = effects.extend(image, effects.clean({"canvas_width": 30, "canvas_height": 20, "canvas_place": place}))
        assert result.size == (30, 20) and result.getpixel(corner) == (255, 0, 0, 255)
        assert result.getextrema()[3][0] == 0
    small = effects.extend(photo(), effects.clean({"canvas_width": 50, "canvas_height": 40}))
    assert small.size == (50, 40) and small.getextrema()[3][0] == 255


def ring():
    """A white background, a black ring and white inside."""
    image = Image.new("RGB", (60, 60), "white")
    ImageDraw.Draw(image).ellipse((10, 10, 50, 50), "white", "black", 6)
    return image


@pytest.mark.parametrize("options, inside", [({"key": "edges"}, 255), ({"key": "all"}, 0), ({"key": "light"}, 0),
                                             ({"key": "all", "key_color": "#ffffff", "key_soft": 0}, 0)])
def test_background_becomes_transparent(options, inside):
    result = effects.cut_out(ring(), effects.clean(options))
    assert result.getpixel((1, 1))[3] == 0 and result.getpixel((12, 30))[3] == 255
    assert result.getpixel((30, 30))[3] == inside


def test_background_gets_another_color():
    result = effects.cut_out(ring(), effects.clean({"key": "edges", "key_fill": "#00ff00"}))
    assert result.mode == "RGB" and result.getpixel((1, 1)) == (0, 255, 0) and result.getpixel((30, 30)) == (255, 255, 255)


def test_green_edges_lose_their_color():
    image = Image.new("RGB", (20, 20), (0, 220, 0))
    image.paste((150, 190, 150), (5, 5, 15, 15))
    result = effects.cut_out(image, effects.clean({"key": "all", "key_despill": True}))
    assert result.getpixel((0, 0))[3] == 0 and result.getpixel((10, 10)) == (150, 150, 150, 255)


def test_resize_shapes():
    image = Image.new("RGB", (40, 20), "red")
    for mode, alpha in (("stretch", None), ("crop", None), ("pad", 0)):
        result = effects.resize(image, (30, 30), {**effects.clean({"exact_mode": mode}), "resize": "exact"})
        assert result.size == (30, 30)
        assert result.mode == "RGB" if alpha is None else result.getpixel((0, 0))[3] == alpha


# Layers -----------------------------------------------------------------------


def test_text_only_on_some_frames(tmp_path):
    frames = read(run(make(tmp_path, "gif"), tmp_path, layers=[{"kind": "text", "text": "HEY", "size": 60, "y": 0.5, "first": 2, "last": 3}]))
    plain = read(run(make(tmp_path, "gif"), tmp_path))
    assert [differs(a[0], b[0]) for a, b in zip(frames, plain)] == [False, True, True, False]


@pytest.mark.parametrize("move", layers.MOVES)
def test_moving_text(move):
    layer = layers.clean({"layers": [{"kind": "text", "text": "Moving", "size": 30, "move": move}]})
    starts = tuple(i * 100.0 for i in range(20))
    pictures = [layers.draw(photo(), layer, layers.Moment(i + 1, 20, start, 2000.0, starts)).tobytes() for i, start in enumerate(starts)]
    assert (len(set(pictures)) == 1) == (move == "none")


def test_counter_shows_the_time():
    layer = layers.clean({"layers": [{"kind": "text", "text": "{seconds} {time} {left} {frame}/{frames}"}]})[0]
    assert layers._words(layer, layers.Moment(3, 9, 1500, 4000)) == "1 1.5 2.5 3/9"


def test_animated_overlay_runs_and_repeats(tmp_path):
    base = make(tmp_path, "gif")
    Image.new("RGB", (40, 30), "white").save(tmp_path / "white.png")
    ball = [Image.new("RGB", (10, 10), color) for color in ("red", "blue")]
    ball[0].save(tmp_path / "ball.gif", save_all=True, append_images=ball[1:], duration=60, loop=0)
    frames = [[0, 0, 60]] * 4
    for repeat, colors in ((True, "rbrb"), (False, "rbbb")):
        result = read(run(base, tmp_path, clips=[{"path": str(tmp_path / "white.png")}], frames=frames, format="apng",
                          layers=[{"kind": "image", "path": str(tmp_path / "ball.gif"), "size": 50, "repeat": repeat}]))
        seen = []
        for image, duration in result:
            seen += ["r" if image.getpixel((20, 15))[0] > 200 else "b"] * round(duration / 60)
        assert "".join(seen) == colors


@pytest.mark.parametrize("method", layers.METHODS)
def test_hidden_area(method):
    image = photo()
    ImageDraw.Draw(image).text((50, 30), "secret", "red")
    result = layers.draw(image, layers.clean({"layers": [{"kind": "area", "method": method, "box": [0.25, 0.25, 0.75, 0.75]}]}))
    assert differs(image.crop((30, 20, 90, 60)), result.crop((30, 20, 90, 60)))
    assert not differs(image.crop((0, 0, 120, 20)), result.crop((0, 0, 120, 20)))


def test_erasing_restores_an_even_background():
    image = Image.new("RGB", (60, 60), "teal")
    ImageDraw.Draw(image).rectangle((25, 25, 34, 34), "red")
    result = layers.draw(image, layers.clean({"layers": [{"kind": "area", "method": "erase", "box": [0.3, 0.3, 0.7, 0.7]}]}))
    assert not differs(result, Image.new("RGB", (60, 60), "teal"))


# Motions ------------------------------------------------------------------------


@pytest.mark.parametrize("kind", list(motion.MOTIONS)[1:])
@pytest.mark.parametrize("mode", ["RGB", "RGBA"])
def test_motions_move(kind, mode):
    image, options = photo(mode=mode), motion.clean({"motion": kind, "motion_amount": 60})
    pictures = [motion.apply(image, options, i / 8, i) for i in range(8)]
    assert all(picture.size == image.size for picture in pictures)
    assert len({picture.convert("RGBA").tobytes() for picture in pictures}) >= 2


def test_still_picture_becomes_an_animation(tmp_path):
    photo().save(tmp_path / "still.png")
    frames = read(run(tmp_path / "still.png", tmp_path, motion="spin", motion_frames=12, motion_ms=50))
    assert len(frames) == 12 and total(frames) == 600


# Time ---------------------------------------------------------------------------


def test_length_hold_repeat_and_ends(tmp_path):
    file = make(tmp_path, "gif")
    assert total(read(run(file, tmp_path, total_ms=1000))) == 1000
    assert total(read(run(file, tmp_path, total_ms=900, boomerang=True, repeat=3))) == 900
    frames = read(run(file, tmp_path, hold=700))
    assert frames[-1][1] == DURATIONS[-1] + 700
    assert len(read(run(file, tmp_path, repeat=3))) == 12
    assert total(read(run(file, tmp_path, boomerang=True, boomerang_ends=True))) == 2 * sum(DURATIONS)


@pytest.mark.parametrize("loops", [0, 1, 2, 7])
def test_number_of_plays(tmp_path, store, loops):  # noqa: F811
    for target in ("gif", "webp", "apng"):
        for full in (False, True):
            with store.open(Clip(run(make(tmp_path, "gif"), tmp_path, format=target, loops=loops, full=full))) as frames:
                assert frames.loops == loops


@pytest.mark.parametrize("loop, count", [(True, 4 + 4 * 3), (False, 4 + 3 * 3)])
def test_crossfade(tmp_path, loop, count):
    frames = read(run(make(tmp_path, "gif"), tmp_path, format="apng", crossfade=90, crossfade_steps=3, crossfade_loop=loop))
    assert len(frames) == count
    assert close(frames[2][0].getpixel((15, 10)), (128, 128, 0, 255), 3)


def test_doubles_are_joined(tmp_path):
    file = make(tmp_path, "gif")
    frames = [[0, 0, 50], [0, 0, 50], [0, 1, 50], [0, 1, 50], [0, 1, 50]]
    facts = gif_facts.read(run(file, tmp_path, clips=[{"path": str(file)}], frames=frames, dedupe=True))
    assert [frame["ms"] for frame in facts["frames"]] == [100, 150]


def test_old_history_entries_still_work():
    options = op.clean({"dither": False, "forever": False})
    assert options["dither"] == "none" and options["loops"] == 1


# Putting together and taking apart --------------------------------------------------


@pytest.mark.parametrize("layout, size", [("row", (85, 30)), ("column", (40, 65)), ("grid", (85, 30))])
def test_side_by_side(tmp_path, store, layout, size):  # noqa: F811
    first, second = make(tmp_path, "gif"), make(tmp_path, "webp", name="two")
    join = {"files": [str(first), str(second)], "layout": layout, "gap": 5}
    with store.open(Clip(run(first, tmp_path, clips=[{"path": str(first), "join": join}]))) as frames:
        assert frames.size == size and sum(frames.durations) == sum(DURATIONS)
        assert len(frames.durations) == 4


def test_shorter_file_repeats(tmp_path, store):  # noqa: F811
    long = make(tmp_path, "gif")
    pair = [Image.new("RGB", (40, 30), color) for color in ("red", "blue")]
    pair[0].save(tmp_path / "short.gif", save_all=True, append_images=pair[1:], duration=50, loop=0)
    from tempestedit.core.frames import Join
    with store.open(Clip(long, join=Join((long, tmp_path / "short.gif")))) as frames:
        now, seen = 0, []
        for index, duration in enumerate(frames.durations):
            with Image.open(frames.file(index)) as image:
                seen.append((now, image.convert("RGB").getpixel((60, 15))[0] > 200))
            now += duration
        assert now == sum(DURATIONS) and all(red == (time % 100 < 50) for time, red in seen)


@pytest.mark.parametrize("mode, red_at", [("fit", None), ("fill", (0, 0)), ("stretch", (0, 0)), ("original", (0, 0))])
def test_frames_of_other_sizes(tmp_path, mode, red_at):
    Image.new("RGB", (40, 40), "white").save(tmp_path / "a.png")
    Image.new("RGB", (20, 10), "red").save(tmp_path / "b.png")
    clips = [{"path": str(tmp_path / name)} for name in ("a.png", "b.png")]
    image = read(run(tmp_path / "a.png", tmp_path, clips=clips, format="apng", mixed=mode, align="top-left"))[1][0]
    assert image.getpixel((0, 0)) == (255, 0, 0, 255)
    assert image.getpixel((39, 39))[3] == (255 if mode in ("fill", "stretch") else 0)


def test_sheet_there_and_back(tmp_path, store):  # noqa: F811
    sheet = run(make(tmp_path, "gif"), tmp_path, format="png-sheet", sheet_columns=3, sheet_gap=4, sheet_edge=True)
    with Image.open(sheet) as image:
        assert image.size == (3 * 44 + 4, 2 * 34 + 4)
        image.load()
        clear = Image.new("RGBA", image.size)
        clear.paste(image.crop((0, 0, 136, 38)))
        clear.paste(image.crop((0, 38, 48, 72)), (0, 38))
        clear.save(tmp_path / "sheet.png")
    by_count = {"x": 3, "y": 2, "left": 4, "top": 4, "gap_x": 4, "gap_y": 4}
    for grid in (by_count, {**by_count, "by_size": True, "x": 40, "y": 30}):
        frames = read(run(tmp_path / "sheet.png", tmp_path, clips=[{"path": str(tmp_path / "sheet.png"), "grid": grid}], format="apng"))
        assert [image.getpixel((15, 10))[:3] for image, _ in frames][:4] == [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)]


def test_a_sheet_that_does_not_fit(tmp_path):
    photo().save(tmp_path / "x.png")
    with pytest.raises(ProcessingError, match="do not fit"):
        run(tmp_path / "x.png", tmp_path, clips=[{"grid": {"by_size": True, "x": 500, "y": 5}}])


# GIF files ----------------------------------------------------------------------------


@pytest.mark.parametrize("dither", DITHERS)
def test_all_dithering_methods_keep_the_average_color(tmp_path, dither):
    Image.new("RGB", (48, 48), (100, 150, 200)).save(tmp_path / "flat.png")
    other = Image.radial_gradient("L").resize((48, 48)).convert("RGB")
    other.save(tmp_path / "other.png")
    clips = [{"path": str(tmp_path / name)} for name in ("flat.png", "other.png")]
    image = read(run(tmp_path / "flat.png", tmp_path, clips=clips, colors=32, dither=dither))[0][0]
    assert close(np.asarray(image.convert("RGB")).mean(axis=(0, 1)), (100, 150, 200), 12)


@pytest.mark.parametrize("transparent", [False, True])
@pytest.mark.parametrize("options", [{"full": True}, {"palette": "frame"}, {"palette": "frame", "full": True}])
def test_gif_variants_show_the_right_pixels(tmp_path, options, transparent):
    file = make(tmp_path, "apng", transparent)
    target = run(file, tmp_path, **options)
    for (a, ms_a), (b, ms_b) in zip(read(file), read(target), strict=True):
        assert ms_a == ms_b
        for spot in ((15, 10), (2, 2), (35, 25)):
            assert a.getpixel(spot)[3] == b.getpixel(spot)[3]
            assert not a.getpixel(spot)[3] or close(a.getpixel(spot), b.getpixel(spot), 8)
    if options.get("full"):
        assert all((frame["width"], frame["height"]) == (40, 30) for frame in gif_facts.read(target)["frames"])


def test_facts(tmp_path):
    facts = gif_facts.read(run(make(tmp_path, "gif"), tmp_path, loops=3))
    assert (facts["width"], facts["height"], facts["count"], facts["plays"]) == (40, 30, 4, 3)
    assert [frame["ms"] for frame in facts["frames"]] == DURATIONS and not facts["damaged"]
    assert "#ff0000" in facts["colors"]


def test_a_damaged_file_is_saved_as_far_as_possible(tmp_path, store):  # noqa: F811
    file = make(tmp_path, "gif")
    facts = gif_facts.read(file)
    file.write_bytes(file.read_bytes()[:facts["size"] - facts["frames"][-1]["size"] // 2 - 1])
    assert gif_facts.read(file)["damaged"]
    with store.open(Clip(file)) as frames:
        count = len(frames.durations)
        assert frames.damaged and count >= 3
    with pytest.raises(ProcessingError, match="damaged"):
        run(file, tmp_path)
    chosen = [[0, index, 100] for index in range(count)]
    assert len(read(run(file, tmp_path, clips=[{"path": str(file)}], frames=chosen))) == count


# Other targets ------------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["png", "jpg", "webp", "avif", "gif", "bmp"])
def test_frames_in_every_format(tmp_path, kind):
    with zipfile.ZipFile(run(make(tmp_path, "gif", True), tmp_path, format=f"{kind}-zip")) as archive:
        assert archive.namelist() == [f"frame_{number:04}.{kind}" for number in range(1, 5)]
        with archive.open(archive.namelist()[0]) as file, Image.open(file) as image:
            assert close(image.convert("RGB").getpixel((15, 10)), (255, 0, 0))


def test_sticker_and_doorbell(tmp_path):
    for fmt, side, limit in (("sticker", 512, 500_000), ("doorbell", 240, 1_000_000)):
        target = run(make(tmp_path, "gif"), tmp_path, format=fmt)
        assert target.stat().st_size <= limit and read(target)[0][0].size == (side, side)


@pytest.mark.parametrize("bitmap, order, first", [("mono", "horizontal", 0x80), ("mono", "xbm", 0x01), ("mono", "vertical", 0x01),
                                                  ("gray", "horizontal", 0xF0), ("color", "horizontal", 0xFF)])
def test_array_for_displays(tmp_path, bitmap, order, first):
    image = Image.new("RGB", (16, 8))
    image.putpixel((0, 0), (255, 255, 255))
    image.save(tmp_path / "dot.png")
    text = run(tmp_path / "dot.png", tmp_path, format="c-array", bitmap=bitmap, bit_order=order, dither="none").read_text()
    data = [int(value, 16) for value in re.findall(r"0x(\w\w)", text)]
    assert data[0] == first and sum(value > 0 for value in data) == (2 if bitmap == "color" else 1)
    assert len(data) == {"mono": 16, "gray": 64, "color": 256}[bitmap]


@needs_ffmpeg
def test_mov(tmp_path):
    assert run(make(tmp_path, "gif"), tmp_path, format="mov").stat().st_size > 500


# The whole way --------------------------------------------------------------------------


def test_everything_together_matches_the_preview(tmp_path):
    file = make(tmp_path, "gif")
    options = {"clips": [{"path": str(file)}], "frames": [[0, index, 100] for index in range(4)], "format": "apng",
               "resize": "percent", "percent": 300, "tilt": 10, "key": "edges", "vignette": 40, "canvas_width": 200,
               "layers": [{"kind": "text", "text": "{frame}"}, {"kind": "area", "box": [0, 0, 0.2, 0.2]}],
               "border": 4, "corners": 10, "reflect": "bottom", "reverse": True}
    frames = read(run(file, tmp_path, **options))
    shown = animation_frame(file, options, 3, True)  # the last one comes first, because it runs backwards
    assert (shown["width"], shown["height"]) == frames[0][0].size
    stage = animation_frame(file, options, 3, False)
    assert len(stage["boxes"]) == 2 and stage["width"] == 200
    summary = op.summary(op.clean(options))
    assert "reversed" in summary and "border" in summary and "hidden area" in summary


def test_trim_uses_one_box_for_all_frames(tmp_path):
    frames = read(run(make(tmp_path, "gif", True), tmp_path, trim_clear=True, format="apng"))
    assert {image.size for image, _ in frames} == {(16, 16)}


@pytest.mark.parametrize("options", [
    {"layers": [{"kind": "image"}]}, {"layers": [{"first": 5, "last": 2}]}, {"layers": [{"kind": "area", "box": [0.5, 0, 0.5, 1]}]},
    {"dither": "x"}, {"clips": [{"join": {"files": ["a"]}}]}, {"motion": "x"}, {"art_palette": "x"}, {"loops": -1},
])
def test_bad_options(options):
    with pytest.raises(ProcessingError):
        op.clean(options)


def test_no_option_is_called_length():
    """pywebview takes objects with this key for lists and drops everything else in them."""
    from tempestedit.operations import OPERATIONS
    for operation in OPERATIONS.values():
        try:
            assert "length" not in operation.clean({})
        except ProcessingError:
            pass  # needs a password or pages


def test_transparent_areas_can_be_filled(tmp_path):
    image = read(run(make(tmp_path, "gif", True), tmp_path, solid=True, background="#0000ff"))[0][0]
    assert close(image.getpixel((2, 2)), (0, 0, 255, 255), 8)


def test_a_smaller_first_frame_does_not_shrink_the_animation(tmp_path):
    file = make(tmp_path, "gif")
    small = tmp_path / "small.png"
    Image.new("RGB", (5, 5), "blue").save(small)
    with Image.open(file) as image:
        size = image.size
    frames = read(run(file, tmp_path, format="apng", clips=[{"path": str(file)}, {"path": str(small)}], frames=[[1, 0, 50], [0, 1, 50]]))
    assert [frame[0].size for frame in frames] == [size, size]
