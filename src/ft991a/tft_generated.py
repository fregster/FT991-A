"""Generated TFT images: drawn at build time from committed parameters (ADR 0009).

Two generators, each a pure function of its parameters and the pinned fonts:

- ``glyph-strip``: characters of an OFL font in fixed-width cells, left to right, so code
  finds glyph ``i`` at ``x = i * cell_width``.
- ``arc-scale``: an arc-meter scale (arc, ticks and labels). It also reports what it drew
  (label and tick boxes, needle end points), and :func:`arc_problems` checks WS8's layout
  rules (``analysis/tft/scope_layouts.md`` §7.5) against that geometry.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from ft991a import glyphs, tft_images
from ft991a.errors import PatchSetError

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

#: Generator names, as written in a ``[[generated]]`` record.
GENERATORS: Final = ("glyph-strip", "arc-scale")
MAX_SIZE: Final = 320  # the screen is 320 x 240; nothing generated is larger
ARC_STEPS: Final = 96
Box = tuple[int, int, int, int]  # inclusive x0, y0, x1, y1


@dataclass(frozen=True)
class GlyphStrip:
    """Characters of ``font`` at ``size`` pixels per em, in cells of ``cell_width``.

    ``cell_width`` 0 means the narrowest width that holds every glyph's ink. ``background``
    ``None`` (``bg = "key"``) leaves the background transparent: the record's colour key.
    Edge pixels then blend over ``matte`` if given, or else take the foreground when at least
    half covered and the key otherwise, so the strip draws cleanly over any colour.
    """

    font: str
    size: int
    chars: str
    foreground: int
    background: int | None
    cell_width: int = 0
    matte: int | None = None


@dataclass(frozen=True)
class Tick:
    """A scale tick at ``at`` (0 to 1 along the sweep), ``length`` pixels in from the arc."""

    at: float
    length: int


@dataclass(frozen=True)
class Label:
    """A scale label, centred on its point on ``label_radius`` at ``at``."""

    text: str
    at: float


@dataclass(frozen=True)
class ArcScale:
    """An arc-meter scale. Angles are degrees from vertical, negative to the left.

    A value ``at`` (0 to 1) sits at ``start + at * (end - start)``. A point at radius ``r``
    and angle ``a`` is ``(cx + r sin a, cy - r cos a)``; y grows downwards.
    """

    width: int
    height: int
    cx: float
    cy: float
    radius: float
    start: float
    end: float
    thickness: float
    arc_colour: int
    ticks: tuple[Tick, ...]
    labels: tuple[Label, ...]
    label_font: str
    label_size: int
    label_radius: float
    needle_inner: float
    needle_outer: float
    foreground: int
    background: int

    def point(self, radius: float, at: float) -> tuple[float, float]:
        """The pixel at ``radius`` and sweep position ``at``."""
        sin, cos = sin_cos(self.start + at * (self.end - self.start))
        return self.cx + radius * sin, self.cy - radius * cos


Generator = GlyphStrip | ArcScale


@dataclass(frozen=True)
class Strip:
    """A drawn glyph strip and the constants code needs to draw from it."""

    pixmap: tft_images.Pixmap
    cell_width: int
    baseline: int


@dataclass(frozen=True)
class Arc:
    """A drawn arc scale and the geometry it was drawn with."""

    pixmap: tft_images.Pixmap
    labels: tuple[tuple[str, Box | None], ...]
    ticks: tuple[tuple[float, Box | None], ...]
    needle: tuple[tuple[float, float], ...]


_RADIANS_PER_DEGREE: Final = 0.017453292519943295
#: Taylor terms; at |x| <= pi the 21st power term is below 1e-11 of the result.
_TERMS: Final = 12


def sin_cos(degrees: float) -> tuple[float, float]:
    """Sine and cosine of ``degrees`` (-180 to 180) by a fixed Taylor sum.

    Only IEEE-754 multiply, divide and add are used, which round the same on every
    platform, so generated images (and the SHA-256 a patch set pins) do not depend on the
    C library's ``sin`` and ``cos``.
    """
    x = degrees * _RADIANS_PER_DEGREE
    square = x * x
    sin = cos = 0.0
    for k in range(_TERMS - 1, -1, -1):
        sin = 1.0 - square * sin / ((2 * k + 2) * (2 * k + 3))
        cos = 1.0 - square * cos / ((2 * k + 1) * (2 * k + 2))
    return x * sin, cos


# ------------------------------------------------------------------------------ parsing


def parse(generator: str, params: dict[str, object], where: str) -> Generator:
    """The generator named ``generator`` with ``params`` from a ``[[generated]]`` record.

    Raises:
        PatchSetError: an unknown generator, or a missing, unknown or out-of-range
            parameter.
    """
    if generator == "glyph-strip":
        return _glyph_strip(params, f"{where}: params")
    if generator == "arc-scale":
        return _arc_scale(params, f"{where}: params")
    msg = f"{where}: generator must be one of {', '.join(GENERATORS)}"
    raise PatchSetError(msg)


def _glyph_strip(params: dict[str, object], where: str) -> GlyphStrip:
    _keys(params, {"font", "size", "chars", "fg", "bg"}, {"cell_width", "matte"}, where)
    chars = _text(params, "chars", where)
    if len(set(chars)) != len(chars):
        msg = f"{where}: chars repeats a character"
        raise PatchSetError(msg)
    keyed = params["bg"] == "key"
    if "matte" in params and not keyed:
        msg = f'{where}: matte is only for bg = "key"'
        raise PatchSetError(msg)
    return GlyphStrip(
        _text(params, "font", where),
        _int(params, "size", where, 1, MAX_SIZE),
        chars,
        _int(params, "fg", where, 0, tft_images.MAX_KEY),
        None if keyed else _int(params, "bg", where, 0, tft_images.MAX_KEY),
        _int(params, "cell_width", where, 1, MAX_SIZE) if "cell_width" in params else 0,
        _int(params, "matte", where, 0, tft_images.MAX_KEY) if "matte" in params else None,
    )


_ARC_KEYS: Final = {
    "width",
    "height",
    "cx",
    "cy",
    "radius",
    "start",
    "end",
    "arc",
    "ticks",
    "labels",
    "label_font",
    "label_size",
    "label_radius",
    "needle",
    "fg",
    "bg",
}


def _arc_scale(params: dict[str, object], where: str) -> ArcScale:
    _keys(params, _ARC_KEYS, set(), where)
    arc = _table(params, "arc", where)
    _keys(arc, {"thickness", "colour"}, set(), f"{where}: arc")
    needle = _table(params, "needle", where)
    _keys(needle, {"inner", "outer"}, set(), f"{where}: needle")
    start = _float(params, "start", where, -180, 180)
    end = _float(params, "end", where, -180, 180)
    if start >= end:
        msg = f"{where}: start must be less than end"
        raise PatchSetError(msg)
    inner = _float(needle, "inner", f"{where}: needle", 0, 2 * MAX_SIZE)
    outer = _float(needle, "outer", f"{where}: needle", 0, 2 * MAX_SIZE)
    if inner >= outer:
        msg = f"{where}: needle: inner must be less than outer"
        raise PatchSetError(msg)
    return ArcScale(
        _int(params, "width", where, 1, MAX_SIZE),
        _int(params, "height", where, 1, MAX_SIZE),
        _float(params, "cx", where, -MAX_SIZE, 2 * MAX_SIZE),
        _float(params, "cy", where, -MAX_SIZE, 2 * MAX_SIZE),
        _float(params, "radius", where, 1, 2 * MAX_SIZE),
        start,
        end,
        _float(arc, "thickness", f"{where}: arc", 0.5, MAX_SIZE),
        _int(arc, "colour", f"{where}: arc", 0, tft_images.MAX_KEY),
        tuple(
            _tick(t, f"{where}: ticks[{k}]") for k, t in enumerate(_tables(params, "ticks", where))
        ),
        tuple(
            _label(t, f"{where}: labels[{k}]")
            for k, t in enumerate(_tables(params, "labels", where))
        ),
        _text(params, "label_font", where),
        _int(params, "label_size", where, 1, MAX_SIZE),
        _float(params, "label_radius", where, 0, 2 * MAX_SIZE),
        inner,
        outer,
        _int(params, "fg", where, 0, tft_images.MAX_KEY),
        _int(params, "bg", where, 0, tft_images.MAX_KEY),
    )


def _tick(table: dict[str, object], where: str) -> Tick:
    _keys(table, {"at", "length"}, set(), where)
    return Tick(_float(table, "at", where, 0, 1), _int(table, "length", where, 1, MAX_SIZE))


def _label(table: dict[str, object], where: str) -> Label:
    _keys(table, {"text", "at"}, set(), where)
    return Label(_text(table, "text", where), _float(table, "at", where, 0, 1))


def _keys(table: dict[str, object], required: set[str], optional: set[str], where: str) -> None:
    unknown = sorted(set(table) - required - optional)
    missing = sorted(required - set(table))
    if unknown or missing:
        msg = f"{where}: unknown key(s) {unknown}, missing key(s) {missing}"
        raise PatchSetError(msg)


def _table(table: dict[str, object], name: str, where: str) -> dict[str, object]:
    value = table[name]
    if not isinstance(value, dict):
        msg = f"{where}: {name} must be a table"
        raise PatchSetError(msg)
    return value


def _tables(table: dict[str, object], name: str, where: str) -> list[dict[str, object]]:
    value = table[name]
    if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
        msg = f"{where}: {name} must be an array of tables"
        raise PatchSetError(msg)
    return value


def _text(table: dict[str, object], name: str, where: str) -> str:
    value = table[name]
    if not isinstance(value, str) or not value:
        msg = f"{where}: {name} must be a non-empty string"
        raise PatchSetError(msg)
    return value


def _int(table: dict[str, object], name: str, where: str, low: int, high: int) -> int:
    value = table[name]
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        msg = f"{where}: {name} must be an integer from {low} to {high}"
        raise PatchSetError(msg)
    return value


def _float(table: dict[str, object], name: str, where: str, low: float, high: float) -> float:
    value = table[name]
    if isinstance(value, bool) or not isinstance(value, int | float) or not low <= value <= high:
        msg = f"{where}: {name} must be a number from {low:g} to {high:g}"
        raise PatchSetError(msg)
    return float(value)


# ------------------------------------------------------------------------------ drawing


def fonts_used(generator: Generator) -> tuple[str, ...]:
    """The font names ``generator`` draws with."""
    if isinstance(generator, GlyphStrip):
        return (generator.font,)
    return (generator.label_font,)


def glyph_strip(spec: GlyphStrip, font: glyphs.Font, key: int | None = None) -> Strip:
    """Draw ``spec``; a keyed strip (``bg = "key"``) needs the record's colour ``key``.

    Raises:
        FormatError: the font has no glyph for a character.
        PatchSetError: the strip is empty or too large, a glyph does not fit the requested
            cell width, or a keyed strip has no key or draws a pixel in the key colour.
    """
    if spec.background is None and key is None:
        msg = 'bg = "key" needs encoding = "keyed-rle"'
        raise PatchSetError(msg)
    shapes = [glyphs.outline(font, char, spec.size, 0, 0) for char in spec.chars]
    points = [p for shape in shapes for polygon in shape for p in polygon]
    if not points:
        msg = f"the characters {spec.chars!r} draw no ink"
        raise PatchSetError(msg)
    left = math.floor(min(x for x, _ in points))
    top = math.floor(min(y for _, y in points))
    bottom = math.ceil(max(y for _, y in points))
    rights = [
        math.ceil(max((x for polygon in shape for x, _ in polygon), default=left)) - left
        for shape in shapes
    ]
    cell = spec.cell_width or max(rights)
    for char, right in zip(spec.chars, rights, strict=True):
        if right > cell:
            msg = f"glyph {char!r} needs {right} px, more than the cell width {cell}"
            raise PatchSetError(msg)
    width, height = cell * len(spec.chars), bottom - top
    if width > MAX_SIZE * 8 or height > MAX_SIZE:
        msg = f"a {width} x {height} strip is too large"
        raise PatchSetError(msg)
    polygons = [
        polygon
        for k, char in enumerate(spec.chars)
        for polygon in glyphs.outline(font, char, spec.size, k * cell - left, -top)
    ]
    grid = glyphs.coverage(polygons, width, height)
    if spec.background is None:
        assert key is not None  # noqa: S101 - checked above
        return Strip(_keyed(spec, grid, key, width, height), cell, -top)
    return Strip(_paint(spec.background, [(grid, spec.foreground)], width, height), cell, -top)


def _keyed(
    spec: GlyphStrip, grid: list[list[int]], key: int, width: int, height: int
) -> tft_images.Pixmap:
    """Paint ``grid`` over a transparent background (the colour ``key``)."""
    transparent = tft_images.rgb565(key)
    rows = []
    for y in range(height):
        row = []
        for x in range(width):
            amount = grid[y][x]
            if spec.matte is not None and amount:
                pixel = tft_images.rgb565(glyphs.blend(spec.matte, spec.foreground, amount))
            elif 2 * amount >= glyphs.FULL:
                pixel = tft_images.rgb565(spec.foreground)
            else:
                row.append(transparent)
                continue
            if pixel == transparent:
                msg = f"pixel ({x}, {y}) is 0x{pixel:04X}, the key colour, so it would not draw"
                raise PatchSetError(msg)
            row.append(pixel)
        rows.append(tuple(row))
    return tft_images.Pixmap(width, height, tuple(rows))


def arc_scale(spec: ArcScale, font: glyphs.Font) -> Arc:
    """Draw ``spec``: the arc and ticks in the arc colour, then the labels on top.

    Raises:
        FormatError: the font has no glyph for a label character.
    """
    width, height = spec.width, spec.height
    ring = [spec.point(spec.radius, k / ARC_STEPS) for k in range(ARC_STEPS + 1)]
    inner = spec.radius - spec.thickness
    ring += [spec.point(inner, k / ARC_STEPS) for k in range(ARC_STEPS, -1, -1)]
    ticks = [_tick_polygon(spec, tick) for tick in spec.ticks]
    labels = [_label_polygons(spec, label, font) for label in spec.labels]
    lines = glyphs.coverage([ring, *ticks], width, height)
    text = glyphs.coverage([p for shape in labels for p in shape], width, height)
    pixmap = _paint(
        spec.background, [(lines, spec.arc_colour), (text, spec.foreground)], width, height
    )
    return Arc(
        pixmap,
        tuple(
            (label.text, glyphs.ink(glyphs.coverage(shape, width, height)))
            for label, shape in zip(spec.labels, labels, strict=True)
        ),
        tuple(
            (tick.at, glyphs.ink(glyphs.coverage([polygon], width, height)))
            for tick, polygon in zip(spec.ticks, ticks, strict=True)
        ),
        tuple(
            spec.point(r, at) for at in (0.0, 1.0) for r in (spec.needle_inner, spec.needle_outer)
        ),
    )


def _tick_polygon(spec: ArcScale, tick: Tick) -> glyphs.Polygon:
    sin, cos = sin_cos(spec.start + tick.at * (spec.end - spec.start))
    across = (0.5 * cos, 0.5 * sin)  # half a pixel, perpendicular
    (x0, y0), (x1, y1) = (
        spec.point(spec.radius, tick.at),
        spec.point(spec.radius - tick.length, tick.at),
    )
    return [
        (x0 - across[0], y0 - across[1]),
        (x0 + across[0], y0 + across[1]),
        (x1 + across[0], y1 + across[1]),
        (x1 - across[0], y1 - across[1]),
    ]


def _label_polygons(spec: ArcScale, label: Label, font: glyphs.Font) -> list[glyphs.Polygon]:
    """The label's outlines, its ink box centred on its point on ``label_radius``."""
    shape = glyphs.outline(font, label.text, spec.label_size, 0, 0)
    points = [p for polygon in shape for p in polygon]
    if not points:
        return []
    middle_x = (min(x for x, _ in points) + max(x for x, _ in points)) / 2
    middle_y = (min(y for _, y in points) + max(y for _, y in points)) / 2
    x, y = spec.point(spec.label_radius, label.at)
    return [[(px + x - middle_x, py + y - middle_y) for px, py in polygon] for polygon in shape]


def _paint(
    background: int, layers: Sequence[tuple[list[list[int]], int]], width: int, height: int
) -> tft_images.Pixmap:
    rows = []
    for y in range(height):
        row = []
        for x in range(width):
            colour = background
            for grid, foreground in layers:
                colour = glyphs.blend(colour, foreground, grid[y][x])
            row.append(tft_images.rgb565(colour))
        rows.append(tuple(row))
    return tft_images.Pixmap(width, height, tuple(rows))


# ------------------------------------------------------------------------------ rules


def arc_problems(arc: Arc, width: int, height: int) -> list[str]:
    """WS8's layout rules (``scope_layouts.md`` §7.5) checked against what was drawn.

    Every label and tick lies inside the art with at least 1 px margin; the needle's end
    points lie inside the art at both ends of the sweep; no two label boxes overlap.
    """
    problems = []
    named = [(f"label {text!r}", box) for text, box in arc.labels]
    named += [(f"tick at {at:g}", box) for at, box in arc.ticks]
    for name, box in named:
        if box is None:
            problems.append(f"{name} draws nothing inside the art")
        elif not (box[0] >= 1 and box[1] >= 1 and box[2] <= width - 2 and box[3] <= height - 2):
            problems.append(f"{name} at {list(box)} is not 1 px inside the {width} x {height} art")
    for x, y in arc.needle:
        if not (0 <= x <= width - 1 and 0 <= y <= height - 1):
            problems.append(f"needle end ({x:.1f}, {y:.1f}) is outside the art")
    boxes = [(text, box) for text, box in arc.labels if box is not None]
    for k, (first, a) in enumerate(boxes):
        for second, b in boxes[k + 1 :]:
            if a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]:
                problems.append(f"labels {first!r} and {second!r} overlap")
    return problems


def draw(
    generator: Generator, fonts: Mapping[str, glyphs.Font], key: int | None = None
) -> tft_images.Pixmap:
    """Draw ``generator`` with ``fonts`` (by name) and enforce its rules.

    ``key`` is the record's colour key (keyed-rle only), which a ``bg = "key"`` strip needs.

    Raises:
        PatchSetError: a font is not available, a keyed strip has no key or hits it, or an
            arc scale breaks a layout rule.
        FormatError: a font has no glyph for a character.
    """
    for name in fonts_used(generator):
        if name not in fonts:
            msg = f"font {name!r} is not one of {', '.join(sorted(fonts)) or 'none loaded'}"
            raise PatchSetError(msg)
    if isinstance(generator, GlyphStrip):
        return glyph_strip(generator, fonts[generator.font], key).pixmap
    arc = arc_scale(generator, fonts[generator.label_font])
    problems = arc_problems(arc, generator.width, generator.height)
    if problems:
        raise PatchSetError("; ".join(problems))
    return arc.pixmap
