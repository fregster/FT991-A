"""Golden test for the shared menu extension (``patches/menu-ext/``, WS7).

The set builds on stock MAIN V02.07 into a pinned image, its evidence resolves to sections
tagged verified, and only the declared bytes change. With **no slot filled** it must be
invisible: an H8SX interpreter (``tests/h8sx_emu.py``) runs the stock and the patched bytes
of every hooked site for every input value and finds the same result. A synthetic slot
(written into a copy of the image by this test, never committed) then shows that items
154+ route to their descriptor, the count follows the highest filled slot and a gap
shows the placeholder item.
"""

from collections.abc import Callable
from pathlib import Path

import pytest

from ft991a import evidence, known_files
from ft991a.build import apply_patch_sets
from ft991a.main_fw import MainFirmware
from ft991a.patchset import PatchSet
from h8sx_emu import Cpu

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
SET = REPO_ROOT / "patches" / "menu-ext" / "menu-ext.toml"
PIN = ("22aa43976d117dd6b0fb2787845f1d3bb19ece97e990336d06bec1f69f7c1540", 718_134)

STOCK_COUNT = 153  # items 001-153, indices 0-152
SLOTS, SLOT_COUNT = 0x3F800, 16  # items 154-169
MX_COUNT, PLACEHOLDER = 0x3F000, 0x3F1D8
HELPER = range(0x2C38E, 0x2C3AC)  # the stock switch helper
CORE = range(0x3F000, 0x3F800)
SWITCHES = {  # jsr site -> descriptor offset of its handler
    0x16A06: 40,  # increment
    0x175F8: 44,  # decrement
    0x1817E: 48,  # is default
    0x18C32: 52,  # set default
    0x19640: 56,  # value text
    0x1C968: 60,  # CAT EX set
    0x1E0A6: 64,  # CAT EX read
}
CALLER = 0xABCDE0  # sentinel return address of the function that holds the switch
STACK = 0xFFC000


@pytest.fixture(scope="module")
def images(firmware_file: Loader) -> tuple[bytes, bytes, PatchSet]:
    patch_set = PatchSet.from_bytes(SET.read_bytes(), source=SET.name)
    evidence.check(patch_set.evidence_links(), REPO_ROOT)
    raw = firmware_file("AH067_V0207.SFL", "V02.07")
    result = apply_patch_sets(raw, [patch_set])
    assert (known_files.sha256(result.image), len(result.image)) == PIN
    assert apply_patch_sets(raw, [patch_set]) == result  # reproducible
    stock = MainFirmware.from_bytes(raw).image()
    patched = MainFirmware.from_bytes(result.image).image()
    return stock, patched, patch_set


def test_only_declared_bytes_change(images: tuple[bytes, bytes, PatchSet]) -> None:
    stock, patched, patch_set = images
    declared = {e.address + i for e in patch_set.entries for i in range(len(e.replacement))}
    declared |= {s.address + i for s in patch_set.sections for i in range(len(s.data))}
    changed = {a for a in range(len(stock)) if stock[a] != patched[a]}
    assert changed <= declared
    assert len(declared - changed) < 16  # a few replacement bytes equal the stock ones


def test_slot_table_is_left_erased(images: tuple[bytes, bytes, PatchSet]) -> None:
    _, patched, _ = images
    assert patched[SLOTS : SLOTS + 4 * SLOT_COUNT] == b"\xff" * 4 * SLOT_COUNT


def count(image: bytes) -> int:
    cpu = Cpu(image, MX_COUNT)
    cpu.push(CALLER)
    cpu.run_until({CALLER})
    return cpu.r8(9)


def test_no_slot_means_153_items(images: tuple[bytes, bytes, PatchSet]) -> None:
    assert count(images[1]) == STOCK_COUNT


def run_site(image: bytes, site: int, size: int, r0: int, er1: int = 0x12345678) -> Cpu:
    cpu = Cpu(image, site, er=[r0, er1, 0x22222222, 0, 0, 0, 0, STACK])
    cpu.run_until({site + size})
    return cpu


@pytest.mark.parametrize(("site", "size"), [(0x16976, 8), (0x1699E, 8), (0x2E2E2, 8), (0x2E330, 8)])
def test_wrap_sites_match_stock(
    images: tuple[bytes, bytes, PatchSet], site: int, size: int
) -> None:
    stock, patched, _ = images
    for value in range(STOCK_COUNT):
        before, after = run_site(stock, site, size, value), run_site(patched, site, size, value)
        assert after.r8(8) == before.r8(8), (hex(site), value)
        assert after.er[1:] == before.er[1:]


def test_screen_first_line_matches_stock(images: tuple[bytes, bytes, PatchSet]) -> None:
    stock, patched, _ = images
    for cursor in range(STOCK_COUNT):
        for row in range(3):
            r0 = row << 8 | cursor
            before = run_site(stock, 0x2E2C2, 6, r0)
            after = run_site(patched, 0x2E2C2, 6, r0)
            assert after.r8(8) == before.r8(8), (cursor, row)
            assert after.er[1:] == before.er[1:]


def test_report_loop_carry_matches_stock(images: tuple[bytes, bytes, PatchSet]) -> None:
    stock, patched, _ = images
    for value in range(256):
        before = run_site(stock, 0x20256, 4, value)
        after = run_site(patched, 0x20256, 4, value)
        assert (after.r8(8), after.c) == (before.r8(8), before.c), value
        assert after.er[1:] == before.er[1:]


def test_ex_range_carry_matches_stock(images: tuple[bytes, bytes, PatchSet]) -> None:
    stock, patched, _ = images
    for value in [*range(0x200), 0x7FFF, 0x8000, 0xFFFF]:
        before = run_site(stock, 0x21896, 4, value)
        after = run_site(patched, 0x21896, 4, value)
        assert after.c == before.c, value
        assert after.er == before.er


def test_digit_count_and_name_match_stock(images: tuple[bytes, bytes, PatchSet]) -> None:
    stock, patched, _ = images
    for index in range(STOCK_COUNT):
        before, after = run_site(stock, 0x1C94A, 8, index), run_site(patched, 0x1C94A, 8, index)
        assert after.er == before.er, index
        name = index * 0x28
        before = run_site(stock, 0x2E300, 6, index, er1=name)
        after = run_site(patched, 0x2E300, 6, index, er1=name)
        assert after.er == before.er, index


def run_switch(image: bytes, site: int, index: int) -> Cpu:
    """Enter a switch with ``index`` in r0l; stop at the case it jumps to or the caller."""
    cpu = Cpu(image, site, er=[index, 0, 0, 0, 0, 0, 0, STACK])
    cpu.push(CALLER)
    while cpu.pc == site or cpu.pc in HELPER or cpu.pc in CORE:
        cpu.step()
    return cpu


@pytest.mark.parametrize("site", sorted(SWITCHES))
def test_switches_match_stock_for_every_index(
    images: tuple[bytes, bytes, PatchSet], site: int
) -> None:
    stock, patched, _ = images
    for index in range(256):
        before, after = run_switch(stock, site, index), run_switch(patched, site, index)
        assert (after.pc, after.er[7]) == (before.pc, before.er[7]), (hex(site), index)
        if index < STOCK_COUNT:
            assert after.er == before.er
        else:
            assert after.pc == CALLER


# ------------------------------------------------------------------ synthetic slots
DESCRIPTOR = 0x3FA00  # a scratch descriptor in the test's copy of the image


def with_slots(image: bytes, filled: dict[int, int]) -> bytes:
    """A copy with ``filled`` slots pointing at a synthetic descriptor per slot."""
    data = bytearray(image)
    for slot, digits in filled.items():
        descriptor = DESCRIPTOR + 0x50 * slot
        data[SLOTS + 4 * slot : SLOTS + 4 * slot + 4] = descriptor.to_bytes(4, "big")
        data[descriptor : descriptor + 40] = f"{154 + slot} TEST".ljust(40).encode()
        for k, offset in enumerate(SWITCHES.values()):
            handler = 0x3FF00 + 0x10 * slot + 2 * k
            data[descriptor + offset : descriptor + offset + 4] = handler.to_bytes(4, "big")
        data[descriptor + 68] = digits
    return bytes(data)


def test_count_follows_highest_filled_slot(images: tuple[bytes, bytes, PatchSet]) -> None:
    patched = images[1]
    assert count(with_slots(patched, {0: 1})) == STOCK_COUNT + 1
    assert count(with_slots(patched, {2: 1})) == STOCK_COUNT + 3
    assert count(with_slots(patched, {6: 1})) == STOCK_COUNT + 7
    assert count(with_slots(patched, {15: 1})) == STOCK_COUNT + SLOT_COUNT
    assert count(with_slots(patched, {0: 1, 15: 1})) == STOCK_COUNT + SLOT_COUNT


def test_filled_slot_routes_every_switch(images: tuple[bytes, bytes, PatchSet]) -> None:
    image = with_slots(images[1], {0: 2})
    for k, site in enumerate(SWITCHES):
        cpu = run_switch(image, site, STOCK_COUNT)
        assert cpu.pc == 0x3FF00 + 2 * k
        assert cpu.er[7] == STACK - 4  # the switch's table pointer was dropped
        assert run_switch(image, site, STOCK_COUNT + 1).pc == CALLER  # beyond the count
        assert run_switch(image, site, 3).pc == run_switch(images[1], site, 3).pc
    digits = run_site(image, 0x1C94A, 8, STOCK_COUNT)
    assert digits.r8(9) == 2
    name = run_site(image, 0x2E300, 6, STOCK_COUNT, er1=STOCK_COUNT * 0x28)
    assert name.er[1] == DESCRIPTOR
    assert image[DESCRIPTOR : DESCRIPTOR + 8] == b"154 TEST"


def test_gap_shows_the_placeholder(images: tuple[bytes, bytes, PatchSet]) -> None:
    image = with_slots(images[1], {1: 1})
    name = run_site(image, 0x2E300, 6, STOCK_COUNT, er1=STOCK_COUNT * 0x28)
    assert name.er[1] == PLACEHOLDER
    assert image[PLACEHOLDER : PLACEHOLDER + 40].decode().startswith("--- (NOT INSTALLED)")
    is_default = run_switch(image, 0x1817E, STOCK_COUNT)
    while is_default.pc != CALLER:
        is_default.step()
    assert is_default.c  # the placeholder always reads as default (no marker)
    ex_set = run_switch(image, 0x1C968, STOCK_COUNT)
    while ex_set.pc != CALLER:
        ex_set.step()
    assert not ex_set.c  # EX set is refused
    assert run_switch(image, 0x1E0A6, STOCK_COUNT).pc == 0x203FA  # EX read answers ?;
