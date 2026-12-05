r"""Host model of WS8's scope layout records (``analysis/tft/scope_layouts.md`` §6, §7.1).

The SH-2A layout engine (stage S2b) draws the main screen from a 20-byte **layout record**,
never from per-state code. This module holds the five tap states as Python data, encodes
them to the exact bytes the engine reads, and checks the geometric rules every record must
keep:

* :data:`STATES` are the five records of §6 and §14, in state-byte order (state byte 0 =
  state 1);
* :func:`encode` / :func:`decode` convert one record to and from its 20 bytes (§7.1 table);
* :func:`violations` lists every rule a record breaks (an empty list means it is valid);
* :func:`site_values` gives, for a record, the value of every stock geometry immediate that
  M0OAI's Waterfall-Envy "Patch C" (their "Lite") edits. For state 1 these are the stock
  values, for state 2 Patch C's; ``analysis/tft/layout_state2.md`` has the evidence.

Usage::

    # print the five records as hex, one per line, with their field values
    uv run python tools/display/layouts.py
"""

from __future__ import annotations

import sys
from dataclasses import astuple, dataclass, fields
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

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

#: The five tap states of §6 and §14. ``tx_layout`` is a record index (state - 1): states 3
#: and 4 show states 1 and 2 while transmitting, and state 5 shows state 1 (its SPECTRUM path
#: stays forced, so it is 5-lite in transmit).
STATES: Final = (
    # 1 Original (stock): every value read in the stock image.
    Layout(STOCK_BAR, 90, 38, 87, 115, 129, 137, 61, 138, 29, 168, 29, 138, 59, 187, 137, 60, 0, 0),
    # 2 Compact (M0OAI's Patch C geometry): meter 30 rows, spectrum 20, waterfall 50. In
    # SPECTRUM mode the stock 59-row buffer sits at the frame bottom (option (b), §13.1).
    Layout(
        COMPACT_BAR, 90, 30, 87, 118, 121, 129, 73, 130, 20, 151, 50, 142, 59, 191, 129, 72, 1, 0
    ),
    # 3 Full screen, original proportions (S3b).
    Layout(HIDDEN, 0, 0, 87, 118, 88, 96, 106, 97, 51, 149, 52, 97, 104, 191, 96, 105, 0, 0),
    # 4 Full screen, compact proportions (S3b).
    Layout(HIDDEN, 0, 0, 87, 118, 88, 96, 106, 97, 29, 127, 74, 97, 104, 191, 96, 105, 1, 0),
    # 5 SPECTRUM ONLY, full screen (5-full, S3b): state 3's record; its path is forced to
    # SPECTRUM, so the WATER FALL fields are never drawn.
    Layout(HIDDEN, 0, 0, 87, 118, 88, 96, 106, 97, 51, 149, 52, 97, 104, 191, 96, 105, 0, 0),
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
        (lay.full_h <= lay.frame_h - 2, "SPECTRUM mode: N > H - 2"),
        (lay.full_y + lay.full_h == frame_end - 1, "SPECTRUM mode: y + N != frame y + H - 1"),
        (lay.spec_y == lay.frame_y + 1, "spectrum y != frame y + 1"),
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
    # Waterfall line painter 0x0C015E98, its scroll loop: rows - 1.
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
#: zone is rows 16-21; the clear (106, 112) covers y 106-112, both edges inclusive (§18).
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


# --- The engine's blit hook (S2b piece b1) ---------------------------------------------
#
# Every record-driven frame, buffer, label, marker, meter and box site of §7.2 is an
# argument of the stock blit 0x0C025A00 (r7 = y, stack @r15 = w, @(4,r15) = h), called
# through one of seven literal-pool words. The engine points those words at its own hook,
# which finds the call by its return address and, for the current state, replaces y, w or
# h with the value the record gives, then jumps to the blit. Calls not in the table pass
# through untouched.

#: Load address of the TFT image; the stock blit, the engine's hook in the pad, and the
#: state byte S1 cycles.
BASE: Final = 0x0C000000
BLIT: Final = 0x0C025A00
HOOK: Final = 0x0C001C40
STATE_BYTE: Final = 0x0C001B80
#: The literal-pool words that hold the blit's address in the routines of §7.2. Every load
#: from them is followed by ``jsr/n`` through the loaded register (checked on firmware).
HOOK_LITERALS: Final = (
    0x0C00AD28,  # main screen 0x0C00AC28: box 124
    0x0C00AF24,  # main screen 0x0C00AC28: meter background
    0x0C015004,  # meter routine 0x0C014EBE: overlays 144/131, meter bar
    0x0C015340,  # meter routine 0x0C014EBE: meter bar (second path)
    0x0C0154DC,  # labels 0x0C01518A: span labels
    0x0C015828,  # markers 0x0C01518A: off-span arrows, centre lines, R/T markers
    0x0C015AB0,  # frames and buffers 0x0C01584C
)
#: Blit parameters a hook entry can replace.
PARAMS: Final = ("y", "w", "h")
KEEP: Final = 0xFFFF
#: Each hooked call: its return address (``jsr/n`` + 2) and the site that sets each
#: parameter. Derived from the firmware by :func:`trace_call` (the test re-derives it).
BLIT_CALLS: Final[tuple[tuple[int, dict[str, int]], ...]] = (
    (0x0C015924, {"h": 0x0C015902, "y": 0x0C015914}),  # frame (WATER FALL)
    (0x0C01594C, {"h": 0x0C01592A, "y": 0x0C01593C}),  # spectrum buffer
    (0x0C015974, {"h": 0x0C015952, "y": 0x0C015964}),  # waterfall buffer
    (0x0C0159AE, {"h": 0x0C01598C, "y": 0x0C01599E}),  # frame (SPECTRUM)
    (0x0C0159D8, {"h": 0x0C0159B4, "y": 0x0C0159C8}),  # SPECTRUM buffer
    (0x0C0153B2, {"y": 0x0C01539E}),  # span label, x 280
    (0x0C0153EA, {"y": 0x0C0153DA}),  # span label, x 10
    (0x0C015530, {"y": 0x0C01551C}),  # off-span arrow, x 295
    (0x0C01556E, {"y": 0x0C01555E}),  # off-span arrow, x 12
    (0x0C01560E, {"h": 0x0C0155F0, "y": 0x0C015600}),  # TX centre line
    (0x0C015654, {"h": 0x0C015636, "y": 0x0C015646}),  # RX centre line
    (0x0C015750, {"y": 0x0C015742}),  # R/T marker
    (0x0C01578C, {"y": 0x0C01577E}),  # R/T marker
    (0x0C0157CE, {"y": 0x0C0157C0}),  # R/T marker
    (0x0C015814, {"y": 0x0C015806}),  # R/T marker
    (0x0C00ADA0, {"h": 0x0C00AD82}),  # meter background
    (0x0C00ACB2, {"h": 0x0C00AC96}),  # box 124
    (0x0C014FEC, {"h": 0x0C014FD0}),  # meter bar
    (0x0C0150F8, {"h": 0x0C0150DC}),  # meter bar
    (0x0C014F14, {"h": 0x0C014EF8, "w": 0x0C014EFC, "y": 0x0C014F08}),  # overlay 144
    (0x0C014F68, {"h": 0x0C014F4C, "w": 0x0C014F50, "y": 0x0C014F5C}),  # overlay 131
)
#: Meter row maps per meter style: (label column drops, scale area drops).
STYLE_DROPS: Final = {
    STOCK_BAR: (frozenset[int](), frozenset[int]()),
    COMPACT_BAR: (COMPACT_LABEL_DROP, COMPACT_SCALE_DROP),
}


def all_site_values(layout: Layout) -> dict[int, int]:
    """Every hooked site's value under ``layout``: record sites and meter-style sites.

    Raises:
        ValueError: the layout's meter style has no row maps (a hidden meter, S3).
    """
    if layout.meter_style not in STYLE_DROPS:
        msg = f"meter style {layout.meter_style} has no row maps"
        raise ValueError(msg)
    return {**site_values(layout), **meter_style_sites(*STYLE_DROPS[layout.meter_style])}


#: What a hook entry's per-state word means (piece c2): nothing; the buffer the call's RAM
#: descriptor must point at (written with the h at blit time); or the cell map, a list of
#: (stock cell, derived cell) pairs ending in a zero word, searched for r5. Kind 3 (S3a,
#: :data:`KIND_EXTRA`) adds a blit; kind 4 (S3b) skips the call: the hook returns to the
#: caller without drawing (no caller of a skipped blit reads r0 after it).
KIND_NONE, KIND_BUFFER, KIND_CELLS, KIND_SKIP = 0, 1, 2, 4
#: Kind 6 (PR 3b): jump to the routine in the word, with the call's registers and stack as
#: the hook leaves them and PR the caller's; the routine returns to the caller. The New
#: layout's frame calls use it (:func:`frame_asm`).
KIND_CALL: Final = 6
#: The current screen frame's ID (read by 0x0C01A66C). Rule P0: the hook treats every state
#: as state 1 unless it is 0x20 or 0x21, the two IDs the main-screen redraw serves (§6).
FRAME_ID: Final = 0x0C37D30C
SCOPE_FRAME_IDS: Final = (0x20, 0x21)
#: The image table (``analysis/tft/images.md`` §1): r5 of an image blit is ``&table[index]``,
#: the stock cell of that image.
IMAGE_TABLE: Final = 0x0C0F34F8
#: The scope buffers (§12): A (waterfall), B (WATER FALL spectrum, A + 29 rows), C (SPECTRUM).
BUFFER_A, BUFFER_B, BUFFER_C = 0x0C3146B8, 0x0C318A76, 0x0C374888
#: The three buffer blits, by return address, and each state's buffer (state 1: the
#: descriptors' stock buffers; state 2: §15, the waterfall in A, both spectra in C).
BUFFER_CALLS: Final = {
    0x0C01594C: (BUFFER_B, BUFFER_C),  # WATER FALL spectrum, cell 0x0C37D2AC
    0x0C015974: (BUFFER_A, BUFFER_A),  # waterfall, cell 0x0C37D2A8
    0x0C0159D8: (BUFFER_C, BUFFER_C),  # SPECTRUM, cell 0x0C37D2A4
}
#: The image blits whose art a state replaces through its cell map (frames, meter, box,
#: and from S3b the two SPECTRUM-mode centre lines, which state 2 leaves stock).
IMAGE_CALLS: Final = frozenset(
    {
        0x0C015924,
        0x0C0159AE,
        0x0C00ADA0,
        0x0C00ACB2,
        0x0C014FEC,
        0x0C0150F8,
        0x0C014F14,
        0x0C014F68,
        0x0C01560E,
        0x0C015654,
    }
)
#: The meter's own blits (background, two bar paths, two scale overlays): a hidden meter
#: (states 3-5) skips them (kind 4). Box 124 is not among them: it is the background.
METER_CALLS: Final = frozenset({0x0C00ADA0, 0x0C014FEC, 0x0C0150F8, 0x0C014F14, 0x0C014F68})


def hook_entry_size(states: int) -> int:
    """Bytes per hook entry: the return address, then per state y, w, h, kind and a word."""
    return 4 + 12 * states


def buffer_plan(ret: int, state: int) -> tuple[int, int, int | None, int | None]:
    """``(kind, word, y, h)`` of buffer call ``ret`` in state index ``state`` (§15).

    ``y`` and ``h`` replace the record's values when not None (a split's first part).
    States 1 and 2 as c2. States 3-5: the WATER FALL spectrum in C; the waterfall in A (52
    rows), or for state 4 A + B (58 rows) and the tail in C rows 29-44 by an extra blit
    through the idle SPECTRUM cell; the SPECTRUM path as two parts, A + B rows 1-45 (an
    extra blit through the idle waterfall cell, first) and C rows 0-58 (the main blit).
    """
    layout = STATES[state]
    if layout.meter_style != HIDDEN:
        return KIND_BUFFER, BUFFER_CALLS[ret][state], None, None
    if ret == SPECTRUM_CALL:
        return (
            KIND_EXTRA,
            EXTRA_SPECTRUM,
            layout.full_y + SPECTRUM_TOP,
            layout.full_h - SPECTRUM_TOP,
        )
    if ret == WATERFALL_CALL and layout.wf_h > AB_ROWS:
        return KIND_EXTRA, EXTRA_WATERFALL, None, AB_ROWS
    return KIND_BUFFER, BUFFER_CALLS[ret][1], None, None


def call_entry(ret: int, params: dict[str, int], state: int) -> tuple[int, ...]:
    """``(y, w, h, kind, word)`` of the call returning at ``ret`` in state index ``state``.

    State 1 (index 0) keeps every stock cell, so only its buffer calls carry a word: the
    stock buffer, which the descriptor already holds. A hidden meter's calls are skipped.
    """
    layout = STATES[state]
    hidden = layout.meter_style == HIDDEN
    if hidden and ret in METER_CALLS:
        return KEEP, KEEP, KEEP, KIND_SKIP, 0
    values = site_values(layout) if hidden else all_site_values(layout)
    y, w, h = (KEEP if params.get(p) is None else values[params[p]] for p in PARAMS)
    if ret in BUFFER_CALLS:
        kind, word, new_y, new_h = buffer_plan(ret, state)
        return new_y or y, w, new_h or h, kind, word
    if state and ret in IMAGE_CALLS:
        return y, w, h, KIND_CELLS, CELL_MAPS[state]
    return y, w, h, KIND_NONE, 0


def hook_table(states: int) -> bytes:
    """The hook's table: one entry per :data:`BLIT_CALLS` call, then a zero word.

    An entry is the return address (u32), then for each state index y, w, h (u16 each,
    :data:`KEEP` = leave the stock argument), the kind (u16) and its word (u32).
    """
    out = bytearray()
    for ret, params in BLIT_CALLS:
        out += ret.to_bytes(4, "big")
        for state in range(states):
            *values, word = engine_entry(ret, params, state)
            out += b"".join(v.to_bytes(2, "big") for v in values) + word.to_bytes(4, "big")
    return bytes(out + bytes(4))


def cell_pairs(cells: dict[int, int]) -> bytes:
    """(stock cell, derived cell) pairs for ``{stock image index: derived cell}``, sorted."""
    pairs = sorted((IMAGE_TABLE + 4 * index, cell) for index, cell in cells.items())
    return b"".join(a.to_bytes(4, "big") + b.to_bytes(4, "big") for a, b in pairs)


def cell_map(cells: dict[int, int]) -> bytes:
    """:func:`cell_pairs`, then the zero word that ends the map."""
    return cell_pairs(cells) + bytes(4)


#: The transmit flag (S3b): bit 1 of frame byte 2, which ``patches/tx-status-bit`` (#85)
#: makes MAIN set while it transmits, in the TFT's record of the latest common block
#: (``analysis/tft/tx_status_bit.md`` §1-§2: 0x0C31CF78 + 1; no stock TFT code reads it).
TX_BYTE: Final = 0x0C31CF79
TX_BIT: Final = 1
#: Map-table entries per transmit flag: state bytes 0-7 (8 and above count as state 1).
MAP_STRIDE: Final = 8
#: The New layout's two engine indices (§7.13): SPLIT and SPECTRUM ONLY, after Classic's 0-4.
NEW_SPLIT, NEW_SPECTRUM = 5, 6
#: The state byte that shows SPECTRUM ONLY under NEW (menu 158 = 5, as Classic's state 5).
NEW_SPECTRUM_BYTE: Final = 4
#: Menu 159 = NEW is bit 3 of the frame-0x21 record's byte 0, which stock keeps at
#: SCOPE_RECORD (0x0C019D02(0x21) always copies it to 0x0C31D920 and returns that copy, so
#: reading the source byte is the same test the New hooks make) [verified, §22].
STYLE_NEW_BIT: Final = 3


def state_map(layouts: Sequence[Layout]) -> bytes:
    """The engine's state index for each state byte 0-7: Classic RX, Classic TX, NEW RX, NEW TX.

    Classic receiving, state byte s is index s; transmitting, it is the record's
    ``tx_layout`` (states 3 and 4 show 1 and 2, state 5 shows 1). Unknown bytes are state 1
    both ways. Under NEW, byte 4 is SPECTRUM ONLY and every other byte SPLIT, receiving and
    transmitting alike (the scope is frozen in TX, §7.13).
    """
    rx = [s if s < len(layouts) else 0 for s in range(MAP_STRIDE)]
    tx = [layouts[s].tx_layout if s < len(layouts) else 0 for s in range(MAP_STRIDE)]
    new = [NEW_SPECTRUM if s == NEW_SPECTRUM_BYTE else NEW_SPLIT for s in range(MAP_STRIDE)]
    return bytes(rx + tx + new + new)


def index_asm(dst: str, scratch: str, label: str) -> tuple[str, ...]:
    """``dst`` = the engine's state index from the map table; ``scratch`` is clobbered.

    It reads the state byte (8 or more counts as 0), the transmit bit and menu 159's NEW bit,
    then the map entry ``byte + 8 x TX + 16 x NEW`` (:func:`state_map`). The routine must
    define the literals 86 (:data:`STATE_BYTE`), 87 (:data:`TX_BYTE`), 88 (the map table)
    and 89 (:data:`SCOPE_RECORD`).
    """
    return (
        f"\tmov.l 86f,{dst}",
        f"\tmov.b @{dst},{dst}",
        f"\textu.b {dst},{dst}",
        f"\tmov #{MAP_STRIDE},{scratch}",
        f"\tcmp/hs {scratch},{dst}",
        f"\tbf {label}f",
        f"\tmov #0,{dst}",
        f"{label}:\tmov.l 87f,{scratch}",
        f"\tmov.b @{scratch},{scratch}",
        *(f"\tshlr {scratch}",) * (TX_BIT + 1),
        f"\tmovt {scratch}",
        f"\tshll2 {scratch}",
        f"\tshll {scratch}",
        f"\tadd {scratch},{dst}",
        f"\tmov.l 89f,{scratch}",
        f"\tmov.b @{scratch},{scratch}",
        f"\tbld #{STYLE_NEW_BIT},{scratch}",
        f"\tmovt {scratch}",
        f"\tshll2 {scratch}",
        f"\tshll2 {scratch}",
        f"\tadd {scratch},{dst}",
        f"\tmov.l 88f,{scratch}",
        f"\tadd {scratch},{dst}",
        f"\tmov.b @{dst},{dst}",
    )


def index_literals() -> tuple[str, ...]:
    """The four literals :func:`index_asm` loads (after an ``.align 2``)."""
    return (
        f"86:\t.long 0x{STATE_BYTE:08X}",
        f"87:\t.long 0x{TX_BYTE:08X}",
        f"88:\t.long 0x{STATE_MAP:08X}",
        f"89:\t.long 0x{SCOPE_RECORD:08X}",
    )


def state_asm() -> tuple[str, ...]:
    """r2 = the state index, under rule P0; r3 is scratch. Labels 81-82 are used."""
    return (
        *index_asm("r2", "r3", "81"),
        "\tmov.l 93f,r3",
        "\tmov.b @r3,r3",
        "\textu.b r3,r3",
        f"\tadd #-{SCOPE_FRAME_IDS[0]},r3",
        "\tshlr r3",
        "\ttst r3,r3",
        "\tbt 82f",
        "\tmov #0,r2",
        "82:",
    )


def extra_asm() -> tuple[str, ...]:
    """Kind 3 (S3a, §15.2): the main call's descriptor from the record, then one more blit.

    Entered at label 30 with r1 = the record (:func:`extra_record`). It writes the main
    buffer and h into r5's descriptor, saves PR, r0 and r4-r7, pushes the flag, the extra
    h and w, points the extra cell's descriptor at the extra buffer and h, calls the blit
    with r5 = the extra cell and r7 = the extra y (r4 and r6 as the caller set them), then
    pops all of it and falls through to the main call's jump at label 9.
    """
    return (
        "30:\tmov.l @r5,r3",
        "\tmov.l @r1,r2",
        "\tmov.l r2,@(16,r3)",
        "\tmov.l @(4,r15),r2",
        "\tadd #4,r3",
        "\tmov.w r2,@r3",
        "\tsts.l pr,@-r15",
        "\tmov.l r0,@-r15",
        "\tmov.l r4,@-r15",
        "\tmov.l r5,@-r15",
        "\tmov.l r6,@-r15",
        "\tmov.l r7,@-r15",
        "\tmov.l @(32,r15),r2",
        "\tmov.l r2,@-r15",
        "\tmov r1,r3",
        "\tadd #10,r3",
        "\tmov.w @r3,r2",
        "\tmov.l r2,@-r15",
        "\tmov.l @(32,r15),r2",
        "\tmov.l r2,@-r15",
        "\tmov.l @(4,r1),r5",
        "\tmov r1,r3",
        "\tadd #8,r3",
        "\tmov.w @r3,r7",
        "\tmov.l @r5,r3",
        "\tmov.l @(12,r1),r2",
        "\tmov.l r2,@(16,r3)",
        "\tmov.l @(4,r15),r2",
        "\tadd #4,r3",
        "\tmov.w r2,@r3",
        "\tmov.l 94f,r3",
        "\tjsr/n @r3",
        "\tadd #12,r15",
        "\tmov.l @r15+,r7",
        "\tmov.l @r15+,r6",
        "\tmov.l @r15+,r5",
        "\tmov.l @r15+,r4",
        "\tmov.l @r15+,r0",
        "\tlds.l @r15+,pr",
    )


#: Kind 3: a buffer call with one more blit (S3a): its word points at an extra record.
KIND_EXTRA: Final = 3
#: The three buffer calls by role, and the cells the extra blits borrow (§15.1): the idle
#: SPECTRUM cell in WATER FALL mode, the idle waterfall cell in SPECTRUM mode.
SPECTRUM_CALL, WATERFALL_CALL = 0x0C0159D8, 0x0C015974
WATERFALL_SPECTRUM_CALL: Final = 0x0C01594C
SPECTRUM_CELL, WATERFALL_CELL = 0x0C37D2A4, 0x0C37D2A8


def extra_record(main: int, cell: int, y: int, h: int, buffer: int) -> bytes:
    """Kind 3's record: the main buffer, then the extra blit's cell, y, h and buffer.

    The main call's buffer (u32), the extra cell (u32), y and h (u16) and buffer (u32). The
    extra blit uses the main call's x, w and flag.
    """
    return (
        b"".join(
            (main.to_bytes(4, "big"), cell.to_bytes(4, "big"), y.to_bytes(2, "big")),
        )
        + h.to_bytes(2, "big")
        + buffer.to_bytes(4, "big")
    )


def hook_asm(table: int, states: int) -> str:
    """SH-2A source of the hook (our own code), linked at :data:`HOOK`.

    It finds the call by PR; a call it does not know goes to the blit exactly as stock.
    Otherwise it takes the state (a value not below ``states``, or a screen other than
    :data:`SCOPE_FRAME_IDS`, means state 1) and writes y (r7), w (@r15) and h (@(4,r15))
    unless 0xFFFF. Then, by the entry's kind: a buffer call writes that buffer and the h
    it passes into the descriptor its cell points at (+16 and +4; the size at +12 is left
    stock); an image call replaces r5 when the cell map lists it. It uses r1-r3 (r3 = the
    blit address at the jump, as the stock caller had it) and r5 only as described, and
    never moves r15.
    """
    entry = hook_entry_size(states)
    return "\n".join(
        (
            "\tsts pr,r3",
            "\tmov.l 91f,r1",
            "1:\tmov.l @r1,r2",
            "\ttst r2,r2",
            "\tbt 9f",
            "\tcmp/eq r2,r3",
            "\tbf/s 1b",
            f"\tadd #{entry},r1",
            *state_asm(),
            "\tmov r2,r3",
            "\tshll r3",
            "\tadd r2,r3",
            "\tshll2 r3",
            "\tadd r3,r1",
            f"\tadd #{4 - entry},r1",
            "\tmov.w @r1+,r2",
            "\tcmp/pz r2",
            "\tbf 3f",
            "\tmov r2,r7",
            "3:\tmov.w @r1+,r2",
            "\tcmp/pz r2",
            "\tbf 4f",
            "\tmov.l r2,@r15",
            "4:\tmov.w @r1+,r2",
            "\tcmp/pz r2",
            "\tbf 5f",
            "\tmov.l r2,@(4,r15)",
            "5:\tmov.w @r1+,r2",
            "\tmov.l @r1,r1",
            "\tshlr r2",
            "\tbt 7f",
            "\ttst r2,r2",
            "\tbt 9f",
            "\tshlr r2",
            "\tbf 29f",
            "\ttst r2,r2",
            "\tbf 28f",
            "6:\tmov.l @r1+,r2",
            "\ttst r2,r2",
            "\tbt 9f",
            "\tcmp/eq r2,r5",
            "\tbf/s 6b",
            "\tmov.l @r1+,r2",
            "\tbra 9f",
            "\tmov r2,r5",
            "28:\tjmp @r1",
            "\tnop",
            "29:\trts/n",
            "7:\ttst r2,r2",
            "\tbf 30f",
            "\tmov.l @r5,r3",
            "\tmov.l r1,@(16,r3)",
            "\tmov.l @(4,r15),r2",
            "\tadd #4,r3",
            "\tmov.w r2,@r3",
            "\tbra 9f",
            "\tnop",
            *extra_asm(),
            "9:\tmov.l 94f,r3",
            "\tjmp @r3",
            "\tnop",
            "\t.align 2",
            f"91:\t.long 0x{table:08X}",
            f"93:\t.long 0x{FRAME_ID:08X}",
            f"94:\t.long 0x{BLIT:08X}",
            *index_literals(),
            "",
        )
    )


#: How far :func:`trace_call` looks for the call, in bytes.
_REACH: Final = 64
#: (mask, value, kind) of the instructions :func:`trace_call` models, in match order.
_OPS: Final = (
    (0xF0FF, 0x404B, "call"),  # jsr/n @Rn
    (0xF000, 0xE000, "imm"),  # mov #imm,Rn
    (0xF00F, 0x0000, "imm20"),  # movi20 #imm,Rn (4 bytes)
    (0xF00F, 0x6003, "copy"),  # mov Rm,Rn
    (0xF00F, 0x600F, "copy"),  # exts.w Rm,Rn (small positive values pass unchanged)
    (0xFF0F, 0x2F06, "push"),  # mov.l Rm,@-r15
    (0xF000, 0xD000, "clobber"),  # mov.l @(disp,PC),Rn
    (0xF00F, 0x6002, "clobber"),  # mov.l @Rm,Rn
    (0xF0FF, 0x006A, "clobber"),  # sts fpscr,Rn
    (0xF00F, 0x2009, "clobber"),  # and Rm,Rn
    (0xF0FF, 0x406A, "none"),  # lds Rm,fpscr
)


def trace_call(image: bytes, start: int, sites: Sequence[int]) -> tuple[int, dict[str, int]]:
    """Follow ``sites`` from ``start`` to the next ``jsr/n`` and say where each value lands.

    A tiny forward model of the stock code between the sites and the call: immediate
    moves, register moves and sign extensions carry a site's value; ``mov.l Rm,@-r15``
    pushes it. At the call, r7 is the blit's y, the last push its w and the one before its
    h. Any instruction outside the small set seen at these call sites stops the model.

    Returns:
        The return address (``jsr/n`` + 2) and parameter -> site for every site that
        reaches y, w or h.

    Raises:
        ValueError: an instruction the model does not know, or no call within 64 bytes.
    """
    regs: dict[int, int | None] = {}
    pushes: list[int | None] = []
    address = start
    while address < start + _REACH:
        op = int.from_bytes(image[address - BASE : address - BASE + 2], "big")
        kind = next((k for mask, value, k in _OPS if op & mask == value), None)
        n, m = (op >> 8) & 15, (op >> 4) & 15
        if kind == "call":
            found = {"y": regs.get(7)}
            if len(pushes) >= len(("w", "h")):
                found |= {"w": pushes[-1], "h": pushes[-2]}
            return address + 2, {k: v for k, v in found.items() if v is not None}
        if kind is None:
            msg = f"0x{op:04X} at 0x{address:08X} is outside the model"
            raise ValueError(msg)
        if kind in {"imm", "imm20"}:
            regs[n] = address if address in sites else None
        elif kind == "copy":
            regs[n] = regs.get(m)
        elif kind == "push":
            pushes.append(regs.get(m))
        elif kind == "clobber":
            regs[n] = None
        address += 4 if kind == "imm20" else 2
    msg = f"no call within 64 bytes of 0x{start:08X}"
    raise ValueError(msg)


# --- The engine's painters (S2b piece b2a) ----------------------------------------------
#
# The two stock scope painters (SPECTRUM 0x0C015A12, WATER FALL 0x0C015C54) differ only in
# constants: rows, buffer, column and level variables, and sprites (layout_state2.md §8).
# The engine replaces both with one routine of our own, :func:`paint_asm`, that takes those
# constants from a per-painter, per-state parameter block. Each stock entry becomes a jump
# to it with r1 = that painter's block for state 1, so every caller, including
# tft-waterfall's ISR hook, reaches it unchanged.

#: Our painter: in the pad up to c2; from S3a (412 bytes, with the split and fill path) in
#: the frame block's freed tail, read only, at a fixed address after the engine's tables.
PAINT: Final = 0x0C0B3000
#: The parameter blocks, moved in piece c1 to the end of the pad so the painter can grow:
#: the SPECTRUM painter's blocks, then the WATER FALL painter's (state 1: 48 bytes each).
BLOCKS: Final = 0x0C001F84
#: Bytes per parameter block (piece c2, §15.2): mode and N (u8), S (u16), buffer, &X, &L,
#: default sprite, six sprites, column map (u32 each), then split, fill (u8), source rows
#: (u16), second part and row map (u32). c2 builds split 0 and fill 0 only.
PARAMS_SIZE: Final = 60
#: The column limit both painters wrap at.
COLUMNS: Final = 299
#: The sprites' colour key: the painters write it as 0 (black).
KEY: Final = 0xF81F
#: Painter modes, the high byte of a block's row count (piece c1): paint always (state 1),
#: only while the scope shows WATER FALL mode (frame-0x21 record byte 0 bit 6 set), or only
#: in SPECTRUM mode (bit 6 clear). A gated block paints nothing without a frame record.
#: Mode 3 paints nothing (§14.2: the gate's arithmetic never matches it).
ALWAYS, WATERFALL_ONLY, SPECTRUM_ONLY, NEVER = 0, 1, 2, 3


@dataclass(frozen=True, slots=True)
class Painter:
    """One stock scope painter's constants (``layout_state2.md`` §8)."""

    name: str
    entry: int
    rows: int
    buffer: int
    column: int
    level: int
    default: int
    sprites: tuple[int, ...]
    #: Image-table indices of the default sprite and the six menu-117 sprites, whose data
    #: addresses are ``default`` and ``sprites`` (checked on firmware).
    images: tuple[int, ...]
    #: The mode a state-2 block of this painter paints in.
    mode: int


PAINTERS: Final = (
    Painter(
        "SPECTRUM",
        0x0C015A12,
        59,
        0x0C374888,
        0x0C31CE6C,
        0x0C31CE68,
        0x0C08B4B4,
        (0x0C08D000, 0x0C08EB4C, 0x0C090698, 0x0C0921E4, 0x0C093D30, 0x0C09587C),
        (160, 161, 162, 163, 164, 165, 166),
        SPECTRUM_ONLY,
    ),
    Painter(
        "WATER FALL",
        0x0C015C54,
        29,
        0x0C318A76,
        0x0C31CE74,
        0x0C31CE70,
        0x0C0E3F80,
        (0x0C0E4874, 0x0C0E4F1C, 0x0C0E55C4, 0x0C0E5C6C, 0x0C0E6314, 0x0C0E69BC),
        (833, 841, 842, 843, 844, 845, 846),
        WATERFALL_ONLY,
    ),
)


#: Where piece c2 puts the state-2 fill sprites and the column map: the derived images'
#: cells (``scope-layout-s2.toml``; the data follows the 4-byte cell) and the tail table.
WF_SPRITE_CELLS: Final = (
    0x0C0AF32C,
    0x0C0AF7CC,
    0x0C0AFC6C,
    0x0C0B010C,
    0x0C0B05AC,
    0x0C0B0A4C,
    0x0C0B0EEC,
)


def painter_params(painter: Painter, state: int) -> bytes:
    """The parameter block of ``painter`` in state index ``state`` (§15).

    State 1 is the stock painter in every mode. State 2 as c2: the SPECTRUM painter keeps
    its stock constants but paints only in SPECTRUM mode, and the WATER FALL painter paints
    ``spec_h`` rows into C from the derived sprites, through the column map, only in WATER
    FALL mode. States 3-5: the SPECTRUM painter paints 104 rows split at 45 (A + B rows
    1-45, then C) from the stock sprites through a row map and a column map, in SPECTRUM
    mode (always in state 5); the WATER FALL painter paints ``spec_h`` rows into C from the
    stock sprites (through maps when ``spec_h`` is not 29) in WATER FALL mode, never in
    state 5.
    """
    layout = STATES[state]
    words = (painter.buffer, painter.column, painter.level, painter.default, *painter.sprites)
    forced = PATHS[state] == PATH_SPECTRUM
    if state == 0:
        return params_block(ALWAYS, painter.rows, painter.rows, words, 0)
    if layout.meter_style != HIDDEN and painter.mode == SPECTRUM_ONLY:
        return params_block(SPECTRUM_ONLY, layout.full_h, painter.rows, words, 0)
    if layout.meter_style != HIDDEN:
        data = tuple(cell + 4 for cell in WF_SPRITE_CELLS)
        derived = (BUFFER_C, painter.column, painter.level, *data)
        return params_block(WATERFALL_ONLY, layout.spec_h, painter.rows, derived, COLUMN_MAP)
    if painter.mode == SPECTRUM_ONLY:
        split = (SPECTRUM_TOP_BUFFER, *words[1:])
        return params_block(
            ALWAYS if forced else SPECTRUM_ONLY,
            layout.full_h,
            painter.rows,
            split,
            FULL_COLUMNS,
            split=SPECTRUM_TOP,
            source_rows=painter.rows,
            second=BUFFER_C,
            row_map=FULL_ROWS,
        )
    rows = layout.spec_h
    maps = (WF3_COLUMNS, WF3_ROWS) if rows != painter.rows else (0, 0)
    return params_block(
        NEVER if forced else WATERFALL_ONLY,
        rows,
        painter.rows,
        (BUFFER_C, *words[1:]),
        maps[0],
        source_rows=painter.rows,
        row_map=maps[1],
    )


#: Fill modes (§15.2): sprite (as c1), or the row table (level-coloured fill).
FILL_SPRITE, FILL_TABLE = 0, 1


def params_block(  # noqa: PLR0913 - one argument per block field
    mode: int,
    rows: int,
    stride: int,
    words: Sequence[int],
    column_map: int,
    *,
    split: int = 0,
    fill: int = FILL_SPRITE,
    source_rows: int = 0,
    second: int = 0,
    row_map: int = 0,
) -> bytes:
    """One 60-byte parameter block.

    ``mode`` (u8) and the row count N (u8), the sprite stride (u16), then ``words``: buffer,
    column and level variables, default sprite and six sprites (u32 each), then the column
    map's address (0 = none), then the split k and the fill mode (u8), the sprites' rows
    (u16; 0 means N, no row map), the second part's address and the row map's (u32).

    Raises:
        ValueError: a field does not fit, ``words`` is not 10 words, or the split, fill,
            second part and row map do not agree (§15.2).
    """
    if len(words) != len(("buffer", "X", "L", "default")) + 6:
        msg = "a block holds buffer, X, L, the default and six sprites"
        raise ValueError(msg)
    byte = 0xFF
    if not (0 <= mode <= NEVER and 0 < rows <= byte and 0 < stride <= byte):
        msg = f"mode {mode}, rows {rows} or stride {stride} out of range"
        raise ValueError(msg)
    source_rows = source_rows or rows
    if not (0 <= split < rows and (split == 0) == (second == 0)):
        msg = f"split {split} needs 0 < k < N and a second part, or k = 0 and none"
        raise ValueError(msg)
    if fill not in {FILL_SPRITE, FILL_TABLE} or (fill == FILL_TABLE and row_map):
        msg = f"fill {fill}: 0 (sprite) or 1 (row table, no row map)"
        raise ValueError(msg)
    if (source_rows != rows) != bool(row_map) and fill == FILL_SPRITE:
        msg = f"{source_rows} sprite rows for N = {rows} need a row map, and only then"
        raise ValueError(msg)
    out = bytes((mode, rows)) + stride.to_bytes(2, "big")
    out += b"".join(w.to_bytes(4, "big") for w in (*words, column_map))
    out += bytes((split, fill)) + source_rows.to_bytes(2, "big")
    return out + second.to_bytes(4, "big") + row_map.to_bytes(4, "big")


def paint_column(  # noqa: PLR0913 - the block's fields
    rows: int,
    level: int,
    pixel: Callable[[int], int],
    *,
    split: int = 0,
    fill: int = FILL_SPRITE,
    row_map: Sequence[int] | None = None,
    table: Sequence[int] = (),
) -> list[tuple[int, int, int]]:
    """Host model of one painted column: ``(part, row in part, value)`` for r = 0..N-1.

    ``pixel(s)`` is the sprite's pixel in sprite row s at the level's column; part 0 is the
    buffer, part 1 the second part (rows from k on).
    """
    out = []
    for r in range(rows):
        part, row = (0, r) if not split or r < split else (1, r - split)
        if fill == FILL_TABLE:
            h = rows - 1 - r
            value = table[h] if h <= level else 0
        else:
            value = pixel(row_map[r] if row_map else r)
            value = 0 if value == KEY else value
        out.append((part, row, value))
    return out


def nearest(index: int, source: int, target: int) -> int:
    """The nearest-neighbour source index of ``index`` when ``source`` items become ``target``.

    ``round(index * (source - 1) / (target - 1))`` with halves rounded up, so the first and
    last items stay first and last.
    """
    return (2 * index * (source - 1) + target - 1) // (2 * (target - 1))


def sprite_rows(source: int, rows: int) -> list[int]:
    """Row map of a fill sprite from ``source`` rows to ``rows`` (the scope's rows).

    Row r of a sprite is scope row r, so the floor stays the floor and the top the top.
    """
    return [nearest(r, source, rows) for r in range(rows)]


def column_map(levels: int, columns: int) -> bytes:
    """One byte per level 0..levels-1: the sprite column (bar height) it draws."""
    return bytes(nearest(level, columns, levels) for level in range(levels))


def params_table(painter: Painter, states: int) -> bytes:
    """The painter's blocks in state-index order (the New indices: :func:`new_params`)."""
    return b"".join(
        painter_params(painter, state) if state < len(STATES) else new_params(painter, state)
        for state in range(states)
    )


def entry_asm(params: int) -> str:
    """SH-2A source that replaces a stock painter's entry: r1 = its blocks, then jump.

    It must start on a 4-byte boundary (the assembler places the literals assuming so); an
    entry at 2 mod 4 gets a ``nop`` first, as its own patch.
    """
    return "\n".join(
        (
            "\tmov.l 1f,r1",
            "\tmov.l 2f,r0",
            "\tjmp @r0",
            "\tnop",
            f"1:\t.long 0x{params:08X}",
            f"2:\t.long 0x{PAINT:08X}",
            "",
        )
    )


def paint_asm() -> str:
    """SH-2A source of our painter (our own code), linked at :data:`PAINT`.

    Called with r1 = the painter's state-1 block, r4 = the level bytes and r5 = the
    column index. It reads the level, asks 0x0C019D02 for frame 0x21 to pick the sprite
    (menu 117 colour). A block whose mode is not :data:`ALWAYS` returns at once, painting
    nothing, unless the frame record exists and its byte 0 bit 6 shows the block's scope
    mode (1 = WATER FALL, bit set; 2 = SPECTRUM, bit clear). It then resets the column
    variable when the index is not positive or the column has reached 299, sets the level
    variable to floor(N v / 255) - 1 clamped to 0..N-1, paints one column of N rows (the
    colour key 0xF81F becomes 0), and paints a second column when the index is odd and the
    column has not reached 299.
    """
    return "\n".join(
        (
            "\tmovmu.l r8,@-r15",
            "\tsts.l macl,@-r15",
            "\tsts.l mach,@-r15",
            "\tmov r1,r14",
            "\tmov r5,r13",
            "\tmov r5,r0",
            "\tmov.b @(r0,r4),r8",
            "\textu.b r8,r8",
            *index_asm("r1", "r2", "85"),
            f"\tmov #{PARAMS_SIZE},r0",
            "\tmulr r0,r1",
            "\tadd r1,r14",
            "\tmov #33,r4",
            "\tmov.l 92f,r3",
            "\tjsr/n @r3",
            "\tsts fpscr,r2",
            "\tmov.l 93f,r1",
            "\tand r1,r2",
            "\tlds r2,fpscr",
            "\tmov.b @r14,r1",
            "\ttst r1,r1",
            "\tbt 12f",
            "\ttst r0,r0",
            "\tbt 9f",
            "\tmov.b @r0,r2",
            "\tshlr2 r2",
            "\tshlr2 r2",
            "\tshlr2 r2",
            "\tmov #1,r3",
            "\tand r3,r2",
            "\tmov #2,r3",
            "\tsub r1,r3",
            "\tcmp/eq r3,r2",
            "\tbf 9f",
            "12:\tmov.l @(16,r14),r12",
            "\ttst r0,r0",
            "\tbt 2f",
            "\tmov.b @(15,r0),r0",
            "\textu.b r0,r0",
            "\tshlr2 r0",
            "\tshlr2 r0",
            "\tadd #-1,r0",
            "\tmov #6,r1",
            "\tcmp/hs r1,r0",
            "\tbt 2f",
            "\tshll2 r0",
            "\tadd #20,r0",
            "\tmov.l @(r0,r14),r12",
            "2:\tmov.l @(8,r14),r9",
            "\tcmp/pl r13",
            "\tbf 3f",
            "\tmov.l @r9,r1",
            f"\tmovi20 #{COLUMNS},r2",
            "\tcmp/ge r2,r1",
            "\tbf 4f",
            "3:\tmov r14,r1",
            "\tadd #49,r1",
            "\tmov.b @r1,r1",
            "\tdt r1",
            "\tbf 31f",
            "\tmov.l 95f,r1",
            "\tjsr/n @r1",
            "31:\tmov #0,r1",
            "\tmov.l r1,@r9",
            "4:\tmov.b @(1,r14),r0",
            "\textu.b r0,r0",
            "\tmov r0,r10",
            "\tmov r8,r2",
            "\tmulr r0,r2",
            "\tmov.l 94f,r6",
            "\tdmuls.l r2,r6",
            "\tsts mach,r6",
            "\tadd r2,r6",
            "\tmov #-7,r7",
            "\tshad r7,r6",
            "\tadd #-1,r6",
            "\tcmp/ge r10,r6",
            "\tbf 5f",
            "\tmov r10,r6",
            "\tadd #-1,r6",
            "5:\tcmp/pz r6",
            "\tbt 6f",
            "\tmov #0,r6",
            "6:\tmov.l @(12,r14),r1",
            "\tmov.l r6,@r1",
            "\tmov.l @(44,r14),r0",
            "\ttst r0,r0",
            "\tbt 7f",
            "\tmov.b @(r0,r6),r6",
            "\textu.b r6,r6",
            "7:\tshll r6",
            "\tadd r6,r12",
            "\tmov.w @(2,r14),r0",
            "\tshll r0",
            "\tmov r0,r11",
            "\tmov.l @(4,r14),r8",
            "\tbsr 8f",
            "\tnop",
            "\tmov.l @r9,r1",
            f"\tmovi20 #{COLUMNS},r2",
            "\tcmp/ge r2,r1",
            "\tbt 9f",
            "\tmov r13,r0",
            "\ttst #1,r0",
            "\tbt 9f",
            "\tbsr 8f",
            "\tnop",
            "9:\tlds.l @r15+,mach",
            "\tlds.l @r15+,macl",
            "\tmovmu.l @r15+,r8",
            "\trts/n",
            "8:\tmov.l @r9,r1",
            "\tshll r1",
            "\tadd r8,r1",
            "\tmov r14,r7",
            "\tadd #48,r7",
            "\tmov.w @r7,r7",
            "\ttst r7,r7",
            "\tbf 20f",
            "\tmov.l @(56,r14),r7",
            "\ttst r7,r7",
            "\tbf 20f",
            "\tmov r12,r2",
            "\tmov r10,r3",
            "\tmovi20 #0xF81F,r4",
            "\tmovi20 #598,r5",
            "10:\tmov.w @r2,r0",
            "\textu.w r0,r0",
            "\tcmp/eq r4,r0",
            "\tbf 11f",
            "\tmov #0,r0",
            "11:\tmov.w r0,@r1",
            "\tadd r11,r2",
            "\tdt r3",
            "\tbf/s 10b",
            "\tadd r5,r1",
            "19:\tmov.l @r9,r1",
            "\tadd #1,r1",
            "\trts",
            "\tmov.l r1,@r9",
            *split_asm(),
            "\t.align 2",
            "92:\t.long 0x0C019D02",
            "93:\t.long 0xFFE7FFFF",
            "94:\t.long 0x80808081",
            f"95:\t.long 0x{SWEEP:08X}",
            *index_literals(),
            "",
        )
    )


def split_asm() -> tuple[str, ...]:
    """The painter's general column (S3a, §15.2): split, row map and fill mode.

    Entered from the column subroutine with r1 = buffer + 2X, r12 = the sprite at its
    column, r11 = 2 x stride, r10 = N, r9 = &X, r14 = the block; ends at label 19 (the
    column advance). Logical row r (0 = top) goes to buffer + 598 r below the split k and
    to second + 2X + 598 (r - k) from it. Fill 0 reads sprite row ``row_map[r]`` (r without
    a map), the colour key 0xF81F as 0; fill 1 writes table[h] with h = N - 1 - r when
    h <= the level, else 0 (the table is the default-sprite word). Uses r0-r7.
    """
    return (
        "20:\tmov #0,r3",
        "\tmov r1,r6",
        "21:\tmov r14,r7",
        "\tadd #48,r7",
        "\tmov.b @r7,r7",
        "\textu.b r7,r7",
        "\ttst r7,r7",
        "\tbt 22f",
        "\tcmp/eq r3,r7",
        "\tbf 22f",
        "\tmov.l @(52,r14),r6",
        "\tmov.l @r9,r0",
        "\tshll r0",
        "\tadd r0,r6",
        "22:\tmov r14,r7",
        "\tadd #49,r7",
        "\tmov.b @r7,r7",
        "\ttst r7,r7",
        "\tbf 25f",
        "\tmov.l @(56,r14),r7",
        "\tmov r3,r0",
        "\ttst r7,r7",
        "\tbt 23f",
        "\tmov.b @(r0,r7),r0",
        "\textu.b r0,r0",
        "23:\tmov r11,r7",
        "\tmulr r0,r7",
        "\tadd r12,r7",
        "\tmov.w @r7,r0",
        "\textu.w r0,r0",
        "\tmovi20 #0xF81F,r7",
        "\tcmp/eq r7,r0",
        "\tbf 26f",
        "\tbra 26f",
        "\tmov #0,r0",
        "25:\tmov r10,r7",
        "\tadd #-1,r7",
        "\tsub r3,r7",
        "\tmov.l @(12,r14),r0",
        "\tmov.l @r0,r0",
        "\tcmp/gt r0,r7",
        "\tbt/s 26f",
        "\tmov #0,r0",
        "\tmov.l @(16,r14),r0",
        "\tshll r7",
        "\tadd r7,r0",
        "\tmov.w @r0,r0",
        "26:\tmov.w r0,@r6",
        f"\tmovi20 #{ROW_BYTES},r7",
        "\tadd r7,r6",
        "\tadd #1,r3",
        "\tcmp/ge r10,r3",
        "\tbf 21b",
        "\tbra 19b",
        "\tnop",
    )


# --- The engine's waterfall scroll (S2b piece b2b) --------------------------------------
#
# The waterfall line painter 0x0C015E98 scrolls the waterfall buffer down one row (when its
# index is not positive) by calling the copy routine 0x0C01DEFC once per row, bottom-up,
# for wf_h - 1 = 28 rows, through the literal-pool word 0x0C016004. tft-waterfall patches
# this routine's level code and palette literals, so the engine does not replace it: it
# points that one word at :func:`scroll_asm`, which passes every call through for the stock
# height and, for another height, does the whole scroll on the first call and skips the
# rest (layout_state2.md §9).

#: The scroll hook: in the pad up to S3a; from S3b in the freed tail, after the painter.
SCROLL: Final = 0x0C0B3200
COPY: Final = 0x0C01DEFC
COPY_LITERAL: Final = 0x0C016004
LINE_PAINTER: Final = 0x0C015E98
#: Return address of the line painter's only copy call (``jsr/n`` at 0x0C015F76).
COPY_RETURN: Final = 0x0C015F78
WATERFALL_BUFFER: Final = 0x0C3146B8
ROW_BYTES: Final = 598
STOCK_WATERFALL_ROWS: Final = 29
#: Rows of A + B together (A = 29 rows, then B): the most a waterfall's top part can use.
AB_ROWS: Final = 58


def scroll_record(rows: int, split: int = 0, tail: int = 0, *, gated: bool = False) -> bytes:
    """One state's scroll record (§15.2): W (u16), the split k (u8), the gate (u8), Q (u32).

    Logical waterfall row j is A + 598 j below k and Q + 598 (j - k) from k (k = 0: all in
    A). The stock height with no split passes every copy through. W = 0 never scrolls (a
    state that shows no waterfall, S3b). A gated record scrolls only while the scope shows
    WATER FALL mode (frame-0x21 record byte 0 bit 6), so an auto state whose SPECTRUM mode
    uses A + B for its spectrum (states 3 and 4) does not move those rows.

    Raises:
        ValueError: k is not below W, the split and the tail disagree, the top part does
            not fit A + B (58 rows), or a split or gated waterfall has the stock height.
    """
    if not rows and (split or tail or gated):
        msg = "a state that never scrolls has no split, tail or gate"
        raise ValueError(msg)
    if rows and not (
        0 <= split < rows and (split == 0) == (tail == 0) and (split or rows) <= AB_ROWS
    ):
        msg = f"waterfall {rows} rows split at {split}: need k < W, k <= 58, a tail iff k > 0"
        raise ValueError(msg)
    if (split or gated) and rows == STOCK_WATERFALL_ROWS:
        msg = "a split or gated waterfall cannot have the stock height (it would pass through)"
        raise ValueError(msg)
    head = rows.to_bytes(2, "big") + bytes((split, int(gated)))
    return head + tail.to_bytes(4, "big")


def scroll_moves(rows: int, split: int = 0, tail: int = 0) -> list[tuple[int, int]]:
    """Host model of one scroll: the (dst, src) row copies, in order, for W rows.

    Logical rows W - 2 down to 0 move one row down; W <= 1 moves nothing.
    """

    def row(j: int) -> int:
        return (
            WATERFALL_BUFFER + ROW_BYTES * j
            if not split or j < split
            else tail + ROW_BYTES * (j - split)
        )

    return [(row(j + 1), row(j)) for j in range(rows - 2, -1, -1)]


def scroll_plan(state: int) -> bytes:
    """State index ``state``'s scroll record (§15).

    States 1 and 2 as c2; state 3 its 52 rows in A + B, gated; state 4 74 rows split at 58
    with the tail in C rows 29-44, gated; a forced-SPECTRUM state (5) never scrolls.
    """
    layout = STATES[state]
    if PATHS[state] == PATH_SPECTRUM:
        return scroll_record(0)
    if layout.meter_style != HIDDEN:
        return scroll_record(layout.wf_h)
    if layout.wf_h <= AB_ROWS:
        return scroll_record(layout.wf_h, gated=True)
    return scroll_record(layout.wf_h, AB_ROWS, WATERFALL_TAIL, gated=True)


def scroll_rows(states: int) -> bytes:
    """The scroll hook's table: each state index's record, in order."""
    return b"".join(
        scroll_plan(state) if state < len(STATES) else new_scroll(state) for state in range(states)
    )


def scroll_asm(rows_table: int) -> str:
    """SH-2A source of the scroll hook (our own code), linked at :data:`SCROLL`.

    Entered instead of the copy routine with r4 = dst, r5 = src, r6 = length. For the
    stock height it uses only r3 and r7 (r3 = the copy routine, as the caller left it; the
    copy routine writes r7 before reading it) and jumps to the copy routine. For another
    height it recognises the line painter's call (PR, length 598, src = dst - 598, dst a
    row of the buffer): on the first, bottom call (dst = row 28) it moves logical rows
    W-2 down to 0 one row down, bottom-up like stock, each row in A below the split k and
    in the tail Q from k (S3a), so the join loses nothing; later calls return at once.
    W <= 1 (the count is tested before the loop), or a gated record while frame 0x21 is
    missing or shows SPECTRUM mode, moves nothing (S3b). Anything else goes to the copy
    routine. The state is the engine's index
    (:func:`index_asm`, transmit included).
    """
    first = (STOCK_WATERFALL_ROWS - 1) * ROW_BYTES
    return "\n".join(
        (
            *index_asm("r3", "r7", "85"),
            "\tshll2 r3",
            "\tshll r3",
            "\tmov.l 92f,r7",
            "\tadd r7,r3",
            "\tmov.w @r3,r7",
            f"\tadd #-{STOCK_WATERFALL_ROWS},r7",
            "\ttst r7,r7",
            "\tbf 2f",
            "9:\tmov.l 94f,r3",
            "\tjmp @r3",
            "\tnop",
            "2:\tsts pr,r7",
            "\tmov.l 95f,r0",
            "\tcmp/eq r0,r7",
            "\tbf 9b",
            f"\tmovi20 #{ROW_BYTES},r0",
            "\tcmp/eq r0,r6",
            "\tbf 9b",
            "\tmov r4,r7",
            "\tsub r5,r7",
            "\tcmp/eq r0,r7",
            "\tbf 9b",
            "\tmov.l 93f,r1",
            "\tmov r4,r2",
            "\tsub r1,r2",
            f"\tmovi20 #{first},r0",
            "\tcmp/eq r0,r2",
            "\tbt 3f",
            "\tcmp/hs r0,r2",
            "\tbt 9b",
            "\ttst r2,r2",
            "\tbt 9b",
            "\trts",
            "\tnop",
            "3:\tmovmu.l r10,@-r15",
            "\tmov r3,r10",
            "\tmov.w @r10,r14",
            "\tadd #-2,r14",
            "\tcmp/pz r14",
            "\tbf 28f",
            "\tmov.b @(3,r10),r0",
            "\ttst r0,r0",
            "\tbt 27f",
            "\tmov #33,r4",
            "\tmov.l 96f,r3",
            "\tjsr/n @r3",
            "\tsts fpscr,r2",
            "\tmov.l 97f,r1",
            "\tand r1,r2",
            "\tlds r2,fpscr",
            "\ttst r0,r0",
            "\tbt 28f",
            "\tmov.b @r0,r0",
            "\ttst #64,r0",
            "\tbt 28f",
            "27:\tmov.b @(2,r10),r0",
            "\textu.b r0,r11",
            "\tmov.l @(4,r10),r12",
            "\tmov.l 93f,r13",
            "4:\tmov r14,r0",
            "\tbsr 5f",
            "\tnop",
            "\tmov r10,r5",
            "\tmov r14,r0",
            "\tadd #1,r0",
            "\tbsr 5f",
            "\tnop",
            "\tmov r10,r4",
            f"\tmovi20 #{ROW_BYTES},r6",
            "\tmov.l 94f,r3",
            "\tjsr/n @r3",
            "\tadd #-1,r14",
            "\tcmp/pz r14",
            "\tbt 4b",
            "28:\tmovmu.l @r15+,r10",
            "\trts/n",
            "5:\ttst r11,r11",
            "\tbt 6f",
            "\tcmp/hs r11,r0",
            "\tbf 6f",
            "\tsub r11,r0",
            f"\tmovi20 #{ROW_BYTES},r10",
            "\tmulr r0,r10",
            "\trts",
            "\tadd r12,r10",
            f"6:\tmovi20 #{ROW_BYTES},r10",
            "\tmulr r0,r10",
            "\trts",
            "\tadd r13,r10",
            "\t.align 2",
            f"92:\t.long 0x{rows_table:08X}",
            f"93:\t.long 0x{WATERFALL_BUFFER:08X}",
            f"94:\t.long 0x{COPY:08X}",
            f"95:\t.long 0x{COPY_RETURN:08X}",
            "96:\t.long 0x0C019D02",
            "97:\t.long 0xFFE7FFFF",
            *index_literals(),
            "",
        )
    )


# ------------------------------------------------------------------ 5-lite: the path byte

#: Per-state scope path (``layout_state2.md`` §15.2): follow record byte 0 bit 6 as stock,
#: force the WATER FALL path, or force the SPECTRUM path.
PATH_AUTO, PATH_WATERFALL, PATH_SPECTRUM = 0, 1, 2
#: The stock mode test this replaces in place: ``mov.b @r4,r6`` ... ``bra 0x0C01597A; nop``.
FORCE: Final = 0x0C015850
FORCE_STOCK: Final = bytes.fromhex("6640626c622c872e8901a08e0009")
#: The literal-pool word the stub loads: the blit's address, which b1 points at :data:`HOOK`.
FORCE_POOL: Final = 0x0C015AB0
#: The stock WATER FALL and SPECTRUM paths of the scope blit routine 0x0C01584C.
WATERFALL_PATH: Final = 0x0C01585E
SPECTRUM_PATH: Final = 0x0C01597A
#: The path routine sits 128 bytes below :data:`HOOK`, so the stub reaches it with one ``add``.
PATH_CODE: Final = HOOK - 128
#: Next-state table (S1 reads entry s + 1 after the state byte) and path table (entry s + 8).
WRAP_TABLE: Final = STATE_BYTE + 1
PATH_TABLE: Final = STATE_BYTE + 8
#: State bytes a tap can reach (state byte 4 = state 5).
STATE_BYTES: Final = 5


def wrap_table(cycle: Sequence[int]) -> bytes:
    """S1's next-state table for a tap cycle of state bytes, e.g. ``(0, 4)`` for 1 <-> 5.

    A state byte outside the cycle goes back to state 1.

    Raises:
        ValueError: the cycle does not start at state 1 (byte 0) or names an unknown state.
    """
    if not cycle or cycle[0] != 0 or not all(0 <= s < STATE_BYTES for s in cycle):
        msg = f"cycle {tuple(cycle)} must start at 0 and use state bytes 0-{STATE_BYTES - 1}"
        raise ValueError(msg)
    table = [0] * STATE_BYTES
    for here, after in zip(cycle, (*cycle[1:], cycle[0]), strict=True):
        table[here] = after
    return bytes(table)


def path_table(paths: Sequence[int]) -> bytes:
    """One path byte per state byte 0-4 (:data:`PATH_AUTO` and so on)."""
    if len(paths) != STATE_BYTES or not all(PATH_AUTO <= p <= PATH_SPECTRUM for p in paths):
        msg = f"need {STATE_BYTES} paths, each {PATH_AUTO}-{PATH_SPECTRUM}"
        raise ValueError(msg)
    return bytes(paths)


def force_asm() -> str:
    """The 14 bytes at :data:`FORCE` (our code): ask the path routine, then take a stock path.

    The pool word :data:`FORCE_POOL` holds :data:`HOOK` once b1 is applied, and 128 below it is
    :data:`PATH_CODE`. ``bt`` lands on the WATER FALL path, the fall-through ``bra`` on the
    SPECTRUM path; its delay slot and the last halfword are ``nop``.
    """
    return "\n".join(
        (
            f"\tmov.l .+{FORCE_POOL - FORCE:#x},r3",
            "\tadd #-128,r3",
            "\tjsr/n @r3",
            "\tbt 1f",
            f"\tbra .+{SPECTRUM_PATH - (FORCE + 8):#x}",
            "\tnop",
            "\tnop",
            "1:",
        )
    )


def path_asm() -> str:
    """The path routine at :data:`PATH_CODE` (our code): T = 1 for the WATER FALL path.

    Entered with r3 = :data:`PATH_CODE` and r4 = the frame-0x21 record, as the stock test had
    it. Under NEW (bit 3 of :data:`SCOPE_RECORD`, the record's byte 0) the sub-state picks
    the path: SPECTRUM for state byte :data:`NEW_SPECTRUM_BYTE`, WATER FALL for any other
    (§7.13, the mode bit is ignored).
    Otherwise it reads the path byte of the current state: auto takes record byte 0 bit 6,
    as stock does; 1 forces WATER FALL; anything else forces SPECTRUM. It changes only r0,
    r3 and T.
    """
    return "\n".join(
        (
            f"\tadd #{STATE_BYTE - PATH_CODE},r3",
            "\tmov.l 9f,r0",
            "\tmov.b @r0,r0",
            f"\ttst #{1 << STYLE_NEW_BIT},r0",
            "\tbt 2f",
            "\tmov.b @r3,r0",
            f"\tcmp/eq #{NEW_SPECTRUM_BYTE},r0",
            "\tmovt r0",
            "\ttst r0,r0",
            "\trts/n",
            "2:",
            "\tmov.b @r3,r0",
            f"\tadd #{PATH_TABLE - STATE_BYTE},r0",
            "\tmov.b @(r0,r3),r0",
            "\ttst r0,r0",
            "\tbt 1f",
            f"\tcmp/eq #{PATH_WATERFALL},r0",
            "\trts/n",
            "1:\tmov.b @r4,r0",
            "\tbld #6,r0",
            "\trts/n",
            "\t.align 2",
            f"9:\t.long 0x{SCOPE_RECORD:08X}",
            "",
        )
    )


# ------------------------------------------------------------- piece c2: state 2 is live

#: The engine's state count (PR 3b): Classic's five states, then the New layout's SPLIT and
#: SPECTRUM ONLY (:data:`NEW_SPLIT`, :data:`NEW_SPECTRUM`). A Classic state byte of 5 or more
#: is state 1; transmitting, :func:`state_map` sends states 3-5 to the records' ``tx_layout``.
ENGINE_STATES: Final = 7


#: The tap cycle 1 -> 2 -> 3 -> 4 -> 5 -> 1 (state bytes) and each state byte's path.
CYCLE: Final = (0, 1, 2, 3, 4)
PATHS: Final = (PATH_AUTO, PATH_AUTO, PATH_AUTO, PATH_AUTO, PATH_SPECTRUM)
#: The bar-zone clear: the meter routine calls the rectangle routine 0x0C03740C (r4 = the
#: rectangle, r5 = x0, r6 = top, r7 = x1, @r15 = bottom) through the literal-pool word
#: 0x0C015348, whose two loads are both followed by ``jsr/n`` (0x0C015148, 0x0C0151AE).
RECT: Final = 0x0C03740C
RECT_LITERAL: Final = 0x0C015348
#: Return address of the bar-zone clear's call (``jsr/n`` at 0x0C01514A).
RECT_RETURN: Final = 0x0C01514C
#: A hidden meter's bar-zone clear (S3b): the routine still sets a clip from the rectangle
#: and fills it (0x0C0287BC, 0x0C0288B0, 0x0C025B1C), so the rectangle moves to row 205
#: alone (top = bottom = 205: both far edges are inclusive, §18), which 0x0C00AC28 clears on
#: every redraw anyway. Row 206 is the soft-key bar's top row and is not touched.
HIDDEN_BAR_ROWS: Final = (205, 205)
#: S3b's split parts (§15): the SPECTRUM path's top part is A + B rows 1-45 (A row 0 is the
#: line painter's), its bottom part C rows 0-58; state 4's waterfall tail is C rows 29-44.
SPECTRUM_TOP: Final = 45
SPECTRUM_TOP_BUFFER: Final = BUFFER_A + ROW_BYTES
WATERFALL_TAIL: Final = BUFFER_C + STATES[3].spec_h * ROW_BYTES
#: Our tables and the rectangle hook live in the frame block's freed tail (a ``[[section]]``
#: after the derived images, read only). Each table's address follows from the sizes.
TAIL: Final = 0x0C0B2000
RECT_HOOK: Final = TAIL
#: The tap routine (PR 3b), in the tail the engine data left.
TAP: Final = TAIL + 0xA0
#: The engine's data (PR 3b, seven states): Classic's reserve in the freed frame block,
#: 0x0C0C8B9C-0x0C0CBFFF (``layout_state2.md`` §20).
ENGINE_DATA: Final = 0x0C0C8B9C
ENGINE_DATA_END: Final = 0x0C0CC000
HOOK_TABLE: Final = ENGINE_DATA
HOOK_TABLE_SIZE: Final = len(BLIT_CALLS) * hook_entry_size(ENGINE_STATES) + 4
STATE_MAP: Final = HOOK_TABLE + HOOK_TABLE_SIZE
CELL_MAP: Final = STATE_MAP + 4 * MAP_STRIDE
#: The derived cells state 2 draws instead of the stock images (``scope-layout-s2.toml``).
DERIVED_CELLS: Final = {
    136: 0x0C09E9DC,
    137: 0x0C09F528,
    138: 0x0C0A05DC,
    139: 0x0C0A15D4,
    140: 0x0C0A2724,
    141: 0x0C0A3924,
    126: 0x0C0A4790,
    129: 0x0C0A4934,
    134: 0x0C0A5400,
    135: 0x0C0A55A4,
    142: 0x0C0A6070,
    143: 0x0C0A6214,
    144: 0x0C0A6CE0,
    131: 0x0C0A6E08,
    124: 0x0C0A6FB4,
    825: 0x0C0A7F8C,
    826: 0x0C0A8B74,
    827: 0x0C0A975C,
    828: 0x0C0AA340,
    829: 0x0C0AAF28,
    830: 0x0C0ABB10,
    831: 0x0C0AC6F8,
    832: 0x0C0AD2E0,
    159: 0x0C0ADEC8,
}
#: S3b's derived cells: the 106-row WATER FALL frames of states 3 and 4, and what states
#: 3-5 share: box 124 at 118 rows (state 2's), the 106-row SPECTRUM frame and the 104-row
#: centre lines.
S3_FRAMES: Final = {
    825: 0x0C0B3800,
    826: 0x0C0B4CDC,
    827: 0x0C0B61B8,
    828: 0x0C0B7690,
    829: 0x0C0B8B6C,
    830: 0x0C0BA048,
    831: 0x0C0BB524,
    832: 0x0C0BCA00,
}
S4_FRAMES: Final = {
    825: 0x0C0BDEDC,
    826: 0x0C0BF01C,
    827: 0x0C0C015C,
    828: 0x0C0C1298,
    829: 0x0C0C23D8,
    830: 0x0C0C3518,
    831: 0x0C0C4658,
    832: 0x0C0C5798,
}
FULL_CELLS: Final = {124: DERIVED_CELLS[124], 159: 0x0C0C68D8, 152: 0x0C0C8684, 167: 0x0C0C8910}
CELL_MAP_SIZE: Final = 8 * len(DERIVED_CELLS) + 4
#: State 3's map is its frames, then the shared cells; state 5's is that shared suffix.
CELL_MAP_3: Final = CELL_MAP + CELL_MAP_SIZE
CELL_MAP_5: Final = CELL_MAP_3 + 8 * len(S3_FRAMES)
CELL_MAP_4: Final = CELL_MAP_5 + 8 * len(FULL_CELLS) + 4
CELL_MAPS: Final = (0, CELL_MAP, CELL_MAP_3, CELL_MAP_4, CELL_MAP_5)
BLOCKS_C2: Final = CELL_MAP_4 + 8 * (len(S4_FRAMES) + len(FULL_CELLS)) + 4
BLOCKS_SIZE: Final = PARAMS_SIZE * ENGINE_STATES
#: The extra-blit records (kind 3): states 3-5's SPECTRUM top part, state 4's tail.
EXTRA_SPECTRUM: Final = BLOCKS_C2 + len(PAINTERS) * BLOCKS_SIZE
EXTRA_WATERFALL: Final = EXTRA_SPECTRUM + 16
SCROLL_ROWS: Final = EXTRA_WATERFALL + 16
RECT_TABLE: Final = SCROLL_ROWS + 8 * ENGINE_STATES
#: The New layout's two extra-blit records (PR 3b): SPLIT's waterfall tail, SPECTRUM ONLY's
#: bottom part.
NEW_EXTRA_SPLIT: Final = RECT_TABLE + 4 * ENGINE_STATES
NEW_EXTRA_ONLY: Final = NEW_EXTRA_SPLIT + 16
#: The New indices' cell maps (the two centre marker lines at each sub-state's height).
NEW_CELL_MAP_SPLIT: Final = NEW_EXTRA_ONLY + 16
NEW_CELL_MAP_ONLY: Final = NEW_CELL_MAP_SPLIT + 8 * 2 + 4
#: Byte tables (column and row maps), each padded to 4 bytes: state 2's column map (20
#: levels -> 29 columns), state 3's WATER FALL maps (51 rows from 29), states 3-5's
#: SPECTRUM maps (104 rows from 59).
COLUMN_MAP: Final = NEW_CELL_MAP_ONLY + 8 * 2 + 4
WF3_COLUMNS: Final = COLUMN_MAP + 20
WF3_ROWS: Final = WF3_COLUMNS + 52
FULL_COLUMNS: Final = WF3_ROWS + 52
FULL_ROWS: Final = FULL_COLUMNS + 104
TAIL_END: Final = FULL_ROWS + 104
#: The tap areas follow the byte tables (seven u16 pairs).
TOUCH_AREAS: Final = TAIL_END


def byte_tables() -> bytes:
    """The column and row maps, each padded to a multiple of 4 bytes."""
    tables = (
        column_map(STATES[1].spec_h, PAINTERS[1].rows),
        column_map(STATES[2].spec_h, PAINTERS[1].rows),
        bytes(sprite_rows(PAINTERS[1].rows, STATES[2].spec_h)),
        column_map(STATES[2].full_h, PAINTERS[0].rows),
        bytes(sprite_rows(PAINTERS[0].rows, STATES[2].full_h)),
    )
    return b"".join(t + bytes(-len(t) % 4) for t in tables)


def extra_records() -> bytes:
    """The two extra-blit records (§15.2): SPECTRUM top part, then state 4's tail."""
    s3, s4 = STATES[2], STATES[3]
    top = extra_record(BUFFER_C, WATERFALL_CELL, s3.full_y, SPECTRUM_TOP, SPECTRUM_TOP_BUFFER)
    tail_rows = s4.wf_h - AB_ROWS
    tail = extra_record(BUFFER_A, SPECTRUM_CELL, s4.wf_y + AB_ROWS, tail_rows, WATERFALL_TAIL)
    return top + tail


def rect_table(states: int) -> bytes:
    """Per state index the bar-zone clear's top and bottom (u16 each), from the meter style.

    A hidden meter's clear goes to :data:`HIDDEN_BAR_ROWS`.
    """
    out = bytearray()
    for layout in (STATES[state if state < len(STATES) else 0] for state in range(states)):
        if layout.meter_style == HIDDEN:
            top, bottom = HIDDEN_BAR_ROWS
        else:
            sites = meter_style_sites(*STYLE_DROPS[layout.meter_style])
            top, bottom = (sites[a] for a in BAR_CLEAR_SITES)
        out += top.to_bytes(2, "big") + bottom.to_bytes(2, "big")
    return bytes(out)


def rect_asm(table: int) -> str:
    """SH-2A source of the rectangle hook (our code), linked at :data:`RECT_HOOK`.

    The literal-pool word :data:`RECT_LITERAL` points here. For the bar-zone clear (PR =
    :data:`RECT_RETURN`) in a state other than 1 (rule P0 applies) it writes the state's top
    into r6 and its bottom into @r15; every call then goes to 0x0C03740C, which reads none
    of r1-r3 before writing them. It never moves r15.
    """
    return "\n".join(
        (
            "\tsts pr,r1",
            "\tmov.l 91f,r2",
            "\tcmp/eq r1,r2",
            "\tbf 9f",
            *state_asm(),
            "\ttst r2,r2",
            "\tbt 9f",
            "\tshll2 r2",
            "\tmov.l 95f,r1",
            "\tadd r2,r1",
            "\tmov.w @r1+,r6",
            "\tmov.w @r1,r2",
            "\tmov.l r2,@r15",
            "9:\tmov.l 94f,r3",
            "\tjmp @r3",
            "\tnop",
            "\t.align 2",
            f"91:\t.long 0x{RECT_RETURN:08X}",
            f"93:\t.long 0x{FRAME_ID:08X}",
            f"94:\t.long 0x{RECT:08X}",
            f"95:\t.long 0x{table:08X}",
            *index_literals(),
            "",
        )
    )


#: The stock hit test 0x0C01D9F0 (S3b's tap areas). At 0x0C01DA20 it points r6 at the
#: current screen's table (:data:`TOUCH_TABLES` + 408 x the screen word at
#: :data:`SCREEN_WORD`) before it scans the entries; 20 bytes there call :func:`touch_asm`.
HIT_HOOK: Final = 0x0C01DA20
HIT_RESUME: Final = 0x0C01DA34
TOUCH_TABLES: Final = 0x0C258E50
SCREEN_WORD: Final = 0x0C37FED4
SCREEN_STRIDE: Final = 408
#: Table 0's entry count and S1's entry 4 (code 0xF0, x, y, w, h as u16).
TOUCH_COUNT: Final = TOUCH_TABLES + 4
TOUCH_ENTRY: Final = TOUCH_TABLES + 8 + 4 * 10
S1_ENTRIES: Final = 5
#: The tap-area routine and its table, after the engine tables in the freed tail.
TOUCH: Final = 0x0C0B2B80


def touch_areas(layouts: Sequence[Layout] = STATES, states: int = ENGINE_STATES) -> bytes:
    """Per engine index: the tap area's (y, h) as u16.

    A state that shows the meter keeps stock's area (S1's entry, y 137-197, maintainer
    decision 2026-12-03); a full-screen state (hidden meter) takes its own frame
    (``touch_y``, ``touch_h``), as do the New indices (:data:`NEW_STATES`).
    """
    stock = layouts[0]
    out = b""
    every = (*layouts, *NEW_STATES)
    for lay in (every[s] if s < len(every) else stock for s in range(states)):
        area = lay if lay.meter_style == HIDDEN else stock
        out += area.touch_y.to_bytes(2, "big") + area.touch_h.to_bytes(2, "big")
    return out


def hit_hook_asm() -> str:
    """The 20 bytes at :data:`HIT_HOOK`.

    They save PR (the hit test is a leaf), call :data:`TOUCH`, restore PR and resume at
    :data:`HIT_RESUME` with the stock registers.
    """
    return "\n".join(
        (
            "\tsts.l pr,@-r15",
            "\tmov.l 9f,r1",
            "\tjsr/n @r1",
            "\tlds.l @r15+,pr",
            f"\tbra .+0x{HIT_RESUME - HIT_HOOK - 8:X}",
            "\tnop",
            "\t.align 2",
            f"9:\t.long 0x{TOUCH:08X}",
            "\tnop",
            "\tnop",
            "",
        )
    )


def touch_asm(areas: int) -> str:
    """SH-2A source of the tap-area routine (our code), linked at :data:`TOUCH`.

    When table 0 has S1's five entries, or the New layout's nine (:func:`tiles_asm`), it
    writes entry 4's y and h: the area of the engine's state index (transmit included,
    :func:`index_asm`) on the scope screens (frame ID 0x20 or 0x21, rule P0), else stock's
    (index 0). Before that it calls :data:`TILES` with the index, which adds or removes the
    New layout's four tile entries. It then sets r0, r1, r2, r5, r6 and r7 exactly as the
    stock instructions it replaces, and keeps r3, r4 and r8-r15.
    """
    return "\n".join(
        (
            "\tmov.l r3,@-r15",
            "\tmov.l 92f,r1",
            "\tmov.l @r1,r0",
            f"\tcmp/eq #{S1_ENTRIES},r0",
            "\tbt 0f",
            f"\tcmp/eq #{NEW_ENTRIES},r0",
            "\tbf 8f",
            "0:\tmov #0,r2",
            "\tmov.l 93f,r1",
            "\tmov.b @r1,r0",
            "\tcmp/eq #0x20,r0",
            "\tbt 1f",
            "\tcmp/eq #0x21,r0",
            "\tbf 2f",
            "1:",
            *index_asm("r2", "r3", "81"),
            "2:\tsts.l pr,@-r15",
            "\tmov.l 98f,r1",
            "\tjsr/n @r1",
            "\tlds.l @r15+,pr",
            "\tshll2 r2",
            "\tmov.l 95f,r1",
            "\tadd r2,r1",
            "\tmov.w @r1+,r0",
            "\tmov.w @r1,r3",
            "\tmov.l 94f,r1",
            "\tmov.w r0,@(4,r1)",
            "\tmov r3,r0",
            "\tmov.w r0,@(8,r1)",
            "8:\tmov.l @r15+,r3",
            "\tmov.l 96f,r1",
            "\tmov.l @r1,r7",
            "\tmov r7,r5",
            f"\tmovi20 #{SCREEN_STRIDE},r1",
            "\tmov r1,r0",
            "\tmov r5,r2",
            "\tmulr r0,r2",
            "\tmov.l 97f,r6",
            "\trts",
            "\tadd r2,r6",
            "\t.align 2",
            f"92:\t.long 0x{TOUCH_COUNT:08X}",
            f"93:\t.long 0x{FRAME_ID:08X}",
            f"94:\t.long 0x{TOUCH_ENTRY:08X}",
            f"95:\t.long 0x{areas:08X}",
            f"96:\t.long 0x{SCREEN_WORD:08X}",
            f"97:\t.long 0x{TOUCH_TABLES:08X}",
            f"98:\t.long 0x{TILES:08X}",
            *index_literals(),
            "",
        )
    )


# --- The New layout's tiles (PR 3c, scope_layouts.md §7.5 "Touch areas") -----------------
#
# Under NEW, table 0 grows from S1's five entries to nine: the four tiles follow the scope's
# entry 4. The codes are the MAIN ``tile-keys`` patch's touch codes 5-9 (new_layout.py
# ATT_CODE ... VOX_CODE); tile 4 sends 8 (SPLIT / RPT) or 9 (VOX) by the role it shows, from
# frame bytes 36 and 37 as new_layout.tiles(). Each entry is (code u8, 0, x, y, w, h u16),
# x = 1 + 79 i, y 52, w 78, h 27 (new_layout.touch_table; the model tests check that they
# agree). The TFT keeps frame bytes 1-81 at COMMON on receipt of frame 0x20 or 0x21
# (0x0C01A13C / 0x0C01A150 copy 81 bytes there) [verified].
NEW_ENTRIES: Final = S1_ENTRIES + 4
TILE_CODES: Final = (5, 6, 7, 8)
VOX_TILE_CODE: Final = 9
TILE_ENTRY_BYTES: Final = 10
TILE_ENTRY: Final = TOUCH_ENTRY + TILE_ENTRY_BYTES
COMMON: Final = 0x0C31CF78
#: The tile routine and its entry table, in the engine's free space (layout_state2.md §20).
TILES: Final = 0x0C0B2100
TILE_TABLE: Final = 0x0C0B2180


def tile_entries() -> bytes:
    """The four tile entries as :func:`tiles_asm` copies them (tile 4 with the SPLIT code)."""
    return b"".join(
        bytes((code, 0)) + b"".join(v.to_bytes(2, "big") for v in (1 + 79 * i, 52, 78, 27))
        for i, code in enumerate(TILE_CODES)
    )


def tile_code(fb36: int, fb37: int) -> int:
    """Tile 4's code, from frame bytes 36 and 37 as new_layout.tiles().

    SPLIT / RPT while byte 37 bits 2-0 are 1-4, else VOX while byte 36 bits 1-0 are 1 or 2,
    else SPLIT.
    """
    if 1 <= fb37 & 7 <= 4 or fb36 & 3 not in (1, 2):  # noqa: PLR2004 - the shift codes
        return TILE_CODES[3]
    return VOX_TILE_CODE


def tiles_asm() -> str:
    """SH-2A source of the tile routine (our code), linked at :data:`TILES`.

    Called by :func:`touch_asm` with r2 = the engine index. For a New index (5 or 6) it
    copies :func:`tile_entries` to entries 5-8 of table 0, sets entry 8's code by
    :func:`tile_code`, then sets the count to nine. For any other index it puts a count of
    nine back to S1's five and zeroes entries 5-8 (as stock leaves them); a count of five
    is left alone, so Classic writes nothing. It clobbers r0, r1 and r5-r7 only.
    """
    halfwords = 4 * TILE_ENTRY_BYTES // 2
    return "\n".join(
        (
            "\tmov.l 92f,r1",
            f"\tmov #{NEW_SPLIT},r0",
            "\tcmp/hs r0,r2",
            "\tbt 3f",
            "\tmov.l @r1,r0",
            f"\tcmp/eq #{NEW_ENTRIES},r0",
            "\tbf 9f",
            f"\tmov #{S1_ENTRIES},r0",
            "\tmov.l r0,@r1",
            "\tmov.l 94f,r5",
            f"\tmov #{halfwords},r6",
            "\tmov #0,r0",
            "1:\tmov.w r0,@r5",
            "\tdt r6",
            "\tbf/s 1b",
            "\tadd #2,r5",
            "9:\trts",
            "\tnop",
            "3:\tmov.l 94f,r5",
            "\tmov.l 95f,r6",
            f"\tmov #{halfwords},r7",
            "4:\tmov.w @r6+,r0",
            "\tmov.w r0,@r5",
            "\tdt r7",
            "\tbf/s 4b",
            "\tadd #2,r5",
            "\tmov.l 96f,r6",
            "\tmov.b @(1,r6),r0",
            "\tand #7,r0",
            "\ttst r0,r0",
            "\tbt 5f",
            "\tmov #4,r7",
            "\tcmp/hi r7,r0",
            "\tbf 6f",
            "5:\tmov.b @r6,r0",
            "\tand #3,r0",
            "\ttst r0,r0",
            "\tbt 6f",
            "\tcmp/eq #3,r0",
            "\tbt 6f",
            f"\tmov #{VOX_TILE_CODE},r0",
            "\tmov.l 97f,r5",
            "\tmov.b r0,@r5",
            f"6:\tmov #{NEW_ENTRIES},r0",
            "\trts",
            "\tmov.l r0,@r1",
            "\t.align 2",
            f"92:\t.long 0x{TOUCH_COUNT:08X}",
            f"94:\t.long 0x{TILE_ENTRY:08X}",
            f"95:\t.long 0x{TILE_TABLE:08X}",
            f"96:\t.long 0x{COMMON + 35:08X}",
            f"97:\t.long 0x{TILE_ENTRY + 3 * TILE_ENTRY_BYTES:08X}",
            "",
        )
    )


#: The start state from menu 158 (§22). MAIN sends layout - 1 of item 158 in frame-0x21
#: (and frame 'p') byte 0x52: bits 1-2 its bits 0-1, bit 4 its bit 2; bit 3 is item 159
#: (1 = NEW). The TFT copies the 19 scope bytes on receipt to SCOPE_RECORD, frame 0x21 at
#: 0x0C01A16C-0x0C01A17C and frame 'p' at 0x0C01A396-0x0C01A3A4, each through the stock
#: copy routine MEMCPY with the destination from a literal-pool word read by that one
#: ``mov.l`` only. Each site's ``mov.l`` loads r3 instead of r4, the ``mov.l`` of MEMCPY
#: into r3 becomes a ``nop``, and the pool word holds START: the stock ``jsr/n @r3`` calls
#: our routine, which does the copy itself (r5 = source, r6 = 19 as before).
SCOPE_RECORD: Final = 0x0C31CFC9
MEMCPY: Final = 0x0C01DEFC
START: Final = 0x0C0B2C40
#: (site of the destination ``mov.l``, site of the MEMCPY ``mov.l``, the pool word), and
#: the stock opcodes at the first two sites.
START_SITES: Final = (
    (0x0C01A16C, 0x0C01A17A, 0x0C01A294, 0xD449, 0xD337),
    (0x0C01A396, 0x0C01A3A2, 0x0C01A53C, 0xD469, 0xD360),
)
#: Byte 0x52 bits the routine compares (158 and 159), item 159's bit, and the state count.
START_BITS: Final = 0x1E
STYLE_NEW: Final = 0x08


def start_value(byte52: int) -> int:
    """The state byte that byte 0x52 selects: layout - 1 from bits 1-2 and 4.

    The values 5-7, which MAIN never sends, give 0 (state 1).
    """
    value = (byte52 >> 1) & 3 | (byte52 >> 2) & 4
    return value if value < STATE_BYTES else 0


def start_state(old: int, new: int, state: int) -> int:
    """The state byte after a frame carrying byte 0x52 ``new`` replaces ``old``.

    Either style takes the menu-158 value when bits 1-4 changed (PR 3b: NEW too, so 158 = 5
    powers on in SPECTRUM ONLY, and a 159 change re-applies 158 both ways); otherwise
    ``state`` is kept, so an unchanged value leaves a tap's state.
    """
    if (old ^ new) & START_BITS:
        return start_value(new)
    return state


def start_asm() -> str:
    """SH-2A source of the start-state routine (our code), linked at :data:`START`.

    Called by the stock ``jsr/n @r3`` with r5 = the 19 received scope bytes and r6 = 19.
    It reads the old byte 0x52, copies through MEMCPY exactly as stock (r4 = SCOPE_RECORD),
    then applies :func:`start_state` to the state byte. It keeps r8-r15 and MEMCPY's r0, and
    uses only r1-r3 after the copy (the callers set r1-r7 again before any use).
    """
    return "\n".join(
        (
            "\tsts.l pr,@-r15",
            "\tmov.l r8,@-r15",
            "\tmov.l 91f,r4",
            "\tmov.b @r4,r8",
            "\tmov.l 92f,r3",
            "\tjsr/n @r3",
            "\tmov.l 91f,r1",
            "\tmov.b @r1,r1",
            "\tmov r1,r2",
            "\txor r8,r2",
            f"\tmov #{START_BITS},r3",
            "\ttst r3,r2",
            "\tbt 9f",
            "\tmov r1,r2",
            "\tshlr r2",
            "\tmov #3,r3",
            "\tand r3,r2",
            "\tshlr2 r1",
            "\tmov #4,r3",
            "\tand r3,r1",
            "\tor r1,r2",
            f"\tmov #{STATE_BYTES},r3",
            "\tcmp/hs r3,r2",
            "\tbf 1f",
            "\tmov #0,r2",
            "1:\tmov.l 93f,r1",
            "\tmov.b r2,@r1",
            "9:\tmov.l @r15+,r8",
            "\tlds.l @r15+,pr",
            "\trts/n",
            "\t.align 2",
            f"91:\t.long 0x{SCOPE_RECORD:08X}",
            f"92:\t.long 0x{MEMCPY:08X}",
            f"93:\t.long 0x{STATE_BYTE:08X}",
            "",
        )
    )


# ------------------------------------------------------------------ PR 3b: the tap rule

#: S1's filter (0x0C001C00, 64 bytes) and its continuation in the pad (0x0C001B90). On a
#: touch-down in the scope area the continuation jumps to the word at :data:`TAP_CELL` when
#: it is not 0 (S2 sets it to :data:`TAP`); otherwise it advances the state byte as S1
#: always did, a byte of 5 or more going back to 0.
FILTER: Final = 0x0C001C00
ADVANCE: Final = 0x0C001B90
TAP_CELL: Final = 0x0C001BBC
#: The stock hit-test words the filter reads: the matched entry index and the touch record.
HIT_INDEX, TOUCH_RECORD = 0x0C31FC0C, 0x0C31F1D4


def filter_asm() -> str:
    """S1's filter at :data:`FILTER` (our code), called by the hit path with r6 = the table.

    Any code but 0xF0: the stock hit result (*r11 = code, *r10 = index, r2 = 0). 0xF0: the
    stock miss result (*r11 = 0, r2 = -1), and on touch-down (touch record +16 is 0) it
    branches to :data:`ADVANCE` with r1 = :data:`STATE_BYTE`.

    No PC-relative load sits in a delay slot (``layout_state2.md`` §23: the real CPU does not
    run one as the interpreter used to): r1 is loaded before the ``bra``, whose slot is a
    ``nop``. The literal pool stays at +0x30.
    """
    return "\n".join(
        (
            "\tmov.l 9f,r1",
            "\tmov.l @r1,r2",
            "\tmov r2,r0",
            "\tmov #10,r3",
            "\tmulr r0,r3",
            "\tadd r6,r3",
            "\tmov.b @(8,r3),r0",
            "\tcmp/eq #-16,r0",
            "\tbt 1f",
            "\tmov.b r0,@r11",
            "\tmov.l r2,@r10",
            "\trts",
            "\tmov #0,r2",
            "1:\tmov #0,r0",
            "\tmov.b r0,@r11",
            "\tmov #-1,r2",
            "\tmov.l 9f+4,r1",
            "\tmov.l @(16,r1),r0",
            "\ttst r0,r0",
            "\tbf 2f",
            "\tmov.l 9f+8,r1",
            f"\tbra .-{FILTER + 0x2A - ADVANCE:#x}",
            "\tnop",
            "2:\trts/n",
            "\t.align 2",
            f"9:\t.long 0x{HIT_INDEX:08X}, 0x{TOUCH_RECORD:08X}, 0x{STATE_BYTE:08X}",
            "",
        )
    )


def advance_asm() -> str:
    """The tap's state step at :data:`ADVANCE` (S1, our code); r1 = :data:`STATE_BYTE`.

    With a non-zero word at :data:`TAP_CELL` it jumps there (r1 and r2 as given). Otherwise
    the state byte becomes its wrap-table entry (:data:`WRAP_TABLE`), or 0 from 5 or more.
    It returns to the filter's caller and keeps r2.
    """
    return "\n".join(
        (
            f"\tmov.l @({TAP_CELL - STATE_BYTE},r1),r3",
            "\ttst r3,r3",
            "\tbf 3f",
            *_wrap_step("4"),
            "3:\tjmp @r3",
            "\tnop",
            "",
        )
    )


def _wrap_step(label: str) -> tuple[str, ...]:
    """Classic's step: state byte (r1) = wrap-table entry, or 0 from 5 or more; returns."""
    return (
        "\tmov.b @r1,r0",
        "\textu.b r0,r0",
        f"\tmov #{STATE_BYTES},r3",
        "\tcmp/hs r3,r0",
        f"\tbt {label}f",
        "\tadd #1,r0",
        "\tmov.b @(r0,r1),r0",
        "\trts",
        "\tmov.b r0,@r1",
        f"{label}:\tmov #0,r0",
        "\trts",
        "\tmov.b r0,@r1",
    )


def tap_asm() -> str:
    """S2's tap rule at :data:`TAP` (our code), jumped to by :func:`advance_asm`.

    Classic: S1's step. NEW (frame-0x21 record byte 0 bit 3): nothing while transmitting
    (the scope is frozen, §7.13); otherwise the state byte toggles between 0 (SPLIT) and
    :data:`NEW_SPECTRUM_BYTE` (SPECTRUM ONLY). It keeps r2 and returns to the filter's caller.
    """
    return "\n".join(
        (
            "\tmov.l 91f,r3",
            "\tmov.b @r3,r0",
            f"\ttst #{1 << STYLE_NEW_BIT},r0",
            "\tbt 5f",
            "\tmov.l 92f,r3",
            "\tmov.b @r3,r0",
            f"\ttst #{1 << TX_BIT},r0",
            "\tbf 9f",
            "\tmov.b @r1,r0",
            f"\tcmp/eq #{NEW_SPECTRUM_BYTE},r0",
            "\tmovt r0",
            "\tadd #-1,r0",
            f"\tand #{NEW_SPECTRUM_BYTE},r0",
            "\tmov.b r0,@r1",
            "\tmov #1,r0",
            "\tmov.l 93f,r3",
            "\tmov.b r0,@r3",
            "9:\trts/n",
            "5:",
            *_wrap_step("6"),
            "\t.align 2",
            f"91:\t.long 0x{SCOPE_RECORD:08X}",
            f"92:\t.long 0x{TX_BYTE:08X}",
            f"93:\t.long 0x{CLEAR_FLAG:08X}",
            "",
        )
    )


# --- The New layout's scope (PR 3b, scope_layouts.md §7.13) ----------------------------
#
# Engine indices 5 (SPLIT) and 6 (SPECTRUM ONLY) are records like Classic's, so the span
# labels, off-span arrows and R/T markers follow the same sites. Their numbers are the
# New-layout model's (tools/display/new_layout.py BOXES, buffer_map, engine_data); the
# model tests check that they agree. The meter and box 124 calls keep state 1's entries,
# so the New layout's own meter and status hooks see stock calls, as before PR 3b.

#: The New scope frame (inclusive): x 2-317, y 89-203; SPLIT's divider row.
NEW_FRAME: Final = (2, 89, 317, 203)
NEW_DIVIDER_Y: Final = 130
#: SPLIT: spectrum 40 rows at y 90, waterfall 71 rows at y 131; SPECTRUM ONLY: 113 rows at
#: y 90. The labels sit 11 rows above the frame bottom, as stock; the R/T markers at y 92
#: (§7.11); the tap area is the frame (h = H - 1: the hit test is inclusive).
NEW_STATES: Final = (
    Layout(HIDDEN, 0, 0, 87, 118, 92, 89, 115, 90, 40, 131, 71, 90, 113, 193, 89, 114, 0, 0),
    Layout(HIDDEN, 0, 0, 87, 118, 92, 89, 115, 90, 40, 131, 71, 90, 113, 193, 89, 114, 0, 0),
)
#: The rows of each buffer part (new_layout.buffer_map): SPLIT's waterfall head in A + B and
#: tail in C after the 40 spectrum rows; SPECTRUM ONLY's fill, A + B rows 1-57 then C 0-55.
NEW_SPLIT_SPECTRUM, NEW_SPLIT_HEAD, NEW_SPLIT_TAIL = 40, 58, 13
NEW_ONLY_TOP, NEW_ONLY_BOTTOM = 57, 56
#: Both row-colour tables in C rows 56-58, spare in both sub-states: SPECTRUM ONLY's (113
#: words), then SPLIT's (40 words) (new_layout.TABLES_AT, table_address).
NEW_TABLES: Final = BUFFER_C + (59 - 3) * ROW_BYTES
NEW_TABLE_ONLY: Final = NEW_TABLES
NEW_TABLE_SPLIT: Final = NEW_TABLES + 2 * (NEW_ONLY_TOP + NEW_ONLY_BOTTOM)
#: The cells the New extra blits borrow (new_layout.EXTRA_CELLS, verified by emulation).
NEW_EXTRA_CELLS: Final = {NEW_SPLIT: SPECTRUM_CELL, NEW_SPECTRUM: WATERFALL_CELL}
#: The meter-side calls (state 1's entries under NEW).
BOX_CALL: Final = 0x0C00ACB2
#: The marker lines at the TX (image 167) and RX (image 152) frequency, which the marker
#: routine 0x0C01518A draws in both scope modes at the SPECTRUM rows (stock y 138, h 59).
#: Under NEW they go through a cell map to lines derived at the sub-state's spectrum
#: height, at its spectrum y: SPLIT 40 rows at y 90, SPECTRUM ONLY 113 rows at y 90.
CENTRE_LINE_CALLS: Final = frozenset({0x0C01560E, 0x0C015654})
CENTRE_IMAGES: Final = (152, 167)
NEW_CENTRE_Y: Final = 90
NEW_CENTRE_HEIGHTS: Final = {NEW_SPLIT: 40, NEW_SPECTRUM: 113}
#: The derived lines' cells, in the engine's reserve after the New scope code (§20).
NEW_CENTRE_CELLS: Final = {
    NEW_SPLIT: {152: 0x0C0C9D00, 167: 0x0C0C9E0C},
    NEW_SPECTRUM: {152: 0x0C0C9F18, 167: 0x0C0CA1DC},
}
NEW_CELL_MAPS: Final = {NEW_SPLIT: NEW_CELL_MAP_SPLIT, NEW_SPECTRUM: NEW_CELL_MAP_ONLY}


def centre_line_rows(rows: int) -> tuple[int, ...]:
    """The stock 59-row marker line's row map to ``rows`` rows.

    Its period-6 dash pattern continued, then its solid end row 58 (as S3b's 104-row lines).
    """
    return (*(r % 6 for r in range(rows - 1)), 58)


FRAME_CALLS: Final = frozenset({0x0C015924, 0x0C0159AE})


def new_buffer_plan(ret: int, state: int) -> tuple[int, int, int | None, int | None]:
    """``(kind, word, y, h)`` of buffer call ``ret`` in New index ``state`` (§7.13).

    SPLIT forces the WATER FALL path: its spectrum is C rows 0-39, its waterfall A + B rows
    0-57 with C rows 40-52 as an extra blit. SPECTRUM ONLY forces the SPECTRUM path: its
    fill is A + B rows 1-57 with C rows 0-55 as an extra blit. The call a forced path never
    makes keeps state 1's buffer.
    """
    if state == NEW_SPLIT and ret == WATERFALL_CALL:
        return KIND_EXTRA, NEW_EXTRA_SPLIT, None, NEW_SPLIT_HEAD
    if state == NEW_SPECTRUM and ret == SPECTRUM_CALL:
        return KIND_EXTRA, NEW_EXTRA_ONLY, None, NEW_ONLY_TOP
    if state == NEW_SPLIT and ret == WATERFALL_SPECTRUM_CALL:
        return KIND_BUFFER, BUFFER_C, None, None
    return KIND_BUFFER, BUFFER_CALLS[ret][0], None, None


def new_entry(ret: int, params: dict[str, int], state: int) -> tuple[int, ...]:
    """``(y, w, h, kind, word)`` of the call returning at ``ret`` in New index ``state``."""
    if ret in METER_CALLS or ret == BOX_CALL:
        return call_entry(ret, params, 0)
    if ret in CENTRE_LINE_CALLS:
        h = NEW_CENTRE_HEIGHTS[state]
        return NEW_CENTRE_Y, KEEP, h, KIND_CELLS, NEW_CELL_MAPS[state]
    values = site_values(NEW_STATES[state - NEW_SPLIT])
    y, w, h = (KEEP if params.get(p) is None else values[params[p]] for p in PARAMS)
    if ret in FRAME_CALLS:
        return y, w, h, KIND_CALL, FRAME_SPLIT if state == NEW_SPLIT else FRAME_ONLY
    if ret in BUFFER_CALLS:
        kind, word, new_y, new_h = new_buffer_plan(ret, state)
        return new_y or y, w, new_h or h, kind, word
    return y, w, h, KIND_NONE, 0


def engine_entry(ret: int, params: dict[str, int], state: int) -> tuple[int, ...]:
    """The hook entry of engine index ``state``: Classic's records, then the New indices."""
    if state < len(STATES):
        return call_entry(ret, params, state)
    return new_entry(ret, params, state)


def new_params(painter: Painter, state: int) -> bytes:
    """The painter block of New index ``state`` (§7.13): fill 1 from the row table.

    SPLIT: the WATER FALL spectrum painter paints 40 rows into C; SPECTRUM ONLY: the
    SPECTRUM painter paints 113 rows, A + B rows 1-57 then C. Both paint whatever the
    stock mode bit says (the New layout ignores it); the other painter never paints.
    """
    words = (painter.buffer, painter.column, painter.level, painter.default, *painter.sprites)
    if state == NEW_SPLIT and painter.mode == WATERFALL_ONLY:
        fill = (BUFFER_C, painter.column, painter.level, NEW_TABLE_SPLIT, *painter.sprites)
        return params_block(ALWAYS, NEW_SPLIT_SPECTRUM, painter.rows, fill, 0, fill=FILL_TABLE)
    if state == NEW_SPECTRUM and painter.mode == SPECTRUM_ONLY:
        rows = NEW_ONLY_TOP + NEW_ONLY_BOTTOM
        top = (SPECTRUM_TOP_BUFFER, painter.column, painter.level, NEW_TABLE_ONLY)
        return params_block(
            ALWAYS,
            rows,
            painter.rows,
            (*top, *painter.sprites),
            0,
            split=NEW_ONLY_TOP,
            fill=FILL_TABLE,
            second=BUFFER_C,
        )
    return params_block(NEVER, painter.rows, painter.rows, words, 0)


def new_scroll(state: int) -> bytes:
    """New index ``state``'s scroll record.

    SPLIT: 71 rows split at 58, with the tail in C after the spectrum, never gated.
    SPECTRUM ONLY never scrolls (W = 0).
    """
    if state == NEW_SPECTRUM:
        return scroll_record(0)
    rows = NEW_SPLIT_HEAD + NEW_SPLIT_TAIL
    tail = BUFFER_C + NEW_SPLIT_SPECTRUM * ROW_BYTES
    return scroll_record(rows, NEW_SPLIT_HEAD, tail)


def new_extra_records() -> bytes:
    """The New extra-blit records: SPLIT's waterfall tail, SPECTRUM ONLY's bottom part."""
    split, only = NEW_STATES
    tail = BUFFER_C + NEW_SPLIT_SPECTRUM * ROW_BYTES
    return extra_record(
        BUFFER_A, NEW_EXTRA_CELLS[NEW_SPLIT], split.wf_y + NEW_SPLIT_HEAD, NEW_SPLIT_TAIL, tail
    ) + extra_record(
        SPECTRUM_TOP_BUFFER,
        NEW_EXTRA_CELLS[NEW_SPECTRUM],
        only.full_y + NEW_ONLY_TOP,
        NEW_ONLY_BOTTOM,
        BUFFER_C,
    )


# The frame (kind 6): the New layout draws its scope frame itself, through the stock
# clip, colour and fill (layout_state2.md §21), with the whole drawing context saved first
# and restored after, as the status-line hook does (new_layout.status_asm). Its own save
# area keeps it independent of that hook's.

#: The frame routine and the sweep routine, after the engine's data in Classic's reserve.
NEW_CODE: Final = 0x0C0C9A00
FRAME_SPLIT: Final = NEW_CODE
FRAME_ONLY: Final = NEW_CODE + 4
#: The frame routine's context save area (684 bytes, written at run time, PR 3b), in the
#: New layout's reserve just below the status hook's (new_layout.CTX_SAVE_AT 0x0C0D5D00).
FRAME_SAVE: Final = 0x0C0D5A00
CTX_CELL: Final = 0x0C31CEA0
CTX_WORDS: Final = 171
SET_CLIP, SET_COLOUR, FILL_RECT = 0x0C0287BC, 0x0C0288B0, 0x0C025B1C
#: Sets the fill's interior colour, ctx + 60 (layout_state2.md §21, new_layout.SET_FILL).
SET_FILL: Final = 0x0C055950
FPSCR_MASK: Final = 0xFFE7FFFF
#: Menu 006 (the accent): frame byte 3 bits 3-0, in the common block's record 0x0C31CF78
#: (frame byte n at + n - 1, tx_status_bit.md §1, verified); 7-15 mean BLUE.
ACCENT_BYTE: Final = 0x0C31CF7A
#: The accents' outline colours, 0xRRGGBB (new_layout.ACCENTS, checked by the model test).
NEW_ACCENTS: Final = (0x3C64FF, 0xA0A0A0, 0x00C800, 0xFF8C28, 0xC850FF, 0xFF4040, 0x78C8FF)
NEW_DIVIDER: Final = 0x50505A


def frame_rects() -> tuple[tuple[int, int, int, int], ...]:
    """The frame's rectangles (inclusive): the black interior, then the four edges."""
    x0, y0, x1, y1 = NEW_FRAME
    return (
        (x0 + 1, y0 + 1, x1 - 1, y1 - 1),
        (x0, y0, x1, y0),
        (x0, y1, x1, y1),
        (x0, y0, x0, y1),
        (x1, y0, x1, y1),
    )


def frame_asm() -> str:
    """SH-2A source of the frame routine (our code) at :data:`FRAME_SPLIT` / :data:`FRAME_ONLY`.

    Reached by the hook's jump (kind 6) in place of the frame blit, with PR = the caller's
    return. It saves r8-r14 and PR, copies the whole context to :data:`FRAME_SAVE` and reads
    each word back (a word the area does not keep means it is not writable: the routine
    draws nothing and jumps to the stock blit with the caller's r4-r7 and stack arguments,
    so the stock frame is drawn as before), clips to the frame, fills the interior black, the edges
    in the accent and, for SPLIT, the divider row, then copies the context back. The stock
    calls get r4 = the context and r5 = a colour or a rectangle; FPSCR's bits 19-20 are
    cleared after each, as the callers do.
    """
    rects = frame_rects()
    x0, _, x1, _ = NEW_FRAME
    divider = (x0 + 1, NEW_DIVIDER_Y, x1 - 1, NEW_DIVIDER_Y)
    return "\n".join(
        (
            "\tbra 1f",
            "\tmov #1,r0",
            "\tbra 1f",
            "\tmov #0,r0",
            "1:\tmovmu.l r8,@-r15",
            "\tmov r0,r13",
            "\tadd #-8,r15",
            "\tmov.l 80f,r1",
            "\tmov.l @r1,r10",
            "\tmov r10,r1",
            "\tmov.l 81f,r2",
            f"\tmovi20 #{CTX_WORDS},r3",
            "2:\tmov.l @r1+,r0",
            "\tmov.l r0,@r2",
            "\tmov.l @r2,r9",
            "\tcmp/eq r0,r9",
            "\tbf 8f",
            "\tdt r3",
            "\tbf/s 2b",
            "\tadd #4,r2",
            "\tmov.l 91f,r5",
            "\tmov.l 82f,r11",
            "\tbsr 50f",
            "\tmov r10,r4",
            "\tmov #0,r5",
            "\tmov.l 83f,r11",
            "\tbsr 50f",
            "\tmov r10,r4",
            # the interior colour too: the fill paints a rect's inside in ctx + 60, which
            # SET_FILL sets (layout_state2.md §21); stock may have left it white
            "\tmov #0,r5",
            "\tmov.l 93f,r11",
            "\tbsr 50f",
            "\tmov r10,r4",
            "\tmov.l 86f,r8",
            "\tbsr 60f",
            "\tnop",
            "\tmov.l 87f,r1",
            "\tmov.b @r1,r0",
            "\tand #15,r0",
            f"\tmov #{len(NEW_ACCENTS) - 1},r1",
            "\tcmp/hi r1,r0",
            "\tbf 3f",
            "\tmov #0,r0",
            "3:\tshll2 r0",
            "\tmov.l 88f,r1",
            "\tmov.l @(r0,r1),r5",
            "\tmov.l 83f,r11",
            "\tbsr 50f",
            "\tmov r10,r4",
            f"\tmov #{len(rects) - 1},r12",
            "4:\tadd #8,r8",
            "\tbsr 60f",
            "\tnop",
            "\tdt r12",
            "\tbf 4b",
            "\ttst r13,r13",
            "\tbt 5f",
            "\tmov.l 89f,r5",
            "\tmov.l 83f,r11",
            "\tbsr 50f",
            "\tmov r10,r4",
            "\tmov.l 85f,r8",
            "\tbsr 60f",
            "\tnop",
            "5:\tmov.l 81f,r1",
            "\tmov r10,r2",
            f"\tmovi20 #{CTX_WORDS},r3",
            "6:\tmov.l @r1+,r0",
            "\tmov.l r0,@r2",
            "\tdt r3",
            "\tbf/s 6b",
            "\tadd #4,r2",
            "9:\tadd #8,r15",
            "\tmovmu.l @r15+,r8",
            "\trts/n",
            # 8: a save word did not stick: nothing drawn, r4-r7 and the stack arguments as
            # the hook left them, so the stock blit draws the stock frame instead.
            "8:\tadd #8,r15",
            "\tmovmu.l @r15+,r8",
            "\tmov.l 92f,r1",
            "\tjmp @r1",
            "\tnop",
            # 50: call the routine in r11 with r4 = ctx (set in the bsr's delay slot) and r5
            # as set. No PC-relative load sits in a delay slot (layout_state2.md §23).
            "50:\tsts.l pr,@-r15",
            "\tjsr/n @r11",
            "\tbra 70f",
            "\tnop",
            # 60: fill the rectangle at r8: copied to the stack scratch first.
            "60:\tsts.l pr,@-r15",
            "\tmov.l @r8,r0",
            "\tmov.l r0,@(4,r15)",
            "\tmov.l @(4,r8),r0",
            "\tmov.l r0,@(8,r15)",
            "\tmov r10,r4",
            "\tmov r15,r5",
            "\tadd #4,r5",
            "\tmov.l 84f,r3",
            "\tjsr/n @r3",
            "70:\tsts fpscr,r2",
            "\tmov.l 90f,r1",
            "\tand r1,r2",
            "\tlds r2,fpscr",
            "\tlds.l @r15+,pr",
            "\trts/n",
            "\t.align 2",
            f"80:\t.long 0x{CTX_CELL:08X}",
            f"81:\t.long 0x{FRAME_SAVE:08X}",
            f"82:\t.long 0x{SET_CLIP:08X}",
            f"83:\t.long 0x{SET_COLOUR:08X}",
            f"84:\t.long 0x{FILL_RECT:08X}",
            "85:\t.long 98f",
            "86:\t.long 97f",
            f"87:\t.long 0x{ACCENT_BYTE:08X}",
            "88:\t.long 96f",
            f"89:\t.long 0x{NEW_DIVIDER:08X}",
            f"90:\t.long 0x{FPSCR_MASK:08X}",
            "91:\t.long 99f",
            f"92:\t.long 0x{BLIT:08X}",
            f"93:\t.long 0x{SET_FILL:08X}",
            "96:",
            *(f"\t.long 0x{c:08X}" for c in NEW_ACCENTS),
            "97:",
            *(f"\t.word {a}, {b}, {c}, {d}" for a, b, c, d in rects),
            "98:",
            "\t.word {}, {}, {}, {}".format(*divider),
            "99:",
            "\t.word {}, {}, {}, {}".format(*NEW_FRAME),
            "",
        )
    )


# The sweep routine: the New fill's per-sweep work, called by the painter at column 0 of a
# fill-1 block (so only under NEW), in the painter's own call: it cannot race the painting.

SWEEP: Final = NEW_CODE + 0x180
#: The deferred history clear (§7.13): the tap rule sets this pad byte on a New toggle, the
#: next sweep clears A + B and C rows 0-55 and resets it. Zero in stock, written by no other
#: record (tests/test_scope_pad_map.py); writable as the state byte beside it is [inferred].
CLEAR_FLAG: Final = 0x0C001B86
CLEAR_AB_BYTES: Final = AB_ROWS * ROW_BYTES
CLEAR_C_BYTES: Final = NEW_ONLY_BOTTOM * ROW_BYTES
#: Menu 118 (the waterfall colour): frame-0x21 record byte 15 bits 3-0. The stock waterfall
#: painter takes the palette from the literal 0x0C015FD8 + 4 (v - 1) for v = 1-7, else from
#: 0x0C015FF4 (0x0C015E98-0x0C015F34, verified); tft-waterfall repoints those literals at
#: its 64-word palettes 0x0C001400-0x0C0017FF and keeps (ref, k) at 0x0C001800.
PALETTE_BYTE: Final = SCOPE_RECORD + 15
PALETTE_LITERALS, PALETTE_DEFAULT = 0x0C015FD8, 0x0C015FF4
WF_PALETTES, WF_SETTINGS = 0x0C001400, 0x0C001800
#: The fill's colour below the window: dark grey (new_layout.FLOOR_565 has the reason).
FLOOR_565: Final = (4 << 11) | (8 << 5) | 4
MAGIC_255: Final = 0x80808081


def sweep_asm() -> str:
    """SH-2A source of the sweep routine (our code) at :data:`SWEEP`; r14 = the block.

    1. If :data:`CLEAR_FLAG` is set: reset it, clear A + B (58 rows) and C rows 0-55.
    2. Rebuild the block's row table (N words at its default-sprite word) from the palette
       and window the waterfall itself uses: with tft-waterfall (the palette pointer in its
       palettes), table[h] = palette[clamp(((4 v - 4 ref)(16 + k)) >> 8, 0, 63)], index 0
       the stock floor colour; without it, the stock mapping palette[28 - clamp(floor(29 v /
       255) - 1, 0, 28)]. v = ceil((h + 1) 255 / N), the lowest sample that lights row h.
    Keeps r8-r15.
    """
    return "\n".join(
        (
            "\tmovmu.l r8,@-r15",
            "\tmov.l 80f,r1",
            "\tmov.b @r1,r0",
            "\ttst r0,r0",
            "\tbt 1f",
            "\tmov #0,r0",
            "\tmov.b r0,@r1",
            "\tmov.l 81f,r1",
            f"\tmovi20 #{CLEAR_AB_BYTES // 4},r3",
            "2:\tmov.l r0,@r1",
            "\tdt r3",
            "\tbf/s 2b",
            "\tadd #4,r1",
            "\tmov.l 82f,r1",
            f"\tmovi20 #{CLEAR_C_BYTES // 4},r3",
            "3:\tmov.l r0,@r1",
            "\tdt r3",
            "\tbf/s 3b",
            "\tadd #4,r1",
            "1:\tmov.l @(16,r14),r8",
            "\tmov.b @(1,r14),r0",
            "\textu.b r0,r9",
            "\tmov.l 83f,r1",
            "\tmov.b @r1,r0",
            "\tand #15,r0",
            "\tadd #-1,r0",
            "\tmov #7,r1",
            "\tcmp/hs r1,r0",
            # no PC-relative load in a delay slot (layout_state2.md §23)
            "\tmov.l 84f,r1",
            "\tbt 5f",
            "\tshll2 r0",
            "\tmov.l 85f,r1",
            "\tadd r0,r1",
            "5:\tmov.l @r1,r10",
            "\tmov.l 86f,r1",
            "\tmov r10,r0",
            "\tsub r1,r0",
            "\tmovi20 #0x400,r1",
            "\tcmp/hs r1,r0",
            "\tmovt r11",
            "\tmov.l 87f,r1",
            "\tmov.b @r1,r12",
            "\textu.b r12,r12",
            "\tshll2 r12",
            "\tmov.b @(1,r1),r0",
            "\textu.b r0,r13",
            "\tadd #16,r13",
            "\tmov #0,r3",
            "\tmov #0,r5",
            "\tmov #0,r6",
            "\tmov #0,r7",
            "6:\tmovi20 #255,r0",
            "\tadd r0,r5",
            "7:\tcmp/ge r5,r7",
            "\tbt 8f",
            "\tadd #1,r6",
            "\tbra 7b",
            "\tadd r9,r7",
            "8:\ttst r11,r11",
            "\tbf 10f",
            "\tmov r6,r0",
            "\tshll2 r0",
            "\tsub r12,r0",
            "\tmov r13,r1",
            "\tmulr r0,r1",
            "\tmov #-8,r2",
            "\tshad r2,r1",
            "\tcmp/pz r1",
            "\tbt 11f",
            "\tmov #0,r1",
            "11:\tmov #63,r2",
            "\tcmp/gt r2,r1",
            "\tbf 12f",
            "\tmov r2,r1",
            "12:\ttst r1,r1",
            "\tbf 13f",
            f"\tmovi20 #{FLOOR_565},r0",
            "\tbra 15f",
            "\tnop",
            "13:\tshll r1",
            "\tmov r1,r0",
            "\tbra 15f",
            "\tmov.w @(r0,r10),r0",
            "10:\tmov #29,r0",
            "\tmov r6,r1",
            "\tmulr r0,r1",
            "\tmov.l 88f,r2",
            "\tdmuls.l r1,r2",
            "\tsts mach,r2",
            "\tadd r1,r2",
            "\tmov #-7,r0",
            "\tshad r0,r2",
            "\tadd #-1,r2",
            "\tcmp/pz r2",
            "\tbt 16f",
            "\tmov #0,r2",
            "16:\tmov #28,r0",
            "\tcmp/gt r0,r2",
            "\tbf 17f",
            "\tmov r0,r2",
            "17:\tmov #28,r0",
            "\tsub r2,r0",
            "\tshll r0",
            "\tmov.w @(r0,r10),r0",
            "15:\tmov r3,r1",
            "\tshll r1",
            "\tadd r8,r1",
            "\tmov.w r0,@r1",
            "\tadd #1,r3",
            "\tcmp/ge r9,r3",
            "\tbf 6b",
            "\tmovmu.l @r15+,r8",
            "\trts/n",
            "\t.align 2",
            f"80:\t.long 0x{CLEAR_FLAG:08X}",
            f"81:\t.long 0x{BUFFER_A:08X}",
            f"82:\t.long 0x{BUFFER_C:08X}",
            f"83:\t.long 0x{PALETTE_BYTE:08X}",
            f"84:\t.long 0x{PALETTE_DEFAULT:08X}",
            f"85:\t.long 0x{PALETTE_LITERALS:08X}",
            f"86:\t.long 0x{WF_PALETTES:08X}",
            f"87:\t.long 0x{WF_SETTINGS:08X}",
            f"88:\t.long 0x{MAGIC_255:08X}",
            "",
        )
    )


def new_code() -> str:
    """The New scope's code section at :data:`NEW_CODE`.

    The frame routine, then (at :data:`SWEEP`) the sweep routine.
    """
    return frame_asm() + f"\t.org 0x{SWEEP - NEW_CODE:X}\n" + sweep_asm()


def engine_tail() -> bytes:
    """The pointer tables of the tail, from :data:`HOOK_TABLE` to :data:`COLUMN_MAP`.

    The byte tables (:func:`byte_tables`, :data:`COLUMN_MAP` to :data:`TAIL_END`) are a
    second ``[[section]]`` with ``kind = "bytes"``: they hold no addresses, so preflight T7
    does not read their words as pointers.
    """
    parts = (
        hook_table(ENGINE_STATES),
        state_map(STATES),
        cell_map(DERIVED_CELLS),
        cell_pairs(S3_FRAMES),
        cell_map(FULL_CELLS),
        cell_pairs(S4_FRAMES),
        cell_map(FULL_CELLS),
        *(params_table(p, ENGINE_STATES) for p in PAINTERS),
        extra_records(),
        scroll_rows(ENGINE_STATES),
        rect_table(ENGINE_STATES),
        new_extra_records(),
        cell_map(NEW_CENTRE_CELLS[NEW_SPLIT]),
        cell_map(NEW_CENTRE_CELLS[NEW_SPECTRUM]),
    )
    return b"".join(parts)


def main(argv: Sequence[str] | None = None) -> int:
    """Command-line entry point: print the five records."""
    del argv
    print("state  bytes                                     " + " ".join(FIELDS))
    for state, layout in enumerate(STATES, start=1):
        values = " ".join(str(v) for v in astuple(layout))
        print(f"{state}      {encode(layout).hex(' ')}  {values}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
