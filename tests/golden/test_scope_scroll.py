"""Differential emulation of the waterfall line painter with the engine's scroll hook (b2b).

The line painter 0x0C015E98 runs in our SH-2A interpreter (``tests/sh2a_emu.py``) in two
pairings: stock against ``scope-layout-s2.toml`` alone, and ``tft-waterfall`` alone against
S1 + S2 + ``tft-waterfall`` (tft-waterfall patches this routine, so each side must carry
it). Inputs cover the scroll branch (index not positive) and the plain branch, all 16
palette nibbles, no frame record, and a spread of levels; the waterfall buffer is filled
with a pattern so a wrong or missing scroll shows. Each pair must write the same bytes and
leave the same callee-saved state. The frame lookup and the copy routine are stubs shared
by both sides (the copy stub is ``memmove``). This is the differential-emulation gate of
``docs/PROGRAM.md`` phase 3d.
"""

import importlib.util
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

from ft991a.build import apply_patch_sets
from ft991a.patchset import PatchSet
from sh2a_emu import RETURN, Cpu

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "ft991a_layouts", REPO_ROOT / "tools" / "display" / "layouts.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


lm = _load()
S1 = REPO_ROOT / "patches" / "scope-layout" / "scope-layout.toml"
S2 = REPO_ROOT / "patches" / "scope-layout" / "scope-layout-s2.toml"
WATERFALL = REPO_ROOT / "patches" / "tft-waterfall" / "tft-waterfall.toml"
FRAME_LOOKUP = 0x0C019D02
LEVELS = 0x0C3E0000
FRAME = 0x0C3E1000
STACK = 0x0C3F0000
ROWS_SHOWN = 52  # rows of the buffer prefilled and compared (more than any state's)


def build(stock: bytes, *paths: Path) -> bytes:
    return apply_patch_sets(stock, [PatchSet.from_bytes(p.read_bytes()) for p in paths]).image


@pytest.fixture(name="images", scope="module")
def _images(firmware_file: Loader) -> dict[str, bytes]:
    stock = firmware_file("TFT_AH067M_V02-00.bin", "V02.00")
    return {
        "stock": stock,
        "s2": build(stock, S2),
        "waterfall": build(stock, WATERFALL),
        "all": build(stock, S1, S2, WATERFALL),
    }


def memmove(cpu: Cpu) -> None:
    dst, src, size = cpu.r[4], cpu.r[5], cpu.r[6]
    data = [cpu.read8(src + i) for i in range(size)]
    for i, byte in enumerate(data):
        cpu.ram[dst + i] = byte
    cpu.r[0] = dst


def run(
    image: bytes, level: int, index: int, nibble: int | None
) -> tuple[dict[int, int], tuple[int, ...]]:
    cpu = Cpu(image)
    cpu.r[4], cpu.r[5], cpu.r[15] = LEVELS, index & 0xFFFFFFFF, STACK
    for k in range(8, 15):
        cpu.r[k] = 0x01010101 * (k + 1)
    cpu.mach, cpu.macl = 0x12345678, 0x9ABCDEF0
    cpu.write((LEVELS + index) & 0xFFFFFFFF, level, 1)
    for offset in range(0, ROWS_SHOWN * lm.ROW_BYTES, 2):
        cpu.write(lm.WATERFALL_BUFFER + offset, (offset * 7 + 3) & 0xFFFF, 2)
    if nibble is not None:
        cpu.write(FRAME + 15, 0x50 | nibble, 1)

    def lookup(c: Cpu) -> None:
        assert c.r[4] & 0xFF == 0x21
        c.r[0] = 0 if nibble is None else FRAME

    cpu.stubs[FRAME_LOOKUP] = lookup
    cpu.stubs[lm.COPY] = memmove
    cpu.call(lm.LINE_PAINTER)
    assert cpu.pc == RETURN
    written = {a: v for a, v in cpu.ram.items() if not STACK - 0x100 <= a < STACK}
    return written, (*cpu.r[8:16], cpu.mach, cpu.macl, cpu.fpscr)


CASES = [
    (level, index, nibble)
    for level in (0, 1, 9, 100, 200, 255)
    for index in (-1, 0, 1, 2)
    for nibble in (None, *range(16))
]


@pytest.mark.parametrize(("left", "right"), [("stock", "s2"), ("waterfall", "all")])
def test_line_painter_with_the_scroll_hook_matches(
    images: dict[str, bytes], left: str, right: str
) -> None:
    for case in CASES:
        assert run(images[right], *case) == run(images[left], *case), case


def test_the_scroll_moves_every_row_once(images: dict[str, bytes]) -> None:
    """Sanity: in the scroll branch row r + 1 holds the old row r (rows 1..28 of 29)."""
    written, _ = run(images["s2"], 100, 0, 3)
    for row in range(1, 29):
        address = lm.WATERFALL_BUFFER + row * lm.ROW_BYTES + 100
        old = ((row - 1) * lm.ROW_BYTES + 100) * 7 + 3
        assert written[address] << 8 | written[address + 1] == old & 0xFFFF, row


def in_state_2(image: bytes) -> bytes:
    """The image with the state byte at 1 (state 2), as a tap leaves it; its rows are 50."""
    offset = lm.STATE_BYTE - lm.BASE
    rows = lm.SCROLL_ROWS - lm.BASE
    assert image[offset] == 0
    table = lm.scroll_rows(lm.ENGINE_STATES)
    assert image[rows : rows + len(table)] == table
    return image[:offset] + b"\x01" + image[offset + 1 :]


def test_another_height_scrolls_once_bottom_up(images: dict[str, bytes]) -> None:
    """State 2 (50 rows): rows 1..49 take rows 0..48, once."""
    image = in_state_2(images["s2"])
    calls: list[tuple[int, int, int]] = []

    def counted(cpu: Cpu) -> None:
        calls.append((cpu.r[4], cpu.r[5], cpu.r[6]))
        memmove(cpu)

    cpu = Cpu(image)
    cpu.r[4], cpu.r[5], cpu.r[15] = LEVELS, 0, STACK
    for offset in range(0, ROWS_SHOWN * lm.ROW_BYTES, 2):
        cpu.write(lm.WATERFALL_BUFFER + offset, (offset * 7 + 3) & 0xFFFF, 2)
    cpu.stubs[FRAME_LOOKUP] = lambda c: c.r.__setitem__(0, 0)
    cpu.stubs[lm.COPY] = counted
    cpu.call(lm.LINE_PAINTER)
    base, row = lm.WATERFALL_BUFFER, lm.ROW_BYTES
    assert calls == [(base + (k + 1) * row, base + k * row, row) for k in range(48, -1, -1)]
    for k in range(1, 50):
        address = base + k * row + 10
        old = ((k - 1) * row + 10) * 7 + 3
        assert cpu.read(address, 2) == old & 0xFFFF, k
    assert cpu.read(base + 50 * row, 2) == (50 * row * 7 + 3) & 0xFFFF


@pytest.mark.parametrize(
    ("pr", "dst_row", "src_delta", "size"),
    [
        (0x0C000100, 28, 598, 598),  # another caller
        (lm.COPY_RETURN, 28, 600, 598),  # src is not the row above
        (lm.COPY_RETURN, 28, 598, 100),  # another length
        (lm.COPY_RETURN, 29, 598, 598),  # below row 28
        (lm.COPY_RETURN, 0, 598, 598),  # row 0
    ],
)
def test_unrecognised_calls_reach_the_copy_routine(
    images: dict[str, bytes], pr: int, dst_row: int, src_delta: int, size: int
) -> None:
    for image in (images["s2"], in_state_2(images["s2"])):
        calls: list[int] = []
        cpu = Cpu(image)
        cpu.r[15] = STACK
        dst = lm.WATERFALL_BUFFER + dst_row * lm.ROW_BYTES
        cpu.r[4], cpu.r[5], cpu.r[6] = dst, dst - src_delta, size

        def record(c: Cpu, seen: list[int] = calls) -> None:
            seen.append(c.r[4])

        cpu.stubs[lm.COPY] = record
        cpu.pc, cpu.pr = lm.SCROLL, pr
        while cpu.pc not in (pr, RETURN) and not calls:
            cpu.step()
        assert calls == [dst]
        assert cpu.r[3] == lm.COPY


def test_later_stock_calls_return_without_side_effects(images: dict[str, bytes]) -> None:
    cpu = Cpu(in_state_2(images["s2"]))
    cpu.r[15] = STACK
    dst = lm.WATERFALL_BUFFER + 5 * lm.ROW_BYTES
    cpu.r[4], cpu.r[5], cpu.r[6] = dst, dst - lm.ROW_BYTES, lm.ROW_BYTES
    cpu.stubs[lm.COPY] = lambda _: pytest.fail("copied")
    cpu.pc, cpu.pr = lm.SCROLL, lm.COPY_RETURN
    while cpu.pc != lm.COPY_RETURN:
        cpu.step()
    assert cpu.ram == {}
    assert cpu.r[15] == STACK


@pytest.mark.parametrize("name", ["s2", "all"])
def test_only_the_line_painter_loads_the_copy_literal(images: dict[str, bytes], name: str) -> None:
    image = images[name]

    def half(address: int) -> int:
        return int.from_bytes(image[address - lm.BASE : address - lm.BASE + 2], "big")

    loads = [
        a
        for a in range(lm.BASE, 0x0C070000, 2)
        if half(a) >> 12 == 0xD and (a & ~3) + 4 + 4 * (half(a) & 0xFF) == lm.COPY_LITERAL
    ]
    assert loads == [lm.COPY_RETURN - 4]
    assert half(lm.COPY_RETURN - 2) == 0x434B  # jsr/n @r3, loaded by the mov.l before it
    assert (half(loads[0]) >> 8) & 15 == 3
    pointing = [
        lm.BASE + o
        for o in range(0, len(image) - 3, 4)
        if int.from_bytes(image[o : o + 4], "big") == lm.SCROLL
    ]
    assert pointing == [lm.COPY_LITERAL]


def in_state(image: bytes, state: int) -> bytes:
    offset = lm.STATE_BYTE - lm.BASE
    return image[:offset] + bytes((state,)) + image[offset + 1 :]


def scroll(
    image: bytes, byte0: int | None, *, tx: bool = False, rows: int = 74
) -> tuple[list[tuple[int, int, int]], Cpu]:
    """Run the line painter's scroll branch; frame 0x21 byte 0 is ``byte0`` (None: none)."""
    calls: list[tuple[int, int, int]] = []

    def counted(cpu: Cpu) -> None:
        calls.append((cpu.r[4], cpu.r[5], cpu.r[6]))
        memmove(cpu)

    def lookup(c: Cpu) -> None:
        c.r[0] = 0 if byte0 is None else FRAME

    cpu = Cpu(image)
    cpu.r[4], cpu.r[5], cpu.r[15] = LEVELS, 0, STACK
    for j in range(rows):
        cpu.write(address(j) + 10, 0x1000 + j, 2)
    if byte0 is not None:
        cpu.write(FRAME, byte0, 1)
    cpu.write(lm.TX_BYTE, 0x02 if tx else 0, 1)
    cpu.stubs[FRAME_LOOKUP] = lookup
    cpu.stubs[lm.COPY] = counted
    cpu.call(lm.LINE_PAINTER)
    assert cpu.r[15] == STACK
    return calls, cpu


def address(j: int) -> int:
    """Logical waterfall row j of state 4: A + B rows 0-57, then C rows 29-44 (§15)."""
    row: int = lm.ROW_BYTES
    split: int = lm.AB_ROWS
    if j < split:
        return int(lm.WATERFALL_BUFFER) + j * row
    return int(lm.WATERFALL_TAIL) + (j - split) * row


def test_state_4_scrolls_its_split_waterfall_across_the_join(images: dict[str, bytes]) -> None:
    """S3a/S3b: state 4's 74 rows, split at 58 with the tail in C rows 29-44, in WATER FALL
    mode: every logical row j takes row j - 1 once, bottom-up, the tail first, A + B row 57
    into tail row 0, and nothing is lost at the join (§15.2)."""
    calls, cpu = scroll(in_state(images["s2"], 3), 0x40)
    row = lm.ROW_BYTES
    assert calls == [(address(j + 1), address(j), row) for j in range(72, -1, -1)]
    for j in range(1, 74):
        assert cpu.read(address(j) + 10, 2) == 0x1000 + j - 1, j
    assert lm.BUFFER_C + 29 * row == lm.WATERFALL_TAIL


def test_state_3_scrolls_52_rows_in_a_and_b(images: dict[str, bytes]) -> None:
    calls, _ = scroll(in_state(images["s2"], 2), 0xFF, rows=58)
    base, row = lm.WATERFALL_BUFFER, lm.ROW_BYTES
    assert calls == [(base + (k + 1) * row, base + k * row, row) for k in range(50, -1, -1)]


@pytest.mark.parametrize(
    ("state", "byte0"),
    [(2, 0x00), (3, 0xBF), (2, None), (3, None), (4, 0x40), (4, 0x00), (4, None)],
)
def test_no_scroll_while_the_spectrum_uses_a_and_b(
    images: dict[str, bytes], state: int, byte0: int | None
) -> None:
    """States 3 and 4 move no row in SPECTRUM mode or without a frame record (their
    SPECTRUM path keeps its top part in A + B rows 1-45); state 5 never moves one."""
    calls, cpu = scroll(in_state(images["s2"], state), byte0)
    assert calls == []
    for j in range(74):
        assert cpu.read(address(j) + 10, 2) == 0x1000 + j, j


@pytest.mark.parametrize(("state", "shown"), [(2, 0), (3, 1), (4, 0)])
def test_transmit_scrolls_as_the_meter_state(
    images: dict[str, bytes], state: int, shown: int
) -> None:
    """Transmitting, states 3-5 scroll as states 1, 2 and 1: state 1 hands every copy to
    the copy routine (28 rows, stock), state 2 moves 49 rows at once."""
    calls, _ = scroll(in_state(images["s2"], state), 0x00, tx=True)
    base, row = lm.WATERFALL_BUFFER, lm.ROW_BYTES
    rows = 28 if shown == 0 else 49
    assert calls == [(base + (k + 1) * row, base + k * row, row) for k in range(rows - 1, -1, -1)]


@pytest.mark.parametrize("rows", [0, 1])
def test_a_waterfall_of_at_most_one_row_moves_nothing(images: dict[str, bytes], rows: int) -> None:
    """W = 0 and W = 1 have no row to move: the hook tests the count before its loop, so it
    copies nothing (W = 1 must not copy the 598 bytes below A onto row 0), writes nothing
    outside the buffer and returns with r15 as on entry; the host model agrees."""
    image = in_state_2(images["s2"])
    at = lm.SCROLL_ROWS + 8 - lm.BASE  # state 2's record
    image = image[:at] + lm.scroll_record(rows) + image[at + 8 :]
    calls: list[tuple[int, int, int]] = []

    def counted(cpu: Cpu) -> None:
        calls.append((cpu.r[4], cpu.r[5], cpu.r[6]))
        memmove(cpu)

    cpu = Cpu(image)
    cpu.r[4], cpu.r[5], cpu.r[15] = LEVELS, 0, STACK
    cpu.stubs[FRAME_LOOKUP] = lambda c: c.r.__setitem__(0, 0)
    cpu.stubs[lm.COPY] = counted
    cpu.call(lm.LINE_PAINTER)
    assert calls == []
    assert lm.scroll_moves(rows) == []
    assert cpu.r[15] == STACK
    below = lm.WATERFALL_BUFFER - lm.ROW_BYTES
    assert not any(below <= a < lm.WATERFALL_BUFFER for a in cpu.ram)


def test_the_scroll_model_matches_the_emulated_moves() -> None:
    row = lm.ROW_BYTES
    assert lm.scroll_moves(3) == [
        (lm.WATERFALL_BUFFER + 2 * row, lm.WATERFALL_BUFFER + row),
        (lm.WATERFALL_BUFFER + row, lm.WATERFALL_BUFFER),
    ]
    assert lm.scroll_moves(60, 58, 0x100)[:2] == [
        (0x100 + row, 0x100),
        (0x100, lm.WATERFALL_BUFFER + 57 * row),
    ]
