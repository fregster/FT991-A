"""A TrueType outline reader and an anti-aliased scan-line rasteriser (ADR 0009).

Only what the generated TFT images need: ``head``, ``hhea``, ``maxp``, ``hmtx``, ``loca``,
``glyf`` (simple glyphs; composite glyphs are refused) and a format-4 ``cmap``. Outlines
are quadratic B-splines; each curve is flattened into a fixed number of segments, and
polygons are filled with the non-zero winding rule at 4 x 4 samples per pixel. The
arithmetic is IEEE-754 doubles in a fixed order, so output is the same on every platform.

There is no hinting: glyphs are slightly softer than a hinted renderer draws them.
"""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from ft991a.errors import FormatError

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

#: Samples per pixel along each axis; coverage runs from 0 to SAMPLES ** 2.
SAMPLES: Final = 4
FULL: Final = SAMPLES * SAMPLES
#: Straight segments per quadratic curve.
CURVE_STEPS: Final = 8
_TRUETYPE: Final = (0x00010000, 0x74727565)  # 1.0 and 'true'
_NEEDED: Final = ("head", "hhea", "maxp", "hmtx", "loca", "glyf", "cmap")
_ON_CURVE: Final = 0x01
_X_SHORT: Final = 0x02
_Y_SHORT: Final = 0x04
_REPEAT: Final = 0x08
_X_SAME: Final = 0x10
_Y_SAME: Final = 0x20

Point = tuple[float, float]
Polygon = list[Point]


def _u16(raw: bytes, offset: int) -> int:
    value: int = struct.unpack_from(">H", raw, offset)[0]
    return value


def _i16(raw: bytes, offset: int) -> int:
    value: int = struct.unpack_from(">h", raw, offset)[0]
    return value


def _u32(raw: bytes, offset: int) -> int:
    value: int = struct.unpack_from(">I", raw, offset)[0]
    return value


@dataclass(frozen=True)
class Font:
    """The parts of a TrueType font the rasteriser reads. Units are font units (y up)."""

    raw: bytes
    units_per_em: int
    ascent: int
    descent: int
    advances: tuple[int, ...]
    offsets: tuple[int, ...]
    glyf: int
    cmap: dict[int, int]

    @classmethod
    def from_bytes(cls, raw: bytes) -> Font:
        """Parse a TrueType (``glyf``-outline) font.

        Raises:
            FormatError: not a TrueType font, a needed table is missing or truncated, or the
                font has no format-4 Unicode ``cmap``.
        """
        try:
            return cls._parse(raw)
        except struct.error as exc:
            msg = f"truncated TrueType font: {exc}"
            raise FormatError(msg) from exc

    @classmethod
    def _parse(cls, raw: bytes) -> Font:
        if _u32(raw, 0) not in _TRUETYPE:
            msg = "not a TrueType font with glyf outlines"
            raise FormatError(msg)
        tables = {}
        for k in range(_u16(raw, 4)):
            record = 12 + 16 * k
            tables[raw[record : record + 4].decode("latin-1")] = _u32(raw, record + 8)
        missing = [tag for tag in _NEEDED if tag not in tables]
        if missing:
            msg = f"the font has no {', '.join(missing)} table"
            raise FormatError(msg)
        head, hhea = tables["head"], tables["hhea"]
        count = _u16(raw, tables["maxp"] + 4)
        metrics = _u16(raw, hhea + 34)
        advances = [_u16(raw, tables["hmtx"] + 4 * k) for k in range(min(metrics, count))]
        advances += [advances[-1]] * (count - len(advances))
        loca = tables["loca"]
        if _i16(raw, head + 50):
            offsets = [_u32(raw, loca + 4 * k) for k in range(count + 1)]
        else:
            offsets = [2 * _u16(raw, loca + 2 * k) for k in range(count + 1)]
        return cls(
            raw,
            _u16(raw, head + 18),
            _i16(raw, hhea + 4),
            _i16(raw, hhea + 6),
            tuple(advances),
            tuple(offsets),
            tables["glyf"],
            _cmap(raw, tables["cmap"]),
        )

    def glyph(self, char: str) -> int:
        """The glyph index of ``char``.

        Raises:
            FormatError: the font has no glyph for it.
        """
        index = self.cmap.get(ord(char), 0)
        if not index:
            msg = f"the font has no glyph for {char!r}"
            raise FormatError(msg)
        return index

    def contours(self, index: int) -> list[list[tuple[int, int, bool]]]:
        """The outline of glyph ``index``: contours of ``(x, y, on_curve)`` points.

        Raises:
            FormatError: a composite glyph (not supported).
        """
        start, end = self.offsets[index], self.offsets[index + 1]
        if start == end:
            return []
        offset = self.glyf + start
        count = _i16(self.raw, offset)
        if count < 0:
            msg = f"glyph {index} is a composite glyph, which is not supported"
            raise FormatError(msg)
        if not count:
            return []
        ends = [_u16(self.raw, offset + 10 + 2 * k) for k in range(count)]
        total = ends[-1] + 1
        cursor = offset + 10 + 2 * count
        cursor += 2 + _u16(self.raw, cursor)  # skip the instructions
        flags: list[int] = []
        while len(flags) < total:
            flag = self.raw[cursor]
            cursor += 1
            repeat = 1
            if flag & _REPEAT:
                repeat += self.raw[cursor]
                cursor += 1
            flags += [flag] * repeat
        xs, cursor = _coordinates(self.raw, cursor, flags, _X_SHORT, _X_SAME)
        ys, _ = _coordinates(self.raw, cursor, flags, _Y_SHORT, _Y_SAME)
        points = [(x, y, bool(f & _ON_CURVE)) for x, y, f in zip(xs, ys, flags, strict=True)]
        contours, first = [], 0
        for last in ends:
            contours.append(points[first : last + 1])
            first = last + 1
        return contours


def _cmap(raw: bytes, cmap: int) -> dict[int, int]:
    for k in range(_u16(raw, cmap + 2)):
        record = cmap + 4 + 8 * k
        subtable = cmap + _u32(raw, record + 4)
        if (_u16(raw, record), _u16(raw, record + 2)) in {(3, 1), (0, 3)} and (
            _u16(raw, subtable) == 4  # noqa: PLR2004 (cmap format 4)
        ):
            return _format4(raw, subtable)
    msg = "the font has no format-4 Unicode cmap"
    raise FormatError(msg)


def _format4(raw: bytes, table: int) -> dict[int, int]:
    segments = _u16(raw, table + 6) // 2
    ends = table + 14
    starts = ends + 2 * segments + 2
    deltas = starts + 2 * segments
    ranges = deltas + 2 * segments
    mapping = {}
    for k in range(segments):
        first, last = _u16(raw, starts + 2 * k), _u16(raw, ends + 2 * k)
        delta, at = _i16(raw, deltas + 2 * k), ranges + 2 * k
        offset = _u16(raw, at)
        for code in range(first, last + 1):  # the final 0xFFFF segment maps to glyph 0
            if offset:
                index = _u16(raw, at + offset + 2 * (code - first))
                index = (index + delta) & 0xFFFF if index else 0
            else:
                index = (code + delta) & 0xFFFF
            if index:
                mapping[code] = index
    return mapping


def _coordinates(
    raw: bytes, cursor: int, flags: Sequence[int], short: int, same: int
) -> tuple[list[int], int]:
    values, value = [], 0
    for flag in flags:
        if flag & short:
            step = raw[cursor]
            cursor += 1
            value += step if flag & same else -step
        elif not flag & same:
            value += _i16(raw, cursor)
            cursor += 2
        values.append(value)
    return values, cursor


def flatten(contour: Sequence[tuple[float, float, bool]]) -> Polygon:
    """A closed TrueType contour as a polygon (curves become CURVE_STEPS segments each)."""
    if not contour:
        return []
    points = list(contour)
    # Start on an on-curve point; two off-curve points in a row imply one between them.
    start = next((k for k, p in enumerate(points) if p[2]), None)
    if start is None:
        # The implied point between the first two becomes the start; the first point, an
        # off-curve control, moves to the end, just before the contour closes.
        a, b = points[0], points[1 % len(points)]
        points = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, True), *points[1:], a]
    else:
        points = points[start:] + points[:start]
    polygon: Polygon = [(points[0][0], points[0][1])]
    current = polygon[0]
    control: Point | None = None
    for x, y, on in [*points[1:], points[0]]:
        if on:
            if control is None:
                polygon.append((x, y))
            else:
                polygon += _curve(current, control, (x, y))
            current, control = (x, y), None
        elif control is None:
            control = (x, y)
        else:
            middle = ((control[0] + x) / 2, (control[1] + y) / 2)
            polygon += _curve(current, control, middle)
            current, control = middle, (x, y)
    return polygon


def _curve(p0: Point, p1: Point, p2: Point) -> list[Point]:
    out = []
    for k in range(1, CURVE_STEPS + 1):
        t = k / CURVE_STEPS
        u = 1 - t
        out.append(
            (
                u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0],
                u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1],
            )
        )
    return out


@dataclass(frozen=True)
class Placement:
    """Font units to pixels: ``x = left + scale * fx``, ``y = baseline - scale * fy``."""

    scale: float
    left: float
    baseline: float


def outline(font: Font, text: str, size: float, left: float, baseline: float) -> list[Polygon]:
    """Polygons, in pixels (y down), for ``text`` at ``size`` pixels per em.

    The pen starts at ``left`` on ``baseline`` and advances by each glyph's advance width.
    """
    scale = size / font.units_per_em
    polygons = []
    pen = left
    for char in text:
        index = font.glyph(char)
        place = Placement(scale, pen, baseline)
        polygons += [_placed(contour, place) for contour in font.contours(index)]
        pen += scale * font.advances[index]
    return polygons


def advance(font: Font, text: str, size: float) -> float:
    """The width, in pixels, that ``text`` advances the pen at ``size`` pixels per em."""
    return sum(font.advances[font.glyph(char)] for char in text) * size / font.units_per_em


def _placed(contour: Sequence[tuple[int, int, bool]], place: Placement) -> Polygon:
    return flatten(
        [
            (place.left + place.scale * x, place.baseline - place.scale * y, on)
            for x, y, on in contour
        ]
    )


def coverage(polygons: Iterable[Sequence[Point]], width: int, height: int) -> list[list[int]]:
    """Per-pixel coverage, 0 to FULL, of ``polygons`` filled with the non-zero winding rule.

    Sample (i, j) of pixel (x, y) is at ``(x + (i + 0.5) / SAMPLES, y + (j + 0.5) / SAMPLES)``.
    """
    edges = []
    for polygon in polygons:
        for k, (x0, y0) in enumerate(polygon):
            x1, y1 = polygon[(k + 1) % len(polygon)]
            if y0 != y1:
                edges.append((x0, y0, x1, y1))
    grid = [[0] * width for _ in range(height)]
    for sub in range(height * SAMPLES):
        y = (sub + 0.5) / SAMPLES
        crossings = []
        for x0, y0, x1, y1 in edges:
            if min(y0, y1) <= y < max(y0, y1):
                crossings.append((x0 + (y - y0) * (x1 - x0) / (y1 - y0), 1 if y1 > y0 else -1))
        crossings.sort()
        row = grid[sub // SAMPLES]
        winding = 0
        for k, (x, direction) in enumerate(crossings[:-1]):
            winding += direction
            if winding:
                _fill(row, x, crossings[k + 1][0], width)
    return grid


def _fill(row: list[int], start: float, end: float, width: int) -> None:
    first = max(0, math.ceil(start * SAMPLES - 0.5))
    last = min(width * SAMPLES, math.ceil(end * SAMPLES - 0.5))
    for sample in range(first, last):
        row[sample // SAMPLES] += 1


def ink(grid: Sequence[Sequence[int]]) -> tuple[int, int, int, int] | None:
    """The inclusive pixel box ``(x0, y0, x1, y1)`` of every covered pixel, or None if blank."""
    rows = [y for y, row in enumerate(grid) if any(row)]
    if not rows:
        return None
    columns = [x for row in grid for x, value in enumerate(row) if value]
    return min(columns), rows[0], max(columns), rows[-1]


def blend(background: int, foreground: int, amount: int) -> int:
    """``amount`` / FULL of the way from one 0x00RRGGBB colour to another, per channel."""
    out = 0
    for shift in (16, 8, 0):
        low, high = (background >> shift) & 0xFF, (foreground >> shift) & 0xFF
        out |= ((low * (FULL - amount) + high * amount + FULL // 2) // FULL) << shift
    return out
