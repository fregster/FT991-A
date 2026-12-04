"""The New layout's scope (PR 3b, ``scope_layouts.md`` §7.13), by emulation.

Our interpreter (``tests/sh2a_emu.py``) runs the hash-pinned stock TFT image with S1, S2
and tft-waterfall applied (and S1 + S2 alone, for a build without tft-waterfall), with menu
159 = NEW (bit 3 of 0x0C31CFC9):

- the stock scope routine 0x0C01584C draws each sub-state's buffers where the model's
  buffer map puts them, through the path the sub-state forces, whatever bit 6 says; the
  frame call runs our frame routine instead of a blit;
- the marker routine 0x0C01518A draws the RX and TX frequency lines at the model's place,
  from lines derived at the sub-state's spectrum height;
- the stock waterfall painter's 29-step mapping, which a build without tft-waterfall
  keeps, is the model's ``stock_colour_index`` for every sample and menu 118 value;
- the sweep routine rebuilds each row-colour table as the model's ``row_colours`` (or
  ``row_colours_stock`` without tft-waterfall) for every (ref, k) menus 155 and 156 allow
  and every menu 118 value, runs the deferred history clear exactly once, and touches
  nothing else; the painter calls it at column 0 of a New block, so the column it paints
  next already uses the new table;
- the tap rule sets the clear flag only for a New toggle.

The stock bytes come only from the local image, found by hash.
"""

import importlib.util
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import cast

import pytest
import test_scope_state2 as blit_tests

from ft991a import tft_images
from ft991a.build import apply_patch_sets
from ft991a.patchset import PatchSet
from sh2a_emu import RETURN, Cpu

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
S1 = REPO_ROOT / "patches" / "scope-layout" / "scope-layout.toml"
S2 = REPO_ROOT / "patches" / "scope-layout" / "scope-layout-s2.toml"
WATERFALL = REPO_ROOT / "patches" / "tft-waterfall" / "tft-waterfall.toml"
lm = blit_tests.lm
NEW = 1 << lm.STYLE_NEW_BIT
STACK = 0x0C3F0000
SAMPLES = 0x0C3E0000
#: Menus 155 and 156: ref and k are 16 x step, steps 0-9 (patches/menu-waterfall).
MENU_STEPS = tuple(16 * step for step in range(10))
LINE_PAINTER, LINE_COLUMN, LINE_ROW = 0x0C015E98, 0x0C37D2C4, 0x0C37D2C8


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


nl = _load("ft991a_new_scope_model", REPO_ROOT / "tools" / "display" / "new_layout.py")
SCOPES = {lm.NEW_SPLIT: nl.SPLIT, lm.NEW_SPECTRUM: nl.SPECTRUM_ONLY}
STATE_BYTE = {nl.SPLIT: 0, nl.SPECTRUM_ONLY: lm.NEW_SPECTRUM_BYTE}


@pytest.fixture(name="builds", scope="module")
def _builds(firmware_file: Loader) -> tuple[bytes, bytes, bytes]:
    """Stock; S1 + S2 + tft-waterfall; S1 + S2 alone."""
    stock = firmware_file("TFT_AH067M_V02-00.bin", "V02.00")
    out = [stock]
    for paths in ((S1, S2, WATERFALL), (S1, S2)):
        sets = [PatchSet.from_bytes(p.read_bytes()) for p in paths]
        out.append(apply_patch_sets(stock, sets).image)
    return out[0], out[1], out[2]


def word(image: bytes, address: int, size: int = 4) -> int:
    at = address - lm.BASE
    return int.from_bytes(image[at : at + size], "big")


# --- the scope routine ----------------------------------------------------------------


Call = tuple[object, ...]


def _descriptor(call: Call) -> tuple[int, int, int] | None:
    """A recorded blit's descriptor (h, buffer, ...), or None for an image blit."""
    return cast("tuple[int, int, int] | None", call[-1])


def _scope_run(
    builds: tuple[bytes, bytes, bytes], scope: str, byte0: int, state: int | None = None
) -> list[Call]:
    stock, image, _ = builds
    state = STATE_BYTE[scope] if state is None else state
    cpu = blit_tests._cpu(image, stock, state, 0x21)  # noqa: SLF001 - shared set-up
    cpu.write(blit_tests.RECORD, byte0, 1)
    cpu.write(lm.SCOPE_RECORD, byte0, 1)
    calls: list[Call] = blit_tests._record_calls(cpu)  # noqa: SLF001 - shared blit stub

    def frame(c: Cpu) -> None:
        calls.append(("frame", c.pc))

    cpu.stubs[lm.FRAME_SPLIT] = frame
    cpu.stubs[lm.FRAME_ONLY] = frame
    cpu.r[4] = blit_tests.RECORD
    cpu.call(blit_tests.SCOPE_BLITS)
    assert cpu.r[15] == blit_tests.STACK
    return calls


@pytest.mark.parametrize("scope", [nl.SPLIT, nl.SPECTRUM_ONLY])
@pytest.mark.parametrize("mode", [0x00, 0x40])
def test_each_sub_state_draws_the_model_segments_whatever_bit_6_says(
    builds: tuple[bytes, bytes, bytes], scope: str, mode: int
) -> None:
    calls = _scope_run(builds, scope, NEW | mode | 0x02)
    frames = [c for c in calls if c[0] == "frame"]
    entry = lm.FRAME_SPLIT if scope == nl.SPLIT else lm.FRAME_ONLY
    assert frames == [("frame", entry)]
    buffers = {
        (desc[2], c[4], desc[0])  # descriptor buffer, y, descriptor h
        for c in calls
        if c[0] != "frame" and (desc := _descriptor(c)) is not None
    }
    want = {(s.start, s.screen_y, s.rows) for s in nl.buffer_map(scope)}
    assert buffers == want
    images = [c for c in calls if c[0] != "frame" and _descriptor(c) is None]
    assert not [c for c in images if c[0] in lm.FRAME_CALLS]


def test_the_extra_parts_borrow_the_model_cells(builds: tuple[bytes, bytes, bytes]) -> None:
    for state, scope in SCOPES.items():
        calls = _scope_run(builds, scope, NEW)
        extra = [c for c in calls if c[0] == "hook"]
        assert [c[2] for c in extra] == [nl.EXTRA_CELLS[scope]], state


def _tap_byte(image: bytes, state: int, style: int) -> int:
    cpu = Cpu(image)
    cpu.write(lm.STATE_BYTE, state, 1)
    cpu.write(lm.SCOPE_RECORD, style, 1)
    cpu.r[1] = lm.STATE_BYTE
    cpu.call(lm.TAP)
    return cpu.read8(lm.STATE_BYTE)


def test_switching_style_lands_on_the_mapped_state(builds: tuple[bytes, bytes, bytes]) -> None:
    """Classic -> NEW: every state byte shows SPLIT but 4 (SPECTRUM ONLY); taps toggle 0 / 4.
    NEW -> Classic: the byte a tap left (0 or 4) draws Classic's frame blit, not ours (that
    it draws as before 3b is ``test_scope_classic_unchanged.py``)."""
    _, image, _ = builds
    for state in (*range(8), 0x80, 0xFF):
        frames = [c for c in _scope_run(builds, nl.SPLIT, NEW, state) if c[0] == "frame"]
        want = lm.FRAME_ONLY if state == lm.NEW_SPECTRUM_BYTE else lm.FRAME_SPLIT
        assert frames == [("frame", want)], state
        after = _tap_byte(image, state, NEW)
        assert after == (0 if state == lm.NEW_SPECTRUM_BYTE else lm.NEW_SPECTRUM_BYTE), state
        assert _tap_byte(image, after, NEW) == (state == lm.NEW_SPECTRUM_BYTE) * 4
    for state in (0, lm.NEW_SPECTRUM_BYTE):
        for mode in (0x00, 0x40):
            classic = _scope_run(builds, nl.SPLIT, mode, state)
            assert not [c for c in classic if c[0] == "frame"]
            assert [c for c in classic if c[0] in lm.FRAME_CALLS]  # the stock frame blit


# --- the frequency marker lines (the marker routine 0x0C01518A) ---------------------------

MARKERS_ROUTINE = 0x0C01518A
KEY = 0xF81F
CENTRE, SPAN_KHZ = 14_000_000, 100
#: (RX, TX) frequencies: both on the span, the TX one above it in split operation.
FREQUENCIES = (CENTRE - 20_000, CENTRE + 10_000)
MARKER_CALLS = {0x0C015654: nl.RX_MARKER, 0x0C01560E: nl.TX_MARKER}


def _marker_run(
    builds: tuple[bytes, bytes, bytes], image: bytes, state: int, byte0: int, *, tx: bool
) -> list[Call]:
    stock = builds[0]
    cpu = blit_tests._cpu(image, stock, state, 0x21, tx=tx)  # noqa: SLF001 - shared set-up
    record = bytearray(19)
    record[0] = byte0
    record[1:3] = SPAN_KHZ.to_bytes(2, "big")
    record[3:7] = FREQUENCIES[0].to_bytes(4, "big")  # RX (0x0C31CE50)
    record[7:11] = FREQUENCIES[1].to_bytes(4, "big")  # TX (0x0C31CE54)
    record[11:15] = CENTRE.to_bytes(4, "big")
    for k, value in enumerate(record):
        cpu.write(blit_tests.RECORD + k, value, 1)
    cpu.write(lm.SCOPE_RECORD, byte0, 1)
    calls: list[Call] = blit_tests._record_calls(cpu)  # noqa: SLF001 - shared blit stub
    for entry in (lm.FRAME_SPLIT, lm.FRAME_ONLY):
        cpu.stubs[entry] = lambda _c: None
    cpu.r[4] = blit_tests.RECORD
    cpu.call(MARKERS_ROUTINE, limit=3_000_000)
    assert cpu.r[15] == blit_tests.STACK
    return [c for c in calls if c[0] in MARKER_CALLS]


def _pixels(image: bytes, cell: int) -> tuple[int | None, ...]:
    header = int.from_bytes(image[cell - lm.BASE : cell - lm.BASE + 4], "big")
    pixmap = tft_images.read_image(image, header).pixmap()
    assert pixmap.width == 1
    return tuple(None if row[0] == KEY else row[0] for row in pixmap.rows)


def test_the_stock_marker_lines_are_the_model(builds: tuple[bytes, bytes, bytes]) -> None:
    stock = builds[0]
    for which, marker in nl.MARKERS.items():
        pixmap = tft_images.stock_image(stock, marker.image).pixmap()
        stock_pixels = tuple(None if row[0] == KEY else row[0] for row in pixmap.rows)
        assert stock_pixels == nl.marker_pixels(which, 59), which


@pytest.mark.parametrize("scope", [nl.SPLIT, nl.SPECTRUM_ONLY])
@pytest.mark.parametrize("mode", [0x00, 0x40])
@pytest.mark.parametrize("tx", [False, True])
def test_the_marker_lines_are_drawn_as_the_model(
    builds: tuple[bytes, bytes, bytes], scope: str, mode: int, *, tx: bool
) -> None:
    """Under NEW both lines are drawn at the model's x, y and height, from lines derived
    at the sub-state's spectrum height, in either mode, receiving or transmitting."""
    _, image, _ = builds
    calls = _marker_run(builds, image, STATE_BYTE[scope], NEW | mode, tx=tx)
    rows = nl.marker_rows(scope)
    xs = dict(zip((nl.RX_MARKER, nl.TX_MARKER), FREQUENCIES, strict=True))
    seen = set()
    for call in calls:
        which = MARKER_CALLS[cast("int", call[0])]
        seen.add(which)
        x = nl.marker_x(xs[which], CENTRE, SPAN_KHZ * 1000)
        assert call[3:5] == (x, nl.MARKER_Y), which
        assert call[5:7] == (1, rows), which
        assert _pixels(image, cast("int", call[2])) == nl.marker_pixels(which, rows), which
    assert seen == {nl.RX_MARKER, nl.TX_MARKER}


def test_classic_keeps_the_stock_marker_lines(builds: tuple[bytes, bytes, bytes]) -> None:
    stock, image, _ = builds
    for mode in (0x00, 0x40):
        want = _marker_run(builds, stock, 0, mode, tx=False)
        assert [c[3:7] for c in want] == [(189, 138, 1, 59), (99, 138, 1, 59)]
        assert [c[3:7] for c in _marker_run(builds, image, 0, mode, tx=False)] == [
            c[3:7] for c in want
        ]


# --- the stock mapping a build without tft-waterfall keeps -------------------------------


def test_the_stock_waterfall_mapping_is_the_model(builds: tuple[bytes, bytes, bytes]) -> None:
    stock, _, _ = builds
    for sel in range(16):
        literal = lm.PALETTE_LITERALS + 4 * (sel - 1) if 1 <= sel <= 7 else lm.PALETTE_DEFAULT
        palette = word(stock, literal)
        for value in range(256):
            cpu = Cpu(stock)
            cpu.write(lm.PALETTE_BYTE, sel, 1)
            cpu.write(LINE_COLUMN, 5, 4)
            cpu.write(LINE_ROW, 0, 4)
            cpu.write(SAMPLES + 4, value, 1)
            cpu.r[4], cpu.r[5], cpu.r[15] = SAMPLES, 4, STACK
            cpu.call(LINE_PAINTER, limit=200_000)
            want = word(stock, palette + 2 * nl.stock_colour_index(value), 2)
            assert cpu.read(lm.BUFFER_A + 10, 2) == want, (sel, value)


# --- the sweep routine ----------------------------------------------------------------


def _block(state: int, painter: int) -> int:
    return int(lm.BLOCKS_C2 + painter * lm.BLOCKS_SIZE + state * lm.PARAMS_SIZE)


#: The fill-1 block of each New index: the WATER FALL painter's for SPLIT, the SPECTRUM
#: painter's for SPECTRUM ONLY.
FILL_BLOCKS = {nl.SPLIT: _block(lm.NEW_SPLIT, 1), nl.SPECTRUM_ONLY: _block(lm.NEW_SPECTRUM, 0)}


def _sweep(image: bytes, scope: str, *, sel: int = 0, ref: int = 0, k: int = 0) -> Cpu:
    cpu = Cpu(image)
    cpu.write(lm.PALETTE_BYTE, sel, 1)
    cpu.write(lm.WF_SETTINGS, ref, 1)
    cpu.write(lm.WF_SETTINGS + 1, k, 1)
    for n in range(8, 15):
        cpu.r[n] = 0x1000 + n
    cpu.r[14] = FILL_BLOCKS[scope]
    cpu.r[15] = STACK
    cpu.call(lm.SWEEP, limit=2_000_000)
    assert [cpu.r[n] for n in range(8, 14)] == [0x1000 + n for n in range(8, 14)]
    assert cpu.r[14] == FILL_BLOCKS[scope]
    assert cpu.r[15] == STACK
    return cpu


def _table(cpu: Cpu, scope: str) -> tuple[int, ...]:
    rows = nl.engine_data(scope).rows
    start = nl.table_address(scope)
    return tuple(cpu.read(start + 2 * h, 2) for h in range(rows))


def _palette(image: bytes, sel: int, steps: int) -> tuple[int, ...]:
    literal = lm.PALETTE_LITERALS + 4 * (sel - 1) if 1 <= sel <= 7 else lm.PALETTE_DEFAULT
    base = word(image, literal)
    return tuple(word(image, base + 2 * i, 2) for i in range(steps))


@pytest.mark.parametrize("scope", [nl.SPLIT, nl.SPECTRUM_ONLY])
def test_the_table_is_the_model_for_every_menu_window(
    builds: tuple[bytes, bytes, bytes], scope: str
) -> None:
    _, image, _ = builds
    palette = _palette(image, 0, 64)
    assert palette == tuple(nl.palettes()["blue"])
    rows = nl.engine_data(scope).rows
    for ref in MENU_STEPS:
        for k in MENU_STEPS:
            cpu = _sweep(image, scope, ref=ref, k=k)
            assert _table(cpu, scope) == nl.row_colours(rows, ref, k, palette), (ref, k)


@pytest.mark.parametrize("scope", [nl.SPLIT, nl.SPECTRUM_ONLY])
def test_the_table_follows_every_menu_118_value(
    builds: tuple[bytes, bytes, bytes], scope: str
) -> None:
    _, with_w, without_w = builds
    rows = nl.engine_data(scope).rows
    for sel in range(16):
        cpu = _sweep(with_w, scope, sel=sel, ref=32, k=16)
        want = nl.row_colours(rows, 32, 16, _palette(with_w, sel, 64))
        assert _table(cpu, scope) == want, sel
        cpu = _sweep(without_w, scope, sel=sel, ref=32, k=16)  # (ref, k) mean nothing
        want = nl.row_colours_stock(rows, _palette(without_w, sel, nl.STOCK_STEPS))
        assert _table(cpu, scope) == want, sel


def test_ref_and_k_zero_give_the_full_range(builds: tuple[bytes, bytes, bytes]) -> None:
    """With W, ref = k = 0 is the full-range window: index v >> 2 (D8.3's output), the
    floor colour for index 0; without W, the stock mapping."""
    _, with_w, without_w = builds
    for scope in SCOPES.values():
        rows = nl.engine_data(scope).rows
        table = _table(_sweep(with_w, scope), scope)
        palette = _palette(with_w, 0, 64)
        for h, colour in enumerate(table):
            index = (((h + 1) * 255 + rows - 1) // rows) >> 2
            assert colour == (nl.FLOOR_565 if index == 0 else palette[index])
        stock = _table(_sweep(without_w, scope), scope)
        assert stock == nl.row_colours_stock(rows, _palette(without_w, 0, nl.STOCK_STEPS))


def test_the_sweep_writes_only_its_table(builds: tuple[bytes, bytes, bytes]) -> None:
    _, image, _ = builds
    for scope in SCOPES.values():
        cpu = _sweep(image, scope, ref=48, k=32)
        start = nl.table_address(scope)
        end = start + 2 * nl.engine_data(scope).rows
        written = {
            a
            for a in cpu.ram
            if not STACK - 0x100 <= a < STACK
            and a not in {lm.PALETTE_BYTE, lm.WF_SETTINGS, lm.WF_SETTINGS + 1}
        }
        assert written == set(range(start, end)), scope


def _fill(cpu: Cpu, start: int, size: int, value: int) -> None:
    for a in range(start, start + size, 4):
        cpu.write(a, value, 4)


def test_the_history_clear_runs_once_per_flag(builds: tuple[bytes, bytes, bytes]) -> None:
    _, image, _ = builds
    cpu = Cpu(image)
    _fill(cpu, lm.BUFFER_A, 58 * lm.ROW_BYTES, 0x5A5A5A5A)
    _fill(cpu, lm.BUFFER_C, 59 * lm.ROW_BYTES, 0x5A5A5A5A)
    cpu.write(lm.CLEAR_FLAG, 1, 1)
    for run in range(2):
        cpu.r[14], cpu.r[15] = FILL_BLOCKS[nl.SPLIT], STACK
        cpu.call(lm.SWEEP, limit=2_000_000)
        assert cpu.read8(lm.CLEAR_FLAG) == 0
        cleared = {cpu.read(a, 4) for a in range(lm.BUFFER_A, lm.BUFFER_A + 58 * 598, 4)}
        cleared |= {cpu.read(a, 4) for a in range(lm.BUFFER_C, lm.BUFFER_C + 56 * 598, 4)}
        assert cleared == {0}, run
        if run == 0:  # paint again: the second sweep, with no flag, must not clear it
            _fill(cpu, lm.BUFFER_A, 58 * lm.ROW_BYTES, 0x5A5A5A5A)
            _fill(cpu, lm.BUFFER_C, 56 * lm.ROW_BYTES, 0x5A5A5A5A)
            cpu.r[14], cpu.r[15] = FILL_BLOCKS[nl.SPLIT], STACK
            cpu.call(lm.SWEEP, limit=2_000_000)
            kept = {cpu.read(a, 4) for a in range(lm.BUFFER_A, lm.BUFFER_A + 58 * 598, 4)}
            assert kept == {0x5A5A5A5A}
            cpu.write(lm.CLEAR_FLAG, 1, 1)
    # C rows 56-58 are not cleared: the other sub-state's table is as it was
    assert cpu.read(nl.TABLES_AT, 4) == 0x5A5A5A5A


@pytest.mark.parametrize(("style", "tx", "sets"), [(NEW, 0, True), (NEW, 2, False), (0, 0, False)])
def test_only_a_new_toggle_sets_the_clear_flag(
    builds: tuple[bytes, bytes, bytes], style: int, tx: int, *, sets: bool
) -> None:
    _, image, _ = builds
    for state in range(256):
        cpu = Cpu(image)
        cpu.write(lm.STATE_BYTE, state, 1)
        cpu.write(lm.SCOPE_RECORD, style, 1)
        cpu.write(lm.TX_BYTE, tx, 1)
        cpu.r[1] = lm.STATE_BYTE
        cpu.call(lm.TAP)
        assert cpu.read8(lm.CLEAR_FLAG) == int(sets), state


# --- the painter calls the sweep at column 0 --------------------------------------------


@pytest.mark.parametrize("scope", [nl.SPLIT, nl.SPECTRUM_ONLY])
def test_the_first_column_already_uses_the_new_table(
    builds: tuple[bytes, bytes, bytes], scope: str
) -> None:
    _, image, _ = builds
    painter = lm.PAINTERS[1] if scope == nl.SPLIT else lm.PAINTERS[0]
    data = nl.engine_data(scope)
    level = 200
    cpu = Cpu(image)
    cpu.write(lm.STATE_BYTE, STATE_BYTE[scope], 1)
    cpu.write(lm.SCOPE_RECORD, NEW, 1)
    cpu.write(lm.WF_SETTINGS, 32, 1)
    cpu.write(lm.WF_SETTINGS + 1, 16, 1)
    _fill(cpu, nl.TABLES_AT, 3 * lm.ROW_BYTES, 0x12341234)  # a stale table
    cpu.write(SAMPLES, level, 1)
    cpu.r[4], cpu.r[5], cpu.r[15] = SAMPLES, 0, STACK
    cpu.call(painter.entry, limit=2_000_000)
    table = nl.row_colours(data.rows, 32, 16, _palette(image, 0, 64))
    lit = nl.level(level, data.rows)
    for r in range(data.rows):
        h = data.rows - 1 - r
        part = 0 if not data.split or r < data.split else 1
        row = r if part == 0 else r - data.split
        base = data.buffer if part == 0 else data.second
        assert cpu.read(base + row * lm.ROW_BYTES, 2) == (table[h] if h <= lit else 0), r


def test_classic_never_runs_the_sweep(builds: tuple[bytes, bytes, bytes]) -> None:
    _, image, _ = builds
    for state in range(5):
        for painter in lm.PAINTERS:
            cpu = Cpu(image)
            cpu.write(lm.STATE_BYTE, state, 1)
            cpu.write(lm.CLEAR_FLAG, 1, 1)
            cpu.write(SAMPLES, 100, 1)
            cpu.r[4], cpu.r[5], cpu.r[15] = SAMPLES, 0, STACK
            cpu.stubs[lm.SWEEP] = lambda _c: pytest.fail("the sweep ran in Classic")
            cpu.call(painter.entry, limit=2_000_000)
            assert cpu.read8(lm.CLEAR_FLAG) == 1


# --- the frame routine, through the real stock clip, colour and fill ---------------------

FRAME_BUFFER, SCREEN_W, SCREEN_H = 0x3C080000, 320, 240
BEFORE = 0x1234  # what the screen held: every frame pixel must be drawn over


class _Traced(Cpu):
    """Records every write's address; drops writes to the words in ``read_only``."""

    log: list[int]
    read_only: frozenset[int] = frozenset()

    def write(self, address: int, value: int, size: int) -> None:
        self.log.append(address)
        if address & ~3 not in self.read_only:
            super().write(address, value, size)


@pytest.fixture(name="booted", scope="module")
def _booted(firmware_file: Loader) -> dict[int, int]:
    """The RAM of stock from reset to the display set-up's first full-screen blit, when the
    drawing context exists (as ``tests/golden/test_stock_fill_ctx.py``)."""
    import test_stock_fill_ctx as fill_tests  # noqa: PLC0415 - its boot constants

    cpu = Cpu(firmware_file("TFT_AH067M_V02-00.bin", "V02.00"))
    for address in fill_tests.PERIPHERAL_SETUP:
        cpu.stubs[address] = lambda _c: None
    cpu.r[15], cpu.pc = fill_tests.RESET_SP, fill_tests.RESET
    while cpu.pc != fill_tests.DISPLAY_READY:
        cpu.step()
        assert cpu.steps < 3_000_000
    ctx = cpu.read(lm.CTX_CELL, 4)
    assert cpu.read(cpu.read(ctx + 72, 4) + 8, 4) == FRAME_BUFFER
    assert cpu.read(cpu.read(ctx + 72, 4), 4) == SCREEN_W  # the stride, in pixels
    return dict(cpu.ram)


def _frame_run(
    image: bytes, booted: dict[int, int], entry: int, nibble: int, read_only: frozenset[int]
) -> tuple[_Traced, bytes, list[tuple[int, ...]]]:
    cpu = _Traced(image, ram=dict(booted))
    cpu.read_only = read_only
    cpu.log = []
    x0, y0, x1, y1 = lm.NEW_FRAME
    for y in range(y0 - 1, y1 + 2):
        for x in range(x0 - 1, x1 + 2):
            cpu.write(FRAME_BUFFER + 2 * (SCREEN_W * y + x), BEFORE, 2)
    cpu.write(lm.ACCENT_BYTE, 0xA0 | nibble, 1)
    ctx = cpu.read(lm.CTX_CELL, 4)
    before = bytes(cpu.read8(ctx + k) for k in range(4 * lm.CTX_WORDS))
    for n in range(8, 15):
        cpu.r[n] = 0x2000 + n
    cpu.r[15], cpu.fpscr = STACK, 0x00180001
    for n in range(4, 8):  # the frame blit's arguments, as the hook passes them on
        cpu.r[n] = 0x4000 + n
    for k in range(3):
        cpu.write(STACK + 4 * k, 0x5000 + k, 4)
    blits: list[tuple[int, ...]] = []

    def blit(c: Cpu) -> None:
        stack = (c.read(c.r[15] + 4 * k, 4) for k in range(3))
        blits.append((*c.r[4:8], *stack, c.r[15], c.pr))

    cpu.stubs[lm.BLIT] = blit
    cpu.log = []
    cpu.call(entry, limit=5_000_000)
    assert [cpu.r[n] for n in range(8, 16)] == [*(0x2000 + n for n in range(8, 15)), STACK]
    after = bytes(cpu.read8(ctx + k) for k in range(4 * lm.CTX_WORDS))
    assert after == before  # the whole context is as the caller left it
    return cpu, before, blits


def _model(scope: str, nibble: int) -> list[list[int]]:
    canvas = nl.Canvas()
    canvas.fill(nl.BOXES["scope-frame"], 0, "interior")
    canvas.outline(nl.BOXES["scope-frame"], nl.accent(nibble).outline, "accent-outline")
    if scope == nl.SPLIT:
        box = nl.BOXES["scope-frame"]
        canvas.fill((box[0] + 1, nl.DIVIDER_Y, box[2] - 1, nl.DIVIDER_Y), nl.DIVIDER, "divider")
    pixels: list[list[int]] = canvas.pixels
    return pixels


@pytest.mark.parametrize("scope", [nl.SPLIT, nl.SPECTRUM_ONLY])
@pytest.mark.parametrize("nibble", [*range(7), 7, 15])
def test_the_frame_routine_draws_the_model_frame(
    builds: tuple[bytes, bytes, bytes], booted: dict[int, int], scope: str, nibble: int
) -> None:
    _, image, _ = builds
    assert nl.BOXES["scope-frame"] == lm.NEW_FRAME
    assert (lm.NEW_DIVIDER_Y, lm.NEW_DIVIDER) == (nl.DIVIDER_Y, nl.DIVIDER)
    entry = lm.FRAME_SPLIT if scope == nl.SPLIT else lm.FRAME_ONLY
    cpu, before, blits = _frame_run(image, booted, entry, nibble, frozenset())
    assert blits == []  # drawn by our routine, not the stock frame blit
    model = _model(scope, nibble)
    x0, y0, x1, y1 = lm.NEW_FRAME
    for y in range(y0 - 1, y1 + 2):
        for x in range(x0 - 1, x1 + 2):
            inside = x0 <= x <= x1 and y0 <= y <= y1
            want = model[y][x] if inside else BEFORE
            assert cpu.read(FRAME_BUFFER + 2 * (SCREEN_W * y + x), 2) == want, (x, y)
    screen = range(FRAME_BUFFER, FRAME_BUFFER + 2 * SCREEN_W * SCREEN_H)
    drawn = {a for a in cpu.log if a in screen}
    assert all(y0 <= (a - FRAME_BUFFER) // (2 * SCREEN_W) <= y1 for a in drawn)
    save = bytes(cpu.read8(lm.FRAME_SAVE + k) for k in range(4 * lm.CTX_WORDS))
    assert save == before  # the save area holds the context as it was
    assert cpu.fpscr & 0x00180000 == 0


def test_a_save_area_that_does_not_keep_a_word_leaves_the_stock_frame(
    builds: tuple[bytes, bytes, bytes], booted: dict[int, int]
) -> None:
    """If a save word does not stick, the routine draws nothing and the stock frame blit
    runs with the caller's arguments, returning to the caller: the screen keeps the stock
    frame. A word that does not stick reads back as the image's 0, so the test drops the
    first and the last context word that is not 0."""
    _, image, _ = builds
    probe = Cpu(image, ram=dict(booted))
    ctx = probe.read(lm.CTX_CELL, 4)
    live = [k for k in range(lm.CTX_WORDS) if probe.read(ctx + 4 * k, 4)]
    assert live
    for k in (live[0], live[-1]):
        word_at = lm.FRAME_SAVE + 4 * k
        for entry in (lm.FRAME_SPLIT, lm.FRAME_ONLY):
            cpu, _, blits = _frame_run(image, booted, entry, 0, frozenset({word_at}))
            screen = range(FRAME_BUFFER, FRAME_BUFFER + 2 * SCREEN_W * SCREEN_H)
            assert not [a for a in cpu.log if a in screen]
            stock_call = (0x4004, 0x4005, 0x4006, 0x4007, 0x5000, 0x5001, 0x5002, STACK, RETURN)
            assert blits == [stock_call]


def test_the_frame_save_area_is_its_own() -> None:
    assert lm.FRAME_SAVE + 4 * lm.CTX_WORDS <= nl.CTX_SAVE_AT  # below the status hook's
    assert 4 * lm.CTX_WORDS == nl.CTX_BYTES


# --- cost in the IRQ1 path (scope_layouts.md §7.13) -----------------------------------------


def _steps(image: bytes, entry: int, setup: Callable[[Cpu], None]) -> int:
    cpu = Cpu(image)
    setup(cpu)
    cpu.r[15] = STACK
    cpu.call(entry, limit=5_000_000)
    return int(cpu.steps)


def test_the_sweep_costs_what_the_notes_say(builds: tuple[bytes, bytes, bytes]) -> None:
    """Instruction counts: the stock line painter's scroll (column 0: 28 row moves, run once
    per sweep in the same IRQ1 path), the table rebuild per sweep and the clear once per
    toggle."""
    stock, image, _ = builds

    def scroll(cpu: Cpu) -> None:
        cpu.write(LINE_COLUMN, 0, 4)
        cpu.write(LINE_ROW, 0, 4)
        cpu.r[4], cpu.r[5] = SAMPLES, 0

    def block(scope: str, flag: int) -> Callable[[Cpu], None]:
        def setup(cpu: Cpu) -> None:
            cpu.write(lm.CLEAR_FLAG, flag, 1)
            cpu.r[14] = FILL_BLOCKS[scope]

        return setup

    stock_scroll = _steps(stock, LINE_PAINTER, scroll)
    split = _steps(image, lm.SWEEP, block(nl.SPLIT, 0))
    only = _steps(image, lm.SWEEP, block(nl.SPECTRUM_ONLY, 0))
    clear = _steps(image, lm.SWEEP, block(nl.SPECTRUM_ONLY, 1))
    assert 30_000 < stock_scroll < 40_000
    assert split < 2_500
    assert only < 5_000
    assert clear < 60_000
