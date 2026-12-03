"""Generated TFT images: parameter parsing, the two generators, and WS8's layout rules.

The layout-rule tests are the host test of ``analysis/tft/scope_layouts.md`` §7.5: every
arc label and tick inside the art with 1 px margin, the needle ends inside at both ends of
the sweep, and no overlapping labels.
"""

from __future__ import annotations

import copy
import hashlib
import math
from pathlib import Path

import pytest

from builders import make_font
from ft991a import fonts, glyphs, tft_images
from ft991a import tft_generated as tg
from ft991a.errors import FormatError, PatchSetError

ROOT = Path(__file__).resolve().parents[1]
BOX = [[(0, 0, True), (0, 700, True), (500, 700, True), (500, 0, True)]]
WIDE = [[(0, 0, True), (0, 700, True), (900, 700, True), (900, 0, True)]]
LOW = [[(0, -200, True), (0, 100, True), (300, 100, True), (300, -200, True)]]
SYNTHETIC = glyphs.Font.from_bytes(
    make_font([BOX, WIDE, LOW, b""], {0x30: 1, 0x31: 2, 0x2E: 3, 0x20: 4}, advances=[0, 600])
)


def strip_params(**changes: object) -> dict[str, object]:
    return {"font": "f", "size": 10, "chars": "01.", "fg": 0xFFFFFF, "bg": 0} | changes


def arc_params(**changes: object) -> dict[str, object]:
    params: dict[str, object] = {
        "width": 126,
        "height": 50,
        "cx": 63,
        "cy": 104,
        "radius": 96,
        "start": -30.0,
        "end": 30,
        "arc": {"thickness": 2, "colour": 0xC0C0C0},
        "ticks": [{"at": k / 4, "length": 5} for k in range(5)],
        "labels": [{"text": "1", "at": 0.0}, {"text": "9", "at": 0.5}, {"text": "+60", "at": 1.0}],
        "label_font": "saira-medium",
        "label_size": 11,
        "label_radius": 80,
        "needle": {"inner": 70, "outer": 94},
        "fg": 0xFFFFFF,
        "bg": 0,
    }
    return params | changes


@pytest.fixture(scope="module")
def saira() -> dict[str, glyphs.Font]:
    return fonts.load(ROOT, ["saira-italic", "saira-medium"])


# ------------------------------------------------------------------------------ sin and cos


def test_sin_cos_matches_the_library_closely() -> None:
    for tenth in range(-1800, 1801, 7):
        sin, cos = tg.sin_cos(tenth / 10)
        assert sin == pytest.approx(math.sin(math.radians(tenth / 10)), abs=1e-11)
        assert cos == pytest.approx(math.cos(math.radians(tenth / 10)), abs=1e-11)
    assert tg.sin_cos(0) == (0.0, 1.0)
    assert tg.sin_cos(30)[0] == pytest.approx(0.5, abs=1e-15)


# ------------------------------------------------------------------------------ parsing


def test_parse_both_generators() -> None:
    strip = tg.parse("glyph-strip", strip_params(cell_width=7), "w")
    assert strip == tg.GlyphStrip("f", 10, "01.", 0xFFFFFF, 0, 7)
    assert tg.parse("glyph-strip", strip_params(), "w").cell_width == 0  # type: ignore[union-attr]
    arc = tg.parse("arc-scale", arc_params(), "w")
    assert isinstance(arc, tg.ArcScale)
    assert (arc.start, arc.end, arc.thickness, arc.arc_colour) == (-30.0, 30.0, 2.0, 0xC0C0C0)
    assert arc.ticks[1] == tg.Tick(0.25, 5)
    assert arc.labels[2] == tg.Label("+60", 1.0)
    assert (arc.needle_inner, arc.needle_outer, arc.label_radius) == (70.0, 94.0, 80.0)
    assert isinstance(arc.cx, float)
    assert tg.fonts_used(strip) == ("f",)
    assert tg.fonts_used(arc) == ("saira-medium",)


def _without(params: dict[str, object], key: str) -> dict[str, object]:
    return {k: v for k, v in params.items() if k != key}


def _nested(**changes: object) -> dict[str, object]:
    params = copy.deepcopy(arc_params())
    for path, value in changes.items():
        table, key = path.split("__")
        params[table][key] = value  # type: ignore[index]
    return params


@pytest.mark.parametrize(
    ("generator", "params", "message"),
    [
        ("spin", {}, r"^w: generator must be one of glyph-strip, arc-scale$"),
        (
            "glyph-strip",
            _without(strip_params(), "bg"),
            r"^w: params: unknown key\(s\) \[\], missing key\(s\) \['bg'\]$",
        ),
        ("glyph-strip", strip_params(x=1), r"^w: params: unknown key\(s\) \['x'\]"),
        ("glyph-strip", strip_params(chars="00"), r"^w: params: chars repeats a character$"),
        ("glyph-strip", strip_params(chars=""), r"^w: params: chars must be a non-empty string$"),
        ("glyph-strip", strip_params(font=1), r"^w: params: font must be a non-empty string$"),
        (
            "glyph-strip",
            strip_params(size=0),
            r"^w: params: size must be an integer from 1 to 320$",
        ),
        ("glyph-strip", strip_params(size=321), "size must be an integer from 1 to 320"),
        ("glyph-strip", strip_params(size=True), "size must be an integer"),
        ("glyph-strip", strip_params(size=1.5), "size must be an integer"),
        ("glyph-strip", strip_params(fg=0x1000000), r"fg must be an integer from 0 to 16777215$"),
        ("glyph-strip", strip_params(bg=-1), "bg must be an integer"),
        ("glyph-strip", strip_params(bg="clear"), "bg must be an integer"),
        ("glyph-strip", strip_params(matte=0), r'^w: params: matte is only for bg = "key"$'),
        ("glyph-strip", strip_params(bg="key", matte=-1), r"matte must be an integer from 0 to"),
        ("glyph-strip", strip_params(cell_width=0), "cell_width must be an integer from 1"),
        ("arc-scale", arc_params(start=30.0), r"^w: params: start must be less than end$"),
        (
            "arc-scale",
            arc_params(start=-181),
            r"^w: params: start must be a number from -180 to 180$",
        ),
        ("arc-scale", arc_params(end=180.5), "end must be a number from -180 to 180"),
        ("arc-scale", arc_params(cx=True), r"cx must be a number from -320 to 640$"),
        ("arc-scale", arc_params(cy="1"), "cy must be a number"),
        ("arc-scale", arc_params(radius=0.5), r"radius must be a number from 1 to 640$"),
        ("arc-scale", arc_params(arc=1), r"^w: params: arc must be a table$"),
        ("arc-scale", arc_params(needle=[]), r"^w: params: needle must be a table$"),
        ("arc-scale", _nested(arc__width=1), r"^w: params: arc: unknown key\(s\) \['width'\]"),
        ("arc-scale", _nested(needle__tip=1), r"^w: params: needle: unknown key\(s\) \['tip'\]"),
        ("arc-scale", _nested(arc__thickness=0.4), r"^w: params: arc: thickness must be a number"),
        ("arc-scale", _nested(arc__colour=-1), r"^w: params: arc: colour must be an integer"),
        ("arc-scale", _nested(needle__inner=94), r"^w: params: needle: inner must be less than"),
        ("arc-scale", _nested(needle__outer=641), r"^w: params: needle: outer must be a number"),
        ("arc-scale", _nested(needle__inner=-1), r"^w: params: needle: inner must be a number"),
        ("arc-scale", arc_params(ticks={}), r"^w: params: ticks must be an array of tables$"),
        ("arc-scale", arc_params(labels=[1]), r"^w: params: labels must be an array of tables$"),
        (
            "arc-scale",
            arc_params(ticks=[{"at": 1.5, "length": 1}]),
            r"^w: params: ticks\[0\]: at must be a number from 0 to 1$",
        ),
        (
            "arc-scale",
            arc_params(ticks=[{"at": 0, "length": 0}]),
            r"^w: params: ticks\[0\]: length must be an integer from 1 to 320$",
        ),
        ("arc-scale", arc_params(ticks=[{"at": 0}]), r"^w: params: ticks\[0\]: unknown key"),
        (
            "arc-scale",
            arc_params(labels=[{"text": "", "at": 0}]),
            r"^w: params: labels\[0\]: text must be a non-empty string$",
        ),
        ("arc-scale", arc_params(labels=[{"text": "1"}]), r"^w: params: labels\[0\]: unknown key"),
        ("arc-scale", arc_params(label_size=0), r"label_size must be an integer from 1 to 320$"),
        ("arc-scale", arc_params(label_radius=-1), r"label_radius must be a number from 0 to 640$"),
        ("arc-scale", arc_params(width=321), r"width must be an integer from 1 to 320$"),
        ("arc-scale", arc_params(height=0), r"height must be an integer from 1 to 320$"),
        ("arc-scale", _without(arc_params(), "fg"), r"missing key\(s\) \['fg'\]$"),
        ("arc-scale", arc_params(fg=-1), r"^w: params: fg must be an integer from 0"),
        ("arc-scale", arc_params(bg=-1), r"^w: params: bg must be an integer from 0"),
        ("arc-scale", arc_params(label_font=""), r"^w: params: label_font must be a non-empty"),
        ("arc-scale", arc_params(cy=641), r"^w: params: cy must be a number from -320 to 640$"),
        ("arc-scale", _nested(needle__inner=641), r"^w: params: needle: inner must be a number"),
        (
            "arc-scale",
            arc_params(labels=[{"text": "1", "at": 1.5}]),
            r"^w: params: labels\[0\]: at must be a number from 0 to 1$",
        ),
    ],
)
def test_parse_refuses(generator: str, params: dict[str, object], message: str) -> None:
    with pytest.raises(PatchSetError, match=message) as exc:
        tg.parse(generator, params, "w")
    assert str(exc.value).startswith("w: ")
    assert "None" not in str(exc.value)


def test_parse_accepts_the_edges() -> None:
    edges = tg.parse(
        "arc-scale",
        arc_params(
            start=-180,
            end=180,
            width=320,
            height=1,
            cx=-320,
            cy=640,
            radius=640,
            label_radius=0,
            label_size=320,
            arc={"thickness": 0.5, "colour": 0},
            needle={"inner": 0, "outer": 0.5},
            fg=0,
            ticks=[{"at": 0, "length": 320}, {"at": 1, "length": 1}],
        ),
        "w",
    )
    assert isinstance(edges, tg.ArcScale)
    assert edges.width == 320
    strip = tg.parse("glyph-strip", strip_params(size=320, fg=0xFFFFFF, cell_width=320), "w")
    assert strip.size == 320  # type: ignore[union-attr]


# ------------------------------------------------------------------------------ glyph strip


def test_glyph_strip_cells_and_baseline() -> None:
    spec = tg.parse("glyph-strip", strip_params(chars="01. "), "w")
    assert isinstance(spec, tg.GlyphStrip)
    strip = tg.glyph_strip(spec, SYNTHETIC)
    # ink spans x 0..9 (the wide glyph), y -7..2 at 10 px per em: cells 9 wide, 9 tall
    assert (strip.cell_width, strip.pixmap.width, strip.pixmap.height, strip.baseline) == (
        9,
        36,
        9,
        7,
    )
    white, black = 0xFFFF, 0x0000
    assert strip.pixmap.rows[0][:9] == (white,) * 5 + (black,) * 4  # "0": 5 px of ink
    assert strip.pixmap.rows[0][9:18] == (white,) * 9  # "1": 9 px
    assert strip.pixmap.rows[8][18:27] == (white,) * 3 + (black,) * 6  # ".": below baseline
    assert strip.pixmap.rows[0][27:] == (black,) * 9  # " ": no ink


def test_glyph_strip_ink_left_of_the_origin() -> None:
    overhang = [[(-200, 0, True), (-200, 700, True), (300, 700, True), (300, 0, True)]]
    font = glyphs.Font.from_bytes(make_font([BOX, overhang], {0x30: 1, 0x31: 2}))
    strip = tg.glyph_strip(tg.GlyphStrip("f", 10, "01", 0xFFFFFF, 0), font)
    # ink from x -2 (the overhang) to 5: cells 7 wide, every glyph shifted right by 2
    assert strip.cell_width == 7
    white, black = 0xFFFF, 0x0000
    assert strip.pixmap.rows[0][:7] == (black,) * 2 + (white,) * 5
    assert strip.pixmap.rows[0][7:] == (white,) * 5 + (black,) * 2


def test_glyph_strip_cell_width_and_refusals() -> None:
    wide = tg.GlyphStrip("f", 10, "01", 0xFFFFFF, 0x0000FF, 12)
    strip = tg.glyph_strip(wide, SYNTHETIC)
    assert (strip.cell_width, strip.pixmap.width) == (12, 24)
    assert strip.pixmap.rows[0][11] == tft_images.rgb565(0x0000FF)
    assert tg.glyph_strip(tg.GlyphStrip("f", 10, "01", 1, 0, 9), SYNTHETIC).cell_width == 9
    with pytest.raises(PatchSetError, match=r"^glyph '1' needs 9 px, more than the cell width 8$"):
        tg.glyph_strip(tg.GlyphStrip("f", 10, "01", 1, 0, 8), SYNTHETIC)
    with pytest.raises(PatchSetError, match=r"^the characters ' ' draw no ink$"):
        tg.glyph_strip(tg.GlyphStrip("f", 10, " ", 1, 0), SYNTHETIC)
    with pytest.raises(PatchSetError, match=r"^a 2601 x 7 strip is too large$"):
        tg.glyph_strip(tg.GlyphStrip("f", 10, "0", 1, 0, 2601), SYNTHETIC)
    assert tg.glyph_strip(tg.GlyphStrip("f", 10, "0", 1, 0, 2560), SYNTHETIC).pixmap.width == 2560
    tall = tg.glyph_strip(tg.GlyphStrip("f", 457, "0", 1, 0), SYNTHETIC)
    assert tall.pixmap.height == 320
    with pytest.raises(PatchSetError, match=r"^a 229 x 321 strip is too large$"):
        tg.glyph_strip(tg.GlyphStrip("f", 458, "0", 1, 0), SYNTHETIC)
    with pytest.raises(FormatError, match="no glyph for 'Z'"):
        tg.glyph_strip(tg.GlyphStrip("f", 10, "Z", 1, 0), SYNTHETIC)


def test_glyph_strip_of_the_vfo_digits(saira: dict[str, glyphs.Font]) -> None:
    spec = tg.GlyphStrip("saira-italic", 34, "0123456789.-", 0xFFFFFF, 0)
    strip = tg.glyph_strip(spec, saira["saira-italic"])
    assert (strip.cell_width, strip.pixmap.height, strip.baseline) == (24, 25, 24)
    assert strip.pixmap.width == 12 * 24
    digest = hashlib.sha256(tft_images.encode(strip.pixmap, tft_images.ImageType.RAW).data)
    assert digest.hexdigest() == "f00bf103358dae41162516ea443e660f1a2c08896ced0083d75ef39cd0686b50"


def test_parse_a_keyed_strip() -> None:
    keyed = tg.parse("glyph-strip", strip_params(bg="key"), "w")
    assert keyed == tg.GlyphStrip("f", 10, "01.", 0xFFFFFF, None)
    matte = tg.parse("glyph-strip", strip_params(bg="key", matte=0x2D2D34), "w")
    assert matte == tg.GlyphStrip("f", 10, "01.", 0xFFFFFF, None, 0, 0x2D2D34)


# Glyphs whose right edge falls inside a pixel at 10 px per em: 5.25 px and 5.75 px wide.
QUARTER = [[(0, 0, True), (0, 700, True), (525, 700, True), (525, 0, True)]]
THREE_QUARTERS = [[(0, 0, True), (0, 700, True), (575, 700, True), (575, 0, True)]]
EDGES = glyphs.Font.from_bytes(make_font([QUARTER, THREE_QUARTERS], {0x30: 1, 0x31: 2}))
KEY = 0xFF00FF
PRINTABLE_CELLS = (23, 22, 17)  # cell width, height, baseline row
PRINTABLE_SHA256 = "7f0e3adff9f6af27340ea40a4c17dd8b9b0fec5901d93c6d983d20e3461e81da"


def test_a_keyed_strip_keeps_only_the_ink() -> None:
    strip = tg.glyph_strip(tg.GlyphStrip("f", 10, "01", 0xFFFFFF, None), EDGES, KEY)
    key, white = tft_images.rgb565(KEY), 0xFFFF
    assert strip.cell_width == 6
    # "0": its 5th pixel is a quarter covered, so it is transparent; "1": three quarters, ink
    assert strip.pixmap.rows[0][:6] == (white,) * 5 + (key,)
    assert strip.pixmap.rows[0][6:] == (white,) * 6
    assert {p for row in strip.pixmap.rows for p in row} == {key, white}


def test_a_keyed_strip_blends_its_edges_over_the_matte() -> None:
    spec = tg.GlyphStrip("f", 10, "01", 0xFFFFFF, None, 0, 0x000000)
    strip = tg.glyph_strip(spec, EDGES, KEY)
    quarter, three = glyphs.blend(0, 0xFFFFFF, 4), glyphs.blend(0, 0xFFFFFF, 12)
    assert strip.pixmap.rows[0][5] == tft_images.rgb565(quarter)
    assert strip.pixmap.rows[0][11] == tft_images.rgb565(three)
    assert strip.pixmap.rows[0][0] == 0xFFFF


def test_a_keyed_strip_needs_a_key_it_does_not_draw() -> None:
    spec = tg.GlyphStrip("f", 10, "01", 0xFFFFFF, None)
    with pytest.raises(PatchSetError, match=r'^bg = "key" needs encoding = "keyed-rle"$'):
        tg.glyph_strip(spec, EDGES)
    with pytest.raises(PatchSetError, match=r"^pixel \(0, 0\) is 0xFFFF, the key colour, so it"):
        tg.glyph_strip(spec, EDGES, 0xFFFFFF)
    matte = tg.GlyphStrip("f", 10, "01", 0xFFFFFF, None, 0, 0x000000)
    edge = glyphs.blend(0, 0xFFFFFF, 4)
    with pytest.raises(PatchSetError, match=r"^pixel \(5, 0\) is 0x"):
        tg.glyph_strip(matte, EDGES, edge)
    assert tg.draw(spec, {"f": EDGES}, KEY) == tg.glyph_strip(spec, EDGES, KEY).pixmap


def test_a_keyed_strip_of_all_printable_ascii(saira: dict[str, glyphs.Font]) -> None:
    """WS8's memory and DG-ID tags (scope_layouts.md §7.10): 0x20 to 0x7E at about 16 px."""
    chars = "".join(map(chr, range(0x20, 0x7F)))
    spec = tg.GlyphStrip("saira-medium", 22, chars, 0xFFFFFF, None)
    strip = tg.glyph_strip(spec, saira["saira-medium"], tft_images.DEFAULT_KEY)
    assert strip.pixmap.width == 95 * strip.cell_width
    assert strip.pixmap.width <= 8 * tg.MAX_SIZE
    encoded = tft_images.encode(
        strip.pixmap, tft_images.ImageType.KEYED_RLE, tft_images.DEFAULT_KEY
    )
    assert (strip.cell_width, strip.pixmap.height, strip.baseline) == PRINTABLE_CELLS
    assert encoded.sha256 == PRINTABLE_SHA256


# ------------------------------------------------------------------------------ arc scale


def _arc(saira: dict[str, glyphs.Font], **changes: object) -> tg.Arc:
    spec = tg.parse("arc-scale", arc_params(**changes), "w")
    assert isinstance(spec, tg.ArcScale)
    return tg.arc_scale(spec, saira["saira-medium"])


def test_a_scale_that_keeps_every_rule(saira: dict[str, glyphs.Font]) -> None:
    arc = _arc(saira)
    assert tg.arc_problems(arc, 126, 50) == []
    assert [text for text, _ in arc.labels] == ["1", "9", "+60"]
    assert all(box is not None for _, box in arc.labels + arc.ticks)
    assert arc.needle[0] == pytest.approx((63 - 70 * 0.5, 104 - 70 * math.cos(math.pi / 6)))
    assert arc.needle[3] == pytest.approx((63 + 94 * 0.5, 104 - 94 * math.cos(math.pi / 6)))
    assert (arc.pixmap.width, arc.pixmap.height) == (126, 50)
    top = arc.pixmap.rows[8][63]  # the arc's top, in the arc colour
    assert top == tft_images.rgb565(0xC0C0C0)
    digest = hashlib.sha256(tft_images.encode(arc.pixmap, tft_images.ImageType.RAW).data)
    assert digest.hexdigest() == "773fde024ad14b060d1a826dd69b71480a80a11546aa8a2b8f68b9c8d493e8d6"


def test_every_label_and_tick_must_be_1_px_inside(saira: dict[str, glyphs.Font]) -> None:
    labels = [{"text": "1", "at": 0.0}, {"text": "+60", "at": 1.0}]
    wide = _arc(saira, start=-38.0, end=38.0, labels=labels, ticks=[], label_radius=92)
    problems = tg.arc_problems(wide, 126, 50)
    assert problems
    assert all(
        p.startswith("label ") and "is not 1 px inside the 126 x 50 art" in p for p in problems
    )
    # a tick drawn off the art draws nothing, and is named
    off = _arc(saira, ticks=[{"at": 0.5, "length": 2}], cy=160, labels=[])
    assert "tick at 0.5 draws nothing inside the art" in tg.arc_problems(off, 126, 50)


def test_the_margin_is_exactly_1_px() -> None:
    def problems(box: tuple[int, int, int, int]) -> list[str]:
        arc = tg.Arc(tft_images.Pixmap(0, 0, ()), (("x", box),), (), ())
        return tg.arc_problems(arc, 10, 8)

    assert problems((1, 1, 8, 6)) == []
    for box in [(0, 1, 8, 6), (1, 0, 8, 6), (1, 1, 9, 6), (1, 1, 8, 7)]:
        assert problems(box) == [f"label 'x' at {list(box)} is not 1 px inside the 10 x 8 art"]


def test_the_needle_must_stay_inside(saira: dict[str, glyphs.Font]) -> None:
    long = _arc(saira, needle={"inner": 70, "outer": 125})
    assert tg.arc_problems(long, 126, 50) == [
        "needle end (0.5, -4.3) is outside the art",
        "needle end (125.5, -4.3) is outside the art",
    ]

    def ends(*points: tuple[float, float]) -> list[str]:
        return tg.arc_problems(tg.Arc(tft_images.Pixmap(0, 0, ()), (), (), points), 10, 8)

    assert ends((0, 0), (9, 7)) == []
    assert len(ends((-0.1, 0), (9.1, 0), (0, -0.1), (0, 7.1))) == 4


def test_labels_must_not_overlap(saira: dict[str, glyphs.Font]) -> None:
    crowded = [{"text": t, "at": a} for t, a in [("+20", 0.7), ("+40", 0.85), ("+60", 1.0)]]
    arc = _arc(saira, labels=crowded)
    assert tg.arc_problems(arc, 126, 50) == [
        "labels '+20' and '+40' overlap",
        "labels '+40' and '+60' overlap",
    ]

    def overlap(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
        arc = tg.Arc(tft_images.Pixmap(0, 0, ()), (("a", a), ("b", b), ("c", None)), (), ())
        return any("overlap" in p for p in tg.arc_problems(arc, 100, 100))

    assert overlap((1, 1, 5, 5), (5, 5, 9, 9))  # touching corners overlap (inclusive)
    assert overlap((5, 1, 9, 5), (1, 1, 5, 5))  # a's left edge on b's right edge
    assert overlap((1, 5, 5, 9), (1, 1, 5, 5))  # a's top edge on b's bottom edge
    assert not overlap((1, 1, 5, 5), (6, 1, 9, 5))
    assert not overlap((1, 1, 5, 5), (1, 6, 5, 9))
    assert not overlap((6, 1, 9, 5), (1, 1, 5, 5))
    assert not overlap((1, 6, 5, 9), (1, 1, 5, 5))


def test_a_label_of_spaces_draws_nothing() -> None:
    spec = tg.parse("arc-scale", arc_params(labels=[{"text": " ", "at": 0.5}], ticks=[]), "w")
    assert isinstance(spec, tg.ArcScale)
    arc = tg.arc_scale(spec, SYNTHETIC)
    assert arc.labels == ((" ", None),)
    assert tg.arc_problems(arc, 126, 50) == ["label ' ' draws nothing inside the art"]


# ------------------------------------------------------------------------------ draw


def test_draw_checks_fonts_and_rules(saira: dict[str, glyphs.Font]) -> None:
    strip = tg.GlyphStrip("saira-italic", 20, "01", 0xFFFFFF, 0)
    assert tg.draw(strip, saira).height == 15
    with pytest.raises(PatchSetError, match=r"^font 'saira-italic' is not one of none loaded$"):
        tg.draw(strip, {})
    with pytest.raises(PatchSetError, match=r"^font 'x' is not one of saira-italic, saira-medium$"):
        tg.draw(tg.GlyphStrip("x", 20, "01", 1, 0), saira)
    good = tg.parse("arc-scale", arc_params(), "w")
    assert tg.draw(good, saira).width == 126
    bad = tg.parse("arc-scale", arc_params(needle={"inner": 70, "outer": 125}), "w")
    with pytest.raises(PatchSetError, match=r"^needle end .*; needle end .* is outside the art$"):
        tg.draw(bad, saira)


# ------------------------------------------------------------------------------ fonts


def test_fonts_are_pinned() -> None:
    assert [f.name for f in fonts.FONTS] == [
        "saira-italic",
        "saira-medium",
        "saira-semicondensed-italic",
        "saira-condensed-italic",
    ]
    for pinned in fonts.FONTS:
        raw = (ROOT / pinned.path).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == pinned.sha256
    with pytest.raises(
        FormatError,
        match=r"^font 'x' is not pinned \(known: saira-condensed-italic, saira-italic, "
        r"saira-medium, saira-semicondensed-italic\)$",
    ):
        fonts.parse("x", b"")
    with pytest.raises(
        FormatError,
        match=r"^assets/fonts/saira/Saira-Medium.ttf has SHA-256 [0-9a-f]{64}, not the pinned",
    ):
        fonts.parse("saira-medium", b"not the font")
    assert fonts.load(ROOT, []) == {}
    assert list(fonts.load(ROOT, ["saira-medium", "saira-medium"])) == ["saira-medium"]
    with pytest.raises(FormatError, match="'nope' is not pinned"):
        fonts.load(ROOT, ["nope"])
    with pytest.raises(OSError, match=r"Saira-Italic\.ttf"):
        fonts.load(ROOT / "missing", ["saira-italic"])
