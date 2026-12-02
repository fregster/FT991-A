r"""Host model of WS8's scope layout records (``analysis/tft/scope_layouts.md`` §6, §7.1).

The SH-2A layout engine (stage S2b) draws the main screen from a 20-byte **layout record**,
never from per-state code. This module holds the four tap states as Python data, encodes
them to the exact bytes the engine reads, and checks the geometric rules every record must
keep:

* :data:`STATES` are the four records of §6, in state-byte order (state byte 0 = state 1);
* :func:`encode` / :func:`decode` convert one record to and from its 20 bytes (§7.1 table);
* :func:`violations` lists every rule a record breaks (an empty list means it is valid);
* :func:`site_values` gives, for a record, the value of every stock geometry immediate that
  M0OAI's Waterfall-Envy "Patch C" (their "Lite") edits. For state 1 these are the stock
  values, for state 2 Patch C's; ``analysis/tft/layout_state2.md`` has the evidence.

Usage::

    # print the four records as hex, one per line, with their field values
    uv run python tools/display/layouts.py
"""

from __future__ import annotations

import sys
from dataclasses import astuple, dataclass, fields
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Sequence

#: Record size in bytes: 19 one-byte fields and one pad byte, a multiple of 4.
RECORD_SIZE: Final = 20
#: Meter styles (§7.1). 3 (arc) is reserved for the New layout.
STOCK_BAR, COMPACT_BAR, HIDDEN = 0, 1, 2
#: Fixed for every record: the frame is 316 wide at x = 2; the buffers 299 wide at x = 10.
FRAME_X, FRAME_W = 2, 316
#: Screen limits: 320 x 240; the soft-key bar starts at y 206; the info row ends at y 86.
SCREEN_H, SOFT_KEYS_Y, INFO_ROW_END = 240, 206, 86
#: The R/T markers are 9 x 7 images (153-158, 168).
MARKER_H: Final = 7
#: The span labels are 29 x 10 images.
LABEL_H: Final = 10


@dataclass(frozen=True, slots=True)
class Layout:
    """One layout record. Field order is the byte order of the encoded record."""

    meter_style: int
    meter_y: int
    meter_h: int
    box_y: int
    box_h: int
    rt_y: int
    frame_y: int
    frame_h: int
    spec_y: int
    spec_h: int
    wf_y: int
    wf_h: int
    full_y: int
    full_h: int
    label_y: int
    touch_y: int
    touch_h: int
    tx_layout: int
    digits_style: int


FIELDS: Final = tuple(f.name for f in fields(Layout))

#: The four tap states of §6. ``tx_layout`` is a record index (state - 1): states 3 and 4
#: show states 1 and 2 while transmitting.
STATES: Final = (
    # 1 Original (stock): every value read in the stock image.
    Layout(STOCK_BAR, 90, 38, 87, 115, 129, 137, 61, 138, 29, 168, 29, 138, 59, 187, 137, 60, 0, 0),
    # 2 Compact (M0OAI's Patch C geometry): meter 30 rows, spectrum 20, waterfall 50.
    Layout(
        COMPACT_BAR, 90, 30, 87, 118, 121, 129, 73, 130, 20, 151, 50, 130, 71, 191, 129, 72, 1, 0
    ),
    # 3 Full screen, original proportions (design, S3).
    Layout(HIDDEN, 0, 0, 87, 118, 88, 96, 106, 97, 51, 149, 52, 97, 104, 191, 96, 105, 0, 0),
    # 4 Full screen, compact proportions (design, S3).
    Layout(HIDDEN, 0, 0, 87, 118, 88, 96, 106, 97, 29, 127, 74, 97, 104, 191, 96, 105, 1, 0),
)


def encode(layout: Layout) -> bytes:
    """The record's 20 bytes: one byte per field in :data:`FIELDS` order, then a zero pad.

    Raises:
        ValueError: a field does not fit one unsigned byte.
    """
    values = astuple(layout)
    for name, value in zip(FIELDS, values, strict=True):
        if not 0 <= value <= 0xFF:  # noqa: PLR2004 - one unsigned byte
            msg = f"{name} = {value} does not fit one byte"
            raise ValueError(msg)
    return bytes(values) + bytes(RECORD_SIZE - len(values))


def decode(raw: bytes) -> Layout:
    """The record encoded in ``raw`` (exactly :data:`RECORD_SIZE` bytes, zero pad).

    Raises:
        ValueError: wrong length, or a non-zero pad byte.
    """
    if len(raw) != RECORD_SIZE or any(raw[len(FIELDS) :]):
        msg = f"a layout record is {RECORD_SIZE} bytes with a zero pad"
        raise ValueError(msg)
    return Layout(*raw[: len(FIELDS)])


def encode_table(layouts: Sequence[Layout] = STATES) -> bytes:
    """The records back to back, as the engine indexes them by the state byte."""
    return b"".join(encode(layout) for layout in layouts)


def violations(layout: Layout, count: int = len(STATES)) -> list[str]:
    """Every geometric rule of §6 that ``layout`` breaks; ``count`` records exist."""
    lay = layout
    hidden = lay.meter_style == HIDDEN
    frame_end, box_end = lay.frame_y + lay.frame_h, lay.box_y + lay.box_h
    rules = (
        (lay.frame_h == lay.spec_h + lay.wf_h + 3, "WATER FALL mode: H != S + W + 3"),
        (lay.full_h == lay.frame_h - 2, "SPECTRUM mode: N != H - 2"),
        (lay.spec_y == lay.full_y == lay.frame_y + 1, "spectrum y != frame y + 1"),
        (lay.wf_y == lay.spec_y + lay.spec_h + 1, "waterfall y != spectrum y + S + 1"),
        (lay.label_y == frame_end - 11, "label y != frame y + H - 11"),
        # The hit test is inclusive (y <= ty <= y + h), so the frame's entry has h = H - 1.
        ((lay.touch_y, lay.touch_h) == (lay.frame_y, lay.frame_h - 1), "touch rectangle != frame"),
        (max(frame_end, box_end) <= SOFT_KEYS_Y, "reaches the soft keys at y 206"),
        (min(lay.box_y, lay.rt_y) > INFO_ROW_END, "overlaps the info row (y 59-86)"),
        (lay.box_y <= lay.frame_y and frame_end <= box_end, "frame outside its background box"),
        (lay.rt_y + MARKER_H <= lay.frame_y, "R/T markers overlap the frame"),
        (not hidden or lay.meter_y == lay.meter_h == 0, "a hidden meter has y and h = 0"),
        (
            hidden or lay.box_y <= lay.meter_y <= lay.meter_y + lay.meter_h <= lay.rt_y,
            "meter does not fit between the box top and the R/T markers",
        ),
        (0 <= lay.tx_layout < count, "tx_layout is not a record index"),
        (lay.digits_style == 0, "digits_style other than 0 (stock) is reserved"),
    )
    return [message for holds, message in rules if not holds]


#: A Patch C site: address, ``mov`` (8-bit immediate) or ``movi20``, the register, what it
#: sets, and how the value follows from a record (``field`` + ``delta``).
Site = tuple[int, str, int, str, str, int]

#: The 46 record-driven sites, in the order of ``layout_state2.md`` §2.
GEOMETRY_SITES: Final[tuple[Site, ...]] = (
    # WATER FALL mode spectrum painter 0x0C015C54: levels, clamp, row loops, sprite stride.
    (0x0C015D02, "mov", 4, "levels = rows", "spec_h", 0),
    (0x0C015D2E, "mov", 7, "level clamp", "spec_h", -1),
    (0x0C015D88, "mov", 7, "row loop", "spec_h", 0),
    (0x0C015D92, "mov", 7, "sprite stride", "spec_h", 0),
    (0x0C015DF6, "mov", 7, "row loop", "spec_h", 0),
    (0x0C015E14, "mov", 7, "row loop", "spec_h", 0),
    (0x0C015E1E, "mov", 7, "sprite stride", "spec_h", 0),
    (0x0C015E7E, "mov", 7, "row loop", "spec_h", 0),
    # Waterfall scroll 0x0C015E98: rows - 1.
    (0x0C015F46, "mov", 7, "scroll loop", "wf_h", -1),
    (0x0C015F4E, "mov", 2, "scroll source row", "wf_h", -1),
    (0x0C015F62, "mov", 2, "scroll target row", "wf_h", -1),
    (0x0C015F82, "mov", 7, "scroll loop", "wf_h", -1),
    # SPECTRUM mode painter 0x0C015A12.
    (0x0C015AFE, "mov", 4, "levels = rows", "full_h", 0),
    (0x0C015B2A, "mov", 7, "level clamp", "full_h", -1),
    (0x0C015B44, "mov", 7, "row loop", "full_h", 0),
    (0x0C015B4E, "mov", 7, "sprite stride", "full_h", 0),
    (0x0C015BB2, "mov", 7, "row loop", "full_h", 0),
    (0x0C015BD0, "mov", 7, "row loop", "full_h", 0),
    (0x0C015BDA, "mov", 7, "sprite stride", "full_h", 0),
    (0x0C015C3A, "mov", 7, "row loop", "full_h", 0),
    # Frame and buffer blits in 0x0C01584C.
    (0x0C015902, "mov", 13, "frame h (WATER FALL)", "frame_h", 0),
    (0x0C015914, "movi20", 13, "frame y (WATER FALL)", "frame_y", 0),
    (0x0C01592A, "mov", 13, "spectrum buffer h", "spec_h", 0),
    (0x0C01593C, "movi20", 13, "spectrum buffer y", "spec_y", 0),
    (0x0C015952, "mov", 13, "waterfall buffer h", "wf_h", 0),
    (0x0C015964, "movi20", 13, "waterfall buffer y", "wf_y", 0),
    (0x0C01598C, "mov", 13, "frame h (SPECTRUM)", "frame_h", 0),
    (0x0C01599E, "movi20", 13, "frame y (SPECTRUM)", "frame_y", 0),
    (0x0C0159B4, "mov", 13, "SPECTRUM buffer h", "full_h", 0),
    (0x0C0159C8, "movi20", 13, "SPECTRUM buffer y", "full_y", 0),
    # Labels, off-span arrows, centre marker lines and R/T markers in 0x0C01518A.
    (0x0C01539E, "movi20", 9, "span label y (x 280)", "label_y", 0),
    (0x0C0153DA, "movi20", 9, "span label y (x 10)", "label_y", 0),
    (0x0C01551C, "movi20", 1, "off-span arrow y (x 295)", "frame_y", 3),
    (0x0C01555E, "movi20", 9, "off-span arrow y (x 12)", "frame_y", 3),
    (0x0C0155F0, "mov", 9, "TX centre line h (image 167)", "full_h", 0),
    (0x0C015600, "movi20", 9, "TX centre line y", "full_y", 0),
    (0x0C015636, "mov", 9, "RX centre line h (image 152)", "full_h", 0),
    (0x0C015646, "movi20", 9, "RX centre line y", "full_y", 0),
    (0x0C015742, "movi20", 9, "R/T marker y", "rt_y", 0),
    (0x0C01577E, "movi20", 9, "R/T marker y", "rt_y", 0),
    (0x0C0157C0, "movi20", 9, "R/T marker y", "rt_y", 0),
    (0x0C015806, "movi20", 9, "R/T marker y", "rt_y", 0),
    # Main screen 0x0C00AC28: meter background h, box 124 h; meter routine 0x0C014EBE.
    (0x0C00AD82, "mov", 11, "meter background h", "meter_h", 0),
    (0x0C00AC96, "mov", 11, "box 124 h", "box_h", 0),
    (0x0C014FD0, "mov", 12, "meter bar h", "meter_h", 0),
    (0x0C0150DC, "mov", 12, "meter bar h", "meter_h", 0),
)


def site_values(layout: Layout) -> dict[int, int]:
    """The value each record-driven Patch C site takes under ``layout``."""
    return {
        address: getattr(layout, field) + delta for address, _, _, _, field, delta in GEOMETRY_SITES
    }


#: The meter routine 0x0C014EBE's per-style sites: scale-label overlays 144 and 131 (h, w, y)
#: and the bar-zone clear (top, bottom). They follow the meter art, not the record.
OVERLAY_SITES: Final = (0x0C014EF8, 0x0C014EFC, 0x0C014F08, 0x0C014F4C, 0x0C014F50, 0x0C014F5C)
BAR_CLEAR_SITES: Final = (0x0C015144, 0x0C01513C)
#: Stock meter art: 38 rows at y 90; overlays 36 x 14 from source rows 4 and 20; the bar
#: zone is rows 16-21 (cleared as y 106 up to 112).
METER_ROWS, METER_Y = 38, 90
OVERLAY_SOURCES: Final = (4, 20)
OVERLAY_H, OVERLAY_W = 14, 36
BAR_ROWS: Final = (16, 22)


def meter_style_sites(label_drop: frozenset[int], scale_drop: frozenset[int]) -> dict[int, int]:
    """Overlay and bar-clear values for a compact meter that drops these rows.

    The label column (x < 40) drops ``label_drop`` and the scale area ``scale_drop``; both
    must drop the same number of rows. An overlay keeps its source rows that the label column
    keeps and is cropped to 35 px; the bar zone keeps the rows the scale area keeps. Kept rows
    of a contiguous span stay contiguous, so only an emptied part is an error. Empty sets give
    the stock values. Whether a dropped row is blank is a pixel fact, checked at build time.

    Raises:
        ValueError: the two maps keep different row counts, or an overlay or the bar zone
            loses all its rows.
    """
    if len(label_drop) != len(scale_drop):
        msg = "label column and scale area must drop the same number of rows"
        raise ValueError(msg)
    keep_label = [r for r in range(METER_ROWS) if r not in label_drop]
    keep_scale = [r for r in range(METER_ROWS) if r not in scale_drop]
    width = OVERLAY_W - 1 if label_drop else OVERLAY_W
    values: list[int] = []
    for source in OVERLAY_SOURCES:
        kept = [keep_label.index(r) for r in range(source, source + OVERLAY_H) if r in keep_label]
        if not kept:
            msg = f"the overlay from row {source} loses all its rows"
            raise ValueError(msg)
        values += [len(kept), width, METER_Y + kept[0]]
    bar = [keep_scale.index(r) for r in range(*BAR_ROWS) if r in keep_scale]
    if not bar:
        msg = "the bar zone loses all its rows"
        raise ValueError(msg)
    values += [METER_Y + bar[0], METER_Y + bar[-1] + 1]
    return dict(zip(OVERLAY_SITES + BAR_CLEAR_SITES, values, strict=True))


#: State 2's meter row maps (our parameters; layout_state2.md §5): rows the label column
#: (x 0..39) and the scale area (x 40..313) drop. Overlays and bar zone follow from them.
COMPACT_LABEL_DROP: Final = frozenset({0, 1, 2, 17, 20, 35, 36, 37})
COMPACT_SCALE_DROP: Final = frozenset({0, 11, 13, 17, 20, 26, 28, 37})
#: Column where the label band ends (columns 38..41 are blank in every meter image).
LABEL_COLUMNS: Final = 40
#: Stock frame images: rows of the WATER FALL frames 825-832 and the SPECTRUM frame 159.
BORDER, SECOND, INTERIOR, QUARTER, DIVIDER, WF_INTERIOR, WF_LAST = 0, 1, 2, 15, 30, 31, 59
SPECTRUM_LAST_TWO: Final = (59, 60)
#: Box 145 (the other screens' box) in state 2: 36 rows (WS8 decision on S2a).
BOX_145_ROWS: Final = 36
#: Centre marker lines 152/167: a dash pattern of period 6, then a solid end row (58).
LINE_PERIOD, LINE_END = 6, 58


def meter_rows(
    label_drop: frozenset[int], scale_drop: frozenset[int]
) -> tuple[list[int], list[int]]:
    """``(scale rows, label rows)``: the source row of each output row of a compact meter."""
    keep = [r for r in range(METER_ROWS) if r not in scale_drop]
    return keep, [r for r in range(METER_ROWS) if r not in label_drop]


def waterfall_frame_rows(layout: Layout) -> list[int]:
    """Source rows (of a stock 61-row WATER FALL frame) that make the record's frame.

    Border, second row, interior with one quarter line in the middle of the spectrum,
    divider, waterfall interior, waterfall last row, border.
    """
    s, h = layout.spec_h, layout.frame_h
    spectrum = [QUARTER if r == 1 + s // 2 else INTERIOR for r in range(2, s + 1)]
    waterfall = [WF_INTERIOR] * (h - s - 4)
    return [BORDER, SECOND, *spectrum, DIVIDER, *waterfall, WF_LAST, BORDER]


def spectrum_frame_rows(layout: Layout) -> list[int]:
    """Source rows (of stock frame 159) for the record's SPECTRUM frame.

    Quarter lines at a quarter and three quarters of the height, the centre line at a half.
    """
    h = layout.frame_h
    quarters = {round((h - 1) / 4), round(3 * (h - 1) / 4)}
    middle = [
        QUARTER if r in quarters else DIVIDER if r == round((h - 1) / 2) else INTERIOR
        for r in range(2, h - 2)
    ]
    return [BORDER, SECOND, *middle, *SPECTRUM_LAST_TWO]


def centre_line_rows(layout: Layout) -> list[int]:
    """Source rows of a centre marker line for the record's SPECTRUM height N."""
    return [i % LINE_PERIOD for i in range(layout.full_h - 1)] + [LINE_END]


def main(argv: Sequence[str] | None = None) -> int:
    """Command-line entry point: print the four records."""
    del argv
    print("state  bytes                                     " + " ".join(FIELDS))
    for state, layout in enumerate(STATES, start=1):
        values = " ".join(str(v) for v in astuple(layout))
        print(f"{state}      {encode(layout).hex(' ')}  {values}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
