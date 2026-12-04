"""New layout: the extra blit (hook kind 3) through an idle cell, for SPLIT and SPECTRUM ONLY.

Differential emulation (``tests/sh2a_emu.py``) of the stock scope blit routine 0x0C01584C on
the hash-pinned stock image with S1, S2 and the waterfall applied, the blit 0x0C025A00 as a
recording stub that also reads the descriptor the cell points at (``layout_state2.md``
§15.2, §18; ``scope_layouts.md`` §7.13). A test-only kind-3 entry with the New layout's
data (``new_layout.engine_data``) replaces one state's entry:

- SPLIT (WATER FALL path): the waterfall call first blits the tail, C rows 40-52 at y 189,
  through the idle SPECTRUM cell 0x0C37D2A4, then makes the main call exactly as without
  it, its own descriptor pointing at A+B with h 58;
- SPECTRUM ONLY (SPECTRUM path): the spectrum call first blits the bottom part, C rows
  0-55 at y 147, through the idle waterfall cell 0x0C37D2A8, then the main call draws A+B
  rows 1-57 at y 90 through the SPECTRUM cell;
- borrowing 0x0C37D2A4 on the SPECTRUM path instead would leave the main call's
  descriptor pointing at the extra part: the main call's own cell is not idle there.

The stock bytes come only from the local image, found by hash.
"""

import importlib.util
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from ft991a.build import apply_patch_sets
from ft991a.patchset import PatchSet
from sh2a_emu import Cpu

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
SETS = tuple(
    REPO_ROOT / "patches" / name
    for name in (
        "scope-layout/scope-layout.toml",
        "scope-layout/scope-layout-s2.toml",
        "tft-waterfall/tft-waterfall.toml",
    )
)
RECORD = 0x0C3E1000
STACK = 0x0C3F0000
SCOPE_BLITS = 0x0C01584C
DESCRIPTORS = (0x0C37D25C, 0x0C37D274, 0x0C37D28C)
CELLS_END = 0x0C37D2B0
DATA_ROM = 0x0C2693E4 - 0x0C37D2A4
EXTRA = 0x0C3E8000  # the test-only extra record
#: Frame-0x21 record byte 0: bit 6 set is WATER FALL mode, clear is SPECTRUM (stock test).
WATER_FALL, SPECTRUM = 0x4A, 0x0A
Call = tuple[object, ...]


def _module(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


lm = _module("ft991a_layouts_k3", REPO_ROOT / "tools" / "display" / "layouts.py")
nl = _module("ft991a_new_layout_k3", REPO_ROOT / "tools" / "display" / "new_layout.py")


@pytest.fixture(name="images", scope="module")
def _images(firmware_file: Loader) -> tuple[bytes, bytes]:
    stock = firmware_file("TFT_AH067M_V02-00.bin", "V02.00")
    sets = [PatchSet.from_bytes(p.read_bytes()) for p in SETS]
    return stock, apply_patch_sets(stock, sets).image


def _descriptor(cpu: Cpu, cell: int) -> tuple[int, int, int] | None:
    desc = cpu.read(cell, 4)
    if desc not in DESCRIPTORS:
        return None
    return cpu.read(desc + 4, 2), cpu.read(desc + 12, 4), cpu.read(desc + 16, 4)


def _calls(
    images: tuple[bytes, bytes], image: bytes, byte0: int, record: bytes = b""
) -> list[Call]:
    """The blits of the scope routine in state byte 1 (state 2, an auto state)."""
    stock, _ = images
    cpu = Cpu(image)
    for a in range(DESCRIPTORS[0], CELLS_END, 4):
        at = a + DATA_ROM - lm.BASE
        cpu.write(a, int.from_bytes(stock[at : at + 4], "big"), 4)
    cpu.write(lm.STATE_BYTE, 1, 1)
    cpu.write(lm.FRAME_ID, 0x21, 1)
    cpu.write(lm.TX_BYTE, 0, 1)
    for i, byte in enumerate(record):
        cpu.write(EXTRA + i, byte, 1)
    cpu.write(RECORD, byte0, 1)
    calls: list[Call] = []

    def blit(c: Cpu) -> None:
        stack = tuple(c.read(c.r[15] + k, 4) for k in (0, 4, 8))
        ret = "hook" if lm.HOOK <= c.pr < lm.HOOK + 0x150 else c.pr
        calls.append((ret, c.r[4], c.r[5], c.r[6], c.r[7], *stack, _descriptor(c, c.r[5])))

    cpu.stubs[lm.BLIT] = blit
    cpu.stubs[lm.RECT] = lambda _c: None
    cpu.r[4], cpu.r[15] = RECORD, STACK
    cpu.call(SCOPE_BLITS)
    assert cpu.r[15] == STACK
    return calls


def _with_entry(image: bytes, call: int) -> bytes:
    """``image`` with state 2's entry for ``call`` made kind 3, its word at :data:`EXTRA`."""
    entry = lm.hook_entry_size(lm.ENGINE_STATES)
    k = next(i for i, (ret, _) in enumerate(lm.BLIT_CALLS) if ret == call)
    at = lm.HOOK_TABLE + k * entry + 4 + 12 * 1 + 6 - lm.BASE
    patched = bytearray(image)
    patched[at : at + 6] = lm.KIND_EXTRA.to_bytes(2, "big") + EXTRA.to_bytes(4, "big")
    return bytes(patched)


CASES = {
    # scope: (the call that carries the extra part, the mode byte that takes its path)
    nl.SPLIT: (lm.WATERFALL_CALL, WATER_FALL),
    nl.SPECTRUM_ONLY: (lm.SPECTRUM_CALL, SPECTRUM),
}


def _record(scope: str, cell: int) -> tuple[bytes, Any]:
    data = nl.engine_data(scope)
    (blit,) = [b for b in data.blits if b.extra is not None]
    main, extra = blit.main, blit.extra
    assert extra is not None
    return lm.extra_record(main.start, cell, extra.screen_y, extra.rows, extra.start), blit


@pytest.mark.parametrize("scope", [nl.SPLIT, nl.SPECTRUM_ONLY])
def test_the_extra_part_goes_through_the_idle_cell(images: tuple[bytes, bytes], scope: str) -> None:
    _, ours = images
    call, byte0 = CASES[scope]
    record, blit = _record(scope, nl.EXTRA_CELLS[scope])
    assert blit.extra is not None
    plain = _calls(images, ours, byte0)
    calls = _calls(images, _with_entry(ours, call), byte0, record)
    k = next(i for i, c in enumerate(plain) if c[0] == call)
    assert calls[:k] == plain[:k]  # every blit before it is unchanged
    assert calls[k + 2 :] == plain[k + 1 :]  # and every blit after it
    first, main = calls[k], calls[k + 1]
    ret, r4, cell, x, y, w, h, flag, desc = first
    assert ret == "hook"
    assert (r4, x, w, flag) == (main[1], main[3], main[5], main[7])
    assert cell == nl.EXTRA_CELLS[scope]
    assert isinstance(desc, tuple)
    assert (y, h, desc[0], desc[2]) == (
        blit.extra.screen_y,
        blit.extra.rows,
        blit.extra.rows,
        blit.extra.start,
    )
    # the main call: its own cell and position, its descriptor at the main part
    stock_main = plain[k]
    assert main[:5] == stock_main[:5]
    assert main[5:8] == stock_main[5:8]  # the entry's own y, w, h are untouched here
    assert isinstance(main[8], tuple)
    assert (main[8][0], main[8][2]) == (stock_main[6], blit.main.start)


def test_borrowing_the_spectrum_cell_on_the_spectrum_path_breaks_the_main_part(
    images: tuple[bytes, bytes],
) -> None:
    """Why SPECTRUM ONLY may not borrow 0x0C37D2A4: it is that path's own spectrum cell."""
    _, ours = images
    call, byte0 = CASES[nl.SPECTRUM_ONLY]
    record, blit = _record(nl.SPECTRUM_ONLY, nl.EXTRA_CELLS[nl.SPLIT])
    calls = _calls(images, _with_entry(ours, call), byte0, record)
    main = next(c for c in calls if c[0] == call)
    assert isinstance(main[8], tuple)
    assert blit.extra is not None
    assert main[8][2] == blit.extra.start  # the main blit would draw the extra part again
