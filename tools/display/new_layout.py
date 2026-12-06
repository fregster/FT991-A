r"""Host model of WS8's New layout (``analysis/tft/scope_layouts.md`` §7.4-§7.12).

The New layout is an FTDX10-style main screen: a split-band arc meter, large Saira digits,
four inline tiles, a status line with the RF-P bar, and a 40 + 71 row scope. This module is
the reference the SH-2A drawing code (PR 2) is written against and tested with:

* the geometry of §7.5 (:data:`BOXES`), the touch table with the tile codes 5-9
  (:func:`touch_table`) and the stock hit-test rule (:func:`hit`);
* the decoding of frame 0x20 for every element: tiles (:func:`tiles`), badges
  (:func:`state_badge`, :func:`channel_badge`), digits (:func:`vfo_a_text`), the RF-P bar
  with its band/mode zones (:func:`bar_segments`, §7.9) and the accent colour (§7.12);
* the level-coloured spectrum fill of §7.7 (:func:`level_sprite`), with the waterfall's own
  palettes and window (``tools/display/waterfall.py``);
* the art: every ``[[generated]]`` image of ``patches/scope-layout/new-layout.toml`` drawn with
  the build's own generators (:func:`load_art`), with the glyph-strip constants the drawing
  code needs (:class:`Strip`);
* :func:`render`, which composes a full 320 x 240 frame from all of the above. Every pixel
  carries the role that drew it, so the tests can check the colour rules of §7.12 pixel by
  pixel. The soft keys are stock (drawn by the stock routine) and show as placeholders.

Usage::

    # write PNG previews of the sample states, one per accent colour (never commit them)
    uv run python tools/display/new_layout.py preview build/new-layout-preview
    # print the accent, contrast and touch tables and the strip constants
    uv run python tools/display/new_layout.py tables
"""

from __future__ import annotations

import argparse
import functools
import importlib.util
import math
import sys
import zlib
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Final

from ft991a import fonts, glyphs, tft_generated, tft_images
from ft991a.patchset import PatchSet

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence
    from types import ModuleType

ROOT: Final = Path(__file__).resolve().parents[2]
PATCH_SET: Final = ROOT / "patches" / "scope-layout" / "new-layout.toml"
RAMPS: Final = ROOT / "patches" / "tft-waterfall" / "ramps.json"

Box = tuple[int, int, int, int]  # inclusive x0, y0, x1, y1
BadgeStyle = tuple[int, int, int | None]  # fill (-1: none), text colour, outline (None: none)


def _sibling(name: str) -> ModuleType:
    """Load ``tools/display/<name>.py`` (the tools are scripts, not a package)."""
    module_name = f"ft991a_display_{name}"
    if module_name in sys.modules:
        return sys.modules[module_name]
    spec = importlib.util.spec_from_file_location(
        module_name, Path(__file__).with_name(f"{name}.py")
    )
    if spec is None or spec.loader is None:  # pragma: no cover - the file is in the repo
        msg = f"cannot load tools/display/{name}.py"
        raise ImportError(msg)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


waterfall = _sibling("waterfall")


def _toolchain() -> ModuleType:  # pragma: no cover - needs the built SH binutils
    """``tools/toolchain/assemble.py``, for the ``sections`` command."""
    spec = importlib.util.spec_from_file_location(
        "ft991a_display_assemble", Path(__file__).parents[1] / "toolchain" / "assemble.py"
    )
    if spec is None or spec.loader is None:
        msg = "cannot load tools/toolchain/assemble.py"
        raise ImportError(msg)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


# ------------------------------------------------------------------------- rule P0 (§7.11)

#: The New layout's main-screen frames; with the MENU page 0x40 (since 2026-12-05,
#: :func:`menu_asm`) the frames its hooks draw on. Every other page stays Classic.
FRAME_IDS: Final = (0x20, 0x21)
NEW_FRAMES: Final = (*FRAME_IDS, 0x40)
#: Where the TFT keeps the last screen-frame ID; every New-layout hook tests it first.
FRAME_ID_ADDRESS: Final = 0x0C37D30C

# ------------------------------------------------------------------------- geometry (§7.5)

SCREEN_W, SCREEN_H = 320, 240
TILE_COUNT: Final = 4
TILE_W, TILE_PITCH, TILE_X0 = 78, 79, 2
BAR_SEGMENTS, BAR_X0, BAR_PITCH, BAR_W = 32, 28, 3, 2
BAR_Y0, BAR_Y1 = 79, 84
TICK_Y0, TICK_Y1 = 85, 86
SPECTRUM_ROWS, WATERFALL_ROWS, SCOPE_W = 40, 71, 299
#: SPECTRUM ONLY: the level-coloured fill takes the whole scope interior, y 90-202.
SPECTRUM_ONLY_ROWS: Final = 113
#: The scope sub-states of the New layout (§7.13): a scope tap toggles them.
SPLIT, SPECTRUM_ONLY = "split", "spectrum"
#: Menu 158's value that starts the New layout in SPECTRUM ONLY (every other value: SPLIT).
MENU_158_SPECTRUM: Final = 5
#: The verified-writable scope buffers (``layout_state2.md`` §12): A+B and C, 598-byte rows.
BUFFER_A, BUFFER_A_ROWS = 0x0C3146B8, 58
BUFFER_C, BUFFER_C_ROWS = 0x0C374888, 59
ROW_BYTES: Final = 2 * SCOPE_W
#: Where the two arc images go: the outer band (126 x 31) and the inner PO band (126 x 19).
ARC_OUTER_AT: Final = (2, 2)
ARC_INNER_AT: Final = (2, 33)

BOXES: Final[dict[str, Box]] = {
    "arc-box": (1, 1, 129, 53),
    "arc-art": (2, 2, 127, 51),
    "badge-state": (132, 3, 170, 12),
    #: 12 rows (y 14-25), for 11 px mode text (maintainer, 2026-12-05: 9 px was unreadable).
    "badge-mode-a": (132, 14, 170, 25),
    "badge-b-label": (132, 27, 170, 36),
    "badge-mode-b": (132, 38, 170, 47),
    #: C4FM sub-mode text (DN / VW / AN): 27 x 6, the 6 ink rows of nl-text-9's capitals
    #: (§7.5 gave 27 x 5, which no strip fits); y 53 is free right of the arc box.
    "c4fm": (136, 48, 162, 53),
    "channel-badge": (134, 31, 168, 47),
    #: §7.10, SPLIT in a memory state: the channel badge compressed into the VFO-B label's
    #: place, above the VFO-B mode badge.
    "channel-badge-split": (134, 27, 168, 36),
    "vfo-a": (172, 4, 318, 28),
    "vfo-b-row": (172, 31, 318, 49),
    "vfo-b": (172, 33, 318, 49),
    "tag": (178, 31, 318, 49),
    #: C4FM station text (§7.11): the EMERGENCY badge, right-aligned on the row's lower line.
    "emergency": (258, 40, 318, 49),
    **{
        f"tile-{i}": (TILE_X0 + TILE_PITCH * i, 55, TILE_X0 + TILE_PITCH * i + 77, 74)
        for i in range(4)
    },
    "status-line": (0, 76, 319, 87),
    "status-text": (0, 77, 319, 86),
    "multi-label": (4, 77, 26, 86),
    "bar": (BAR_X0, BAR_Y0, BAR_X0 + BAR_PITCH * (BAR_SEGMENTS - 1) + BAR_W - 1, BAR_Y1),
    "vfo-b-text": (128, 77, 225, 86),
    "vox-badge": (208, 77, 225, 86),
    #: AGC/NB/DNR (#99): right-aligned here outside memory states (maintainer, 2026-12-03).
    "dsp-badges": (128, 77, 205, 86),
    #: HI-SWR: the meter box's top right (maintainer, 2026-12-05), not the status line. Clear
    #: of every needle and of the S, ALC, SWR and ID scales; on PO, COMP and VDD the red badge
    #: covers the top-right scale numbers while the alarm is lit.
    "hi-swr": (91, 2, 126, 11),
    "tone-badge": (228, 77, 245, 86),
    "rec-badge": (248, 77, 270, 86),  # widened from 18 px for PLAY (coordinator)
    "gps": (272, 77, 281, 86),
    "clock": (282, 77, 318, 86),
    "scope-frame": (2, 89, 317, 203),
    "spectrum": (10, 90, 10 + SCOPE_W - 1, 90 + SPECTRUM_ROWS - 1),
    "waterfall": (10, 131, 10 + SCOPE_W - 1, 131 + WATERFALL_ROWS - 1),
    "spectrum-only": (10, 90, 10 + SCOPE_W - 1, 90 + SPECTRUM_ONLY_ROWS - 1),
    "soft-keys": (0, 206, 319, 239),
}
#: The New MENU page (stage 1, maintainer 2026-12-05): on frame 0x40 the New top (y 0-86)
#: stays and the menu lines take the scope's place. The stock page routine 0x0C00B300 reads
#: the frame-0x40 record [verified, disassembly 0x0C00B300-0x0C00BA76]: byte 0 bits 0-2 the
#: selected line, bit 3 the value being changed (MAIN 0xFF201D bit 5); byte 1 bit i the
#: value colour of line i (0x6464FF when set, else white; MAIN sets it when the value is
#: the default, ``analysis/main/menu.md`` §4); then three 56-byte lines, of which it draws
#: the number (3 characters at +0), the name (18 at +16) and the value (11 at +40), each
#: without its trailing spaces. MAIN sends exactly three lines (0x2E292); six rows are
#: stage 2, a MAIN patch.
MENU_FRAME_ID: Final = 0x40
MENU_LINES: Final = 3
MENU_LINE_BYTES: Final = 56
MENU_RECORD_SIZE: Final = 2 + MENU_LINES * MENU_LINE_BYTES
MENU_CURSOR_MASK, MENU_EDIT_BIT = 0x07, 0x08
MENU_FIELDS: Final = {"number": (0, 3), "name": (16, 18), "value": (40, 11)}
#: What the page clears (y 87-205: the stock meter strip, title and lines; the stock soft
#: keys below stay), the accent frame (the scope frame's box), and the rows: 37 px apart
#: from y 91, the selected one a 36-row tile-coloured box with the accent outline.
MENU_CLEAR: Final[Box] = (0, 87, SCREEN_W - 1, 205)
MENU_TOP, MENU_PITCH, MENU_ROW_H, MENU_BASELINE = 91, 37, 36, 24
MENU_ROW_X: Final = (4, 315)
#: Pens: number (grey) and name (white) in nl-text-11, the value right-aligned in nl-tag,
#: or in nl-text-11 when the large value would come within MENU_GAP of the name.
MENU_NUMBER_X, MENU_NAME_X, MENU_VALUE_RIGHT, MENU_GAP = 10, 40, 309, 8
#: The rectangles the status hook clears black above the band (PR 3d), so no stock header,
#: top-bar or meter-strip pixel shows through: y 0-53, except the arc art (the meter hook
#: blits it, opaque, later in the same pass) and the VFO-A box (the digits hook drew it
#: earlier in the same pass).
TOP_CLEAR: Final[tuple[Box, ...]] = (
    (0, 0, 319, 1),
    (0, 2, 1, 51),
    (128, 2, 171, 51),
    (172, 2, 319, 3),
    (319, 4, 319, 28),
    (172, 29, 319, 51),
    (0, 52, 319, 53),
)
#: C4FM sub-mode text by frame byte 2 bits 7-5, as the stock icons 856 / 852 / 854 / 855 /
#: 853 (0x0C009646) [verified]; the other codes draw nothing.
C4FM_SUBMODES: Final = {1: "DN", 2: "VW", 5: "DN", 6: "VW", 7: "AN"}
C4FM_BASELINE: Final = 54
#: C4FM station text in the VFO-B row: the callsign on the upper line, then the distance and
#: unit (or the EMERGENCY badge) right-aligned on the lower line.
CALL_BASELINE, DISTANCE_BASELINE = 41, 48
#: Frame byte 37 bit 6 shows the distance and unit, bit 7 picks mile (image 858) over km
#: (image 857); frame byte 35 bits 7 and 3 together mean EMERGENCY (image 869) [verified,
#: 0x0C00A3EE-0x0C00A4BC].
DISTANCE_BIT, MILE_BIT, EMERGENCY_BITS = 0x40, 0x80, 0x88
UNITS: Final = ("km", "mile")
DIVIDER_Y: Final = 130
STATUS_RULE_Y: Final = 76
#: The text baselines (screen rows) the strips are drawn on.
STATUS_BASELINE: Final = 84
BADGE_BASELINE_OFFSET: Final = 8  # below the badge top
#: The VFO-A mode badge: nl-text-11 with its 8 cap rows centred in the 12-row box, or, when
#: the text is wider than MODE_FIT (RTTY-x, DATA-x), nl-text-9 centred the same way.
MODE_BIG_OFFSET, MODE_SMALL_OFFSET, MODE_FIT = 10, 9, 35
TILE_BASELINE: Final = 69

# ------------------------------------------------------------------------- colours (§7.12)

BLACK, WHITE = 0x000000, 0xFFFFFF
TILE_FILL: Final = 0x2D2D34
VALUE_OFF: Final = 0x96969E
MODE_A_FILL, MODE_B_FILL, MODE_B_TEXT = 0x24242C, 0x3C3C46, 0xDCDCDC
GREY_DIGITS: Final = 0x96969E
TAG_BLUE, CHANNEL_FILL = 0x78C8FF, 0x1E50B4
TX_RED: Final = 0xFF3030
HI_SWR_FILL: Final = 0xC81E1E  # white text on it is 5.5:1
BAR_ON, BAR_OFF, BAR_YELLOW, BAR_RED = 0xDCDCDC, 0x3C3C46, 0xFFD200, 0xFF3030
TICK: Final = 0x96969E
SCALE_NAME: Final = 0xC8C8C8
#: The needle: red and 2 px wide, so it stands out on the white scale (maintainer,
#: 2026-12-05; the FTDX10 and FTX-1 meters do the same). A red role (:data:`RED_ROLES`).
NEEDLE: Final = 0xFF2020
NEEDLE_WIDTH: Final = 2
DIVIDER: Final = 0x50505A
STOCK_PLACEHOLDER: Final = 0x30303A
#: The level-coloured fill's colour below the waterfall window: a dark grey, RGB565
#: components (4, 8, 4), so the rows below ``ref`` read as "below range" (maintainer,
#: 2026-12-05). It was the stock BLUE gradient's floor (10, 20, 27), a bright violet that
#: showed as a solid band under the noise once menu 155 set a reference level.
FLOOR_565: Final = (4 << 11) | (8 << 5) | 4


@dataclass(frozen=True)
class Accent:
    """One menu 006 value as the New layout's accent (§7.12)."""

    name: str
    outline: int
    badge_text: int
    label: int
    filled: bool = True  # RED is outline-only, so a filled red shape always means TX


ACCENTS: Final = (
    Accent("BLUE", 0x3C64FF, WHITE, 0x7896FF),
    Accent("GRAY", 0xA0A0A0, BLACK, 0xA0A0A0),
    Accent("GREEN", 0x00C800, BLACK, 0x00C800),
    Accent("ORANGE", 0xFF8C28, BLACK, 0xFF8C28),
    Accent("PURPLE", 0xC850FF, BLACK, 0xD278FF),
    Accent("RED", 0xFF4040, WHITE, 0xC8C8C8, filled=False),
    Accent("SKY BLUE", 0x78C8FF, BLACK, 0x78C8FF),
)


def accent(nibble: int) -> Accent:
    """The accent for frame byte 3 bits 3-0; values 7-15 fall back to BLUE, as stock does."""
    return ACCENTS[nibble] if nibble < len(ACCENTS) else ACCENTS[0]


def luminance(rgb: int) -> float:
    """WCAG 2.x relative luminance of a 0xRRGGBB colour."""
    out = 0.0
    for shift, weight in ((16, 0.2126), (8, 0.7152), (0, 0.0722)):
        c = ((rgb >> shift) & 0xFF) / 255
        linear = c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4  # noqa: PLR2004 - sRGB
        out += weight * linear
    return out


def contrast(a: int, b: int) -> float:
    """WCAG 2.x contrast ratio of two 0xRRGGBB colours (1 to 21)."""
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def rgb888(word: int) -> int:
    """An RGB565 word as 0xRRGGBB (each channel scaled to 0..255)."""
    red, green, blue = (word >> 11) & 0x1F, (word >> 5) & 0x3F, word & 0x1F
    return (
        ((red * 255 + 15) // 31) << 16 | ((green * 255 + 31) // 63) << 8 | (blue * 255 + 15) // 31
    )


def is_red(word: int) -> bool:
    """A pixel that reads as red: strong red, weak green and blue."""
    rgb = rgb888(word)
    return (rgb >> 16) >= 150 and ((rgb >> 8) & 0xFF) < 110 and (rgb & 0xFF) < 110  # noqa: PLR2004


# ------------------------------------------------------------------------- frame 0x20

FRAME_SIZE: Final = 82  # frame bytes 1-81; index 0 is the frame ID
MODES: Final = (
    "LSB", "USB", "CW-U", "CW-L", "AM", "FM", "RTTY-L", "RTTY-U", "DATA-L", "DATA-U", "DATA-FM",
    "C4FM",
)  # fmt: skip
AM: Final = 4
STATES: Final = {
    1: "VFO-A", 2: "MEM", 3: "MT", 4: "HOME", 5: "PMS", 6: "QMB", 7: "MT", 8: "MEM", 9: "MEM",
    10: "MCK",
}  # fmt: skip
METERS: Final = ("PO", "ALC", "SWR", "COMP", "ID", "VDD")
#: The outer-band art per meter: S in receive, the selected meter in transmit (§7.8).
ARC_IMAGES: Final = {
    "S": "nl-arc-s",
    "PO": "nl-arc-po",
    "ALC": "nl-arc-alc",
    "SWR": "nl-arc-swr",
    "COMP": "nl-arc-comp",
    "ID": "nl-arc-id",
    "VDD": "nl-arc-vdd",
}
SUB_SPLIT, SUB_CLAR, SUB_MEMORY, SUB_C4FM = 0, 1, 2, 3
RF_PWR: Final = 1
VHF: Final = 100_000_000  # at or above: 144/430 MHz, full scale 50 W


@dataclass(frozen=True)
class Screen:
    """What the TFT has when it draws the main screen.

    ``frame`` is frame 0x20 (index = frame byte number, byte 0 the ID). ``meter`` is the
    analogue meter value on ADC channel 0 (0-255); ``trace`` the scope samples (8-bit).
    """

    frame: bytes
    meter: int = 0
    trace: tuple[int, ...] = ()
    ref: int = 0
    k: int = 0
    palette: str = "blue"
    scope: str = SPLIT
    #: The meter table T (segments per ADC value); the host stand-in unless a test passes
    #: the stock one.
    table: tuple[int, ...] = ()
    #: The frequency marker lines on the scope: (RX or TX, screen x), as :func:`marker_x`.
    markers: tuple[tuple[str, int], ...] = ()
    #: The frame-0x40 record while the MENU page shows (:data:`MENU_RECORD_SIZE` bytes),
    #: else empty: the main screen.
    menu: bytes = b""

    def __post_init__(self) -> None:
        """Refuse a frame or menu record of the wrong size or an unknown scope sub-state."""
        if len(self.frame) != FRAME_SIZE:
            msg = f"frame 0x20 has {FRAME_SIZE} bytes, not {len(self.frame)}"
            raise ValueError(msg)
        if self.menu and len(self.menu) != MENU_RECORD_SIZE:
            msg = f"the menu record has {MENU_RECORD_SIZE} bytes, not {len(self.menu)}"
            raise ValueError(msg)
        if self.scope not in (SPLIT, SPECTRUM_ONLY):
            msg = f"unknown scope sub-state {self.scope!r}"
            raise ValueError(msg)
        if not self.table:
            object.__setattr__(self, "table", STAND_IN_TABLE)


# ------------------------------------------------------------------------- scope sub-states (§7.13)


def power_on_scope(menu_158: int) -> str:
    """The sub-state the New layout starts in: SPECTRUM ONLY for 158 = 5, else SPLIT.

    The stock SPECTRUM/WATER FALL bit (frame 0x21 byte 0 bit 6) is ignored in the New layout.
    """
    return SPECTRUM_ONLY if menu_158 == MENU_158_SPECTRUM else SPLIT


def after_scope_tap(scope: str, *, transmitting: bool) -> str:
    """The sub-state after a tap on the scope: a toggle in receive, a no-op in transmit."""
    if transmitting:
        return scope
    return SPECTRUM_ONLY if scope == SPLIT else SPLIT


@dataclass(frozen=True)
class Segment:
    """``rows`` screen rows from ``screen_y`` held in buffer rows ``first``... of ``base``."""

    what: str
    base: int
    first: int
    rows: int
    screen_y: int

    @property
    def start(self) -> int:
        """The address of the segment's first byte."""
        return self.base + self.first * ROW_BYTES

    @property
    def end(self) -> int:
        """The address one past the segment's last byte."""
        return self.start + self.rows * ROW_BYTES


def buffer_map(scope: str) -> tuple[Segment, ...]:
    """Where each sub-state's rows live in A+B and C (one blit per segment, §7.13).

    SPLIT: the waterfall's first 58 rows in A+B (row 0 is the stock line painter's row), its
    last 13 rows in C rows 40-52, the spectrum in C rows 0-39. SPECTRUM ONLY: A row 0 is
    left to the stock line painter, so the fill uses A+B rows 1-57 and C rows 0-55.
    """
    spectrum_y, fall_y = BOXES["spectrum"][1], BOXES["waterfall"][1]
    if scope == SPLIT:
        head = BUFFER_A_ROWS
        return (
            Segment("spectrum", BUFFER_C, 0, SPECTRUM_ROWS, spectrum_y),
            Segment("waterfall", BUFFER_A, 0, head, fall_y),
            Segment("waterfall", BUFFER_C, SPECTRUM_ROWS, WATERFALL_ROWS - head, fall_y + head),
        )
    head = BUFFER_A_ROWS - 1
    return (
        Segment("spectrum", BUFFER_A, 1, head, spectrum_y),
        Segment("spectrum", BUFFER_C, 0, SPECTRUM_ONLY_ROWS - head, spectrum_y + head),
    )


# The engine's split-buffer data for each sub-state (§7.13; layout_state2.md §15.2, §18).

#: The per-state path byte: auto (bit 6), force the WATER FALL path, force the SPECTRUM path.
PATH_AUTO, PATH_WATERFALL, PATH_SPECTRUM = 0, 1, 2
#: The painter's fill mode 1: the row table (level-coloured fill, h = N - 1 - r).
FILL_TABLE: Final = 1
#: The cell each sub-state's extra blit (hook kind 3) borrows: the one its forced path leaves
#: idle (layout_state2.md §15.1). SPLIT forces WATER FALL, whose blits use the waterfall and
#: WATER FALL spectrum cells, so the SPECTRUM cell 0x0C37D2A4 is idle. SPECTRUM ONLY forces
#: SPECTRUM, whose main blit itself goes through 0x0C37D2A4, so its extra part must borrow
#: the idle waterfall cell 0x0C37D2A8 [verified by emulation, test_new_layout_kind3.py].
EXTRA_CELLS: Final = {SPLIT: 0x0C37D2A4, SPECTRUM_ONLY: 0x0C37D2A8}
#: The rows the stock line painter scrolls (A only), and the most a split head may use.
STOCK_WATERFALL_ROWS, SPLIT_HEAD_MAX = 29, 58
#: A scroll record of W = 0 moves nothing (S3a: W 0 and 1 are explicit no-ops, the count
#: tested before the loop): SPECTRUM ONLY has no waterfall.
NO_SCROLL_ROWS: Final = 0
#: Both row tables live in C's last three rows, spare in both sub-states, so a toggle never
#: rebuilds them: the SPECTRUM ONLY table (113 words), then the SPLIT table (40 words).
TABLES_AT: Final = BUFFER_C + (BUFFER_C_ROWS - 3) * ROW_BYTES


def table_address(scope: str) -> int:
    """Where the sub-state's row table (RGB565 per row height, 0 = floor) lives."""
    return TABLES_AT if scope == SPECTRUM_ONLY else TABLES_AT + 2 * SPECTRUM_ONLY_ROWS


@dataclass(frozen=True)
class Blit:
    """One blit call: the main part, and the extra part a kind-3 entry adds (or None)."""

    call: str
    main: Segment
    extra: Segment | None


@dataclass(frozen=True)
class EngineData:
    """A sub-state's data for the engine (§7.13).

    The painter block's fields (fill 1, no row map): N, buffer, split k, second part and
    row table. The scroll record: W, k and tail Q. The blits, and the path byte.
    """

    path: int
    rows: int
    buffer: int
    split: int
    second: int
    table: int
    scroll: tuple[int, int, int]
    blits: tuple[Blit, ...]


def engine_data(scope: str) -> EngineData:
    """The engine data of ``scope``, derived from :func:`buffer_map`."""
    segments = buffer_map(scope)
    parts = {what: [s for s in segments if s.what == what] for what in ("spectrum", "waterfall")}
    blits = tuple(
        Blit(what, found[0], found[1] if len(found) > 1 else None)
        for what, found in parts.items()
        if found
    )
    spectrum = parts["spectrum"]
    split = spectrum[0].rows if len(spectrum) > 1 else 0
    if fall := parts["waterfall"]:
        scroll = (sum(s.rows for s in fall), fall[0].rows, fall[1].start)
    else:
        scroll = (NO_SCROLL_ROWS, 0, 0)
    return EngineData(
        path=PATH_WATERFALL if scope == SPLIT else PATH_SPECTRUM,
        rows=sum(s.rows for s in spectrum),
        buffer=spectrum[0].start,
        split=split,
        second=spectrum[1].start if split else 0,
        table=table_address(scope),
        scroll=scroll,
        blits=blits,
    )


def make_frame(fields: dict[int, int | bytes], *, base: bytes | None = None) -> bytes:
    """A frame 0x20: ``base`` (or all zero but the channel and tag spaces) under ``fields``.

    A ``bytes`` value fills consecutive frame bytes from its index.
    """
    if base is None:
        frame = bytearray(FRAME_SIZE)
        frame[0] = 0x20
        frame[41:56] = b" " * 15
    else:
        frame = bytearray(base)
    for index, value in fields.items():
        if isinstance(value, bytes):
            frame[index : index + len(value)] = value
        else:
            frame[index] = value
    return bytes(frame)


def bcd(hz: int) -> bytes:
    """A frequency as the 10 BCD digits of frame bytes 10-14."""
    digits = f"{hz:010d}"
    return bytes(int(digits[i]) << 4 | int(digits[i + 1]) for i in range(0, 10, 2))


def frequency(raw: bytes) -> int:
    """Frame bytes 10-14 (or 15-19) as Hz; a nibble of 0xA (keypad blank) counts as 0."""
    out = 0
    for byte in raw:
        for nibble in (byte >> 4, byte & 0xF):
            out = 10 * out + (nibble if nibble < 10 else 0)  # noqa: PLR2004
    return out


def vfo_a_text(raw: bytes) -> str:
    """The VFO-A digits as drawn: ``MMM.kkk.hh`` (100 MHz to 10 Hz, the eight stock digits).

    Leading zeros of the MHz group are blank (keeping one digit), and a keypad blank (nibble
    0xA, 0xFF2016 b6) draws as a space. The stock leading-zero rule (fb8 b6) is to be copied
    in PR 2 once the bench has settled it (§7.11).
    """
    return vfo_a_slots(raw).lstrip()


def vfo_a_slots(raw: bytes) -> str:
    """The ten VFO-A slots ``MMM.kkk.hh`` before :func:`vfo_a_text` strips leading blanks."""
    nibbles = [n for byte in raw for n in (byte >> 4, byte & 0xF)][1:9]
    chars = [" " if n >= 10 else str(n) for n in nibbles]  # noqa: PLR2004
    for i in range(2):
        if chars[i] in " 0":
            chars[i] = " "
        else:
            break
    text = "".join(chars)
    return f"{text[:3]}.{text[3:6]}.{text[6:]}"


def state_badge(frame: bytes) -> str:
    """The state badge text, from frame byte 5 (§7.10)."""
    return STATES.get(frame[5], "VFO-A")


def channel_badge(frame: bytes) -> str | None:
    """The memory channel badge text (§7.10), or None outside the memory states."""
    state, channel = frame[5], printable(frame[41:44]).rstrip(" ")
    names = {3: "MT", 4: "HOME", 5: "PMS", 6: "QMB", 7: "MT", 9: "EMG"}
    if state in names:
        return names[state]
    if state == 8:  # noqa: PLR2004 - 5 MHz channel
        return f"5M-{channel}"
    if state == 2:  # noqa: PLR2004 - memory
        prefix = "P" if channel[-1:] in ("L", "U") else "M"
        return f"{prefix}-{channel}"
    return None


def printable(raw: bytes) -> str:
    """``raw`` as text: printable ASCII (0x20-0x7E) kept, every other byte a space.

    MAIN passes tag bytes through unfiltered (§7.10); the stock DG-ID routine draws nothing
    but keeps the cell for a byte it has no glyph for [verified, 0x0C0192B2], and the New
    layout does the same for every text it copies from the frame.
    """
    return "".join(chr(b) if 0x20 <= b <= 0x7E else " " for b in raw)  # noqa: PLR2004


def tag(frame: bytes) -> str:
    """The memory tag, frame bytes 44-55 (:func:`printable`), trailing spaces trimmed."""
    return printable(frame[44:56]).rstrip(" ")


def dgid_text(frame: bytes) -> str:
    """The DG-ID text that replaces the VFO-A digits while frame byte 2 bit 4 is set.

    As the stock routine 0x0C013B86 [verified]: the 8 characters of bytes 72-79 unless
    byte 72 is 0, then the 2 of bytes 80-81 unless byte 80 is 0; :func:`printable`,
    trailing spaces trimmed.
    """
    head = frame[72:80] if frame[72] else b" " * 8
    tail = frame[80:82] if frame[80] else b""
    return printable(head + tail).rstrip(" ")


# ------------------------------------------------------------------------- tiles (§7.5)

ATT_CODE, IPO_CODE, TUNER_CODE, SPLIT_CODE, VOX_CODE = 5, 6, 7, 8, 9
SCOPE_CODE: Final = 0xF0
#: Touch codes 80-87 run whatever the last F page left in RAM (one of them is MOX).
F_MENU_CODES: Final = range(80, 88)


@dataclass(frozen=True)
class Tile:
    """One tile: label and value on one line, the value white when active, and its code."""

    label: str
    value: str
    active: bool
    code: int


def tiles(frame: bytes) -> tuple[Tile, ...]:
    """The four tiles from frame bytes 36 and 37 (§7.5, known states first)."""
    c, d = frame[36], frame[37]
    preamp = (c >> 2) & 3
    tuner = (c >> 5) & 3
    shift, vox = d & 7, c & 3
    if shift == 1:
        fourth = Tile("SPLIT", "ON", active=True, code=SPLIT_CODE)
    elif shift in (2, 3, 4):
        fourth = Tile("RPT", ("DUP", "-", "+")[shift - 2], active=True, code=SPLIT_CODE)
    elif vox in (1, 2):
        fourth = Tile("VOX", ("ON", "D.VOX")[vox - 1], active=True, code=VOX_CODE)
    else:
        fourth = Tile("SPLIT", "OFF", active=False, code=SPLIT_CODE)
    return (
        Tile("ATT", "ON" if c & 0x10 else "OFF", active=bool(c & 0x10), code=ATT_CODE),
        Tile("IPO", ("-", "AMP1", "AMP2", "IPO")[preamp], active=preamp in (1, 2), code=IPO_CODE),
        Tile("TUNER", ("OFF", "ON", "ATAS", "OFF")[tuner], active=tuner in (1, 2), code=TUNER_CODE),
        fourth,
    )


#: AGC codes in frame byte 35 bits 2-0: "AGC as applied" from MAIN RAM 0xFF2044, per WS7
#: rx-state-bits (pending merge); MAIN side verified by WS7. Code 0 means "no data" (stock
#: MAIN), so the whole AGC/NB/DNR group is hidden; codes 1-7 index this tuple from 1.
#: AUTO-x shows as "AGC-A" + the speed.
AGC_CODES: Final = ("FAST", "MID", "SLOW", "OFF", "AUTO-FAST", "AUTO-MID", "AUTO-SLOW")
AGC_TEXT: Final = {"FAST": "AGC-F", "MID": "AGC-M", "SLOW": "AGC-S", "OFF": "AGC-OFF",
                   "AUTO-FAST": "AGC-AF", "AUTO-MID": "AGC-AM",
                   "AUTO-SLOW": "AGC-AS"}  # fmt: skip
#: Frame byte 37 bit 5: the extended-TX indicator, (0xFFB468 == 0xA5) written both ways,
#: per WS7 ws7-ext-tx-label (agreed, pending merge; ``analysis/tft/ext_tx_label.md``).
#: Safety: shown whenever set, in receive and transmit.
EXT_TX_BIT: Final = 0x20
EXT_TX_RGB: Final = 0xFF00FF


@dataclass(frozen=True)
class DspState:
    """AGC, NB and DNR as WS7's MAIN patch sends them (rx-state-bits, #99)."""

    agc: str
    nb: bool
    dnr: bool


def dsp_state(frame: bytes) -> DspState | None:
    """AGC/NB/DNR from frame 0x20, or None when AGC is 0 ("no data").

    Bits (per WS7 rx-state-bits, pending merge; MAIN side verified by WS7; free in the
    stock TFT, verified): AGC byte 35 bits 2-0, NB byte 38 bit 5, DNR byte 38 bit 4.
    One decode for the status-line badges now and tiles later; the gate lives only here,
    so a WS7 change touches this function alone.
    """
    code = frame[35] & 7
    if code == 0:
        return None
    return DspState(AGC_CODES[code - 1], nb=bool(frame[38] & 0x20), dnr=bool(frame[38] & 0x10))


def dsp_badges(state: DspState | None) -> tuple[str, ...]:
    """The badge texts, left to right: AGC, then NB and DNR when on."""
    if state is None:
        return ()
    return (AGC_TEXT[state.agc], *(["NB"] if state.nb else []), *(["DNR"] if state.dnr else []))


@dataclass(frozen=True)
class Touch:
    """A hit-area table entry: code, x, y, w, h (the hit test is inclusive of x + w, y + h)."""

    code: int
    x: int
    y: int
    w: int
    h: int

    def covers(self, x: int, y: int) -> bool:
        """The stock hit test 0x0C01D9F0's rule (§2, verified)."""
        return self.x <= x <= self.x + self.w and self.y <= y <= self.y + self.h


#: The stock soft keys of table 0 (§2, verified): codes 0-3, 71 x 28 at y 209.
SOFT_KEYS: Final = tuple(Touch(i, 3 + 81 * i, 209, 71, 28) for i in range(4))


def touch_table(frame: bytes) -> tuple[Touch, ...]:
    """Table 0 in the New layout: soft keys, the four tiles, the scope (nine entries)."""
    tile_entries = tuple(
        Touch(t.code, 1 + TILE_PITCH * i, 52, 78, 27) for i, t in enumerate(tiles(frame))
    )
    return (*SOFT_KEYS, *tile_entries, Touch(SCOPE_CODE, 2, 89, 315, 114))


def hit(table: Sequence[Touch], x: int, y: int) -> int | None:
    """The code of the first entry that covers (x, y), as the stock hit test walks them."""
    return next((t.code for t in table if t.covers(x, y)), None)


# ------------------------------------------------------------------------- RF-P bar (§7.9)


def full_scale(hz: int) -> int:
    """The bar's full scale in watts: 100 on HF/50 MHz, 50 on 144/430 MHz."""
    return 50 if hz >= VHF else 100


def segment_watts(k: int, scale: int) -> float:
    """The power segment ``k`` (0-31) stands for: its upper edge, in watts."""
    return (k + 1) * scale / BAR_SEGMENTS


def red_zone(mode: int, hz: int) -> frozenset[int]:
    """Segment indices drawn red when lit: 90-100 W on HF/50 MHz, above 25 W in AM."""
    scale = full_scale(hz)
    limit = 25 if mode == AM else 90
    return frozenset(k for k in range(BAR_SEGMENTS) if segment_watts(k, scale) > limit)


def yellow_zone(mode: int, hz: int) -> frozenset[int]:
    """Segment indices drawn yellow when lit: 80-90 W on HF/50 MHz outside AM."""
    if mode == AM or hz >= VHF:
        return frozenset()
    return frozenset(
        k
        for k in range(BAR_SEGMENTS)
        if 80 < segment_watts(k, 100) <= 90  # noqa: PLR2004
    )


def lit_segments(value: int, scale: int) -> int:
    """round(32 v / FS) with v capped at FS, rounding halves up (integer arithmetic)."""
    return (BAR_SEGMENTS * min(value, scale) + scale // 2) // scale


def bar_segments(frame: bytes) -> tuple[int, ...]:
    """The 32 segment colours (0xRRGGBB) of the status-line bar, from frame bytes 6, 7, 9-14.

    The zones apply only to the RF PWR function (byte 6 = 1); any other MULTI function is a
    plain bar on a 0-100 scale, as stock.
    """
    function, value, mode = frame[6], frame[7], frame[9] >> 4
    hz = frequency(vfo_a_bytes(frame))
    if function != RF_PWR:
        lit = lit_segments(value, 100)
        return tuple(BAR_ON if k < lit else BAR_OFF for k in range(BAR_SEGMENTS))
    scale = full_scale(hz)
    lit = lit_segments(value, scale)
    red, yellow = red_zone(mode, hz), yellow_zone(mode, hz)
    out = []
    for k in range(BAR_SEGMENTS):
        if k >= lit:
            out.append(BAR_OFF)
        elif k in red:
            out.append(BAR_RED)
        elif k in yellow:
            out.append(BAR_YELLOW)
        else:
            out.append(BAR_ON)
    return tuple(out)


def bar_ticks(frame: bytes) -> tuple[int, ...]:
    """The x of each tick (5, 25 and 50 W, RF PWR only), in the gap after its segment."""
    if frame[6] != RF_PWR:
        return ()
    scale = full_scale(frequency(vfo_a_bytes(frame)))
    return tuple(BAR_X0 + BAR_PITCH * (BAR_SEGMENTS * watts // scale) - 1 for watts in (5, 25, 50))


# ------------------------------------------------------------------------- spectrum (§7.7)


def level(value: int, height: int) -> int:
    """The stock painters' bar level: clamp(floor(H v / 255) - 1, 0, H - 1).

    Floor, not round: the painter divides by 255 with the magic multiply 0x80808081 and
    ``shad`` -7 (``layout_state2.md`` §8, verified by differential emulation).
    """
    return min(max((height * value) // 255 - 1, 0), height - 1)


def row_colours(height: int, ref: int, k: int, palette: Sequence[int]) -> tuple[int, ...]:
    """The RGB565 colour of each row height h (0 = floor): the waterfall colour of v_h.

    v_h = ceil((h + 1) 255 / H), the lowest sample that lights row h; its colour is the
    waterfall's ``palette[clamp(((4 v_h - 4 ref)(16 + k)) >> 8, 0, 63)]``, and index 0 (below
    the window) takes the stock floor colour.
    """
    out = []
    for h in range(height):
        sample = ((h + 1) * 255 + height - 1) // height
        index = waterfall.colour_index(4 * sample, ref, k)
        out.append(FLOOR_565 if index == 0 else palette[index])
    return tuple(out)


#: Without tft-waterfall the waterfall keeps stock's 29-colour palettes and mapping.
STOCK_STEPS: Final = 29


def stock_colour_index(value: int) -> int:
    """The stock waterfall painter's palette index for the 8-bit sample ``value``.

    ``28 - clamp(floor(29 v / 255) - 1, 0, 28)``: floor, not round (0x0C015F8E-0x0C016034,
    verified by emulating the stock painter for every v and every menu 118 value).
    """
    last = STOCK_STEPS - 1
    return last - min(max(STOCK_STEPS * value // 255 - 1, 0), last)


def row_colours_stock(height: int, palette: Sequence[int]) -> tuple[int, ...]:
    """:func:`row_colours` for a build without tft-waterfall: the stock mapping.

    Its palette (29 words, strongest first) has no window and no floor colour.
    """
    return tuple(
        palette[stock_colour_index(((h + 1) * 255 + height - 1) // height)] for h in range(height)
    )


def level_sprite(
    height: int, ref: int, k: int, palette: Sequence[int]
) -> tuple[tuple[int, ...], ...]:
    """The H x H fill sprite, ``sprite[h][l]``: row h of a bar of level l.

    Rows 0..l take the row colours; rows above the bar stay the key 0xF81F, which the painter
    writes as 0, as stock. There is no white cap (§7.7).
    """
    colours = row_colours(height, ref, k, palette)
    key = tft_images.rgb565(tft_images.DEFAULT_KEY)
    return tuple(
        tuple(colours[h] if h <= lvl else key for lvl in range(height)) for h in range(height)
    )


@functools.cache
def palettes() -> dict[str, tuple[int, ...]]:
    """The menu 118 palettes, 64 RGB565 words each, from ``ramps.json``."""
    return {
        name: tuple(waterfall.palette(points))
        for name, points in waterfall.load_ramps(RAMPS).items()
    }


def sample_trace(seed: int = 0) -> tuple[int, ...]:
    """A deterministic 299-point scope trace: a noise floor and three carriers."""
    out = []
    for x in range(SCOPE_W):
        noise = ((x * 7919 + seed * 104729) * 2654435761 >> 7) % 23
        value = 28 + noise
        for centre, top, width in ((60, 210, 5), (150 + seed % 7, 150, 9), (240, 95, 3)):
            distance = abs(x - centre)
            if distance < width:
                value = max(value, top - (top - 40) * distance // width)
        out.append(min(value, 255))
    return tuple(out)


# ------------------------------------------------------------------------- art


@dataclass(frozen=True)
class Strip:
    """A key-transparent glyph strip and the constants the drawing code uses with it.

    Glyph ``i`` is the cell at ``x = i * cell``. Drawn with its pen at (x, baseline), its cell
    goes at ``(x + left, baseline - baseline_row)``; the pen then moves by ``advances[c]``.
    Every non-key pixel is ink, painted in the caller's colour (a 1-bit mask).
    """

    name: str
    chars: str
    pixmap: tft_images.Pixmap
    cell: int
    left: int
    baseline_row: int
    advances: dict[str, int]
    key: int

    def advance(self, char: str) -> int:
        """The pen advance of ``char``; a character the strip lacks advances as its ``0``.

        Such a character draws nothing: the CLAR offset is ASCII from MAIN, so a byte that is
        not a digit, a point or a sign keeps its tabular cell blank (the hook's font does the
        same, :func:`mask_font` with ``partial``).
        """
        return self.advances.get(char, self.advances.get("0", 0))

    def width(self, text: str) -> int:
        """The pen advance of ``text``."""
        return sum(self.advance(c) for c in text)


@dataclass(frozen=True)
class Art:
    """Every New-layout image drawn from the patch set: strips and arc scales by name."""

    strips: dict[str, Strip]
    arcs: dict[str, tft_images.Pixmap]
    specs: dict[str, tft_generated.ArcScale]


def _strip(name: str, spec: tft_generated.GlyphStrip, font: glyphs.Font, key: int) -> Strip:
    drawn = tft_generated.glyph_strip(spec, font, key)
    points = [
        p
        for char in spec.chars
        for polygon in glyphs.outline(font, char, spec.size, 0, 0)
        for p in polygon
    ]
    left = math.floor(min(x for x, _ in points))
    advances = {c: round(glyphs.advance(font, c, spec.size)) for c in spec.chars}
    if name.startswith("nl-digits"):  # tabular digits, so a frequency never shifts sideways
        pitch = max(advances[c] for c in "0123456789")
        advances |= dict.fromkeys("0123456789", pitch)
    return Strip(
        name, spec.chars, drawn.pixmap, drawn.cell_width, left, drawn.baseline, advances,
        tft_images.rgb565(key),
    )  # fmt: skip


@functools.cache
def load_art(root: Path = ROOT, path: Path = PATCH_SET) -> Art:
    """Draw every ``[[generated]]`` image of the New-layout patch set with the pinned fonts."""
    patch_set = PatchSet.from_bytes(path.read_bytes(), source=path.name)
    images = [i for i in patch_set.images if i.generator is not None]
    loaded = fonts.load(
        root, {n for i in images if i.generator for n in tft_generated.fonts_used(i.generator)}
    )
    strips, arcs, specs = {}, {}, {}
    for image in images:
        generator = image.generator
        if isinstance(generator, tft_generated.GlyphStrip):
            key = tft_images.DEFAULT_KEY if image.key is None else image.key
            strips[image.name] = _strip(image.name, generator, loaded[generator.font], key)
        elif isinstance(generator, tft_generated.ArcScale):
            arcs[image.name] = tft_generated.draw(generator, loaded)
            specs[image.name] = generator
    return Art(strips, arcs, specs)


# ------------------------------------------------------------------------- meter calibration (§7.8)

#: The stock meter table T (RAM, .data; ``analysis/tft/scope_layouts.md`` §7.8): the bar
#: meter routine 0x0C014EBE lights T[v] of its 75 segments for the ADC channel 0 byte v.
METER_TABLE: Final = 0x0C37D3C0
#: T's initial image in ROM, copied to RAM at start-up by the section entry at 0x0C260914.
METER_TABLE_ROM: Final = 0x0C269500
#: The stock bar: 75 segments, 2 px wide on a 3 px pitch from art column 46 (images 129,
#: 135, 143), clipped to 3 (T[v] - 1) + 49 columns.
METER_SEGMENTS, METER_X0, METER_PITCH = 75, 46, 3
#: Columns from the scale's start (46) to its last labelled tick (262): 72 pitches.
SCALE_COLUMNS: Final = 216
#: Needle positions: segments 1..73 map to 0..72; the last two segments (past the scale's
#: end tick) stay at the end.
NEEDLE_STEPS: Final = SCALE_COLUMNS // METER_PITCH + 1
#: The labelled ticks of the stock scales (label, art column), measured on images 136-141:
#: the S scale on every image, the lower scale on its own image.
STOCK_SCALES: Final[dict[str, tuple[tuple[str, float], ...]]] = {
    "S": (("1", 58), ("3", 82), ("5", 106), ("7", 130), ("9", 154), ("+20", 190), ("+40", 226),
          ("+60", 262)),
    "PO": (("0", 46), ("10", 100), ("50", 172), ("100", 217), ("150", 262)),
    "SWR": (("1.0", 46), ("1.5", 91), ("2.0", 115), ("3.0", 154), ("5.0", 190)),
    "COMP": (("0", 46), ("5", 91), ("10", 133), ("15", 175), ("20", 217)),
    "ID": (("0", 46), ("5", 96), ("10", 146), ("15", 196), ("20", 246)),
    "VDD": (("0", 46), ("10", 172), ("13.8", 229.5)),
    "ALC": (("zone end", 164),),
}  # fmt: skip
#: The stock image that carries each lower scale (the S scale is on all six).
STOCK_SCALE_IMAGES: Final = {"ALC": 136, "COMP": 137, "ID": 138, "PO": 139, "SWR": 140, "VDD": 141}
#: A host stand-in for T, linear over 1..75. NOT the stock table: the previews use it when no
#: firmware is at hand; the golden tests use the real T from the user's image.
STAND_IN_TABLE: Final = tuple(1 + (74 * v + 127) // 255 for v in range(256))


def fraction(column: float) -> float:
    """Where a stock scale column sits on our arc: (column - 46) / 216."""
    return (column - METER_X0) / SCALE_COLUMNS


def needle_step(segments: int) -> int:
    """The needle position 0..72 for a bar of ``segments`` lit segments (T[v])."""
    return min(max(segments - 1, 0), NEEDLE_STEPS - 1)


def needle(spec: tft_generated.ArcScale, step: int) -> tuple[tuple[int, int], tuple[int, int]]:
    """The needle's two end points in the art at position ``step`` (0..72).

    The sweep fraction is step / 72, so the needle points where the stock bar would end on
    the same printed scale (every arc places its ticks at :func:`fraction` of the stock
    columns).
    """
    at = needle_step(step + 1) / (NEEDLE_STEPS - 1)
    (x0, y0), (x1, y1) = spec.point(spec.needle_inner, at), spec.point(spec.needle_outer, at)
    return (round(x0), round(y0)), (round(x1), round(y1))


def line_pixels(ends: tuple[tuple[int, int], tuple[int, int]]) -> tuple[tuple[int, int], ...]:
    """The pixels of a 1 px Bresenham line between two end points, both included."""
    (x0, y0), (x1, y1) = ends
    dx, dy = abs(x1 - x0), -abs(y1 - y0)
    sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
    error, out = dx + dy, [(x0, y0)]
    while (x0, y0) != (x1, y1):
        twice = 2 * error
        if twice >= dy:
            error, x0 = error + dy, x0 + sx
        if twice <= dx:
            error, y0 = error + dx, y0 + sy
        out.append((x0, y0))
    return tuple(out)


def needle_spans(
    ends: tuple[tuple[int, int], tuple[int, int]], width: int = NEEDLE_WIDTH
) -> tuple[tuple[int, int, int], ...]:
    """The needle as row spans (y, x first, x last), top row first: what the TFT code fills.

    A line's pixels in one row are contiguous, so each row is one filled rectangle. Each span
    is widened ``width - 1`` px to the right, so the needle is ``width`` px wide.
    """
    rows: dict[int, list[int]] = {}
    for x, y in line_pixels(ends):
        rows.setdefault(y, []).append(x)
    return tuple((y, min(xs), max(xs) + width - 1) for y, xs in sorted(rows.items()))


# ------------------------------------------------------------------------- needle routine (§7.8)

#: The stock drawing calls the routine uses, as the meter routine's bar clear does
#: (0x0C015128-0x0C015182): set clip, set colour, fill rect; ctx is the word at CTX_CELL.
CTX_CELL: Final = 0x0C31CEA0
SET_CLIP, SET_COLOUR, FILL_RECT = 0x0C0287BC, 0x0C0288B0, 0x0C025B1C
#: The fill paints a rect's 1 px edge in the pen colour (ctx + 36, SET_COLOUR) and its
#: interior in a second colour, ctx + 60, which 0x0C055950(ctx, 0x00RRGGBB) sets (it also
#: keeps the colour as given at ctx + 648) [verified by emulation, layout_state2.md §21].
#: Stock sets both before each fill, through 0x0C02886C; a stock text routine leaves ctx +
#: 60 white on the main screen. So every New fill sets both to its colour (PR 3d).
SET_FILL: Final = 0x0C055950
#: The two context words SET_FILL writes (the converted colour and the colour as given).
FILL_WORD, FILL_GIVEN = 60, 648
#: The FPSCR mask stock applies after every call (``and`` 0xFFE7FFFF).
FPSCR_MASK: Final = 0xFFE7FFFF
#: A rect is (x min, y min, x max, y max), s16 each. The stock fill includes its far edges
#: (0; 1 would make them exclusive) [verified by emulation: 0x0C03740C -> 0x0C025B1C ->
#: 0x0C053AC8 fills w = x1 - x0 + 1, h = y1 - y0 + 1; layout_state2.md §3.1, §18,
#: test_the_stock_fill_includes_the_far_edges].
RECT_FAR_EDGE: Final = 0
RECT_BYTES: Final = 8
#: Band block: clip rect (8), colour (4), then one u16 offset per needle step.
BLOCK_HEADER: Final = 12


def rect(x0: int, y0: int, x1: int, y1: int, far: int = RECT_FAR_EDGE) -> bytes:
    """The stock rect covering pixels x0..x1, y0..y1 (both included)."""
    return b"".join(v.to_bytes(2, "big", signed=True) for v in (x0, y0, x1 + far, y1 + far))


def band_block(
    spec: tft_generated.ArcScale, at: tuple[int, int], rgb: int, far: int = RECT_FAR_EDGE
) -> bytes:
    """The needle routine's data for one band, art placed at ``at`` on the screen.

    Clip rect (the art's box), colour 0x00RRGGBB, then per step an offset to its span list:
    a u16 count and that many rects (one per row of the needle).
    """
    x, y = at
    head = rect(x, y, x + spec.width - 1, y + spec.height - 1, far) + rgb.to_bytes(4, "big")
    lists = []
    for step in range(NEEDLE_STEPS):
        spans = needle_spans(needle(spec, step))
        body = b"".join(rect(a + x, row + y, b + x, row + y, far) for row, a, b in spans)
        lists.append(len(spans).to_bytes(2, "big") + body)
    offsets, cursor = [], BLOCK_HEADER + 2 * NEEDLE_STEPS
    for item in lists:
        offsets.append(cursor.to_bytes(2, "big"))
        cursor += len(item)
    return head + b"".join(offsets) + b"".join(lists)


def needle_asm() -> str:
    """SH-2A source of the needle routine (our own code).

    Called with r4 = a band block (:func:`band_block`) and r5 = the step (clamped to 0..72).
    It sets the clip to the band's box and the needle colour (pen and interior,
    :data:`SET_FILL`), fills one rect per span, and resets the clip to the whole surface. The
    two interior-colour words of the context (:data:`FILL_WORD`, :data:`FILL_GIVEN`) are put
    back as it found them. It saves r10-r14 and PR, and applies stock's FPSCR mask after
    every call, as the stock meter routine does.
    """
    fix = ("\tsts fpscr,r2", "\tmov.l 95f,r1", "\tand r1,r2", "\tlds r2,fpscr")
    return "\n".join(
        (
            "\tmovmu.l r10,@-r15",
            "\tmov r4,r14",
            "\tmov r5,r10",
            f"\tmov #{NEEDLE_STEPS - 1},r1",
            "\tcmp/hi r1,r10",
            "\tbf 3f",
            "\tmov r1,r10",
            "3:\tmov.l 91f,r13",
            "\tmov.l @r13,r13",
            # the fill colour words as the caller left them (put back at the end)
            f"\tmov.l @({FILL_WORD},r13),r0",
            "\tmov.l r0,@-r15",
            f"\tmov.l @({FILL_GIVEN},r13),r0",
            "\tmov.l r0,@-r15",
            "\tmov r13,r4",
            "\tmov r14,r5",
            "\tmov.l 92f,r3",
            "\tjsr/n @r3",
            *fix,
            "\tmov r13,r4",
            "\tmov.l @(8,r14),r5",
            "\tmov.l 93f,r3",
            "\tjsr/n @r3",
            *fix,
            "\tmov r13,r4",
            "\tmov.l @(8,r14),r5",
            "\tmov.l 96f,r3",
            "\tjsr/n @r3",
            *fix,
            "\tmov r10,r0",
            "\tadd r0,r0",
            f"\tadd #{BLOCK_HEADER},r0",
            "\tmov.w @(r0,r14),r12",
            "\textu.w r12,r12",
            "\tadd r14,r12",
            "\tmov.w @r12+,r11",
            "\textu.w r11,r11",
            "\ttst r11,r11",
            "\tbt 2f",
            "1:\tmov r13,r4",
            "\tmov r12,r5",
            "\tmov.l 94f,r3",
            "\tjsr/n @r3",
            *fix,
            f"\tadd #{RECT_BYTES},r12",
            "\tdt r11",
            "\tbf 1b",
            "2:\tmov r13,r4",
            "\tmov #0,r5",
            "\tmov.l 92f,r3",
            "\tjsr/n @r3",
            *fix,
            "\tmov.l @r15+,r0",
            f"\tmov.l r0,@({FILL_GIVEN},r13)",
            "\tmov.l @r15+,r0",
            f"\tmov.l r0,@({FILL_WORD},r13)",
            "\tmovmu.l @r15+,r10",
            "\trts/n",
            "\t.align 2",
            f"91:\t.long 0x{CTX_CELL:08X}",
            f"92:\t.long 0x{SET_CLIP:08X}",
            f"93:\t.long 0x{SET_COLOUR:08X}",
            f"94:\t.long 0x{FILL_RECT:08X}",
            f"95:\t.long 0x{FPSCR_MASK:08X}",
            f"96:\t.long 0x{SET_FILL:08X}",
            "",
        )
    )


#: Placement in the freed frame block, just below the art (lowest 0x0C0DC150): the routine,
#: then the outer (S/TX) band block, then the inner (PO) band block, each word-aligned.
NEEDLE_AT: Final = 0x0C0D9400
#: The New layout's share of the freed tail starts here (layout_state2.md §20, S3b); Classic
#: owns everything below it.
NEW_TAIL_FLOOR: Final = 0x0C0CC000
NEEDLE_CODE_MAX: Final = 0x100
ART_FLOOR: Final = 0x0C0DC150
#: The firmware guard exempts assembly records up to 4096 bytes, so a band block is placed
#: as contiguous sections of at most this many bytes.
SECTION_MAX: Final = 4096
#: The bands' art positions, by art name.
NEEDLE_BANDS: Final = (("nl-arc-s", "outer"), ("nl-arc-po-inner", "inner"))


def needle_words(block: bytes) -> str:
    """``block`` as SH-2A ``.word`` lines (8 per line), for a display ``[[section]]``."""
    words = [f"0x{int.from_bytes(block[i : i + 2], 'big'):04X}" for i in range(0, len(block), 2)]
    return "".join(f"\t.word {', '.join(words[i : i + 8])}\n" for i in range(0, len(words), 8))


def needle_layout(art: Art) -> tuple[tuple[str, int, str], ...]:
    """The needle sections: (name, address, asm), the routine, then each band block in parts.

    Raises:
        ValueError: the blocks run into the art above them.
    """
    at = {"outer": ARC_OUTER_AT, "inner": ARC_INNER_AT}
    out = [("needle", NEEDLE_AT, needle_asm())]
    cursor = NEEDLE_AT + NEEDLE_CODE_MAX
    for name, where in NEEDLE_BANDS:
        block = band_block(art.specs[name], at[where], NEEDLE)
        for part, start in enumerate(range(0, len(block), SECTION_MAX)):
            piece = block[start : start + SECTION_MAX]
            out.append((f"needle-{where}-{part}", cursor + start, needle_words(piece)))
        cursor += (len(block) + 3) & ~3
    if cursor > ART_FLOOR:
        msg = f"needle data ends at 0x{cursor:X}, above the art at 0x{ART_FLOOR:X}"
        raise ValueError(msg)
    return tuple(out)


# ------------------------------------------------------------------------- meter hook (§7.8)


def frame_gate(ctx_literal: str, stock: str) -> tuple[str, ...]:
    """Rule P0 for a hook: branch to ``stock`` unless the screen frame is a New-drawn one.

    New-drawn frames are 0x20, 0x21 and the MENU page 0x40 (whose New version keeps the New
    top, :func:`menu_asm`).

    ``ctx_literal`` is the hook's pool label holding :data:`CTX_CELL`; the frame-ID byte is
    read at a 20-bit offset from it, so the pool gains no 0x0C37Dxxx literal (its 0xD30C
    halfword would look like a ``mov.l`` to preflight T6). Clobbers r0 and r1. Without it the
    meter and digits hooks drew the New arcs and digits over Classic pages such as MENU
    (maintainer, 2026-12-05).
    """
    return (
        f"\tmov.l {ctx_literal},r1",
        f"\tmovi20 #{FRAME_ID_ADDRESS - CTX_CELL},r0",
        "\tmov.b @(r0,r1),r0",
        f"\tcmp/eq #{MENU_FRAME_ID},r0",
        "\tbt p0_ok",
        "\tand #0xFE,r0",
        f"\tcmp/eq #{FRAME_IDS[0]},r0",
        f"\tbf {stock}",
        "p0_ok:",
    )


#: The stock meter routine and the two literal-pool words its callers load it from (each read
#: by one ``mov.l`` followed by ``jsr/n``, r4 = the common block). The hook replaces both.
STOCK_METER: Final = 0x0C014EBE
METER_LITERALS: Final = (0x0C00A704, 0x0C00AF2C)
#: The stock calls the hook makes: the frame-record lookup, the ADC read, the blit.
RECORD, ADC_READ, BLIT = 0x0C019D02, 0x0C0024F0, 0x0C025A00
#: Where stock keeps the ADC byte v, and the bar table T (256 x u32, §7.8).
METER_V: Final = 0x0C31CEA4
METER_T: Final = 0x0C37D3C0
#: The frame-0x21 record (the lookup's argument); its byte 0 bit 3 is menu 159 = NEW.
FRAME_21: Final = 0x21
STYLE_NEW_BIT: Final = 0x08
#: The hook's place, below the needle routine in the New layout's share of the freed tail.
METER_AT: Final = 0x0C0D9200
METER_CODE_MAX: Final = 0x200
#: The outer arc images in the hook's cell table: S (receive), then frame byte 3's meters.
OUTER_ARCS: Final = ("S", *METERS)


def band_addresses(art: Art) -> dict[str, int]:
    """The address of each band block ("outer", "inner") in :func:`needle_layout`."""
    cursor, out = NEEDLE_AT + NEEDLE_CODE_MAX, {}
    at = {"outer": ARC_OUTER_AT, "inner": ARC_INNER_AT}
    for name, where in NEEDLE_BANDS:
        out[where] = cursor
        cursor += (len(band_block(art.specs[name], at[where], NEEDLE)) + 3) & ~3
    return out


def meter_asm(art: Art, cells: Mapping[str, int]) -> str:
    """SH-2A source of the New-layout meter hook (our code), linked at :data:`METER_AT`.

    Called in place of the stock meter routine with r4 = the common block (frame byte i at
    r4 + i - 1). On a frame other than 0x20 / 0x21 (rule P0, :func:`frame_gate`), without a
    frame-0x21 record, or with record byte 0 bit 3 clear (Classic),
    it jumps to the stock routine with r4 unchanged. Otherwise, as ``_meter`` in the model:
    it reads v through the ADC routine and stores it where stock does, blits the outer arc
    (S in receive, the selected meter in transmit; an unknown selection shows PO) and draws
    its needle at T[v] - 1, blits the PO arc and, in transmit, draws the PO needle at
    T[PO7 << 1] - 1 when MAIN's marker is set, else at T[v] - 1 when METER = PO. The needle
    routine clamps the step to 0..72. ``cells`` maps image names to their pointer cells.
    """
    fix = ("\tsts fpscr,r2", "\tmov.l 95f,r1", "\tand r1,r2", "\tlds r2,fpscr")
    bands = band_addresses(art)
    outer, inner = art.specs[ARC_IMAGES["S"]], art.specs["nl-arc-po-inner"]

    def blit(spec: tft_generated.ArcScale, at: tuple[int, int]) -> tuple[str, ...]:
        return (
            "\tmov #0,r1",
            "\tmov.l r1,@-r15",
            f"\tmov #{spec.height},r1",
            "\tmov.l r1,@-r15",
            f"\tmovi20 #{spec.width},r1",
            "\tmov.l r1,@-r15",
            "\tmov.l 94f,r4",
            "\tmov.l @r4,r4",
            f"\tmov #{at[0]},r6",
            f"\tmov #{at[1]},r7",
            "\tmov.l 93f,r3",
            "\tjsr/n @r3",
            *fix,
            "\tadd #12,r15",
        )

    def needle_call(block: int) -> tuple[str, ...]:
        return (f"\tmovi20 #{block - NEEDLE_AT},r4", "\tmov.l 97f,r1", "\tadd r1,r4",
                "\tmov r1,r3", "\tjsr/n @r3", *fix)  # fmt: skip

    # r5 = T[index] - 1. T = METER_V + a 20-bit immediate: a pool literal that small would be a
    # new low-window literal for preflight T6, and T's own address has a 0xDnxx halfword.
    def step(index: str) -> tuple[str, ...]:
        return (f"\tmov {index},r0", "\tshll2 r0", f"\tmovi20 #{METER_T - METER_V},r1",
                "\tmov.l 92f,r2",
                "\tadd r2,r1", "\tmov.l @(r0,r1),r5", "\tadd #-1,r5")  # fmt: skip

    # Cells as offsets from NEEDLE_AT: no literal-pool halfword then looks like a mov.l
    # (0xDnxx) whose slot preflight T6 would have to review (the cells are 0x0C0Dxxxx).
    arcs = ", ".join(f"0x{cells[ARC_IMAGES[name]] - NEEDLE_AT:04X}" for name in OUTER_ARCS)
    return "\n".join(
        (
            "\tmovmu.l r12,@-r15",
            "\tmov r4,r14",
            *frame_gate("94f", "8f"),
            f"\tmov #{FRAME_21},r4",
            "\tmov.l 90f,r3",
            "\tjsr/n @r3",
            *fix,
            "\ttst r0,r0",
            "\tbt 8f",
            "\tmov.b @r0,r0",
            f"\ttst #{STYLE_NEW_BIT},r0",
            "\tbt 8f",
            # the whole context to the save area; if a word does not stick, the stock meter
            "\tmov.l 88f,r3",
            "\tjsr/n @r3",
            "\ttst r0,r0",
            "\tbt 8f",
            "\tmov #0,r4",
            "\tmov.l 91f,r3",
            "\tjsr/n @r3",
            *fix,
            "\textu.b r0,r13",
            "\tmov.l 92f,r1",
            "\tmov.b r13,@r1",
            "\tmov #0,r12",
            "\tmov.b @(1,r14),r0",
            "\ttst #2,r0",
            "\tbt 1f",
            "\tmov.b @(2,r14),r0",
            "\textu.b r0,r0",
            "\tshlr2 r0",
            "\tshlr2 r0",
            f"\tmov #{len(METERS)},r1",
            "\tcmp/hs r1,r0",
            "\tbf 2f",
            "\tmov #0,r0",
            "2:\tadd #1,r0",
            "\tmov r0,r12",
            "1:\tmov r12,r0",
            "\tadd r0,r0",
            "\tmov r0,r1",
            "\tmov.l 89f,r0",
            "\tmov.w @(r0,r1),r5",
            "\textu.w r5,r5",
            "\tmov.l 97f,r1",
            "\tadd r1,r5",
            *blit(outer, ARC_OUTER_AT),
            *step("r13"),
            *needle_call(bands["outer"]),
            "\tmov.l 89f,r0",
            f"\tmov.w @({2 * len(OUTER_ARCS)},r0),r0",
            "\textu.w r0,r5",
            "\tmov.l 97f,r1",
            "\tadd r1,r5",
            *blit(inner, ARC_INNER_AT),
            "\tmov.b @(1,r14),r0",
            "\ttst #2,r0",
            "\tbt 7f",
            "\tmov.b @(9,r14),r0",
            f"\ttst #{PO_MARKER},r0",
            "\tbt 3f",
            "\textu.b r0,r0",
            "\tshlr2 r0",
            "\tshlr2 r0",
            "\tshlr r0",
            "\tshll2 r0",
            "\tshll2 r0",
            "\tmov r0,r1",
            "\tmov.b @(13,r14),r0",
            "\tand #15,r0",
            "\tor r1,r0",
            "\tadd r0,r0",
            "\tmov r0,r1",
            *step("r1"),
            "\tbra 4f",
            "\tnop",
            "3:\tmov.b @(2,r14),r0",
            "\textu.b r0,r0",
            "\tshlr2 r0",
            "\tshlr2 r0",
            "\ttst r0,r0",
            "\tbf 7f",
            *step("r13"),
            f"4:{needle_call(bands['inner'])[0]}",
            *needle_call(bands["inner"])[1:],
            # the scale names and the TX cue, then the context back (PR 3c)
            "7:\tmov r12,r4",
            "\tmov.b @(1,r14),r0",
            "\tand #2,r0",
            "\tmov r0,r5",
            "\tmov.l 87f,r3",
            "\tjsr/n @r3",
            "\tmovmu.l @r15+,r12",
            "\trts/n",
            "8:\tmov r14,r4",
            "\tmovmu.l @r15+,r12",
            "\tmov.l 9f,r3",
            "\tjmp @r3",
            "\tnop",
            "\t.align 2",
            f"87:\t.long 0x{METER_TEXT_AT:08X}",
            f"88:\t.long 0x{METER_BEGIN_AT:08X}",
            "89:\t.long 98f",
            f"9:\t.long 0x{STOCK_METER:08X}",
            f"90:\t.long 0x{RECORD:08X}",
            f"91:\t.long 0x{ADC_READ:08X}",
            f"92:\t.long 0x{METER_V:08X}",
            f"93:\t.long 0x{BLIT:08X}",
            f"94:\t.long 0x{CTX_CELL:08X}",
            f"95:\t.long 0x{FPSCR_MASK:08X}",
            f"97:\t.long 0x{NEEDLE_AT:08X}",
            f"98:\t.word {arcs}, 0x{cells['nl-arc-po-inner'] - NEEDLE_AT:04X}",
            "",
        )
    )


# ------------------------------------------------------------------------- VFO-A digits

#: The stock VFO-A digit routine (0x0C0136AC: eight 32 x 31 digits and two points at y 18)
#: and the one literal-pool word its caller 0x0C009B3C loads it from (``mov.l`` + ``jsr/n``,
#: r4 = the common block). With frame byte 2 bit 4 (DG-ID text) the caller draws 0x0C013B86
#: instead and the hook is not called.
STOCK_DIGITS: Final = 0x0C0136AC
DIGITS_LITERAL: Final = 0x0C009C24
#: The hook's place, below the meter hook, and the VFO-A glyphs' place at the floor of the
#: New layout's share of the freed tail (layout_state2.md §20).
DIGITS_AT: Final = 0x0C0D8E00
DIGITS_CODE_MAX: Final = 0x400
GLYPHS_AT: Final = NEW_TAIL_FLOOR
#: The VFO-A characters, one keyed image each (Saira Semi Condensed Italic, 30 px/em, #169),
#: so the hook blits a character from its own cell with the stock blit.
VFO_A_CHARS: Final = "0123456789."
#: Slot modes in the hook's table: the low nibble (else the high one), a point, a leading
#: MHz digit (blank while zero, as :func:`vfo_a_slots`).
SLOT_LOW, SLOT_POINT, SLOT_LEADING = 1, 2, 4
#: The glyph table's entry size: cell offset, left, top row, width, height (u16 each).
GLYPH_ENTRY: Final = 16


def vfo_a_glyph(char: str) -> str:
    """The image name of VFO-A character ``char``."""
    return "nl-a-dot" if char == "." else f"nl-a-{char}"


def vfo_a_pens(art: Art) -> tuple[int, ...]:
    """The pen x of each of the ten slots, right-aligned to the VFO-A box (tabular digits)."""
    pitch = max(art.strips[vfo_a_glyph(c)].advances[c] for c in "0123456789")
    point = art.strips[vfo_a_glyph(".")].advances["."]
    pens, x = [], BOXES["vfo-a"][2]
    for char in reversed("MMM.kkk.hh"):
        x -= point if char == "." else pitch
        pens.append(x)
    return tuple(reversed(pens))


def vfo_a_baseline(art: Art) -> int:
    """The VFO-A baseline: the tallest glyph's top on the box's top row."""
    return BOXES["vfo-a"][1] + max(art.strips[vfo_a_glyph(c)].baseline_row for c in VFO_A_CHARS)


def vfo_a_slot_table() -> tuple[tuple[int, int], ...]:
    """Per slot: the common-block offset of its frame byte (frame byte 10 is r4 + 9) and mode."""
    out, digit = [], 0
    for char in "MMM.kkk.hh":
        if char == ".":
            out.append((0, SLOT_POINT))
            continue
        nibble = digit + 1  # of frame bytes 10-14, high nibble first
        mode = (SLOT_LOW if nibble % 2 else 0) | (SLOT_LEADING if digit < 2 else 0)  # noqa: PLR2004
        out.append((9 + nibble // 2, mode))
        digit += 1
    return tuple(out)


def clear_block() -> bytes:
    """A one-step band block for the needle routine: the VFO-A box filled black."""
    box = rect(*BOXES["vfo-a"])
    head = box + BLACK.to_bytes(4, "big")
    return head + (BLOCK_HEADER + 2).to_bytes(2, "big") + (1).to_bytes(2, "big") + box


def digits_asm(art: Art, cells: Mapping[str, int]) -> str:
    """SH-2A source of the VFO-A digits hook (our code), linked at :data:`DIGITS_AT`.

    Called in place of the stock digit routine with r4 = the common block. On a frame other
    than 0x20 / 0x21 (rule P0), without a frame-0x21 record, or with record byte 0 bit 3
    clear (Classic), it jumps to the stock
    routine with r4 unchanged. Otherwise, as ``_digits`` in the model: it fills the VFO-A box
    black through the needle routine and blits each non-blank slot's glyph (a nibble of 10 or
    more, or a leading MHz zero, is blank; the points always draw). ``cells`` maps image
    names to their pointer cells.
    """
    fix = ("\tsts fpscr,r2", "\tmov.l 95f,r1", "\tand r1,r2", "\tlds r2,fpscr")
    baseline = vfo_a_baseline(art)
    slots = [
        line
        for (offset, mode), pen in zip(vfo_a_slot_table(), vfo_a_pens(art), strict=True)
        for line in (f"\t.byte 0x{offset:02X}, {mode}", f"\t.word {pen}")
    ]
    glyphs = []
    for char in VFO_A_CHARS:
        strip = art.strips[vfo_a_glyph(char)]
        top = baseline - strip.baseline_row
        glyphs.append(
            f"\t.word 0x{cells[vfo_a_glyph(char)] - GLYPHS_AT:04X}, {strip.left & 0xFFFF}, {top}, "
            f"{strip.pixmap.width}, {strip.pixmap.height}, 0, 0, 0"
        )
    return "\n".join(
        (
            "\tmovmu.l r8,@-r15",
            "\tmov r4,r14",
            *frame_gate("94f", "8f"),
            f"\tmov #{FRAME_21},r4",
            "\tmov.l 90f,r3",
            "\tjsr/n @r3",
            *fix,
            "\ttst r0,r0",
            "\tbt 8f",
            "\tmov.b @r0,r0",
            f"\ttst #{STYLE_NEW_BIT},r0",
            "\tbt 8f",
            "\tmov.l 89f,r4",
            "\tmov #0,r5",
            "\tmov.l 97f,r3",
            "\tjsr/n @r3",
            *fix,
            "\tmov.l 88f,r13",
            "\tmov.l 87f,r10",
            "\tmov.l 86f,r9",
            "\tmov #1,r12",
            "\tmov #10,r11",
            "1:\tmov.b @(1,r13),r0",
            "\textu.b r0,r8",
            f"\ttst #{SLOT_POINT},r0",
            "\tbf 5f",
            "\tmov.b @r13,r0",
            "\textu.b r0,r0",
            "\tmov.b @(r0,r14),r0",
            "\textu.b r0,r1",
            "\tmov r8,r0",
            f"\ttst #{SLOT_LOW},r0",
            "\tbf 2f",
            "\tshlr2 r1",
            "\tshlr2 r1",
            "2:\tmov r1,r0",
            "\tand #15,r0",
            "\tmov r0,r1",
            "\tmov r8,r0",
            f"\ttst #{SLOT_LEADING},r0",
            "\tbt 3f",
            "\ttst r12,r12",
            "\tbt 3f",
            "\ttst r1,r1",
            "\tbt 6f",
            "\tmov #9,r2",
            "\tcmp/hi r2,r1",
            "\tbt 6f",
            "\tmov #0,r12",
            "3:\tmov #9,r2",
            "\tcmp/hi r2,r1",
            "\tbt 6f",
            "\tbra 4f",
            "\tmov r1,r0",
            f"5:\tmov #{VFO_A_CHARS.index('.')},r0",
            "4:\tshll2 r0",
            "\tshll2 r0",
            "\tadd r10,r0",
            "\tmov r0,r8",
            "\tmov #0,r1",
            "\tmov.l r1,@-r15",
            "\tmov.w @(8,r8),r0",
            "\textu.w r0,r1",
            "\tmov.l r1,@-r15",
            "\tmov.w @(6,r8),r0",
            "\textu.w r0,r1",
            "\tmov.l r1,@-r15",
            "\tmov.w @(2,r13),r0",
            "\textu.w r0,r6",
            "\tmov.w @(2,r8),r0",
            "\tadd r0,r6",
            "\tmov.w @(4,r8),r0",
            "\textu.w r0,r7",
            "\tmov.w @r8,r5",
            "\textu.w r5,r5",
            "\tadd r9,r5",
            "\tmov.l 94f,r4",
            "\tmov.l @r4,r4",
            "\tmov.l 93f,r3",
            "\tjsr/n @r3",
            *fix,
            "\tadd #12,r15",
            "6:\tadd #4,r13",
            "\tdt r11",
            "\tbf 1b",
            "\tmovmu.l @r15+,r8",
            "\trts/n",
            "8:\tmov r14,r4",
            "\tmovmu.l @r15+,r8",
            "\tmov.l 9f,r3",
            "\tjmp @r3",
            "\tnop",
            "\t.align 2",
            "86:\t.long " + f"0x{GLYPHS_AT:08X}",
            "87:\t.long 98f",
            "88:\t.long 96f",
            "89:\t.long 99f",
            f"9:\t.long 0x{STOCK_DIGITS:08X}",
            f"90:\t.long 0x{RECORD:08X}",
            f"93:\t.long 0x{BLIT:08X}",
            f"94:\t.long 0x{CTX_CELL:08X}",
            f"95:\t.long 0x{FPSCR_MASK:08X}",
            f"97:\t.long 0x{NEEDLE_AT:08X}",
            "96:",
            *slots,
            "98:",
            *glyphs,
            "99:",
            needle_words(clear_block()).rstrip("\n"),
            "",
        )
    )


#: Frame byte 10 bit 4: MAIN's po-in-tx marker (#172, ``analysis/tft/po_in_tx.md``).
PO_MARKER: Final = 0x10


def po7(frame: bytes) -> int | None:
    """PO in transmit from MAIN's po-in-tx patch (#172), 0-127, or None when not sent.

    Valid only with the TX bit (byte 2 bit 1) and the marker (byte 10 bit 4) both set.
    PO7 = (byte 10 bits 7-5) << 4 | byte 14 bits 3-0, equal to MAIN's PO byte 0xFF242A >> 1,
    the value stock sends to the D/A for METER = PO.
    """
    if not (frame[2] & 2 and frame[10] & PO_MARKER):
        return None
    return ((frame[10] >> 5) & 7) << 4 | (frame[14] & 0xF)


def vfo_a_bytes(frame: bytes) -> bytes:
    """Frame bytes 10-14 (VFO-A BCD) for display and band decoding.

    In transmit, the po-in-tx nibbles (byte 10 bits 7-4, byte 14 bits 3-0: the 1 GHz and
    1 Hz digits, which the New layout never shows) are masked out (#172).
    """
    raw = bytearray(frame[10:15])
    if frame[2] & 2:
        raw[0] &= 0x0F
        raw[4] &= 0xF0
    return bytes(raw)


def po_step(screen: Screen) -> int | None:
    """The inner (PO) needle position, or None when it is parked (hidden).

    The single accessor for PO in transmit:

    1. MAIN's po-in-tx value (#172) when sent: T[PO7 << 1], the PO bar stock would show;
    2. otherwise stage N2: while transmitting with METER = PO, the same ADC value as the
       outer needle;
    3. otherwise parked.
    """
    frame = screen.frame
    value = po7(frame)
    if value is not None:
        return needle_step(screen.table[value << 1])
    if not frame[2] & 2 or frame[3] >> 4 != 0:
        return None
    return needle_step(screen.table[screen.meter])


# ---------------------------------------------------------------------- status line (§7.5, PR 3a)

#: The stock sub display (0x0C00A082: VFO-B, CLAR and C4FM text in y 59-86) and the one
#: literal-pool word the main screen 0x0C008A04 and the MENU routine 0x0C008B58 load it from
#: (five ``mov.l`` + ``jsr/n`` sites, r4 = the common block; the golden test proves it).
STOCK_SUB: Final = 0x0C00A082
SUB_LITERAL: Final = 0x0C008BEC
SUB_LITERAL_READERS: Final = (0x0C008A66, 0x0C008ABA, 0x0C008AE4, 0x0C008B0E, 0x0C008B96)
#: The rows the hook paints over after the stock routine has run (the stock sub display and
#: icon band rows, and the status line): x 0-319, y 59-86.
SUB_BAND: Final = (0, 54, SCREEN_W - 1, 86)
#: Where the hook and its text tables, its colour and bar tables, and the nl-text-9 mask
#: font go (layout_state2.md §20): below the digits hook, above the VFO-A glyphs.
STATUS_AT: Final = 0x0C0D7C00
STATUS_CODE_MAX: Final = 0xE00
#: The colour words and the bar tables (:func:`status_tables`), a ``kind = "bytes"``
#: section of their own: plain values in their natural encoding, no addresses.
STATUS_TABLES_AT: Final = STATUS_AT + STATUS_CODE_MAX
STATUS_TABLES_MAX: Final = 0x400
FONT9_AT: Final = 0x0C0D6000
FONT9_MAX: Final = 0x1C00
#: PR 3c: the tile / channel-badge font (nl-text-11) and the large tag font (nl-tag), as
#: mask fonts in the New layout's free range (layout_state2.md §20).
FONT11_AT: Final = 0x0C0CD000
FONT_TAG_AT: Final = 0x0C0CE000
FONT_MAX: Final = 0x1000
#: PR 3d: the top section (``top_asm``: y 0-53 cleared, the arc box, the right column, the
#: VFO-B row) and the VFO-B digit mask font (``nl-digits-b``), in the New layout's free
#: range 0x0C0CF000-0x0C0D59FF (layout_state2.md §20). The section is its own assembly (one
#: section stays under the firmware guard's 4096 bytes); it calls the status hook's
#: helpers through the ``bra`` table at STATUS_AT + 16 (:data:`HELPERS`), with r9 (the
#: scratch frame), r13 (the status hook's pool) and r14 (the common block) as that hook
#: set them, and its own pool's address in the scratch word :data:`TOP_POOL_SLOT`.
TOP_AT: Final = 0x0C0CF000
TOP_STAG_AT: Final = TOP_AT + 4
TOP_MAX: Final = 0x1000
FONTB_AT: Final = 0x0C0D0000
FONTB_MAX: Final = 0x800
HELPERS: Final = ("s_colour", "s_fill", "s_rects", "s_text", "s_right", "s_width", "s_copy",
                  "s_trim", "s_acc", "s_clip", "s_chan", "s_vfob")  # fmt: skip
HELPER_BASE: Final = 16
TOP_POOL_SLOT: Final = 60
#: The hook's other entries, at fixed offsets from :data:`STATUS_AT` (one ``bra`` each):
#: the DG-ID text (the top bar calls it in place of the stock routine), and the meter
#: hook's context save and labels.
DGID_AT: Final = STATUS_AT + 4
METER_BEGIN_AT: Final = STATUS_AT + 8
METER_TEXT_AT: Final = STATUS_AT + 12
#: The stock DG-ID text routine (eight 27 x 31 images at x 45 + 29 i, y 18, and two font-4
#: characters at (278, 34) [verified by emulation]) and the one literal-pool word its caller
#: 0x0C009B46 loads it from (``mov.l`` + ``jsr/n``, r4 = the common block) [verified].
STOCK_DGID: Final = 0x0C013B86
DGID_LITERAL: Final = 0x0C009C28
#: The tag fits the large font up to the tag box's width, else the tile font (§7.10).
TAG_FIT: Final = 141
#: The mask font: 96 advance bytes, 95 u16 offsets, then per glyph a u8 rect count and
#: rects (x0, y0, x1, y1) as s8 relative to the pen and the baseline.
FONT_FIRST, FONT_GLYPHS, FONT_OFFSETS = 32, 95, 96
#: The status-line strings the hook draws from fixed tables.
TONES: Final = ("ENC", "DEC", "DCS")
#: The bar's parameter entries: RF PWR by (VHF, AM), then any other MULTI function.
BAR_ENTRY: Final = 8
OTHER_FUNCTION: Final = 4
#: The drawing context is 684 bytes [verified: 0x0C0557C2 allocates it with
#: 0x0C02F280(1, 0, 684) and clears 684 bytes; layout_state2.md §21]. Our calls change more
#: than the clip (ctx + 24) and colour (ctx + 36, + 640): the fill's outline step 0x0C053644
#: also clears ctx + 50, and a wide pen uses ctx + 452 to + 604 as scratch [verified]. So
#: the hook copies the whole context, as the stock routine left it, to CTX_SAVE_AT, and
#: copies it back after the overdraw. The context is 4-aligned (stock reads ctx + 36 with
#: mov.l), so the copy is 171 long words.
CTX_BYTES: Final = 684
#: The save area, in the New layout's part of the freed block (layout_state2.md §20). That
#: the loaded image is writable at run time is inferred, as for the scope state byte; the
#: bench writability gate covers it. The hook reads every saved word back, and if one did
#: not stick it returns at once, so the stock sub display stays: a safe failure.
CTX_SAVE_AT: Final = 0x0C0D5D00


def ctx_save_asm() -> str:
    """The save area's section: 684 zero bytes at build time, the context copy at run time.

    A section, so the hook's pointer to it lands on declared bytes (preflight T7) and the
    allocation is in the patch set, not only in the notes.
    """
    return f"\t.space {CTX_BYTES}\n"


#: The hook's stack scratch: rect (0-7), ctx (8), advance (12), count (16), last colour
#: (20), pen x (24), saved pointer (28), text buffer (32-47), font (48), and three words
#: for the tiles and the meter labels (52-63).
SCRATCH: Final = 64
TEXT_BUFFER: Final = 32
FONT_SLOT: Final = 48


def glyph_rects(strip: Strip, char: str) -> tuple[tuple[int, int, int, int], ...]:
    """The ink of ``char`` as rects (x0, y0, x1, y1), relative to the pen and the baseline.

    Row runs of non-key pixels, merged down while a run repeats on the next row, so each
    rect is one stock fill. Together they are exactly the pixels ``Canvas.text`` puts.
    """
    index = strip.chars.index(char)
    open_runs: dict[tuple[int, int], int] = {}
    out: list[tuple[int, int, int, int]] = []
    for row, pixels in enumerate([*strip.pixmap.rows, []]):
        cells = [
            column
            for column in range(strip.cell)
            if pixels and pixels[index * strip.cell + column] != strip.key
        ]
        runs: set[tuple[int, int]] = set()
        for column in cells:
            if runs and (start := next((a for a, b in runs if b == column - 1), None)) is not None:
                runs.discard((start, column - 1))
                runs.add((start, column))
            else:
                runs.add((column, column))
        out.extend(
            (run[0], open_runs.pop(run), run[1], row - 1) for run in sorted(set(open_runs) - runs)
        )
        for run in runs:
            open_runs.setdefault(run, row)
    dx, dy = strip.left, -strip.baseline_row
    return tuple(sorted((a + dx, b + dy, c + dx, d + dy) for a, b, c, d in out))


def mask_font(strip: Strip, *, partial: bool = False) -> bytes:
    """The status hook's font table for ``strip`` (printable ASCII, see :data:`FONT_FIRST`).

    With ``partial`` the strip may lack characters: each one it lacks gets no ink and the
    advance of its ``0`` (:meth:`Strip.advance`), as the model draws it (the VFO-B digits).

    Raises:
        ValueError: a strip without every printable ASCII character (unless ``partial``),
            or an offset that does not fit the table's s8 / u8 / u16 fields.
    """
    chars = [chr(FONT_FIRST + i) for i in range(FONT_GLYPHS)]
    if strip.chars != "".join(chars) and not partial:
        msg = f"{strip.name} is not the printable-ASCII strip"
        raise ValueError(msg)
    head = bytes(strip.advance(c) for c in chars) + bytes(FONT_OFFSETS - FONT_GLYPHS)
    lists, offsets = [], []
    cursor = FONT_OFFSETS + 2 * FONT_GLYPHS
    for char in chars:
        rects = glyph_rects(strip, char) if char in strip.chars else ()
        values = [v for r in rects for v in r]
        if len(rects) > 0xFF or any(not -128 <= v <= 127 for v in values):  # noqa: PLR2004
            msg = f"glyph {char!r} does not fit the font table"
            raise ValueError(msg)
        body = bytes([len(rects)]) + bytes(v & 0xFF for v in values)
        offsets.append(cursor.to_bytes(2, "big"))
        lists.append(body)
        cursor += len(body)
    return head + b"".join(offsets) + b"".join(lists)


def font_words(strip: Strip) -> str:
    """:func:`mask_font` as ``.word`` lines, padded to a whole halfword."""
    table = mask_font(strip)
    return needle_words(table + bytes(len(table) % 2))


def bar_params(*, vhf: bool, am: bool, rf: bool) -> tuple[int, int, int, tuple[int, ...]]:
    """(red from, yellow from, lit table, ticks) of one bar entry, from the §7.9 model.

    The red zone is the segments from the first red one to the end, and the yellow zone runs
    from its first segment up to the red one; the hook compares k with the two bounds.

    Raises:
        ValueError: a zone that is not of that shape.
    """
    if not rf:
        return BAR_SEGMENTS, BAR_SEGMENTS, 0, ()
    hz = VHF if vhf else 14_000_000
    mode = AM if am else 0
    red, yellow = red_zone(mode, hz), yellow_zone(mode, hz)
    red_from = min(red, default=BAR_SEGMENTS)
    yellow_from = min(yellow, default=red_from)
    if red != set(range(red_from, BAR_SEGMENTS)) or yellow != set(range(yellow_from, red_from)):
        msg = "a bar zone the hook cannot draw"
        raise ValueError(msg)
    frame = make_frame({6: RF_PWR, 10: bcd(hz)})
    return red_from, yellow_from, int(vhf), bar_ticks(frame)


def bar_tables() -> bytes:
    """The hook's bar data: five 8-byte entries, then the lit-segment tables (100 W, 50 W).

    Entry: red from, yellow from, tick count, three tick x, lit table, pad. Entries 0-3 are
    RF PWR at (VHF, AM) = (0,0), (0,1), (1,0), (1,1); entry 4 is any other MULTI function.
    Each lit table holds the lit-segment count of every meter value 0-255.
    """
    out = b""
    for vhf, am, rf in ((0, 0, 1), (0, 1, 1), (1, 0, 1), (1, 1, 1), (0, 0, 0)):
        red, yellow, table, ticks = bar_params(vhf=bool(vhf), am=bool(am), rf=bool(rf))
        out += bytes([red, yellow, len(ticks), *ticks, *bytes(3 - len(ticks)), table, 0])
    for scale in (100, 50):
        out += bytes(lit_segments(v, scale) for v in range(256))
    return out


def status_colours() -> dict[str, int]:
    """The status hook's colours (0x00RRGGBB), in their order in :func:`status_tables`."""
    return {
        "black": BLACK, "white": WHITE, "scale": SCALE_NAME, "grey": GREY_DIGITS,
        "text": MODE_B_TEXT, "hiswr": HI_SWR_FILL, "on": BAR_ON, "off": BAR_OFF,
        "red": BAR_RED, "yellow": BAR_YELLOW, "tick": TICK, "ext": EXT_TX_RGB,
        "tile": TILE_FILL, "value-off": VALUE_OFF, "channel": CHANNEL_FILL, "tag": TAG_BLUE,
        "mode-a": MODE_A_FILL, "mode-b": MODE_B_FILL,
    }  # fmt: skip


def status_tables() -> bytes:
    """The bytes at :data:`STATUS_TABLES_AT`: the colour words, then the bar tables.

    The colour words are u32 big-endian in the :func:`status_colours` order; then the
    accents' outline and label colours (menu 006, :data:`ACCENTS` order); then come
    :func:`bar_tables`. Values only, no addresses: the hook reaches them through one pool
    pointer each.
    """
    words = b"".join(rgb.to_bytes(4, "big") for rgb in status_colours().values())
    accents = b"".join(a.outline.to_bytes(4, "big") for a in ACCENTS)
    accents += b"".join(a.label.to_bytes(4, "big") for a in ACCENTS)
    accents += b"".join(accent_fill(a).to_bytes(4, "big") for a in ACCENTS)
    accents += b"".join(a.badge_text.to_bytes(4, "big") for a in ACCENTS)
    return words + accents + bar_tables()


#: The accent tables in :func:`status_tables`: outline, label, state-badge fill and text.
ACCENT_TABLES: Final = 4
#: The state badge's fill word for an outline-only accent (RED): no fill, a 1 px outline.
NO_FILL: Final = 0xFFFFFFFF


def accent_fill(colours: Accent) -> int:
    """The state badge's fill (§7.12): the accent, or :data:`NO_FILL` for RED (outline only)."""
    return colours.outline if colours.filled else NO_FILL


def table_words(data: bytes) -> str:
    """``data`` as ``.byte`` lines of 16, the asm of a ``kind = "bytes"`` section."""
    return "".join(
        "\t.byte " + ", ".join(f"0x{b:02X}" for b in data[k : k + 16]) + "\n"
        for k in range(0, len(data), 16)
    )


def status_labels(art: Art) -> dict[str, tuple[str, int, int]]:
    """Fixed texts at fixed pens: name -> (text, pen x, baseline), as ``_status_line`` puts them."""
    strip = art.strips["nl-text-9"]

    def centred(box_name: str, text: str) -> tuple[str, int, int]:
        box = BOXES[box_name]
        return text, (box[0] + box[2] + 1 - strip.width(text)) // 2, box[1] + BADGE_BASELINE_OFFSET

    return {
        "rf": ("RF", 4, STATUS_BASELINE),
        "mlt": ("MLT", 4, STATUS_BASELINE),
        "hi-swr": centred("hi-swr", "HI-SWR"),
        **{t.lower(): centred("tone-badge", t) for t in TONES},
        "rec": centred("rec-badge", "REC"),
        "play": centred("rec-badge", "PLAY"),
        "vox": centred("vox-badge", "VOX"),
        "ext-tx": ("EXT TX", EXT_TX_RIGHT - strip.width("EXT TX"), METER_INNER_BASELINE),
        # the meter's inner-band name: PO, or PO TX in red while transmitting (§7.8, §7.11)
        "po": ("PO", METER_PEN[0], METER_INNER_BASELINE),
        "tx": ("TX", METER_PEN[0] + strip.width("PO") + 3, METER_INNER_BASELINE),
    }


#: The meter labels (``_meter``): the outer scale's name at (4, 10), the inner band's at
#: (4, 50); the outer names by the meter hook's index (0 = S, then :data:`METERS`).
METER_PEN: Final = (4, 10)
METER_INNER_BASELINE: Final = 50
METER_NAMES: Final = ("S", *METERS)
#: Where ``EXT TX`` ends (pen advance), right-aligned on the inner band's baseline: the bottom
#: right of the arc art, clear of the inner scale and its needle. It was drawn in place of the
#: clock until 2026-12-05, when the maintainer asked to keep the clock.
EXT_TX_RIGHT: Final = BOXES["arc-art"][2] - 1
#: Tile records: (label, value) by tile and choice, in the order the hook indexes them:
#: tile 1 by ATT (2), tile 2 by the preamp code (4), tile 3 by the tuner code (4), tile 4
#: by SPLIT OFF, SPLIT, RPT DUP / - / +, VOX, D.VOX (7).
TILE_BASES: Final = (0, 2, 6, 10)


TILE_TOP, TILE_BOTTOM = BOXES["tile-0"][1], BOXES["tile-0"][3]
CHANNEL_BOX: Final = BOXES["channel-badge"]
TAG_BOX: Final = BOXES["tag"]
VFO_A_BOX: Final = BOXES["vfo-a"]
#: In memory states with a tag, the hook clears the VFO-B row right of the channel badge.
TAG_CLEAR: Final = (CHANNEL_BOX[2] + 1, TAG_BOX[1], TAG_BOX[2], TAG_BOX[3])
#: The channel badge's fixed texts and prefixes (:func:`channel_badge`), and the one the
#: hook takes for each state byte 0-9 (0 and 1 are never used: no badge).
CHANNEL_TEXTS: Final = ("", "M-", "MT", "HOME", "PMS", "QMB", "5M-", "EMG")
CHANNEL_STRING: Final = (0, 0, 1, 2, 3, 4, 5, 2, 6, 7)


def tile_records() -> tuple[tuple[str, str], ...]:
    """Every (label, value) a tile can show, in the hook's table order (:data:`TILE_BASES`)."""
    return (
        ("ATT", "OFF"), ("ATT", "ON"),
        ("IPO", "-"), ("IPO", "AMP1"), ("IPO", "AMP2"), ("IPO", "IPO"),
        ("TUNER", "OFF"), ("TUNER", "ON"), ("TUNER", "ATAS"), ("TUNER", "OFF"),
        ("SPLIT", "OFF"), ("SPLIT", "ON"), ("RPT", "DUP"), ("RPT", "-"), ("RPT", "+"),
        ("VOX", "ON"), ("VOX", "D.VOX"),
    )  # fmt: skip


def _sym(name: str) -> str:
    return name.replace("-", "_")


def _rect_words(box: Box) -> str:
    return f"\t.word {box[0]}, {box[1]}, {box[2]}, {box[3]}"


def _asm_pool() -> tuple[str, ...]:
    """Load r13 with the status hook's pool (each entry's prologue)."""
    return ("\tmov.l 0f,r13", "\tbra 1f", "\tnop", "\t.align 2", "0:\t.long pool", "1:")


def _asm_frame() -> tuple[str, ...]:
    """Open the scratch frame at r9 and keep the context pointer at @(8,r9)."""
    return (f"\tadd #-{SCRATCH},r15", "\tmov r15,r9", "\tmov.l a_ctx,r1",
            "\tmov.l @r1,r1", "\tmov.l r1,@(8,r9)")  # fmt: skip


def _asm_font(pointer: str) -> tuple[str, ...]:
    """Select the mask font the pool word ``pointer`` names."""
    return (f"\tmov.l {pointer},r0", f"\tmov.l r0,@({FONT_SLOT},r9)")


def _rect_record(name: str, box: Box) -> str:
    """A one-rect record (count, then x0, y0, x1, y1) labelled ``name``."""
    return f"{name}:\t.word 1\n{_rect_words(box)}"


def _tile_outline(call: Callable[[str], tuple[str, ...]]) -> list[str]:
    """The four 1 px edges of the tile at x (r9 + 52), as stock fills (``s_tile``)."""
    out: list[str] = []
    right = TILE_W - 1
    edges = ((0, TILE_TOP, right, TILE_TOP), (0, TILE_BOTTOM, right, TILE_BOTTOM),
             (0, TILE_TOP, 0, TILE_BOTTOM), (right, TILE_TOP, right, TILE_BOTTOM))  # fmt: skip
    for x0, y0, x1, y1 in edges:
        out += ["\tmov.l @(52,r9),r4", f"\tmov #{y0},r5", "\tmov r4,r6", f"\tadd #{x1},r6",
                f"\tadd #{x0},r4", f"\tmov #{y1},r7", *call("s_fill")]  # fmt: skip
    return out


def _record_tables() -> list[str]:
    """The pointer tables to :func:`_record_texts`: tiles, channel by state, meter names."""
    return [
        "d_tiles:",
        *(f"\t.long t_tl{i}, t_tv{i}" for i in range(len(tile_records()))),
        "d_chan:",
        *(f"\t.long t_ch{index}" for index in CHANNEL_STRING),
        "d_mnames:",
        *(f"\t.long t_mn{i}" for i in range(len(METER_NAMES))),
    ]


def _record_texts() -> dict[str, str]:
    """The status hook's table strings (PR 3c), by symbol suffix.

    Tile labels and values, channel texts and meter names.
    """
    texts = {f"tl{i}": label for i, (label, _) in enumerate(tile_records())}
    texts |= {f"tv{i}": value for i, (_, value) in enumerate(tile_records())}
    texts |= {f"ch{i}": text for i, text in enumerate(CHANNEL_TEXTS)}
    return texts | {f"mn{i}": text for i, text in enumerate(METER_NAMES)}


def status_asm(art: Art) -> str:
    """SH-2A source of the New-layout status-line hook (our code), linked at :data:`STATUS_AT`.

    Called in place of the stock sub display with r4 = the common block. Unless the screen
    frame (0x0C37D30C) is 0x20 or 0x21 (rule P0) and the frame-0x21 record has byte 0 bit 3
    (159 = NEW), it jumps to the stock routine with r4 unchanged. Otherwise it calls the
    stock routine first, so every stock side effect happens as in Classic, and then paints
    over x 0-319, y 59-86 in the same pass: black, then ``_status_line`` of the model. Text
    is the nl-text-9 mask font (:func:`mask_font`), one stock fill per rect, in any colour.
    Around the overdraw it saves the whole drawing context (:data:`CTX_BYTES`) to
    :data:`CTX_SAVE_AT` and copies it back, so the context ends as the stock routine left it.
    """
    fix = ("\tsts fpscr,r2", "\tmov.l a_fpscr,r1", "\tand r1,r2", "\tlds r2,fpscr")
    labels = status_labels(art)
    colour_at = {name: 4 * i for i, name in enumerate(status_colours())}
    accents_at = STATUS_TABLES_AT + 4 * len(colour_at)
    bar_at = accents_at + 4 * ACCENT_TABLES * len(ACCENTS)
    hi = BOXES["hi-swr"]
    gps = BOXES["gps"]
    gps_rects = (
        (gps[0], gps[1], gps[2], gps[1]),
        (gps[0], gps[3], gps[2], gps[3]),
        (gps[0], gps[1], gps[0], gps[3]),
        (gps[2], gps[1], gps[2], gps[3]),
        (gps[0] + 4, gps[1] + 4, gps[0] + 5, gps[1] + 5),
    )
    slots = [
        f"\t.byte 0x{offset + 5 if mode != SLOT_POINT else 0:02X}, {mode}"
        for offset, mode in vfo_a_slot_table()
    ]

    def call(label: str) -> tuple[str, ...]:
        return (f"\tbsr {label}", "\tnop")

    def load_colour(name: str) -> tuple[str, ...]:
        return ("\tmov.l a_colours,r4", f"\tmov.l @({colour_at[name]},r4),r4")

    def colour(name: str) -> tuple[str, ...]:
        return (*load_colour(name), *call("s_colour"))

    def label(name: str) -> tuple[str, ...]:
        return (f"\tmov.l l_{name},r4", *call("s_label"))

    def strings() -> list[str]:
        out = []
        texts = {**{k: v[0] for k, v in labels.items()},
                 **{f"agc{i}": AGC_TEXT[a] for i, a in enumerate(AGC_CODES)},
                 "nb": "NB", "dnr": "DNR"}  # fmt: skip
        texts |= _record_texts()
        for name, text in texts.items():
            out.append(f't_{_sym(name)}:\t.asciz "{text}"')
        return out

    lines = (
        # fixed entries (one bra each): the status line, the DG-ID text, the meter's
        # context save and its labels
        "\tbra e_status",
        "\tnop",
        "\tbra e_dgid",
        "\tnop",
        "\tbra e_mbegin",
        "\tnop",
        "\tbra e_mtext",
        "\tnop",
        # the helpers the top section (top_asm) calls, one bra each at STATUS_AT + 16 + 4 i
        *(line for name in HELPERS for line in (f"\tbra {name}", "\tnop")),
        # the MENU page's entry (MENU_ENTRY_AT): context saved around menu_asm's +4
        "\tbra e_menu",
        "\tnop",
        "e_status:\tmovmu.l r8,@-r15",
        "\tmov r4,r14",
        *_asm_pool(),
        *call("s_new"),
        "\ttst r0,r0",
        "\tbf 1f",
        "8:\tmov r14,r4",
        "\tmov.l a_stock,r3",
        "\tmovmu.l @r15+,r8",
        "\tjmp @r3",
        "\tnop",
        # New: the stock routine first, with every side effect it has
        "1:\tmov r14,r4",
        "\tmov.l a_stock,r3",
        "\tjsr/n @r3",
        *fix,
        *_asm_frame(),
        # the whole context, as the stock routine left it, to the save area
        "\tmov.l @(8,r9),r1",
        *call("s_save"),
        "\ttst r0,r0",
        # the save area did not keep a word: leave the stock sub display as it is
        "\tbt ctx_done",
        *_asm_font("a_font9"),
        "\tmov.l a_band_rect,r4",
        *call("s_clip"),
        *colour("black"),
        "\tmov.l a_band,r4",
        *call("s_rects"),
        # the rule in the accent colour (menu 006; 7-15 as BLUE)
        *call("s_acc"),
        "\tmov.l a_acc_out,r1",
        "\tmov.l @(r0,r1),r4",
        *call("s_colour"),
        "\tmov.l a_rule,r4",
        *call("s_rects"),
        # the MULTI label
        *colour("scale"),
        "\tmov.b @(5,r14),r0",
        f"\tcmp/eq #{RF_PWR},r0",
        "\tmov.l l_mlt,r4",
        "\tbf 1f",
        "\tmov.l l_rf,r4",
        "1:",
        *call("s_label"),
        # the bar: pick the entry
        "\tmov.b @(5,r14),r0",
        f"\tcmp/eq #{RF_PWR},r0",
        "\tbt 1f",
        "\tbra 4f",
        f"\tmov #{OTHER_FUNCTION},r2",
        "1:\tmov.b @(9,r14),r0",
        "\textu.b r0,r1",
        "\tmov.b @(1,r14),r0",
        "\ttst #2,r0",
        "\tbt 1f",
        "\tmov #15,r0",
        "\tand r0,r1",
        "1:\tmov #0,r2",
        "\tmov r1,r3",
        "\tshlr2 r3",
        "\tshlr2 r3",
        "\tmov #9,r0",
        "\tcmp/hi r0,r3",
        "\tbt 2f",
        "\ttst r3,r3",
        "\tbt 2f",
        "\tmov #2,r2",
        "2:\tmov #15,r0",
        "\tand r0,r1",
        "\tmov #9,r0",
        "\tcmp/hi r0,r1",
        "\tbt 3f",
        "\ttst r1,r1",
        "\tbt 3f",
        "\tmov #2,r2",
        "3:\tmov.b @(8,r14),r0",
        "\textu.b r0,r0",
        "\tshlr2 r0",
        "\tshlr2 r0",
        f"\tcmp/eq #{AM},r0",
        "\tmovt r0",
        "\tadd r0,r2",
        "4:\tshll2 r2",
        "\tshll r2",
        "\tmov.l a_bar,r1",
        "\tadd r2,r1",
        "\tmov.l r1,@(28,r9)",
        "\tmov.b @(0,r1),r0",
        "\textu.b r0,r11",
        "\tmov.b @(1,r1),r0",
        "\textu.b r0,r12",
        "\tmov.b @(6,r1),r0",
        "\textu.b r0,r0",
        "\tshll8 r0",
        "\tmov.l a_lit,r2",
        "\tadd r0,r2",
        "\tmov.b @(6,r14),r0",
        "\textu.b r0,r0",
        "\tmov.b @(r0,r2),r10",
        "\textu.b r10,r10",
        # the 32 segments: off / red / yellow / on, the colour set only when it changes
        "\tmov #0,r8",
        "\tmov #-1,r0",
        "\tmov.l r0,@(20,r9)",
        "5:\tmov.l a_colours,r4",
        f"\tmov.l @({colour_at['off']},r4),r4",
        "\tcmp/hs r10,r8",
        "\tbt 6f",
        "\tmov.l a_colours,r4",
        f"\tmov.l @({colour_at['red']},r4),r4",
        "\tcmp/hs r11,r8",
        "\tbt 6f",
        "\tmov.l a_colours,r4",
        f"\tmov.l @({colour_at['yellow']},r4),r4",
        "\tcmp/hs r12,r8",
        "\tbt 6f",
        "\tmov.l a_colours,r4",
        f"\tmov.l @({colour_at['on']},r4),r4",
        "6:\tmov.l @(20,r9),r1",
        "\tcmp/eq r1,r4",
        "\tbt 7f",
        "\tmov.l r4,@(20,r9)",
        *call("s_colour"),
        "7:\tmov r8,r4",
        "\tshll r4",
        "\tadd r8,r4",
        f"\tadd #{BAR_X0},r4",
        "\tmov r4,r6",
        f"\tadd #{BAR_W - 1},r6",
        f"\tmov #{BAR_Y0},r5",
        f"\tmov #{BAR_Y1},r7",
        *call("s_fill"),
        "\tadd #1,r8",
        f"\tmov #{BAR_SEGMENTS},r1",
        "\tcmp/hs r1,r8",
        "\tbf 5b",
        # the ticks
        "\tmov.l @(28,r9),r8",
        "\tmov.b @(2,r8),r0",
        "\textu.b r0,r10",
        "\ttst r10,r10",
        "\tbt 2f",
        *colour("tick"),
        "\tadd #3,r8",
        "1:\tmov.b @r8+,r4",
        "\textu.b r4,r4",
        "\tmov r4,r6",
        f"\tmov #{TICK_Y0},r5",
        f"\tmov #{TICK_Y1},r7",
        *call("s_fill"),
        "\tdt r10",
        "\tbf 1b",
        "2:",
        # memory states: VFO-B text; otherwise the AGC / NB / DNR badges
        "\tmov.b @(7,r14),r0",
        "\tand #15,r0",
        f"\tcmp/eq #{SUB_MEMORY},r0",
        "\tbf 3f",
        *call("s_vfob"),
        "\tadd #-2,r4",
        "\tmov #66,r0",
        "\tmov.b r0,@r4",
        "\tmov #32,r0",
        "\tmov.b r0,@(1,r4)",
        "\tmov.l r4,@(28,r9)",
        *colour("grey"),
        "\tmov.l @(28,r9),r4",
        f"\tmovi20 #{BOXES['vfo-b-text'][2] - 20},r5",
        f"\tmov #{STATUS_BASELINE},r6",
        *call("s_right"),
        "\tbra 9f",
        "\tnop",
        # C4FM R:+ID, or the tag in a memory state with SPLIT (top_asm), in their place
        "3:\tmov.l a_stag,r3",
        "\tjsr/n @r3",
        "\ttst r0,r0",
        "\tbf 9f",
        "\tmov.b @(34,r14),r0",
        "\tand #7,r0",
        "\ttst r0,r0",
        "\tbt 9f",
        "\tmov.l r0,@(28,r9)",
        *colour("text"),
        f"\tmovi20 #{BOXES['dsp-badges'][2]},r0",
        "\tmov.l r0,@(24,r9)",
        "\tmov.b @(37,r14),r0",
        "\ttst #0x10,r0",
        "\tbt 1f",
        "\tmov.l a_dnr,r4",
        *call("s_step"),
        "1:\tmov.b @(37,r14),r0",
        "\ttst #0x20,r0",
        "\tbt 1f",
        "\tmov.l a_nb,r4",
        *call("s_step"),
        "1:\tmov.l @(28,r9),r0",
        "\tadd #-1,r0",
        "\tshll2 r0",
        "\tmov.l a_agc,r1",
        "\tmov.l @(r0,r1),r4",
        *call("s_step"),
        # the tone and REC / PLAY badges (HI-SWR is the meter's, e_mtext)
        "9:\tmov.b @(36,r14),r0",
        "\tshlr2 r0",
        "\tshlr r0",
        "\tand #3,r0",
        "\ttst r0,r0",
        "\tbt 2f",
        "\tmov r0,r8",
        *colour("text"),
        "\tmov r8,r0",
        "\tadd #-1,r0",
        "\tshll2 r0",
        "\tmov.l a_tones,r1",
        "\tmov.l @(r0,r1),r4",
        *call("s_label"),
        "2:\tmov.b @(37,r14),r0",
        "\ttst #0xC0,r0",
        "\tbt 3f",
        "\tmov r0,r8",
        *colour("text"),
        "\tmov r8,r0",
        "\ttst #0x80,r0",
        "\tmov.l l_play,r4",
        "\tbt 1f",
        "\tmov.l l_rec,r4",
        "1:",
        *call("s_label"),
        # VOX while tile 4 shows SPLIT / RPT
        "3:\tmov.b @(36,r14),r0",
        "\ttst #7,r0",
        "\tbt 4f",
        "\tmov.b @(35,r14),r0",
        "\ttst #3,r0",
        "\tbt 4f",
        *colour("text"),
        *label("vox"),
        # GPS mark
        "4:\tmov.b @(37,r14),r0",
        "\ttst #8,r0",
        "\tbt 5f",
        *colour("text"),
        "\tmov.l a_gps,r4",
        *call("s_rects"),
        # the clock, always (EXT TX is the meter's, e_mtext; maintainer, 2026-12-05)
        "5:\tmov r9,r10",
        f"\tadd #{TEXT_BUFFER},r10",
        "\tmov.b @(38,r14),r0",
        "\tbsr s_bcd",
        "\textu.b r0,r1",
        "\tmov #58,r0",
        "\tmov.b r0,@r10",
        "\tadd #1,r10",
        "\tmov.b @(39,r14),r0",
        "\tbsr s_bcd",
        "\textu.b r0,r1",
        "\tmov #0,r0",
        "\tmov.b r0,@r10",
        *colour("text"),
        "\tmov r9,r4",
        f"\tadd #{TEXT_BUFFER},r4",
        f"\tmovi20 #{BOXES['clock'][2]},r5",
        f"\tmov #{STATUS_BASELINE},r6",
        *call("s_right"),
        # the four tiles (§7.5): r5 = the record index, r6 = active
        "7:",
        *_asm_font("a_font11"),
        "\tmov.b @(35,r14),r0",
        "\tshlr2 r0",
        "\tshlr2 r0",
        "\tand #1,r0",
        "\tmov r0,r5",
        "\tmov r0,r6",
        "\tmov #0,r4",
        *call("s_tile"),
        "\tmov.b @(35,r14),r0",
        "\tshlr2 r0",
        "\tand #3,r0",
        *call("s_on12"),
        f"\tadd #{TILE_BASES[1]},r5",
        "\tmov #1,r4",
        *call("s_tile"),
        "\tmov.b @(35,r14),r0",
        "\tshlr2 r0",
        "\tshlr2 r0",
        "\tshlr r0",
        "\tand #3,r0",
        *call("s_on12"),
        f"\tadd #{TILE_BASES[2]},r5",
        "\tmov #2,r4",
        *call("s_tile"),
        "\tmov.b @(36,r14),r0",
        "\tand #7,r0",
        "\tmov r0,r5",
        "\tmov #1,r6",
        "\ttst r0,r0",
        "\tbt 1f",
        "\tmov #4,r1",
        "\tcmp/hi r1,r0",
        "\tbf 2f",
        "1:\tmov.b @(35,r14),r0",
        "\tand #3,r0",
        "\tmov #0,r5",
        "\tmov #0,r6",
        "\ttst r0,r0",
        "\tbt 2f",
        "\tcmp/eq #3,r0",
        "\tbt 2f",
        "\tadd #4,r0",
        "\tmov r0,r5",
        "\tmov #1,r6",
        f"2:\tadd #{TILE_BASES[3]},r5",
        "\tmov #3,r4",
        *call("s_tile"),
        # PR 3d: y 0-53 cleared, the arc box, the right column and the VFO-B row (top_asm)
        "\tmov.l a_top,r3",
        "\tjsr/n @r3",
        *_asm_font("a_font11"),
        # memory states (§7.10): the channel badge and the large tag
        "\tmov.b @(7,r14),r0",
        "\tand #15,r0",
        f"\tcmp/eq #{SUB_MEMORY},r0",
        "\tbf 9f",
        "\tmov.l a_mem_rect,r4",
        *call("s_clip"),
        *call("s_chan"),
        "\ttst r0,r0",
        "\tbt 9f",
        *colour("channel"),
        "\tmov.l a_chan_box,r4",
        *call("s_rects"),
        *colour("white"),
        "\tmov r9,r4",
        f"\tadd #{TEXT_BUFFER},r4",
        *call("s_width"),
        f"\tmovi20 #{CHANNEL_BOX[0] + CHANNEL_BOX[2] + 1},r5",
        "\tsub r0,r5",
        "\tshar r5",
        "\tmov r9,r4",
        f"\tadd #{TEXT_BUFFER},r4",
        f"\tmov #{CHANNEL_BOX[1] + 12},r6",
        *call("s_text"),
        # the tag, right-aligned in the VFO-B row
        "5:\tmov r9,r10",
        f"\tadd #{TEXT_BUFFER},r10",
        "\tmov r14,r4",
        "\tadd #43,r4",
        "\tmov #12,r5",
        *call("s_copy"),
        *call("s_trim"),
        f"\tmov.b @({TEXT_BUFFER},r9),r0",
        "\ttst r0,r0",
        "\tbt 9f",
        *colour("black"),
        "\tmov.l a_tag_clear,r4",
        *call("s_rects"),
        *colour("tag"),
        *call("s_fit"),
        "\tmov r9,r4",
        f"\tadd #{TEXT_BUFFER},r4",
        f"\tmovi20 #{TAG_BOX[2]},r5",
        f"\tmov #{TAG_BOX[3] - 4},r6",
        *call("s_right"),
        # the whole context back as the stock routine left it
        "9:\tmov.l @(8,r9),r1",
        *call("s_restore"),
        f"ctx_done:\tadd #{SCRATCH},r15",
        "\tmovmu.l @r15+,r8",
        "\trts/n",
        # ---- e_dgid: the DG-ID text in the VFO-A box, in place of the stock routine
        "e_dgid:\tmovmu.l r8,@-r15",
        "\tmov r4,r14",
        *_asm_pool(),
        *call("s_new"),
        "\ttst r0,r0",
        "\tbt 8f",
        *_asm_frame(),
        "\tmov.l @(8,r9),r1",
        *call("s_save"),
        "\ttst r0,r0",
        "\tbf 1f",
        f"\tadd #{SCRATCH},r15",
        "8:\tmov r14,r4",
        "\tmov.l a_dgid_stock,r3",
        "\tmovmu.l @r15+,r8",
        "\tjmp @r3",
        "\tnop",
        "1:\tmov.l a_vfoa_rect,r4",
        *call("s_clip"),
        *colour("black"),
        "\tmov.l a_vfoa,r4",
        *call("s_rects"),
        "\tmov r9,r10",
        f"\tadd #{TEXT_BUFFER},r10",
        "\tmov.b @(71,r14),r0",
        "\ttst r0,r0",
        "\tbt 2f",
        "\tmov r14,r4",
        "\tadd #71,r4",
        "\tmov #8,r5",
        *call("s_copy"),
        "\tbra 3f",
        "\tnop",
        "2:\tmov #8,r5",
        "\tmov #32,r0",
        "4:\tmov.b r0,@r10",
        "\tdt r5",
        "\tbf/s 4b",
        "\tadd #1,r10",
        "3:\tmov.b @(79,r14),r0",
        "\ttst r0,r0",
        "\tbt 5f",
        "\tmov r14,r4",
        "\tadd #79,r4",
        "\tmov #2,r5",
        *call("s_copy"),
        "5:",
        *call("s_trim"),
        f"\tmov.b @({TEXT_BUFFER},r9),r0",
        "\ttst r0,r0",
        "\tbt 6f",
        *colour("tag"),
        *call("s_fit"),
        "\tmov r9,r4",
        f"\tadd #{TEXT_BUFFER},r4",
        f"\tmovi20 #{VFO_A_BOX[2]},r5",
        f"\tmov #{VFO_A_BOX[3] - 4},r6",
        *call("s_right"),
        "6:\tmov.l @(8,r9),r1",
        *call("s_restore"),
        f"\tadd #{SCRATCH},r15",
        "\tmovmu.l @r15+,r8",
        "\trts/n",
        # ---- e_mbegin: save the context for the meter hook; r0 = 1, or 0 if a word failed
        "e_mbegin:\tmovmu.l r13,@-r15",
        *_asm_pool(),
        "\tmov.l a_ctx,r1",
        "\tmov.l @r1,r1",
        *call("s_save"),
        "\tmovmu.l @r15+,r13",
        "\trts/n",
        # ---- e_mtext: r4 = the outer scale (0 = S), r5 = transmitting; the meter's
        # labels, then the context back as e_mbegin saved it
        "e_mtext:\tmovmu.l r8,@-r15",
        *_asm_pool(),
        *_asm_frame(),
        "\tmov.l r4,@(52,r9)",
        "\tmov.l r5,@(56,r9)",
        *_asm_font("a_font9"),
        "\tmov.l a_arc_rect,r4",
        *call("s_clip"),
        *colour("scale"),
        "\tmov.l @(52,r9),r0",
        "\tshll2 r0",
        "\tmov.l a_mnames,r1",
        "\tmov.l @(r0,r1),r4",
        f"\tmov #{METER_PEN[0]},r5",
        f"\tmov #{METER_PEN[1]},r6",
        *call("s_text"),
        "\tmov.l @(56,r9),r0",
        "\ttst r0,r0",
        "\tbt 1f",
        *colour("red"),
        *label("po"),
        *label("tx"),
        "\tbra 2f",
        "\tnop",
        "1:",
        *colour("scale"),
        *label("po"),
        # EXT TX (safety): magenta, bottom right of the arc art, while extended TX is on
        "2:\tmov.b @(36,r14),r0",
        f"\ttst #{EXT_TX_BIT},r0",
        "\tbt 3f",
        *colour("ext"),
        *label("ext_tx"),
        # HI-SWR (safety): the red badge, top right of the arc art, over the scale
        "3:\tmov.b @(35,r14),r0",
        "\ttst #0x80,r0",
        "\tbt 4f",
        *colour("hiswr"),
        "\tmov.l a_hiswr,r4",
        *call("s_rects"),
        *colour("white"),
        *label("hi_swr"),
        "4:\tmov.l @(8,r9),r1",
        *call("s_restore"),
        f"\tadd #{SCRATCH},r15",
        "\tmovmu.l @r15+,r8",
        "\trts/n",
        # ---- e_menu: r4 = the frame-0x40 record; the menu page drawn with the context saved
        "e_menu:\tmovmu.l r8,@-r15",
        *_asm_pool(),
        *_asm_frame(),
        "\tmov.l @(8,r9),r1",
        *call("s_save"),
        "\ttst r0,r0",
        "\tbt 1f",
        "\tmov.l a_menu,r3",
        "\tjsr/n @r3",
        "\tmov.l @(8,r9),r1",
        *call("s_restore"),
        f"1:\tadd #{SCRATCH},r15",
        "\tmovmu.l @r15+,r8",
        "\trts/n",
        # ---- s_new: r0 = non-zero on frames 0x20 / 0x21 and the MENU page 0x40 (rule P0)
        # with 159 = NEW
        "s_new:\tsts.l pr,@-r15",
        "\tmov.l a_frame_id,r1",
        "\tmov.b @r1,r0",
        "\textu.b r0,r0",
        f"\tcmp/eq #{MENU_FRAME_ID},r0",
        "\tbt 3f",
        "\tand #0xFE,r0",
        f"\tcmp/eq #{FRAME_IDS[0]},r0",
        "\tbf 1f",
        f"3:\tmov #{FRAME_21},r4",
        "\tmov.l a_record,r3",
        "\tjsr/n @r3",
        *fix,
        "\ttst r0,r0",
        "\tbt 1f",
        "\tmov.b @r0,r0",
        "\tbra 2f",
        f"\tand #{STYLE_NEW_BIT},r0",
        "1:\tmov #0,r0",
        "2:\tlds.l @r15+,pr",
        "\trts/n",
        # ---- s_save: r1 = the context -> the save area, each word read back; r0 = 1 / 0
        "s_save:\tmov.l a_save,r2",
        f"\tmovi20 #{CTX_BYTES // 4},r3",
        "1:\tmov.l @r1+,r0",
        "\tmov.l r0,@r2",
        "\tmov.l @r2,r5",
        "\tcmp/eq r0,r5",
        "\tbf 2f",
        "\tdt r3",
        "\tbf/s 1b",
        "\tadd #4,r2",
        "\trts",
        "\tmov #1,r0",
        "2:\trts",
        "\tmov #0,r0",
        # ---- s_restore: the save area back to the context at r1
        "s_restore:\tmov.l a_save,r2",
        f"\tmovi20 #{CTX_BYTES // 4},r3",
        "1:\tmov.l @r2+,r0",
        "\tmov.l r0,@r1",
        "\tdt r3",
        "\tbf/s 1b",
        "\tadd #4,r1",
        "\trts/n",
        # ---- s_acc: r0 = 4 x the accent index (frame byte 3 bits 3-0; 7-15 as BLUE)
        "s_acc:\tmov.b @(2,r14),r0",
        "\tand #15,r0",
        f"\tmov #{len(ACCENTS) - 1},r1",
        "\tcmp/hi r1,r0",
        "\tbf 1f",
        "\tmov #0,r0",
        "1:\trts",
        "\tshll2 r0",
        # ---- s_on12: r0 = a code 0-3 -> r5 = r0, r6 = 1 for 1 or 2, else 0
        "s_on12:\tmov r0,r5",
        "\tadd #-1,r0",
        "\tmov #2,r1",
        "\tcmp/hs r1,r0",
        "\tmovt r0",
        "\txor #1,r0",
        "\trts",
        "\tmov r0,r6",
        # ---- s_tile: r4 = the tile, r5 = its record, r6 = active (the value white)
        "s_tile:\tsts.l pr,@-r15",
        "\tmov.l r6,@(56,r9)",
        "\tshll2 r5",
        "\tshll r5",
        "\tmov.l a_tiles,r1",
        "\tadd r1,r5",
        "\tmov.l r5,@(60,r9)",
        f"\tmov #{TILE_PITCH},r0",
        "\tmulr r0,r4",
        f"\tadd #{TILE_X0},r4",
        "\tmov.l r4,@(52,r9)",
        *colour("tile"),
        "\tmov.l @(52,r9),r4",
        f"\tmov #{TILE_TOP},r5",
        "\tmov r4,r6",
        f"\tadd #{TILE_W - 1},r6",
        f"\tmov #{TILE_BOTTOM},r7",
        *call("s_fill"),
        *call("s_acc"),
        "\tmov.l a_acc_out,r1",
        "\tmov.l @(r0,r1),r4",
        *call("s_colour"),
        *_tile_outline(call),
        "\tmov.l @(60,r9),r1",
        "\tmov.l @r1,r4",
        *call("s_width"),
        "\tmov.l r0,@(24,r9)",
        "\tmov.l @(60,r9),r1",
        "\tmov.l @(4,r1),r4",
        *call("s_width"),
        "\tmov.l @(24,r9),r1",
        "\tadd r1,r0",
        f"\tmov.l @({FONT_SLOT},r9),r1",
        "\tmov.b @r1,r1",
        "\textu.b r1,r1",
        "\tadd r1,r0",
        "\tmov.l @(52,r9),r5",
        "\tadd r5,r5",
        f"\tadd #{TILE_W},r5",
        "\tsub r0,r5",
        "\tshar r5",
        "\tmov.l r5,@(28,r9)",
        *call("s_acc"),
        "\tmov.l a_acc_label,r1",
        "\tmov.l @(r0,r1),r4",
        *call("s_colour"),
        "\tmov.l @(60,r9),r1",
        "\tmov.l @r1,r4",
        "\tmov.l @(28,r9),r5",
        f"\tmov #{TILE_BASELINE},r6",
        *call("s_text"),
        "\tmov.l @(28,r9),r5",
        "\tmov.l @(24,r9),r1",
        "\tadd r1,r5",
        f"\tmov.l @({FONT_SLOT},r9),r1",
        "\tmov.b @r1,r1",
        "\textu.b r1,r1",
        "\tadd r1,r5",
        "\tmov.l r5,@(28,r9)",
        *load_colour("white"),
        "\tmov.l @(56,r9),r0",
        "\ttst r0,r0",
        "\tbf 1f",
        *load_colour("value-off"),
        "1:",
        *call("s_colour"),
        "\tmov.l @(60,r9),r1",
        "\tmov.l @(4,r1),r4",
        "\tmov.l @(28,r9),r5",
        f"\tmov #{TILE_BASELINE},r6",
        *call("s_text"),
        "\tlds.l @r15+,pr",
        "\trts/n",
        # ---- s_copy: r5 bytes from r4 to r10 (printable ASCII, others a space)
        "s_copy:\tmov.b @r4+,r0",
        "\textu.b r0,r0",
        "\tmov r0,r1",
        f"\tadd #-{FONT_FIRST},r1",
        f"\tmov #{FONT_GLYPHS - 1},r2",
        "\tcmp/hi r2,r1",
        "\tbf 1f",
        "\tmov #32,r0",
        "1:\tmov.b r0,@r10",
        "\tdt r5",
        "\tbf/s s_copy",
        "\tadd #1,r10",
        "\trts/n",
        # ---- s_trim: end the text buffer at r10, without its trailing spaces
        "s_trim:\tmov r9,r1",
        f"\tadd #{TEXT_BUFFER},r1",
        "1:\tcmp/hi r1,r10",
        "\tbf 2f",
        "\tmov r10,r2",
        "\tadd #-1,r2",
        "\tmov.b @r2,r0",
        "\tcmp/eq #32,r0",
        "\tbf 2f",
        "\tbra 1b",
        "\tadd #-1,r10",
        "2:\tmov #0,r0",
        "\trts",
        "\tmov.b r0,@r10",
        # ---- s_fit: the large tag font, or the tile font when the text is wider (§7.10)
        "s_fit:\tsts.l pr,@-r15",
        "\tmov.l a_fonttag,r0",
        f"\tmov.l r0,@({FONT_SLOT},r9)",
        "\tmov r9,r4",
        f"\tadd #{TEXT_BUFFER},r4",
        *call("s_width"),
        f"\tmovi20 #{TAG_FIT},r1",
        "\tcmp/hi r1,r0",
        "\tbf 1f",
        "\tmov.l a_font11,r0",
        f"\tmov.l r0,@({FONT_SLOT},r9)",
        "1:\tlds.l @r15+,pr",
        "\trts/n",
        # ---- s_bcd: r1 = a BCD byte -> two characters at r10 (a nibble over 9 blank)
        "s_bcd:\tmov r1,r0",
        "\tshlr2 r0",
        "\tshlr2 r0",
        "\tmov #9,r3",
        "\tmov #2,r2",
        "1:\tcmp/hi r3,r0",
        "\tbf/s 2f",
        "\tadd #48,r0",
        "\tmov #32,r0",
        "2:\tmov.b r0,@r10",
        "\tadd #1,r10",
        "\tmov #15,r0",
        "\tdt r2",
        "\tbf/s 1b",
        "\tand r1,r0",
        "\trts/n",
        # ---- s_chan: the channel badge's text at the text buffer (§7.10); r0 = 1, or 0
        # (and nothing written) for a state byte outside 2-9
        "s_chan:\tsts.l pr,@-r15",
        "\tmov.b @(4,r14),r0",
        "\textu.b r0,r0",
        "\tmov #9,r1",
        "\tcmp/hi r1,r0",
        "\tbt 8f",
        "\tmov #2,r1",
        "\tcmp/hs r1,r0",
        "\tbf 8f",
        "\tmov r0,r8",
        "\tshll2 r0",
        "\tmov.l a_chan,r1",
        "\tmov.l @(r0,r1),r4",
        "\tmov r9,r10",
        f"\tadd #{TEXT_BUFFER},r10",
        "1:\tmov.b @r4+,r0",
        "\tmov.b r0,@r10",
        "\ttst r0,r0",
        "\tbf/s 1b",
        "\tadd #1,r10",
        "\tadd #-1,r10",
        "\tmov r8,r0",
        "\tcmp/eq #2,r0",
        "\tbt 2f",
        "\tcmp/eq #8,r0",
        "\tbf 4f",
        "2:\tmov r14,r4",
        "\tadd #40,r4",
        "\tmov #3,r5",
        *call("s_copy"),
        *call("s_trim"),
        "\tmov r8,r0",
        "\tcmp/eq #2,r0",
        "\tbf 4f",
        "\tmov r10,r2",
        "\tadd #-1,r2",
        "\tmov.b @r2,r0",
        "\tcmp/eq #76,r0",
        "\tbt 3f",
        "\tcmp/eq #85,r0",
        "\tbf 4f",
        "3:\tmov #80,r0",
        f"\tmov.b r0,@({TEXT_BUFFER},r9)",
        "4:\tbra 9f",
        "\tmov #1,r0",
        "8:\tmov #0,r0",
        "9:\tlds.l @r15+,pr",
        "\trts/n",
        # ---- s_vfob: frame bytes 15-19 as MMM.kkk.hh at the text buffer + 2 (vfo_a_text);
        # r4 = its first non-blank character
        "s_vfob:",
        "\tmov.l a_slots,r8",
        "\tmov r9,r10",
        f"\tadd #{TEXT_BUFFER + 2},r10",
        "\tmov #1,r12",
        "\tmov #10,r11",
        "1:\tmov.b @(1,r8),r0",
        "\textu.b r0,r2",
        f"\ttst #{SLOT_POINT},r0",
        "\tbf 5f",
        "\tmov.b @r8,r0",
        "\textu.b r0,r0",
        "\tmov.b @(r0,r14),r0",
        "\textu.b r0,r1",
        "\tmov r2,r0",
        f"\ttst #{SLOT_LOW},r0",
        "\tbf 2f",
        "\tshlr2 r1",
        "\tshlr2 r1",
        "2:\tmov #15,r0",
        "\tand r0,r1",
        "\tmov r2,r0",
        "\tmov #9,r3",
        f"\ttst #{SLOT_LEADING},r0",
        "\tbt 4f",
        "\ttst r12,r12",
        "\tbt 4f",
        "\ttst r1,r1",
        "\tbt 6f",
        "\tcmp/hi r3,r1",
        "\tbt 6f",
        "\tmov #0,r12",
        "4:\tcmp/hi r3,r1",
        "\tbt 6f",
        "\tmov r1,r0",
        "\tbra 7f",
        "\tadd #48,r0",
        "5:\tbra 7f",
        "\tmov #46,r0",
        "6:\tmov #32,r0",
        "7:\tmov.b r0,@r10",
        "\tadd #1,r10",
        "\tdt r11",
        "\tbf/s 1b",
        "\tadd #2,r8",
        "\tmov #0,r0",
        "\tmov.b r0,@r10",
        "\tmov r9,r4",
        f"\tadd #{TEXT_BUFFER + 2},r4",
        "1:\tmov.b @r4,r0",
        "\tcmp/eq #32,r0",
        "\tbf 2f",
        "\tbra 1b",
        "\tadd #1,r4",
        "\trts/n",
        # ---- s_colour: r4 = 0x00RRGGBB, the pen and the interior colour (SET_FILL)
        "s_colour:\tsts.l pr,@-r15",
        "\tmov.l r4,@-r15",
        "\tmov r4,r5",
        "\tmov.l @(8,r9),r4",
        "\tmov.l a_set_colour,r3",
        "\tjsr/n @r3",
        *fix,
        "\tmov.l @r15+,r5",
        "\tmov.l @(8,r9),r4",
        "\tmov.l a_set_fill,r3",
        "\tjsr/n @r3",
        *fix,
        "\tlds.l @r15+,pr",
        "\trts/n",
        # ---- s_clip: r4 = a rect, or 0 for the whole surface
        "s_clip:\tsts.l pr,@-r15",
        "\tmov r4,r5",
        "\tmov.l @(8,r9),r4",
        "\tmov.l a_set_clip,r3",
        "\tjsr/n @r3",
        *fix,
        "\tlds.l @r15+,pr",
        "\trts/n",
        # ---- s_fill: r4-r7 = x0, y0, x1, y1 (included)
        "s_fill:\tsts.l pr,@-r15",
        "\tmov r9,r1",
        "\tadd #8,r1",
        "\tmov.w r7,@-r1",
        "\tmov.w r6,@-r1",
        "\tmov.w r5,@-r1",
        "\tmov.w r4,@-r1",
        "\tmov.l @(8,r9),r4",
        "\tmov r9,r5",
        "\tmov.l a_fill,r3",
        "\tjsr/n @r3",
        *fix,
        "\tlds.l @r15+,pr",
        "\trts/n",
        # ---- s_rects: r4 = a u16 count, then that many 8-byte rects
        "s_rects:\tsts.l pr,@-r15",
        "\tmov.w @r4+,r0",
        "\tmov.l r4,@(28,r9)",
        "\tmov.l r0,@(16,r9)",
        "1:\tmov.l @(28,r9),r1",
        "\tmov.w @r1+,r4",
        "\tmov.w @r1+,r5",
        "\tmov.w @r1+,r6",
        "\tmov.w @r1+,r7",
        "\tmov.l r1,@(28,r9)",
        *call("s_fill"),
        "\tmov.l @(16,r9),r0",
        "\tdt r0",
        "\tbf/s 1b",
        "\tmov.l r0,@(16,r9)",
        "\tlds.l @r15+,pr",
        "\trts/n",
        # ---- s_label: r4 = a label record (string, pen x, baseline)
        "s_label:\tmov.l @r4,r1",
        "\tmov.w @(4,r4),r0",
        "\tmov r0,r5",
        "\tmov.w @(6,r4),r0",
        "\tmov r0,r6",
        "\tbra s_text",
        "\tmov r1,r4",
        # ---- s_width: r4 = a string -> r0 = its pen advance
        f"s_width:\tmov.l @({FONT_SLOT},r9),r2",
        "\tmov #0,r1",
        f"\tmov #{FONT_GLYPHS - 1},r3",
        "1:\tmov.b @r4+,r0",
        "\textu.b r0,r0",
        "\ttst r0,r0",
        "\tbt 2f",
        f"\tadd #-{FONT_FIRST},r0",
        "\tcmp/hi r3,r0",
        "\tbt 1b",
        "\tmov.b @(r0,r2),r0",
        "\textu.b r0,r0",
        "\tbra 1b",
        "\tadd r0,r1",
        "2:\trts",
        "\tmov r1,r0",
        # ---- s_right: r4 = a string, r5 = the x its advance ends at, r6 = baseline
        "s_right:\tsts.l pr,@-r15",
        "\tmov.l r4,@-r15",
        "\tmov.l r5,@-r15",
        "\tmov.l r6,@-r15",
        *call("s_width"),
        "\tmov.l @r15+,r6",
        "\tmov.l @r15+,r5",
        "\tmov.l @r15+,r4",
        "\tsub r0,r5",
        *call("s_text"),
        "\tlds.l @r15+,pr",
        "\trts/n",
        # ---- s_step: r4 = a badge; right-aligned at x (24, r9), then x -= width + 4
        "s_step:\tsts.l pr,@-r15",
        "\tmov.l r4,@-r15",
        "\tmov.l @(24,r9),r5",
        f"\tmov #{STATUS_BASELINE},r6",
        *call("s_right"),
        "\tmov.l @r15+,r4",
        *call("s_width"),
        "\tmov.l @(24,r9),r1",
        "\tsub r0,r1",
        "\tadd #-4,r1",
        "\tmov.l r1,@(24,r9)",
        "\tlds.l @r15+,pr",
        "\trts/n",
        # ---- s_text: r4 = a string, r5 = pen x, r6 = baseline (clobbers r8, r10-r12)
        "s_text:\tsts.l pr,@-r15",
        "\tmov r4,r8",
        "\tmov r5,r10",
        "\tmov r6,r11",
        "1:\tmov.b @r8+,r0",
        "\textu.b r0,r0",
        "\ttst r0,r0",
        "\tbt 9f",
        f"\tadd #-{FONT_FIRST},r0",
        f"\tmov #{FONT_GLYPHS - 1},r1",
        "\tcmp/hi r1,r0",
        "\tbt 1b",
        f"\tmov.l @({FONT_SLOT},r9),r12",
        "\tmov.b @(r0,r12),r1",
        "\textu.b r1,r1",
        "\tmov.l r1,@(12,r9)",
        "\tadd r0,r0",
        f"\tadd #{FONT_OFFSETS},r0",
        "\tmov.w @(r0,r12),r0",
        "\textu.w r0,r0",
        "\tadd r0,r12",
        "\tmov.b @r12+,r0",
        "\textu.b r0,r0",
        "\ttst r0,r0",
        "\tbt 3f",
        "\tmov.l r0,@(16,r9)",
        "2:\tmov.b @r12+,r4",
        "\tadd r10,r4",
        "\tmov.b @r12+,r5",
        "\tadd r11,r5",
        "\tmov.b @r12+,r6",
        "\tadd r10,r6",
        "\tmov.b @r12+,r7",
        "\tadd r11,r7",
        *call("s_fill"),
        "\tmov.l @(16,r9),r0",
        "\tdt r0",
        "\tbf/s 2b",
        "\tmov.l r0,@(16,r9)",
        "3:\tmov.l @(12,r9),r1",
        "\tbra 1b",
        "\tadd r1,r10",
        "9:\tlds.l @r15+,pr",
        "\trts/n",
        "\t.align 2",
        "pool:",
        f"a_frame_id:\t.long 0x{FRAME_ID_ADDRESS:08X}",
        f"a_record:\t.long 0x{RECORD:08X}",
        f"a_stock:\t.long 0x{STOCK_SUB:08X}",
        f"a_ctx:\t.long 0x{CTX_CELL:08X}",
        f"a_save:\t.long 0x{CTX_SAVE_AT:08X}",
        f"a_set_clip:\t.long 0x{SET_CLIP:08X}",
        f"a_set_colour:\t.long 0x{SET_COLOUR:08X}",
        f"a_fill:\t.long 0x{FILL_RECT:08X}",
        f"a_set_fill:\t.long 0x{SET_FILL:08X}",
        f"a_top:\t.long 0x{TOP_AT:08X}",
        f"a_menu:\t.long 0x{MENU_DRAW_AT:08X}",
        f"a_stag:\t.long 0x{TOP_STAG_AT:08X}",
        f"a_fpscr:\t.long 0x{FPSCR_MASK:08X}",
        f"a_font9:\t.long 0x{FONT9_AT:08X}",
        f"a_font11:\t.long 0x{FONT11_AT:08X}",
        f"a_fonttag:\t.long 0x{FONT_TAG_AT:08X}",
        f"a_dgid_stock:\t.long 0x{STOCK_DGID:08X}",
        "a_tiles:\t.long d_tiles",
        "a_chan:\t.long d_chan",
        "a_chan_box:\t.long d_chan_box",
        "a_mem_rect:\t.long d_mem + 2",
        "a_tag_clear:\t.long d_tag_clear",
        "a_vfoa:\t.long d_vfoa",
        "a_vfoa_rect:\t.long d_vfoa + 2",
        "a_arc_rect:\t.long d_arc + 2",
        "a_mnames:\t.long d_mnames",
        "a_band:\t.long d_band",
        "a_band_rect:\t.long d_band + 2",
        "a_rule:\t.long d_rule",
        "a_hiswr:\t.long d_hiswr",
        "a_gps:\t.long d_gps",
        f"a_colours:\t.long 0x{STATUS_TABLES_AT:08X}",
        f"a_acc_out:\t.long 0x{STATUS_TABLES_AT + 4 * len(colour_at):08X}",
        f"a_acc_label:\t.long 0x{accents_at + 4 * len(ACCENTS):08X}",
        f"a_bar:\t.long 0x{bar_at:08X}",
        f"a_lit:\t.long 0x{bar_at + 5 * BAR_ENTRY:08X}",
        "a_slots:\t.long d_slots",
        "a_agc:\t.long d_agc",
        "a_tones:\t.long d_tones",
        "a_nb:\t.long t_nb",
        "a_dnr:\t.long t_dnr",
        *(f"l_{_sym(name)}:\t.long d_{_sym(name)}" for name in labels),
        *_record_tables(),
        "d_agc:",
        *(f"\t.long t_agc{i}" for i in range(len(AGC_CODES))),
        "d_tones:",
        *(f"\t.long d_{t.lower()}" for t in TONES),
        *(
            f"d_{_sym(name)}:\t.long t_{_sym(name)}\n\t.word {x}, {baseline}"
            for name, (_, x, baseline) in labels.items()
        ),
        _rect_record("d_chan_box", BOXES["channel-badge"]),
        _rect_record("d_mem", (BOXES["channel-badge"][0], TAG_BOX[1], TAG_BOX[2], TAG_BOX[3])),
        _rect_record("d_tag_clear", TAG_CLEAR),
        _rect_record("d_vfoa", VFO_A_BOX),
        _rect_record("d_arc", BOXES["arc-art"]),
        "d_band:\t.word 1",
        _rect_words(SUB_BAND),
        "d_rule:\t.word 1",
        _rect_words((0, STATUS_RULE_Y, SCREEN_W - 1, STATUS_RULE_Y)),
        "d_hiswr:\t.word 1",
        _rect_words(hi),
        f"d_gps:\t.word {len(gps_rects)}",
        *(_rect_words(r) for r in gps_rects),
        "d_slots:",
        *slots,
        *strings(),
        "",
    )
    return _pool_relative(lines)


def _edges(box: Box) -> tuple[Box, ...]:
    """The four 1 px edges ``Canvas.outline`` draws: top, bottom, left, right."""
    x0, y0, x1, y1 = box
    return (x0, y0, x1, y0), (x0, y1, x1, y1), (x0, y0, x0, y1), (x1, y0, x1, y1)


def _rects_record(name: str, rects: Sequence[Box]) -> list[str]:
    """A rect record (u16 count, then the rects) labelled ``name``, for ``s_rects``."""
    return [f"{name}:\t.word {len(rects)}", *(_rect_words(r) for r in rects)]


#: The strings the top section draws, by symbol: state and mode texts by table index.
STATE_TEXTS: Final = tuple(STATES.get(i, "VFO-A") for i in range(11))
MODE_TEXTS: Final = tuple(MODES[i % len(MODES)] for i in range(16))
RXTX_TEXTS: Final = ("", "TX", "RX", "RX TX")
SUBMODE_TEXTS: Final = tuple(C4FM_SUBMODES.get(i, "") for i in range(8))


def top_asm() -> str:  # noqa: C901 - one routine, written out in order
    """SH-2A source of the top section (our code), linked at :data:`TOP_AT` (PR 3d).

    Two entries, called with ``jsr`` from the status hook (``status_asm``) while it has
    the context saved, so whatever they set in the context is put back with it:

    - +0, after the tiles: clip to y 0-53, clear :data:`TOP_CLEAR` black, outline the arc
      box in the accent, then ``_right_column`` and the VFO-B row of ``_digits`` (all but the
      memory-state channel badge and tag, which the status hook draws after it);
    - +4, in the status line's AGC / NB / DNR step: :func:`status_tag`; r0 = 1 if it drew
      the tag (the badges are then skipped), else 0.
    """
    colour_at = {name: 4 * i for i, name in enumerate(status_colours())}
    accents_at = STATUS_TABLES_AT + 4 * len(colour_at)
    n = len(ACCENTS)
    texts: dict[str, str] = {}

    def text(value: str) -> str:
        return texts.setdefault(value, f"t{len(texts)}")

    pool = [(f"h_{h}", f"0x{STATUS_AT + HELPER_BASE + 4 * i:08X}") for i, h in enumerate(HELPERS)]
    pool += [
        ("p_colours", f"0x{STATUS_TABLES_AT:08X}"),
        ("p_acc_out", f"0x{accents_at:08X}"),
        ("p_acc_fill", f"0x{accents_at + 8 * n:08X}"),
        ("p_acc_text", f"0x{accents_at + 12 * n:08X}"),
        ("p_font9", f"0x{FONT9_AT:08X}"),
        ("p_font11", f"0x{FONT11_AT:08X}"),
        ("p_fontb", f"0x{FONTB_AT:08X}"),
        ("p_topclip", "d_topclip + 2"),
        *((f"p_{k}", f"d_{k}") for k in (
            "clear", "arc", "st_out", "ma_out", "b_state", "b_modea", "b_label", "b_modeb",
            "b_chsplit", "b_c4fm", "b_emg", "states", "modes", "rxtx", "submodes")),
        *((f"p_{k}", text(v)) for k, v in (
            ("vfob", "VFO-B"), ("clar", "CLAR"), ("emg", "EMERGENCY"), ("km", f" {UNITS[0]}"),
            ("mile", f" {UNITS[1]}"))),
    ]  # fmt: skip
    off = {name: 4 * i for i, (name, _) in enumerate(pool)}

    def ld(name: str, reg: str) -> tuple[str, ...]:
        return (f"\tmov.l @({TOP_POOL_SLOT},r9),{reg}", f"\tmov.l @({off[name]},{reg}),{reg}")

    def h(name: str) -> tuple[str, ...]:
        return (*ld(f"h_{name}", "r3"), "\tjsr/n @r3")

    def colour(name: str, reg: str = "r4") -> tuple[str, ...]:
        return (*ld("p_colours", reg), f"\tmov.l @({colour_at[name]},{reg}),{reg}")

    def font(name: str) -> tuple[str, ...]:
        return (*ld(name, "r0"), f"\tmov.l r0,@({FONT_SLOT},r9)")

    def styles(fill: str, ink: str) -> tuple[str, ...]:
        return (*ld("p_colours", "r1"), f"\tmov.l @({colour_at[fill]},r1),r6",
                f"\tmov.l @({colour_at[ink]},r1),r7")  # fmt: skip

    def badge(box: str) -> tuple[str, ...]:
        return (*ld(box, "r4"), "\tbsr b_badge", "\tnop")

    def copy(offset: int, count: int) -> tuple[str, ...]:
        """Frame bytes from ``offset`` + 1 (``count``, printable) to the text buffer."""
        return ("\tmov r9,r10", f"\tadd #{TEXT_BUFFER},r10", "\tmov r14,r4",
                f"\tadd #{offset},r4", f"\tmov #{count},r5", *h("s_copy"))  # fmt: skip

    def buffer(reg: str) -> tuple[str, ...]:
        return (f"\tmov r9,{reg}", f"\tadd #{TEXT_BUFFER},{reg}")

    def state_2_to_9(skip: str) -> tuple[str, ...]:
        """Branch to ``skip`` unless frame byte 5 is 2-9 (a channel badge state)."""
        return ("\tmov.b @(4,r14),r0", "\textu.b r0,r0", "\tadd #-2,r0", "\tmov #7,r1",
                "\tcmp/hi r1,r0", f"\tbt {skip}")  # fmt: skip

    enter = ("\tsts.l pr,@-r15", "\tmov.l 0f,r1", "\tbra 1f", "\tnop", "\t.align 2",
             "0:\t.long pool", f"1:\tmov.l r1,@({TOP_POOL_SLOT},r9)")  # fmt: skip
    row = BOXES["vfo-b"]
    digits_baseline = row[1] + load_art().strips["nl-digits-b"].baseline_row
    dsp = BOXES["dsp-badges"]
    c4fm = BOXES["c4fm"]
    lines = [
        "\tbra t_main",
        "\tnop",
        "\tbra t_tag",
        "\tnop",
        # ---- t_main
        "t_main:",
        *enter,
        *font("p_font9"),
        *ld("p_topclip", "r4"),
        *h("s_clip"),
        *colour("black"),
        *h("s_colour"),
        *ld("p_clear", "r4"),
        *h("s_rects"),
        # the arc box in the accent (menu 006; 7-15 as BLUE)
        *h("s_acc"),
        *ld("p_acc_out", "r1"),
        "\tmov.l @(r0,r1),r4",
        *h("s_colour"),
        *ld("p_arc", "r4"),
        *h("s_rects"),
        # the state badge: the accent filled, or (RED) a 1 px outline with white text
        *h("s_acc"),
        "\tmov r0,r2",
        *ld("p_acc_fill", "r1"),
        "\tmov.l @(r0,r1),r6",
        *ld("p_acc_text", "r1"),
        "\tmov r2,r0",
        "\tmov.l @(r0,r1),r7",
        "\tmov #0,r1",
        "\tmov r6,r0",
        "\tcmp/eq #-1,r0",
        "\tbf 1f",
        *ld("p_st_out", "r1"),
        "1:\tmov.l r1,@(20,r9)",
        "\tmov.b @(4,r14),r0",
        "\textu.b r0,r0",
        f"\tmov #{len(STATE_TEXTS) - 1},r1",
        "\tcmp/hi r1,r0",
        "\tbf 2f",
        "\tmov #0,r0",
        "2:\tshll2 r0",
        *ld("p_states", "r1"),
        "\tmov.l @(r0,r1),r5",
        *badge("p_b_state"),
        # the VFO-A mode badge: neutral fill, white text, the accent's 1 px outline
        *ld("p_ma_out", "r1"),
        "\tmov.l r1,@(20,r9)",
        *styles("mode-a", "white"),
        "\tmov.b @(8,r14),r0",
        "\textu.b r0,r0",
        "\tshlr2 r0",
        "\tshlr2 r0",
        "\tshll2 r0",
        *ld("p_modes", "r1"),
        "\tmov.l @(r0,r1),r5",
        *badge("p_b_modea"),
        # the C4FM sub-mode (frame byte 2 bits 7-5)
        "\tmov #0,r1",
        "\tmov.l r1,@(20,r9)",
        "\tmov.b @(1,r14),r0",
        "\textu.b r0,r0",
        "\tshlr2 r0",
        "\tshlr2 r0",
        "\tshlr r0",
        "\tshll2 r0",
        *ld("p_submodes", "r1"),
        "\tmov.l @(r0,r1),r5",
        "\ttst r5,r5",
        "\tbt 3f",
        "\tmov #-1,r6",
        *colour("text", "r7"),
        *badge("p_b_c4fm"),
        # the VFO-B / CLAR badges, or the compressed channel badge (memory with SPLIT)
        "3:\tmov.b @(7,r14),r0",
        "\tand #15,r0",
        f"\tcmp/eq #{SUB_MEMORY},r0",
        "\tbt 10f",
        f"\tcmp/eq #{SUB_CLAR},r0",
        "\tbt 11f",
        f"\tcmp/eq #{SUB_C4FM},r0",
        "\tbt 20f",
        "\ttst r0,r0",
        "\tbf 12f",
        *h("s_chan"),
        "\ttst r0,r0",
        "\tbt 12f",
        *styles("channel", "white"),
        *buffer("r5"),
        *badge("p_b_chsplit"),
        "\tbra 13f",
        "\tnop",
        "10:",
        *state_2_to_9("12f"),
        "\tbra 20f",
        "\tnop",
        "12:",
        *styles("mode-b", "text"),
        *ld("p_vfob", "r5"),
        *badge("p_b_label"),
        "13:",
        *styles("mode-b", "text"),
        "\tmov.b @(8,r14),r0",
        "\tand #15,r0",
        "\tshll2 r0",
        *ld("p_modes", "r1"),
        "\tmov.l @(r0,r1),r5",
        *badge("p_b_modeb"),
        "\tbra 20f",
        "\tnop",
        "11:",
        *styles("mode-b", "text"),
        *ld("p_clar", "r5"),
        *badge("p_b_label"),
        "\tmov.b @(1,r14),r0",
        "\tshlr2 r0",
        "\tand #3,r0",
        "\ttst r0,r0",
        "\tbt 20f",
        "\tshll2 r0",
        *ld("p_rxtx", "r1"),
        "\tmov.l @(r0,r1),r5",
        *styles("mode-b", "text"),
        *badge("p_b_modeb"),
        # ---- the VFO-B row
        "20:\tmov.b @(7,r14),r0",
        "\tand #15,r0",
        f"\tcmp/eq #{SUB_CLAR},r0",
        "\tbt 30f",
        f"\tcmp/eq #{SUB_C4FM},r0",
        "\tbt 40f",
        f"\tcmp/eq #{SUB_MEMORY},r0",
        "\tbf 25f",
        # a memory state with a channel badge and a tag: the status hook draws the tag
        *state_2_to_9("25f"),
        *copy(43, 12),
        *h("s_trim"),
        f"\tmov.b @({TEXT_BUFFER},r9),r0",
        "\ttst r0,r0",
        "\tbf 90f",
        # the VFO-B digits, grey, right-aligned
        "25:",
        *h("s_vfob"),
        "\tmov.l r4,@(56,r9)",
        *font("p_fontb"),
        *colour("grey"),
        *h("s_colour"),
        "\tmov.l @(56,r9),r4",
        f"\tmovi20 #{row[2]},r5",
        f"\tmov #{digits_baseline},r6",
        *h("s_right"),
        "\tbra 90f",
        "\tnop",
        # CLAR: the +-dddd offset as sent, in the digit font
        "30:",
        *copy(14, 5),
        "\tmov #0,r0",
        "\tmov.b r0,@r10",
        *font("p_fontb"),
        *colour("grey"),
        *h("s_colour"),
        *buffer("r4"),
        f"\tmovi20 #{row[2]},r5",
        f"\tmov #{digits_baseline},r6",
        *h("s_right"),
        "\tbra 90f",
        "\tnop",
        # C4FM: the callsign, then EMERGENCY or the distance and unit
        "40:",
        *copy(19, 10),
        *h("s_trim"),
        *font("p_font11"),
        *colour("text"),
        *h("s_colour"),
        *buffer("r4"),
        f"\tmovi20 #{row[0]},r5",
        f"\tmov #{CALL_BASELINE},r6",
        *h("s_text"),
        "\tmov.b @(34,r14),r0",
        "\ttst #128,r0",
        "\tbt 41f",
        "\ttst #8,r0",
        "\tbt 41f",
        *styles("hiswr", "white"),
        *ld("p_emg", "r5"),
        *badge("p_b_emg"),
        "\tbra 90f",
        "\tnop",
        f"41:\tmov.b @({37 - 1},r14),r0",
        f"\ttst #{DISTANCE_BIT},r0",
        "\tbt 90f",
        *copy(29, 5),
        *h("s_trim"),
        f"\tmov.b @({37 - 1},r14),r0",
        f"\ttst #{MILE_BIT},r0",
        *ld("p_km", "r4"),
        "\tbt 42f",
        *ld("p_mile", "r4"),
        "42:\tmov.b @r4+,r0",
        "\tmov.b r0,@r10",
        "\ttst r0,r0",
        "\tbf/s 42b",
        "\tadd #1,r10",
        *buffer("r4"),
        "43:\tmov.b @r4,r0",
        "\tcmp/eq #32,r0",
        "\tbf 44f",
        "\tbra 43b",
        "\tadd #1,r4",
        "44:\tmov.l r4,@(56,r9)",
        *font("p_font9"),
        *colour("text"),
        *h("s_colour"),
        "\tmov.l @(56,r9),r4",
        f"\tmovi20 #{row[2]},r5",
        f"\tmov #{DISTANCE_BASELINE},r6",
        *h("s_right"),
        "90:\tlds.l @r15+,pr",
        "\trts/n",
        # ---- t_tag: the status-line tag (status_tag); r0 = 1 if drawn
        "t_tag:",
        *enter,
        "\tmov.b @(7,r14),r0",
        "\tand #15,r0",
        f"\tcmp/eq #{SUB_C4FM},r0",
        "\tbt 1f",
        "\ttst r0,r0",
        "\tbf 8f",
        *h("s_chan"),
        "\ttst r0,r0",
        "\tbt 8f",
        "1:",
        *copy(43, 12),
        *h("s_trim"),
        *font("p_font9"),
        f"2:\tmov.b @({TEXT_BUFFER},r9),r0",
        "\ttst r0,r0",
        "\tbt 8f",
        *buffer("r4"),
        *h("s_width"),
        f"\tmov #{dsp[2] - dsp[0] + 1},r1",
        "\tcmp/hi r1,r0",
        "\tbf 3f",
        "\tadd #-1,r10",
        "\tmov #0,r0",
        "\tbra 2b",
        "\tmov.b r0,@r10",
        "3:",
        *colour("tag"),
        *h("s_colour"),
        *buffer("r4"),
        f"\tmovi20 #{dsp[0]},r5",
        f"\tmov #{STATUS_BASELINE},r6",
        *h("s_text"),
        "\tbra 9f",
        "\tmov #1,r0",
        "8:\tmov #0,r0",
        "9:\tlds.l @r15+,pr",
        "\trts/n",
        # ---- b_badge: r4 = a one-rect record, r5 = its text, r6 = the fill (-1: none),
        # r7 = the text colour, (20, r9) = an outline record in the accent, or 0
        "b_badge:\tsts.l pr,@-r15",
        "\tmov.l r4,@(52,r9)",
        "\tmov.l r5,@(56,r9)",
        "\tmov.l r7,@(24,r9)",
        "\tmov r6,r0",
        "\tcmp/eq #-1,r0",
        "\tbt 1f",
        "\tmov r6,r4",
        *h("s_colour"),
        "\tmov.l @(52,r9),r4",
        *h("s_rects"),
        "1:\tmov.l @(20,r9),r0",
        "\ttst r0,r0",
        "\tbt 2f",
        *h("s_acc"),
        *ld("p_acc_out", "r1"),
        "\tmov.l @(r0,r1),r4",
        *h("s_colour"),
        "\tmov.l @(20,r9),r4",
        *h("s_rects"),
        "2:\tmov.l @(24,r9),r4",
        *h("s_colour"),
        # the baseline offset goes to (24, r9), free once the ink is set: 8 for every badge
        # but the VFO-A mode badge, which takes nl-text-11 (10) or, if too wide, 9 px (9)
        *font("p_font9"),
        f"\tmov #{BADGE_BASELINE_OFFSET},r0",
        "\tmov.l r0,@(24,r9)",
        *ld("p_b_modea", "r1"),
        "\tmov.l @(52,r9),r2",
        "\tcmp/eq r1,r2",
        "\tbf 3f",
        *font("p_font11"),
        "\tmov.l @(56,r9),r4",
        *h("s_width"),
        f"\tmov #{MODE_FIT},r1",
        "\tcmp/hi r1,r0",
        "\tbt 4f",
        f"\tmov #{MODE_BIG_OFFSET},r0",
        "\tbra 3f",
        "\tmov.l r0,@(24,r9)",
        "4:",
        *font("p_font9"),
        f"\tmov #{MODE_SMALL_OFFSET},r0",
        "\tmov.l r0,@(24,r9)",
        "3:\tmov.l @(56,r9),r4",
        *h("s_width"),
        "\tmov r0,r2",
        "\tmov.l @(52,r9),r1",
        "\tmov.w @(2,r1),r0",
        "\tmov r0,r5",
        "\tmov.w @(6,r1),r0",
        "\tadd r0,r5",
        "\tadd #1,r5",
        "\tsub r2,r5",
        "\tshar r5",
        "\tmov.w @(4,r1),r0",
        "\tmov.l @(24,r9),r3",
        "\tadd r3,r0",
        "\tmov r0,r6",
        "\tmov.l @(56,r9),r4",
        *h("s_text"),
        "\tlds.l @r15+,pr",
        "\trts/n",
        "\t.align 2",
        "pool:",
        *(f"{name}:\t.long {value}" for name, value in pool),
        "d_states:",
        *(f"\t.long {text(v)}" for v in STATE_TEXTS),
        "d_modes:",
        *(f"\t.long {text(v)}" for v in MODE_TEXTS),
        "d_rxtx:",
        *(f"\t.long {text(v) if v else 0}" for v in RXTX_TEXTS),
        "d_submodes:",
        *(f"\t.long {text(v) if v else 0}" for v in SUBMODE_TEXTS),
        *_rects_record("d_topclip", [(0, 0, SCREEN_W - 1, BOXES["arc-box"][3])]),
        *_rects_record("d_clear", TOP_CLEAR),
        *_rects_record("d_arc", _edges(BOXES["arc-box"])),
        *_rects_record("d_st_out", _edges(BOXES["badge-state"])),
        *_rects_record("d_ma_out", _edges(BOXES["badge-mode-a"])),
        *_rects_record("d_b_state", [BOXES["badge-state"]]),
        *_rects_record("d_b_modea", [BOXES["badge-mode-a"]]),
        *_rects_record("d_b_label", [BOXES["badge-b-label"]]),
        *_rects_record("d_b_modeb", [BOXES["badge-mode-b"]]),
        *_rects_record("d_b_chsplit", [BOXES["channel-badge-split"]]),
        # only centred on (never filled): its record's y0 puts the baseline at C4FM_BASELINE
        *_rects_record(
            "d_b_c4fm", [(c4fm[0], C4FM_BASELINE - BADGE_BASELINE_OFFSET, c4fm[2], c4fm[3])]
        ),
        *_rects_record("d_b_emg", [BOXES["emergency"]]),
        *(f'{name}:\t.asciz "{value}"' for value, name in texts.items()),
        "",
    ]
    return "\n".join(lines)


#: The MENU page hook (stage 1), in the New layout's free range (layout_state2.md §20): the
#: one literal-pool word 0x0C008C10, read by the MENU frame routine 0x0C008B58's
#: ``mov.l`` + ``jsr/n`` at 0x0C008BC6 with r4 = the frame-0x40 record [verified], points
#: at the hook (+0); the status hook's menu entry calls the drawing routine (+4).
MENU_AT: Final = 0x0C0D0800
MENU_DRAW_AT: Final = MENU_AT + 4
MENU_MAX: Final = 0x800
MENU_LITERAL: Final = 0x0C008C10
STOCK_MENU: Final = 0x0C00B300
#: The clock-frame hook (MENU section entry +8, scope_layouts.md §7.15) in place of the
#: record lookup 0x0C019D02 behind the literal 0x0C00946C: the frame-0x75 routine
#: 0x0C009294 calls it at 0x0C00935C (return address CLOCK_SITE) for the frame-0x20 record
#: of its stock header redraw, and nine other routines call it for their own records.
CLOCK_AT: Final = MENU_AT + 8
CLOCK_LITERAL: Final = 0x0C00946C
CLOCK_SITE: Final = 0x0C00935E
#: The screen frame dispatched last (written by the frame dispatcher at 0x0C007DD8).
PREV_FRAME_ADDRESS: Final = 0x0C37D2B4
#: The status hook's entry that saves the context, calls MENU_DRAW_AT with the status
#: hook's frame (r9) and pool (r13), and puts the context back: after the helper table.
MENU_ENTRY_AT: Final = STATUS_AT + HELPER_BASE + 4 * len(HELPERS)
#: Scratch words the drawing routine keeps (``SCRATCH`` layout): the record, the line, the
#: line's top row, its text buffer's address, and the name's end x.
MENU_REC, MENU_LINE_SLOT, MENU_TOP_SLOT, MENU_BUF_SLOT, MENU_END_SLOT = 52, 56, 60, 32, 24
MENU_BUFFER: Final = 24  # on the stack: the longest field (18) and its terminator


def menu_asm() -> str:
    """SH-2A source of the MENU page hook (our code), linked at :data:`MENU_AT`.

    - +0, in place of the stock page routine 0x0C00B300 (r4 = the frame-0x40 record): it
      calls the stock routine first, so its side effects (touch table 13, the soft keys)
      stay, and returns unless the screen frame is 0x40 and menu 159 = NEW (the frame-0x21
      record's byte 0 bit 3). Then it calls the status hook's menu entry with r4.
    - +4, from that entry (context saved, r9 / r13 the status hook's): as ``_menu`` in the
      model, y 87-205 cleared black, the accent frame and the three lines.
    - +8, in place of the record lookup 0x0C019D02 behind the literal 0x0C00946C: no
      record for the frame-0x75 routine's header redraw on a New-drawn page with NEW
      (scope_layouts.md §7.15), else the stock lookup with r4 and pr unchanged.
    """
    colour_at = {name: 4 * i for i, name in enumerate(status_colours())}
    accents_at = STATUS_TABLES_AT + 4 * len(colour_at)
    used = ("s_clip", "s_colour", "s_fill", "s_rects", "s_text", "s_right", "s_width",
            "s_copy", "s_acc")  # fmt: skip
    fix = ("\tsts fpscr,r2", "\tmov.l p_fpscr,r1", "\tand r1,r2", "\tlds r2,fpscr")

    def h(name: str) -> tuple[str, ...]:
        return (f"\tmov.l p_{name},r3", "\tjsr/n @r3")

    def colour(name: str) -> tuple[str, ...]:
        return ("\tmov.l p_colours,r4", f"\tmov.l @({colour_at[name]},r4),r4", *h("s_colour"))

    def accent_colour() -> tuple[str, ...]:
        return (*h("s_acc"), "\tmov.l p_acc_out,r1", "\tmov.l @(r0,r1),r4", *h("s_colour"))

    def font(pointer: str) -> tuple[str, ...]:
        return (f"\tmov.l {pointer},r0", f"\tmov.l r0,@({FONT_SLOT},r9)")

    def field(name: str) -> tuple[str, ...]:
        """The field of the current line in the buffer, without trailing spaces; r4 = it."""
        offset, count = MENU_FIELDS[name]
        return (f"\tmov.l @({MENU_LINE_SLOT},r9),r4", f"\tmov #{MENU_LINE_BYTES},r0",
                "\tmulr r0,r4", f"\tmov.l @({MENU_REC},r9),r1", "\tadd r1,r4",
                f"\tadd #{2 + offset},r4", f"\tmov #{count},r5",
                "\tbsr m_get", "\tnop")  # fmt: skip

    def baseline() -> tuple[str, ...]:
        return (f"\tmov.l @({MENU_TOP_SLOT},r9),r6", f"\tadd #{MENU_BASELINE},r6")

    def row_fill(box: Box) -> tuple[str, ...]:
        """Fill ``box`` (y relative to the line's top row)."""
        x0, y0, x1, y1 = box
        return (f"\tmovi20 #{x0},r4", f"\tmov.l @({MENU_TOP_SLOT},r9),r5", "\tmov r5,r7",
                f"\tadd #{y0},r5", f"\tadd #{y1},r7", f"\tmovi20 #{x1},r6",
                *h("s_fill"))  # fmt: skip

    row = (MENU_ROW_X[0], 0, MENU_ROW_X[1], MENU_ROW_H - 1)
    x0, y0, x1, y1 = MENU_CLEAR
    lines = (
        "\tbra m_hook",
        "\tnop",
        "\tbra m_draw",
        "\tnop",
        "\tbra c_record",
        "\tnop",
        # ---- m_hook: in place of the stock page routine, r4 = the frame-0x40 record
        "m_hook:\tsts.l pr,@-r15",
        "\tmov.l r4,@-r15",
        "\tmov.l p_stock,r3",
        "\tjsr/n @r3",
        *fix,
        "\tmov.l p_ctx,r1",
        f"\tmovi20 #{FRAME_ID_ADDRESS - CTX_CELL},r0",
        "\tmov.b @(r0,r1),r0",
        f"\tcmp/eq #{MENU_FRAME_ID},r0",
        "\tbf 9f",
        f"\tmov #{FRAME_21},r4",
        "\tmov.l p_record,r3",
        "\tjsr/n @r3",
        *fix,
        "\ttst r0,r0",
        "\tbt 9f",
        "\tmov.b @r0,r0",
        f"\ttst #{STYLE_NEW_BIT},r0",
        "\tbt 9f",
        "\tmov.l @r15,r4",
        "\tmov.l p_entry,r3",
        "\tjsr/n @r3",
        "9:\tadd #4,r15",
        "\tlds.l @r15+,pr",
        "\trts/n",
        # ---- m_draw: r4 = the record; r9 / r13 the status hook's frame and pool
        "m_draw:\tsts.l pr,@-r15",
        f"\tadd #-{MENU_BUFFER},r15",
        f"\tmov.l r15,@({MENU_BUF_SLOT},r9)",
        f"\tmov.l r4,@({MENU_REC},r9)",
        f"\tmov #{FRAME_IDS[0]},r4",
        "\tmov.l p_record,r3",
        "\tjsr/n @r3",
        *fix,
        "\ttst r0,r0",
        "\tbf 1f",
        "\tbra 99f",
        "\tnop",
        "1:\tmov r0,r14",
        "\tmov.l p_clip,r4",
        *h("s_clip"),
        *colour("black"),
        f"\tmov #{x0},r4",
        f"\tmovi20 #{y0},r5",
        f"\tmovi20 #{x1},r6",
        f"\tmovi20 #{y1},r7",
        *h("s_fill"),
        *accent_colour(),
        "\tmov.l p_frame,r4",
        *h("s_rects"),
        "\tmov #0,r0",
        f"\tmov.l r0,@({MENU_LINE_SLOT},r9)",
        # one line: its top row, the selected box, number, name and value
        f"10:\tmov.l @({MENU_LINE_SLOT},r9),r2",
        f"\tmov #{MENU_PITCH},r0",
        "\tmulr r0,r2",
        f"\tadd #{MENU_TOP},r2",
        f"\tmov.l r2,@({MENU_TOP_SLOT},r9)",
        f"\tmov.l @({MENU_REC},r9),r1",
        "\tmov.b @r1,r0",
        f"\tand #{MENU_CURSOR_MASK},r0",
        f"\tmov.l @({MENU_LINE_SLOT},r9),r1",
        "\tcmp/eq r1,r0",
        "\tbt 11f",
        "\tbra 20f",
        "\tnop",
        "11:",
        *colour("tile"),
        *row_fill(row),
        *accent_colour(),
        *(line for edge in _edges(row) for line in row_fill(edge)),
        "20:",
        *colour("value-off"),
        *font("p_font11"),
        *field("number"),
        f"\tmov #{MENU_NUMBER_X},r5",
        *baseline(),
        *h("s_text"),
        *colour("white"),
        *field("name"),
        f"\tmov #{MENU_NAME_X},r5",
        *baseline(),
        *h("s_text"),
        f"\tmov.l r10,@({MENU_END_SLOT},r9)",
        # the value's colour: yellow while changed, light blue at its default, else white
        f"\tmov.l @({MENU_REC},r9),r1",
        "\tmov.b @r1,r0",
        "\tmov r0,r2",
        f"\tand #{MENU_CURSOR_MASK},r0",
        f"\tmov.l @({MENU_LINE_SLOT},r9),r3",
        "\tcmp/eq r3,r0",
        "\tbf 4f",
        "\tmov r2,r0",
        f"\ttst #{MENU_EDIT_BIT},r0",
        "\tbt 4f",
        *colour("yellow"),
        "\tbra 6f",
        "\tnop",
        "4:\tmov.b @(1,r1),r0",
        "\tmov #1,r2",
        "\tshld r3,r2",
        "\ttst r2,r0",
        "\tbt 5f",
        *colour("tag"),
        "\tbra 6f",
        "\tnop",
        "5:",
        *colour("white"),
        "6:",
        *field("value"),
        *font("p_fonttag"),
        *h("s_width"),
        f"\tmovi20 #{MENU_VALUE_RIGHT},r1",
        "\tsub r0,r1",
        f"\tmov.l @({MENU_END_SLOT},r9),r2",
        f"\tadd #{MENU_GAP},r2",
        "\tcmp/ge r2,r1",
        "\tbt 7f",
        *font("p_font11"),
        f"7:\tmov.l @({MENU_BUF_SLOT},r9),r4",
        f"\tmovi20 #{MENU_VALUE_RIGHT},r5",
        *baseline(),
        *h("s_right"),
        f"\tmov.l @({MENU_LINE_SLOT},r9),r0",
        "\tadd #1,r0",
        f"\tmov.l r0,@({MENU_LINE_SLOT},r9)",
        f"\tcmp/eq #{MENU_LINES},r0",
        "\tbt 99f",
        "\tbra 10b",
        "\tnop",
        f"99:\tadd #{MENU_BUFFER},r15",
        "\tlds.l @r15+,pr",
        "\trts/n",
        # ---- c_record: in place of the record lookup (r4 = a frame id). For the frame-0x75
        # routine's header redraw only (pr = CLOCK_SITE, r4 = 0x20), on a New-drawn page
        # (previous screen 0x20, 0x21 or 0x40) with 159 = NEW, it answers no record, so
        # the stock Classic header is not painted over the New top. Otherwise the stock
        # lookup runs as if called directly.
        # (both addresses built from pool words already there, so the pool gains no
        # 0x0C00935E or 0x0C37D2B4 word: their low halfwords decode as PC-relative loads)
        "c_record:\tsts pr,r0",
        "\tmov.l p_stock,r1",
        f"\tmovi20 #{CLOCK_SITE - STOCK_MENU},r2",
        "\tadd r2,r1",
        "\tcmp/eq r0,r1",
        "\tbf c_stock",
        "\tmov r4,r0",
        f"\tcmp/eq #{FRAME_IDS[0]},r0",
        "\tbf c_stock",
        "\tmov.l p_ctx,r1",
        f"\tmovi20 #{PREV_FRAME_ADDRESS - CTX_CELL},r0",
        "\tmov.b @(r0,r1),r0",
        f"\tcmp/eq #{MENU_FRAME_ID},r0",
        "\tbt 1f",
        "\tand #0xFE,r0",
        f"\tcmp/eq #{FRAME_IDS[0]},r0",
        "\tbf c_stock",
        "1:\tsts.l pr,@-r15",
        f"\tmov #{FRAME_21},r4",
        "\tmov.l p_record,r3",
        "\tjsr/n @r3",
        *fix,
        "\tlds.l @r15+,pr",
        f"\tmov #{FRAME_IDS[0]},r4",
        "\ttst r0,r0",
        "\tbt c_stock",
        "\tmov.b @r0,r0",
        f"\ttst #{STYLE_NEW_BIT},r0",
        "\tbt c_stock",
        "\trts",
        "\tmov #0,r0",
        "c_stock:\tmov.l p_record,r3",
        "\tjmp @r3",
        "\tnop",
        # ---- m_get: r5 bytes from r4 to the buffer (printable), trailing spaces dropped
        "m_get:\tsts.l pr,@-r15",
        f"\tmov.l @({MENU_BUF_SLOT},r9),r10",
        *h("s_copy"),
        f"\tmov.l @({MENU_BUF_SLOT},r9),r1",
        "1:\tcmp/hi r1,r10",
        "\tbf 2f",
        "\tmov r10,r2",
        "\tadd #-1,r2",
        "\tmov.b @r2,r0",
        "\tcmp/eq #32,r0",
        "\tbf 2f",
        "\tbra 1b",
        "\tadd #-1,r10",
        "2:\tmov #0,r0",
        "\tmov.b r0,@r10",
        "\tmov r1,r4",
        "\tlds.l @r15+,pr",
        "\trts/n",
        "\t.align 2",
        f"p_stock:\t.long 0x{STOCK_MENU:08X}",
        f"p_ctx:\t.long 0x{CTX_CELL:08X}",
        f"p_record:\t.long 0x{RECORD:08X}",
        f"p_entry:\t.long 0x{MENU_ENTRY_AT:08X}",
        f"p_fpscr:\t.long 0x{FPSCR_MASK:08X}",
        f"p_colours:\t.long 0x{STATUS_TABLES_AT:08X}",
        f"p_acc_out:\t.long 0x{accents_at:08X}",
        f"p_font11:\t.long 0x{FONT11_AT:08X}",
        f"p_fonttag:\t.long 0x{FONT_TAG_AT:08X}",
        "p_frame:\t.long d_frame",
        "p_clip:\t.long d_clip",
        *(
            f"p_{name}:\t.long 0x{STATUS_AT + HELPER_BASE + 4 * HELPERS.index(name):08X}"
            for name in used
        ),
        *_rects_record("d_frame", _edges(BOXES["scope-frame"])),
        f"d_clip:\t.word {x0}, {y0}, {x1}, {y1}",
        "",
    )
    return "\n".join(lines)


def status_sections(art: Art) -> dict[int, tuple[str, str | None]]:
    """The status line's sections in ``new-layout.toml``, by address: (asm source, kind).

    The one generator of their ``data``: :func:`write_sections` writes it, and the tests
    compare the file with it.
    """
    return {
        CTX_SAVE_AT: (ctx_save_asm(), None),
        FONT9_AT: (font_words(art.strips["nl-text-9"]), None),
        FONT11_AT: (table_words(mask_font(art.strips["nl-text-11"])), "bytes"),
        FONT_TAG_AT: (table_words(mask_font(art.strips["nl-tag"])), "bytes"),
        STATUS_AT: (status_asm(art), None),
        TOP_AT: (top_asm(), None),
        MENU_AT: (menu_asm(), None),
        FONTB_AT: (table_words(mask_font(art.strips["nl-digits-b"], partial=True)), "bytes"),
        STATUS_TABLES_AT: (table_words(status_tables()), "bytes"),
    }


def toml_string(text: str) -> str:
    """``text`` as a one-line TOML basic string."""
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    return '"' + escaped.replace("\t", "\\t").replace("\n", "\\n") + '"'


def write_sections(
    text: str,
    sections: dict[int, tuple[str, str | None]],
    assemble: Callable[[str, int], bytes],
    assembler: str,
) -> str:
    """``text`` (a patch-set file) with the ``data`` of each section in ``sections`` rebuilt.

    Each section must already be in the file at its address, with the same ``kind``; only
    its ``data`` line changes, assembled at its address.

    Raises:
        ValueError: a section that is not in the file, or whose ``kind`` differs.
    """
    blocks = text.split("\n[[")
    for address, (source, kind) in sections.items():
        head = f"section]]\naddress = 0x{address:08X}\n"
        found = [i for i, b in enumerate(blocks) if b.startswith(head)]
        if len(found) != 1:
            msg = f"no single section at 0x{address:08X}"
            raise ValueError(msg)
        lines = blocks[found[0]].split("\n")
        if (f'kind = "{kind}"' if kind else None) != next(
            (line for line in lines if line.startswith("kind = ")), None
        ):
            msg = f"the section at 0x{address:08X} is not of kind {kind!r}"
            raise ValueError(msg)
        code = assemble(source, address)
        data = (
            f'data = {{ arch = "sh2a", asm = {toml_string(source)}, bytes = "{code.hex()}", '
            f"assembler = {toml_string(assembler)} }}"
        )
        blocks[found[0]] = "\n".join(data if line.startswith("data = ") else line for line in lines)
    return "\n[[".join(blocks)


def _pool_relative(lines: Sequence[str]) -> str:
    """Rewrite ``mov.l name,Rn`` of a pool word as ``mov.l @(offset,r13),Rn``.

    The routine is longer than a PC-relative load reaches, so r13 holds the pool's address
    and every pool word is read at its offset from it.
    """
    start = lines.index("pool:") + 1
    offsets = {}
    for index, line in enumerate(lines[start:]):
        name, _, value = line.partition(":\t")
        if not value.startswith(".long"):
            break
        offsets[name] = 4 * index
    out = []
    for source in lines:
        head, _, operands = source.partition("mov.l ")
        name, _, register = operands.partition(",")
        if head.endswith("\t") and name in offsets:
            out.append(f"{head}mov.l @({offsets[name]},r13),{register}")
        else:
            out.append(source)
    return "\n".join(out)


# ------------------------------------------------------------------------- canvas

#: Roles whose pixels may be red (§7.12): the TX cues, HI-SWR, the RF-P red zone, and the
#: accent's 1 px outlines (which are red with the RED accent), and the scope's TX-frequency
#: marker line, red as stock draws it (image 167, PR 3b), and the C4FM EMERGENCY cue (PR 3d,
#: §7.11: a safety cue as HI-SWR, red like stock's image 869), and the meter needle (maintainer,
#: 2026-12-05).
#: A role is ``kind`` or ``kind:element``; these rules look at the kind only.
RED_ROLES: Final = frozenset(
    {"tx-cue", "hi-swr", "emergency", "rfp-red", "accent-outline", "tx-marker", "needle"}
)
#: Roles that never take their colour from the accent (§7.12 "never" list, and the scope).
NEVER_ACCENT_ROLES: Final = frozenset(
    {"tx-cue", "hi-swr", "tile-value", "channel-badge", "channel-badge-split", "tag", "spectrum",
     "waterfall", "rfp", "rfp-red", "needle", "scale", "digits", "dsp-badge", "ext-tx",
     "emergency", "c4fm"}
)  # fmt: skip


def kind(role: str) -> str:
    """The kind of a role: the part before ``:``."""
    return role.split(":", 1)[0]


@dataclass
class Canvas:
    """A 320 x 240 RGB565 frame, with the role that last drew each pixel."""

    pixels: list[list[int]] = field(
        default_factory=lambda: [[0] * SCREEN_W for _ in range(SCREEN_H)]
    )
    roles: list[list[str]] = field(
        default_factory=lambda: [["background"] * SCREEN_W for _ in range(SCREEN_H)]
    )
    ink: dict[str, Box] = field(default_factory=dict)

    def put(self, x: int, y: int, word: int, role: str) -> None:
        """Set one pixel (clipped to the screen) and remember where ``role`` drew."""
        if not (0 <= x < SCREEN_W and 0 <= y < SCREEN_H):
            return
        self.pixels[y][x] = word
        self.roles[y][x] = role
        x0, y0, x1, y1 = self.ink.get(role, (x, y, x, y))
        self.ink[role] = (min(x0, x), min(y0, y), max(x1, x), max(y1, y))

    def fill(self, box: Box, rgb: int, role: str) -> None:
        """Fill the inclusive ``box``."""
        word = tft_images.rgb565(rgb)
        for y in range(box[1], box[3] + 1):
            for x in range(box[0], box[2] + 1):
                self.put(x, y, word, role)

    def outline(self, box: Box, rgb: int, role: str) -> None:
        """A 1 px outline on the edge of the inclusive ``box``."""
        x0, y0, x1, y1 = box
        for edge in ((x0, y0, x1, y0), (x0, y1, x1, y1), (x0, y0, x0, y1), (x1, y0, x1, y1)):
            self.fill(edge, rgb, role)

    def blit(self, pixmap: tft_images.Pixmap, at: tuple[int, int], role: str) -> None:
        """Copy an opaque image with its top left at ``at``."""
        for y, row in enumerate(pixmap.rows):
            for x, word in enumerate(row):
                self.put(at[0] + x, at[1] + y, word, role)

    def text(self, strip: Strip, text: str, pen: tuple[int, int], rgb: int, role: str) -> None:
        """Draw ``text`` from ``strip`` in ``rgb`` with the pen at (x, baseline)."""
        x, baseline = pen
        word = tft_images.rgb565(rgb)
        for char in text:
            index = strip.chars.find(char)
            left, top = x + strip.left, baseline - strip.baseline_row
            for row, pixels in enumerate(strip.pixmap.rows if index >= 0 else ()):
                for column in range(strip.cell):
                    if pixels[index * strip.cell + column] != strip.key:
                        self.put(left + column, top + row, word, role)
            x += strip.advance(char)

    def text_right(
        self, strip: Strip, text: str, pen: tuple[int, int], rgb: int, role: str
    ) -> None:
        """Draw ``text`` with its pen advance ending at x (right-aligned)."""
        self.text(strip, text, (pen[0] - strip.width(text), pen[1]), rgb, role)

    def text_centred(  # noqa: PLR0913
        self, strip: Strip, text: str, box: Box, baseline: int, *, rgb: int, role: str
    ) -> None:
        """Draw ``text`` centred horizontally in ``box``."""
        x = (box[0] + box[2] + 1 - strip.width(text)) // 2
        self.text(strip, text, (x, baseline), rgb, role)


# ------------------------------------------------------------------------- render


def _badge(
    canvas: Canvas, art: Art, name: str, text: str, style: tuple[int, int, int | None]
) -> None:
    """A 10-row badge: ``style`` is (fill or -1 for none, text colour, outline or None)."""
    box = BOXES[name]
    fill, ink, outline = style
    if fill >= 0:
        canvas.fill(box, fill, f"badge:{name}")
    if outline is not None:
        canvas.outline(box, outline, "accent-outline")
    baseline = box[1] + BADGE_BASELINE_OFFSET
    canvas.text_centred(
        art.strips["nl-text-9"], text, box, baseline, rgb=ink, role=f"badge-text:{name}"
    )


def _mode_badge(canvas: Canvas, art: Art, text: str, colours: Accent) -> None:
    """The VFO-A mode badge: dark fill, the accent's outline, white 11 px text (9 px if wide)."""
    box = BOXES["badge-mode-a"]
    canvas.fill(box, MODE_A_FILL, "badge:badge-mode-a")
    canvas.outline(box, colours.outline, "accent-outline")
    strip, offset = art.strips["nl-text-11"], MODE_BIG_OFFSET
    if strip.width(text) > MODE_FIT:
        strip, offset = art.strips["nl-text-9"], MODE_SMALL_OFFSET
    canvas.text_centred(
        strip, text, box, box[1] + offset, rgb=WHITE, role="badge-text:badge-mode-a"
    )


def _meter(canvas: Canvas, art: Art, screen: Screen) -> None:
    frame = screen.frame
    tx = bool(frame[2] & 2)
    selected = METERS[frame[3] >> 4] if (frame[3] >> 4) < len(METERS) else "PO"
    outer = selected if tx else "S"
    bands = [("outer", ARC_IMAGES[outer], ARC_OUTER_AT, True)]
    # The PO needle only in transmit, where po_step has a value (#172, else stage N2).
    bands.append(("inner", "nl-arc-po-inner", ARC_INNER_AT, tx))
    steps = {"outer": needle_step(screen.table[screen.meter]), "inner": po_step(screen)}
    for band, image, (x, y), needle_shown in bands:
        canvas.blit(art.arcs[image], (x, y), f"scale:{band}")
        step = steps[band]
        if needle_shown and step is not None:
            for row, first, last in needle_spans(needle(art.specs[image], step)):
                canvas.fill((first + x, row + y, last + x, row + y), NEEDLE, f"needle:{band}")
    strip = art.strips["nl-text-9"]
    canvas.text(strip, outer, (4, 10), SCALE_NAME, "scale-name:outer")
    if tx:
        canvas.text(strip, "PO", (4, 50), TX_RED, "tx-cue:po")
        canvas.text(strip, "TX", (4 + strip.width("PO") + 3, 50), TX_RED, "tx-cue:tx")
    else:
        canvas.text(strip, "PO", (4, 50), SCALE_NAME, "scale-name:inner")
    if frame[37] & EXT_TX_BIT:  # safety: the extended-TX indicator, beside the meter
        canvas.text_right(
            strip, "EXT TX", (EXT_TX_RIGHT, METER_INNER_BASELINE), EXT_TX_RGB, "ext-tx"
        )
    if frame[36] & 0x80:  # the HI-SWR cue: a filled red shape, top right of the meter
        _alarm(canvas, art, "hi-swr", "HI-SWR")


def _right_column(canvas: Canvas, art: Art, frame: bytes, colours: Accent) -> None:
    """State, VFO-A mode, the VFO-B / CLAR badges or the channel badge, the C4FM sub-mode."""
    state_style: BadgeStyle
    if colours.filled:
        state_style = (colours.outline, colours.badge_text, None)
    else:  # RED: outline only, white text on black
        state_style = (-1, WHITE, colours.outline)
    _badge(canvas, art, "badge-state", state_badge(frame), state_style)
    mode_a, mode_b = frame[9] >> 4, frame[9] & 0xF
    _mode_badge(canvas, art, MODES[mode_a % len(MODES)], colours)
    _c4fm_submode(canvas, art, frame)
    sub = frame[8] & 0xF
    channel = channel_badge(frame)
    secondary = (MODE_B_FILL, MODE_B_TEXT, None)
    if sub == SUB_MEMORY and channel is not None:
        box = BOXES["channel-badge"]
        canvas.fill(box, CHANNEL_FILL, "channel-badge")
        strip = art.strips["nl-text-11"]
        canvas.text_centred(strip, channel, box, box[1] + 12, rgb=WHITE, role="channel-badge:text")
    elif sub == SUB_CLAR:
        _badge(canvas, art, "badge-b-label", "CLAR", secondary)
        mode = ("", "TX", "RX", "RX TX")[(frame[2] >> 2) & 3]
        if mode:
            _badge(canvas, art, "badge-mode-b", mode, secondary)
    elif sub != SUB_C4FM:  # C4FM: the station text owns the row, no VFO-B (as stock)
        if sub == SUB_SPLIT and channel is not None:  # §7.10: SPLIT beats memory
            box = BOXES["channel-badge-split"]
            canvas.fill(box, CHANNEL_FILL, "channel-badge-split")
            canvas.text_centred(
                art.strips["nl-text-9"], channel, box, box[1] + BADGE_BASELINE_OFFSET,
                rgb=WHITE, role="channel-badge-split:text",
            )  # fmt: skip
        else:
            _badge(canvas, art, "badge-b-label", "VFO-B", secondary)
        _badge(canvas, art, "badge-mode-b", MODES[mode_b % len(MODES)], secondary)


def _c4fm_submode(canvas: Canvas, art: Art, frame: bytes) -> None:
    text = C4FM_SUBMODES.get(frame[2] >> 5)
    if text:  # never colour-coded (§7.12): stock's red AN and cyan VW become one grey
        canvas.text_centred(
            art.strips["nl-text-9"], text, BOXES["c4fm"], C4FM_BASELINE, rgb=MODE_B_TEXT,
            role="c4fm",
        )  # fmt: skip


def station(frame: bytes) -> tuple[str, str | None]:
    """The C4FM station text (frame byte 8 = 3): (callsign, distance and unit).

    The second item is ``EMERGENCY`` when frame byte 35 bits 7 and 3 are set, else the
    distance (bytes 30-34) and ``km`` / ``mile`` when byte 37 bit 6 is set, else None, as
    the stock sub display 0x0C00A3A0-0x0C00A4F0 picks them [verified].
    """
    call = printable(frame[20:30]).rstrip(" ")
    if frame[35] & EMERGENCY_BITS == EMERGENCY_BITS:
        return call, "EMERGENCY"
    if not frame[37] & DISTANCE_BIT:
        return call, None
    distance = printable(frame[30:35]).rstrip(" ")
    return call, f"{distance} {UNITS[bool(frame[37] & MILE_BIT)]}".lstrip(" ")


def status_tag(frame: bytes, art: Art | None = None) -> str:
    """The tag text the status line shows in place of the AGC / NB / DNR badges.

    In C4FM (frame byte 8 = 3) bytes 44-55 hold ``R:`` and the ID; in a memory state with
    SPLIT (byte 8 = 0, a channel badge) they hold the memory tag, whose VFO-B row VFO-B
    then owns (§7.10). Otherwise none. Cut from the end until it fits x 128-205.
    """
    sub = frame[8] & 0xF
    if sub != SUB_C4FM and not (sub == SUB_SPLIT and channel_badge(frame) is not None):
        return ""
    strip = (art or load_art()).strips["nl-text-9"]
    text = tag(frame)
    box = BOXES["dsp-badges"]
    while strip.width(text) > box[2] - box[0] + 1:
        text = text[:-1]
    return text


def _fitted_tag(art: Art, text: str) -> Strip:
    """The large tag font, or the tile font when the tag is wider than the tag box."""
    box = BOXES["tag"]
    big = art.strips["nl-tag"]
    return big if big.width(text) <= box[2] - box[0] + 1 else art.strips["nl-text-11"]


def _digits(canvas: Canvas, art: Art, frame: bytes) -> None:
    box = BOXES["vfo-a"]
    if frame[2] & 0x10:  # DG-ID text instead of the digits (gap 1)
        text = dgid_text(frame)
        canvas.text_right(_fitted_tag(art, text), text, (box[2], box[3] - 4), TAG_BLUE, "tag:vfo-a")
    else:
        baseline = vfo_a_baseline(art)
        for char, x in zip(vfo_a_slots(vfo_a_bytes(frame)), vfo_a_pens(art), strict=True):
            if char != " ":
                glyph = art.strips[vfo_a_glyph(char)]
                canvas.text(glyph, char, (x, baseline), WHITE, "digits:vfo-a")
    sub, row = frame[8] & 0xF, BOXES["vfo-b"]
    digits_b = art.strips["nl-digits-b"]
    pen = (row[2], row[1] + digits_b.baseline_row)
    memory_tag = tag(frame)
    if sub == SUB_MEMORY and memory_tag and channel_badge(frame) is not None:
        tag_box = BOXES["tag"]
        pen = (tag_box[2], tag_box[3] - 4)
        canvas.text_right(_fitted_tag(art, memory_tag), memory_tag, pen, TAG_BLUE, "tag:tag")
    elif sub == SUB_CLAR:  # the offset +-dddd, ASCII from MAIN
        canvas.text_right(digits_b, printable(frame[15:20]), pen, GREY_DIGITS, "digits:vfo-b")
    elif sub == SUB_C4FM:
        call, right = station(frame)
        canvas.text(art.strips["nl-text-11"], call, (row[0], CALL_BASELINE), MODE_B_TEXT,
                    "digits:vfo-b")  # fmt: skip
        if right == "EMERGENCY":  # a safety cue, red as HI-SWR (§7.11)
            _alarm(canvas, art, "emergency", right)
        elif right:
            canvas.text_right(art.strips["nl-text-9"], right, (row[2], DISTANCE_BASELINE),
                              MODE_B_TEXT, "digits:vfo-b")  # fmt: skip
    else:
        canvas.text_right(digits_b, vfo_a_text(frame[15:20]), pen, GREY_DIGITS, "digits:vfo-b")


def _alarm(canvas: Canvas, art: Art, name: str, text: str) -> None:
    """A filled red badge with white text: only the HI-SWR and EMERGENCY cues (§7.12)."""
    box = BOXES[name]
    canvas.fill(box, HI_SWR_FILL, name)
    baseline = box[1] + BADGE_BASELINE_OFFSET
    canvas.text_centred(art.strips["nl-text-9"], text, box, baseline, rgb=WHITE,
                        role=f"{name}:text")  # fmt: skip


def _tiles(canvas: Canvas, art: Art, frame: bytes, colours: Accent) -> None:
    strip = art.strips["nl-text-11"]
    for i, t in enumerate(tiles(frame)):
        box = BOXES[f"tile-{i}"]
        canvas.fill(box, TILE_FILL, f"tile:{i}")
        canvas.outline(box, colours.outline, "accent-outline")
        x = (box[0] + box[2] + 1 - strip.width(f"{t.label} {t.value}")) // 2
        canvas.text(strip, t.label, (x, TILE_BASELINE), colours.label, f"tile-label:{i}")
        value = WHITE if t.active else VALUE_OFF
        x += strip.width(f"{t.label} ")
        canvas.text(strip, t.value, (x, TILE_BASELINE), value, f"tile-value:{i}")


def _bar(canvas: Canvas, frame: bytes) -> None:
    red = (
        red_zone(frame[9] >> 4, frequency(vfo_a_bytes(frame)))
        if frame[6] == RF_PWR
        else frozenset()
    )
    for k, rgb in enumerate(bar_segments(frame)):
        x = BAR_X0 + BAR_PITCH * k
        role = f"rfp-red:{k}" if rgb == BAR_RED and k in red else f"rfp:{k}"
        canvas.fill((x, BAR_Y0, x + BAR_W - 1, BAR_Y1), rgb, role)
    for x in bar_ticks(frame):
        canvas.fill((x, TICK_Y0, x, TICK_Y1), TICK, "rfp:tick")


def _status_line(canvas: Canvas, art: Art, frame: bytes, colours: Accent) -> None:
    strip = art.strips["nl-text-9"]
    line = BOXES["status-line"]
    canvas.fill((line[0], STATUS_RULE_Y, line[2], STATUS_RULE_Y), colours.outline, "accent-outline")
    label = "RF" if frame[6] == RF_PWR else "MLT"  # the 18 MULTI names are PR 2's (stock labels)
    canvas.text(strip, label, (4, STATUS_BASELINE), SCALE_NAME, "multi-label")
    _bar(canvas, frame)
    if frame[8] & 0xF == SUB_MEMORY:
        pen = (BOXES["vfo-b-text"][2] - 20, STATUS_BASELINE)
        canvas.text_right(strip, f"B {vfo_a_text(frame[15:20])}", pen, GREY_DIGITS, "status-text")
    elif text := status_tag(frame, art):  # C4FM R:+ID, or the tag in memory with SPLIT
        canvas.text(strip, text, (BOXES["dsp-badges"][0], STATUS_BASELINE), TAG_BLUE, "tag:status")
    else:  # memory states keep the VFO-B text here (maintainer, 2026-12-03)
        x = BOXES["dsp-badges"][2]
        for text in reversed(dsp_badges(dsp_state(frame))):
            canvas.text_right(strip, text, (x, STATUS_BASELINE), MODE_B_TEXT, "dsp-badge")
            x -= strip.width(text) + 4
    c, d, e = frame[36], frame[37], frame[38]
    secondary = (-1, MODE_B_TEXT, None)
    if (d >> 3) & 3:  # HI-SWR is the meter's (_meter) since 2026-12-05
        _badge(canvas, art, "tone-badge", ("", "ENC", "DEC", "DCS")[(d >> 3) & 3], secondary)
    if e & 0xC0:
        _badge(canvas, art, "rec-badge", "REC" if e & 0x80 else "PLAY", secondary)
    if (d & 7) and (c & 3):  # VOX while tile 4 shows SPLIT/RPT (gap 4)
        _badge(canvas, art, "vox-badge", "VOX", secondary)
    if e & 0x08:  # placeholder GPS mark until its 10 x 10 glyph is drawn
        box = BOXES["gps"]
        canvas.outline(box, MODE_B_TEXT, "gps")
        canvas.fill((box[0] + 4, box[1] + 4, box[0] + 5, box[1] + 5), MODE_B_TEXT, "gps")
    clock = ":".join(
        "".join(" " if n > 9 else str(n) for n in (byte >> 4, byte & 0xF))  # noqa: PLR2004
        for byte in frame[39:41]
    )  # a nibble over 9 (not BCD) is blank, as the hook draws it
    canvas.text_right(strip, clock, (BOXES["clock"][2], STATUS_BASELINE), MODE_B_TEXT, "clock")


def _scope(canvas: Canvas, screen: Screen, colours: Accent) -> None:
    frame_box = BOXES["scope-frame"]
    canvas.outline(frame_box, colours.outline, "accent-outline")
    palette = palettes()[screen.palette]
    only = screen.scope == SPECTRUM_ONLY
    rows = SPECTRUM_ONLY_ROWS if only else SPECTRUM_ROWS
    spectrum = BOXES["spectrum-only" if only else "spectrum"]
    role = "spectrum:full" if only else "spectrum"
    # The per-row colour table that replaces the H x H sprite (§7.7): row h is lit when h <= level.
    colour = row_colours(rows, screen.ref, screen.k, palette)
    for x, value in enumerate(screen.trace or sample_trace()):
        lvl = level(value, rows)
        for h in range(rows):
            canvas.put(spectrum[0] + x, spectrum[3] - h, colour[h] if h <= lvl else 0, role)
    for which, x in screen.markers:
        for row, word in enumerate(marker_pixels(which, marker_rows(screen.scope))):
            if word is not None:
                # the TX line keeps stock's red (parity, §7.11; a red role, §7.12)
                role = "tx-marker" if which == TX_MARKER else f"marker:{which}"
                canvas.put(x, MARKER_Y + row, word, role)
    if only:
        return
    divider = (frame_box[0] + 1, DIVIDER_Y, frame_box[2] - 1, DIVIDER_Y)
    canvas.fill(divider, DIVIDER, "divider")
    fall = BOXES["waterfall"]
    for row in range(WATERFALL_ROWS):
        for x, value in enumerate(sample_trace(row + 1)):
            word = palette[waterfall.colour_index(4 * value, screen.ref, screen.k)]
            canvas.put(fall[0] + x, fall[1] + row, word, "waterfall")


# ----------------------------------------------------------------- frequency markers (§7.13)

#: The marker routine 0x0C01518A draws a 1 px line at the RX frequency (image 152) and at
#: the TX frequency (image 167) whenever each lies on the span, in both scope modes, at the
#: SPECTRUM rows (stock y 138, 59 rows) [verified by emulation, tests/golden/test_new_scope.py].
#: Each stock line repeats a 6-row dash pattern over rows 0-57 and ends with a lit row 58
#: (key 0xF81F elsewhere): RX green, TX red [verified from the stock images].
RX_MARKER, TX_MARKER = "rx", "tx"


@dataclass(frozen=True)
class Marker:
    """A marker line: its stock image, its RGB565 colour and which of 6 rows are lit."""

    image: int
    colour: int
    lit: tuple[bool, ...]


MARKERS: Final = {
    RX_MARKER: Marker(152, 0x07E0, (True, False, False, True, True, True)),
    TX_MARKER: Marker(167, 0xF800, (True, True, True, True, False, False)),
}
MARKER_PERIOD: Final = 6
#: The New layout draws them over its spectrum only: SPLIT y 90-129, SPECTRUM ONLY y 90-202.
MARKER_Y: Final = 90


def marker_rows(scope: str) -> int:
    """The marker height in ``scope``: its spectrum's rows."""
    return SPECTRUM_ONLY_ROWS if scope == SPECTRUM_ONLY else SPECTRUM_ROWS


def marker_x(frequency: int, centre: int, span_hz: int) -> int:
    """The stock x of a marker on the span.

    9 + (f - (centre - span / 2)) x 301 // span (0x0C015588-0x0C0155D0, unsigned).
    """
    return 9 + (frequency - centre + span_hz // 2) * 301 // span_hz


def marker_pixels(which: str, rows: int) -> tuple[int | None, ...]:
    """The marker line's pixels at ``rows`` rows (None: not drawn).

    The dash pattern continued, then the lit end row.
    """
    marker = MARKERS[which]
    pattern = [marker.lit[r % MARKER_PERIOD] for r in range(rows - 1)] + [True]
    return tuple(marker.colour if on else None for on in pattern)


def menu_text(record: bytes, line: int, field: str) -> str:
    """A field of a menu line as the page draws it: printable ASCII, no trailing spaces."""
    offset, count = MENU_FIELDS[field]
    start = 2 + MENU_LINE_BYTES * line + offset
    raw = record[start : start + count]
    return "".join(
        chr(b) if FONT_FIRST <= b < FONT_FIRST + FONT_GLYPHS else " " for b in raw
    ).rstrip(" ")


def menu_value_ink(record: bytes, line: int) -> int:
    """The value's colour: yellow while it is being changed, light blue at its default."""
    selected = record[0] & MENU_CURSOR_MASK == line
    if selected and record[0] & MENU_EDIT_BIT:
        return BAR_YELLOW
    return TAG_BLUE if record[1] >> line & 1 else WHITE


def _menu(canvas: Canvas, art: Art, record: bytes, colours: Accent) -> None:
    """The MENU page's lines in the scope's place (stage 1: the three MAIN sends)."""
    small, large = art.strips["nl-text-11"], art.strips["nl-tag"]
    canvas.outline(BOXES["scope-frame"], colours.outline, "accent-outline")
    for line in range(MENU_LINES):
        top = MENU_TOP + MENU_PITCH * line
        baseline = top + MENU_BASELINE
        if record[0] & MENU_CURSOR_MASK == line:
            box = (MENU_ROW_X[0], top, MENU_ROW_X[1], top + MENU_ROW_H - 1)
            canvas.fill(box, TILE_FILL, f"menu-row:{line}")
            canvas.outline(box, colours.outline, "accent-outline")
        number = menu_text(record, line, "number")
        canvas.text(small, number, (MENU_NUMBER_X, baseline), VALUE_OFF, f"menu-number:{line}")
        name = menu_text(record, line, "name")
        canvas.text(small, name, (MENU_NAME_X, baseline), WHITE, f"menu-name:{line}")
        value = menu_text(record, line, "value")
        end = MENU_NAME_X + small.width(name)
        strip = large if MENU_VALUE_RIGHT - large.width(value) >= end + MENU_GAP else small
        canvas.text_right(strip, value, (MENU_VALUE_RIGHT, baseline),
                          menu_value_ink(record, line), f"menu-value:{line}")  # fmt: skip


def render(screen: Screen, art: Art | None = None) -> Canvas:
    """Compose the New-layout screen for ``screen``.

    That is the main screen (frame 0x20 and the scope), or the MENU page when
    ``screen.menu`` holds a frame-0x40 record.
    """
    art = art or load_art()
    frame = screen.frame
    colours = accent(frame[3] & 0xF)
    canvas = Canvas()
    canvas.outline(BOXES["arc-box"], colours.outline, "accent-outline")
    _meter(canvas, art, screen)
    _right_column(canvas, art, frame, colours)
    _digits(canvas, art, frame)
    _tiles(canvas, art, frame, colours)
    _status_line(canvas, art, frame, colours)
    if screen.menu:
        _menu(canvas, art, screen.menu, colours)
        canvas.fill(BOXES["soft-keys"], STOCK_PLACEHOLDER, "stock")  # the stock MENU keys
        return canvas
    _scope(canvas, screen, colours)
    for key in SOFT_KEYS:  # stock: the stock routine draws them
        box = (key.x, key.y, key.x + key.w - 1, key.y + key.h - 1)
        canvas.fill(box, STOCK_PLACEHOLDER, "stock")
    return canvas


def make_menu(
    lines: Sequence[tuple[str, str, str]], *, cursor: int = 0, edit: bool = False, defaults: int = 0
) -> bytes:
    """A frame-0x40 record: (number, name, value) per line, laid out as MAIN builds it."""
    record = bytearray([cursor | (MENU_EDIT_BIT if edit else 0), defaults])
    for number, name, value in lines:
        line = f"{number:<4}{'':<12}{name:<24}{value:<16}".encode("ascii")
        record += line[:MENU_LINE_BYTES]
    return bytes(record)


# ------------------------------------------------------------------------- samples

RX: Final = make_frame({
    3: 0x00, 5: 1, 6: RF_PWR, 7: 100, 8: SUB_SPLIT, 9: 0x11, 10: bcd(14_074_000),
    15: bcd(14_200_000), 35: 0x01, 36: 0x28 | 0x08, 37: 0x01, 38: 0x08 | 0x30, 39: 0x12,
    40: 0x34,
})  # fmt: skip
TX: Final = make_frame({
    2: 0x02, 3: 0x20, 5: 1, 6: RF_PWR, 7: 95, 8: SUB_CLAR, 9: 0x44, 10: bcd(7_150_000),
    15: b"+0120", 36: 0x80 | 0x20 | 0x01, 37: 0x01, 39: 0x09, 40: 0x05,
})  # fmt: skip
MEMORY: Final = make_frame({
    3: 0x00, 5: 2, 6: RF_PWR, 7: 50, 8: SUB_MEMORY, 9: 0x55, 10: bcd(145_500_000),
    15: bcd(144_800_000), 36: 0x14, 37: 0x08, 38: 0x80, 39: 0x23, 40: 0x59, 41: b"12 ",
    44: b"GB3XX RPT   ",
})  # fmt: skip
C4FM: Final = make_frame(base=RX, fields={
    2: 0x20, 8: SUB_C4FM, 20: b"JA1ABC-12 ", 30: b" 12.3", 35: 0x01, 37: 0x41,
    44: b"R:JR1YXP-AB",
})  # fmt: skip
SAMPLES: Final = {
    "rx": Screen(RX, meter=150, markers=((RX_MARKER, 99), (TX_MARKER, 189))),
    "rx-spectrum": Screen(
        RX, meter=150, scope=SPECTRUM_ONLY, markers=((RX_MARKER, 99), (TX_MARKER, 189))
    ),
    "tx": Screen(TX, meter=60),
    "tx-po": Screen(make_frame(base=TX, fields={3: 0x00}), meter=200),
    "memory": Screen(MEMORY, meter=40),
    "split-memory": Screen(make_frame(base=MEMORY, fields={8: SUB_SPLIT}), meter=40),
    "c4fm": Screen(C4FM, meter=120),
    "c4fm-emergency": Screen(make_frame(base=C4FM, fields={35: 0x89}), meter=120),
}


def with_accent(screen: Screen, nibble: int) -> Screen:
    """``screen`` with frame byte 3 bits 3-0 (menu 006) set to ``nibble``."""
    frame = bytearray(screen.frame)
    frame[3] = (frame[3] & 0xF0) | nibble
    return replace(screen, frame=bytes(frame))


# ------------------------------------------------------------------------- output


def png(canvas: Canvas) -> bytes:
    """The canvas as a PNG (8-bit RGB), written with the standard library only."""
    raw = bytearray()
    for row in canvas.pixels:
        raw.append(0)
        for word in row:
            raw += rgb888(word).to_bytes(3, "big")

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return len(data).to_bytes(4, "big") + body + zlib.crc32(body).to_bytes(4, "big")

    header = SCREEN_W.to_bytes(4, "big") + SCREEN_H.to_bytes(4, "big") + bytes((8, 2, 0, 0, 0))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + chunk(b"IEND", b"")
    )


def tables(art: Art) -> Iterable[str]:
    """Lines describing the accent and contrast tables, the touch table and the strips."""
    yield "accent      outline  vs black  badge text  label    label vs #2D2D34"
    for a in ACCENTS:
        yield (
            f"{a.name:10}  #{a.outline:06X}  {contrast(a.outline, BLACK):5.2f}    "
            f"#{a.badge_text:06X}     #{a.label:06X}  {contrast(a.label, TILE_FILL):5.2f}"
        )
    yield ""
    yield "touch table 0 (code, x, y, w, h)"
    yield from (f"  {t.code:#04x} {t.x:3} {t.y:3} {t.w:3} {t.h:3}" for t in touch_table(RX))
    yield ""
    yield "strip       cell  left  baseline  size"
    for s in art.strips.values():
        size = f"{s.pixmap.width}x{s.pixmap.height}"
        yield f"{s.name:11} {s.cell:4}  {s.left:4}  {s.baseline_row:8}  {size}"


def main(argv: Sequence[str] | None = None) -> int:
    """Command line: ``preview OUT_DIR`` or ``tables``."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    preview = commands.add_parser("preview", help="write PNG previews of the sample states")
    preview.add_argument("out", type=Path)
    commands.add_parser("tables", help="print the accent, touch and strip tables")
    sections = commands.add_parser("sections", help="rebuild the status-line sections' data")
    sections.add_argument("toml", type=Path, help="patches/scope-layout/new-layout.toml")
    args = parser.parse_args(argv)
    art = load_art()
    if args.command == "tables":
        for line in tables(art):
            print(line)
        return 0
    if args.command == "sections":
        toolchain = _toolchain()
        text = args.toml.read_text(encoding="utf-8")
        cells = {i.name: i.address for i in PatchSet.from_bytes(text.encode()).images}
        rebuilt: dict[int, tuple[str, str | None]] = {
            **status_sections(art),
            **{address: (source, None) for _, address, source in needle_layout(art)},
            METER_AT: (meter_asm(art, cells), None),
            DIGITS_AT: (digits_asm(art, cells), None),
        }
        args.toml.write_text(
            write_sections(
                text,
                rebuilt,
                lambda source, address: toolchain.assemble("sh2a", source, address),
                toolchain.assembler_version("sh2a"),
            ),
            encoding="utf-8",
        )
        return 0
    args.out.mkdir(parents=True, exist_ok=True)
    for name, screen in SAMPLES.items():
        for nibble, colours in enumerate(ACCENTS):
            target = args.out / f"{name}-{nibble}-{colours.name.lower().replace(' ', '-')}.png"
            target.write_bytes(png(render(with_accent(screen, nibble), art)))
            print(target)
    return 0


if __name__ == "__main__":
    sys.exit(main())
