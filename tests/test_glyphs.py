"""The TrueType reader and rasteriser, on synthetic fonts and the vendored Saira files."""

from __future__ import annotations

import hashlib
import struct
from pathlib import Path

import pytest

from builders import make_font
from ft991a import glyphs as g
from ft991a.errors import FormatError

SQUARE = [[(0, 0, True), (0, 700, True), (500, 700, True), (500, 0, True)]]
ROUND = [[(0, 0, False), (600, 0, False), (600, 600, False), (0, 600, False)]]
FONTS = Path(__file__).resolve().parents[1] / "assets" / "fonts" / "saira"


def font(**knobs: object) -> g.Font:
    return g.Font.from_bytes(make_font([SQUARE, ROUND], {65: 1, 66: 2}, **knobs))  # type: ignore[arg-type]


def test_reads_metrics_and_cmap() -> None:
    parsed = font(advances=[0, 400])
    assert (parsed.units_per_em, parsed.ascent, parsed.descent) == (1000, 800, -200)
    assert parsed.advances == (0, 400, 400)  # the last metric repeats
    assert parsed.cmap == {65: 1, 66: 2}
    assert parsed.glyph("A") == 1
    assert parsed.contours(0) == []
    assert parsed.contours(1) == SQUARE
    assert parsed.contours(2) == ROUND


def test_long_loca_and_ranged_cmap() -> None:
    parsed = g.Font.from_bytes(
        make_font([SQUARE, ROUND], {65: 1}, long_loca=True, ranged={66: 2, 67: 0, 68: 1})
    )
    assert parsed.cmap == {65: 1, 66: 2, 68: 1}
    assert parsed.contours(2) == ROUND


def test_ranged_delta_second_cmap_record_and_wide_advances() -> None:
    parsed = g.Font.from_bytes(
        make_font(
            [SQUARE, ROUND, SQUARE],
            {65: 1},
            ranged={66: 1, 67: 0, 68: 2},
            ranged_delta=1,
            mac_first=True,
            advances=[0, 40000, 300],
        )
    )
    assert parsed.cmap == {65: 1, 66: 2, 68: 3}  # glyphIdArray entries + 1; 0 stays unmapped
    assert parsed.advances == (0, 40000, 300, 300)


def test_unicode_platform_and_true_tag() -> None:
    parsed = g.Font.from_bytes(make_font([SQUARE], {65: 1}, platform=(0, 3), version=0x74727565))
    assert parsed.glyph("A") == 1


def test_coordinates_long_short_same_and_repeated_flags() -> None:
    contour = [(0, 0, True), (1000, 0, True), (1000, -300, True), (-400, -300, False)]
    contour += [(-400, -300, True), (-400, -300, True)] * 3
    parsed = g.Font.from_bytes(make_font([[contour]], {65: 1}))
    assert parsed.contours(1) == [contour]


def test_a_glyph_with_no_contours() -> None:
    empty = struct.pack(">h4h", 0, 0, 0, 0, 0) + b"\x00\x00"
    assert g.Font.from_bytes(make_font([empty], {65: 1})).contours(1) == []


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        (make_font([SQUARE], {65: 1}, version=0x4F54544F), "^not a TrueType font with glyf"),
        (make_font([SQUARE], {65: 1}, skip=["glyf", "loca"]), "^the font has no loca, glyf table$"),
        (make_font([SQUARE], {65: 1}, platform=(1, 0)), "^the font has no format-4 Unicode cmap$"),
        (make_font([SQUARE], {65: 1})[:40], "^truncated TrueType font: "),
    ],
)
def test_refusals(raw: bytes, message: str) -> None:
    with pytest.raises(FormatError, match=message):
        g.Font.from_bytes(raw)


def test_cmap_of_another_format_is_skipped() -> None:
    raw = bytearray(make_font([SQUARE], {65: 1}))
    cmap = raw.index(b"cmap")
    offset = struct.unpack_from(">I", raw, cmap + 8)[0]
    struct.pack_into(">H", raw, offset + 12, 6)  # the subtable claims format 6
    with pytest.raises(FormatError, match="no format-4 Unicode cmap"):
        g.Font.from_bytes(bytes(raw))


def test_missing_glyph_and_composite_glyph() -> None:
    composite = struct.pack(">h4h", -1, 0, 0, 0, 0) + struct.pack(">HHbb", 0, 1, 0, 0)
    parsed = g.Font.from_bytes(make_font([SQUARE, composite], {65: 1, 66: 2}))
    with pytest.raises(FormatError, match=r"^the font has no glyph for 'Z'$"):
        parsed.glyph("Z")
    with pytest.raises(
        FormatError, match=r"^glyph 2 is a composite glyph, which is not supported$"
    ):
        parsed.contours(2)


def test_flatten() -> None:
    assert g.flatten([]) == []
    assert g.flatten([(0, 0, True), (10, 0, True)]) == [(0.0, 0.0), (10.0, 0.0), (0.0, 0.0)]
    # one curve through an off-curve control point
    curve = g.flatten([(0, 0, True), (8, 8, False), (16, 0, True)])
    assert curve[0] == (0.0, 0.0)
    assert curve[g.CURVE_STEPS // 2] == (8.0, 4.0)
    assert curve[g.CURVE_STEPS] == (16.0, 0.0)
    assert len(curve) == g.CURVE_STEPS + 2
    # two off-curve points imply an on-curve point between them
    two = g.flatten([(0, 0, True), (0, 8, False), (8, 8, False)])
    assert two[g.CURVE_STEPS] == (4.0, 8.0)
    # a contour of only off-curve points starts between its first two
    circle = g.flatten([(0, 2, False), (8, 4, False), (8, 8, False), (0, 8, False)])
    assert circle[0] == (4.0, 3.0)
    assert circle[-1] == (4.0, 3.0)
    assert circle[g.CURVE_STEPS] == (8.0, 6.0)
    assert len(circle) == 4 * g.CURVE_STEPS + 1
    # an off-curve last point closes with a curve back to the start
    closing = g.flatten([(0, 0, True), (8, 0, True), (8, 8, False)])
    assert closing[-1] == (0.0, 0.0)
    assert len(closing) == 2 + g.CURVE_STEPS


def test_outline_and_advance() -> None:
    parsed = font(advances=[0, 500, 600])
    polygons = g.outline(parsed, "AB", 10, 1, 9)
    assert polygons[0][:4] == [(1, 9), (1, 2), (6, 2), (6, 9)]
    assert min(x for x, _ in polygons[1]) == pytest.approx(6)  # after A's 5 px advance
    assert g.advance(parsed, "AB", 10) == pytest.approx(11)
    assert g.advance(parsed, "", 10) == 0


def test_coverage_of_a_square() -> None:
    grid = g.coverage([[(1, 1), (3, 1), (3, 3), (1, 3)]], 4, 4)
    assert grid == [[0, 0, 0, 0], [0, 16, 16, 0], [0, 16, 16, 0], [0, 0, 0, 0]]
    half = g.coverage([[(0.5, 0), (1, 0), (1, 1), (0.5, 1)]], 1, 1)
    assert half == [[8]]
    quarter = g.coverage([[(0, 0), (0.5, 0), (0.5, 0.5), (0, 0.5)]], 1, 1)
    assert quarter == [[4]]
    # exactly on a sample position: a sample at x = 0.125 lies inside [0.125, ...)
    assert g.coverage([[(0.125, 0), (1, 0), (1, 1), (0.125, 1)]], 1, 1) == [[16]]
    assert g.coverage([[(0.126, 0), (1, 0), (1, 1), (0.126, 1)]], 1, 1) == [[12]]


def test_non_zero_winding_and_clipping() -> None:
    a = [(0, 0), (2, 0), (2, 2), (0, 2)]
    same = [(1, 0), (3, 0), (3, 2), (1, 2)]
    assert g.coverage([a, same], 3, 2) == [[16, 16, 16], [16, 16, 16]]
    hole = [(0.5, 0.5), (0.5, 1.5), (1.5, 1.5), (1.5, 0.5)]  # reversed: a hole
    assert g.coverage([a, hole], 2, 2) == [[12, 12], [12, 12]]
    outside = [(-5, -5), (10, -5), (10, 10), (-5, 10)]
    assert g.coverage([outside], 2, 1) == [[16, 16]]
    assert g.coverage([[(5, 0), (6, 0), (6, 1), (5, 1)]], 2, 1) == [[0, 0]]
    assert g.coverage([[(0, 0), (1, 0)]], 1, 1) == [[0]]  # horizontal edges add nothing


def test_ink_and_blend() -> None:
    assert g.ink([[0, 0], [0, 0]]) is None
    assert g.ink([[0, 0, 0], [0, 3, 0], [1, 0, 0]]) == (0, 1, 1, 2)
    assert g.blend(0x000000, 0xFFFFFF, 0) == 0x000000
    assert g.blend(0x000000, 0xFFFFFF, g.FULL) == 0xFFFFFF
    assert g.blend(0x102030, 0x30A0F0, 8) == 0x206090
    assert g.blend(0x000000, 0x0000FF, 1) == 0x000010  # 255 / 16 rounds to 16


def test_the_vendored_saira_fonts() -> None:
    italic = g.Font.from_bytes((FONTS / "Saira-Italic.ttf").read_bytes())
    assert italic.units_per_em == 1000
    assert all(italic.glyph(c) for c in "0123456789.-+SdB")
    grid = g.coverage(g.outline(italic, "7", 34, 2, 26), 24, 32)
    assert g.ink(grid) == (5, 2, 22, 25)
    digest = hashlib.sha256(bytes(v for row in grid for v in row)).hexdigest()
    assert digest == "41874f03cbbed5aea76b87414d307f922eb24746573b08859c7c6e808d8d8bd8"


@pytest.mark.parametrize(
    ("name", "size", "width", "rows"),
    [
        # issue #156: eight digits and two points must fit the 147 px VFO-A box at 22-24 rows
        ("SairaSemiCondensed-Italic", 30, 140.8, 22),
        ("SairaCondensed-Italic", 34, 121.1, 25),
    ],
)
def test_the_condensed_saira_digits_fit_the_vfo_box(
    name: str, size: int, width: float, rows: int
) -> None:
    font = g.Font.from_bytes((FONTS / f"{name}.ttf").read_bytes())
    assert font.units_per_em == 1000
    assert all(font.glyph(c) for c in "0123456789.-+")
    assert g.advance(font, "00000000..", size) == pytest.approx(width, abs=0.05)
    grid = g.coverage(g.outline(font, "0123456789", size, 4, size), 200, size + 10)
    ink = g.ink(grid)
    assert ink is not None
    assert ink[3] - ink[1] + 1 == rows
