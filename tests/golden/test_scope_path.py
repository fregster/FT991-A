"""5-lite: the scope path byte and the tap-cycle table (``layout_state2.md`` §16).

Static: the 14 bytes the stub replaces are the stock mode test, its pool word holds the
blit hook once b1 is applied, and 128 below that is the path routine.

Differential emulation (``tests/sh2a_emu.py``) against the hash-pinned stock image, from
the stock mode test at 0x0C015850 to the first instruction of a scope path:
- in every auto state, the built image takes the same path as stock, for every record
  byte 0, with the same r4, r13-r15;
- state 5 always takes the SPECTRUM path.

Our filter alone (S1, our code) cycles the state byte through the table (1 -> 2 -> 5) on
touch-down only. The stock bytes come only from the local image, found by hash.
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
S1 = REPO_ROOT / "patches" / "scope-layout" / "scope-layout.toml"
S2 = REPO_ROOT / "patches" / "scope-layout" / "scope-layout-s2.toml"
WATERFALL = REPO_ROOT / "patches" / "tft-waterfall" / "tft-waterfall.toml"
RECORD = 0x0C3E1000
FILTER = 0x0C001C00
INDEX = 0x0C31FC0C  # the filter's literal: the matched entry index
TOUCH = 0x0C31F1D4  # the filter's literal: the touch record (+16: the previous event)
TABLE = 0x0C3E2000  # a test touch table: entries of 10 bytes, code at +8
OUT_CODE, OUT_INDEX = 0x0C3E3000, 0x0C3E3004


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


@pytest.fixture(name="images", scope="module")
def _images(firmware_file: Loader) -> tuple[bytes, bytes]:
    stock = firmware_file("TFT_AH067M_V02-00.bin", "V02.00")
    sets = [PatchSet.from_bytes(p.read_bytes()) for p in (S1, S2, WATERFALL)]
    return stock, apply_patch_sets(stock, sets).image


def _at(image: bytes, address: int, size: int) -> bytes:
    return image[address - lm.BASE : address - lm.BASE + size]


def test_the_stub_replaces_the_stock_mode_test(images: tuple[bytes, bytes]) -> None:
    stock, ours = images
    assert _at(stock, lm.FORCE, 14) == lm.FORCE_STOCK
    entries = {e.address: e for e in PatchSet.from_bytes(S2.read_bytes()).entries}
    assert entries[lm.FORCE].expected == lm.FORCE_STOCK
    assert _at(stock, lm.FORCE_POOL, 4) == lm.BLIT.to_bytes(4, "big")
    assert _at(ours, lm.FORCE_POOL, 4) == lm.HOOK.to_bytes(4, "big")
    assert lm.PATH_CODE == lm.HOOK - 128
    assert _at(ours, lm.PATH_TABLE, 5) == lm.path_table((0, 0, 0, 0, lm.PATH_SPECTRUM))
    assert _at(ours, lm.WRAP_TABLE, 5) == lm.wrap_table(lm.CYCLE)


def _path(image: bytes, state: int, byte0: int) -> tuple[int, tuple[int, ...]]:
    """Run from the mode test until a scope path starts; return it and r4, r13-r15."""
    cpu = Cpu(image)
    cpu.write(lm.STATE_BYTE, state, 1)
    cpu.write(RECORD, byte0, 1)
    cpu.r[4] = RECORD
    cpu.r[13], cpu.r[14] = 0x13131313, 0x14141414
    cpu.pc, cpu.pr = lm.FORCE, RETURN
    while cpu.pc not in {lm.WATERFALL_PATH, lm.SPECTRUM_PATH}:
        cpu.step()
        assert cpu.steps < 100
    return cpu.pc, (cpu.r[4], cpu.r[13], cpu.r[14], cpu.r[15])


@pytest.mark.parametrize("byte0", [0x00, 0x40, 0x0A, 0x4A, 0xBF, 0xFF])
def test_auto_states_take_the_stock_path_and_state_5_takes_spectrum(
    images: tuple[bytes, bytes], byte0: int
) -> None:
    stock, ours = images
    want = _path(stock, 0, byte0)
    assert want[0] == (lm.WATERFALL_PATH if byte0 & 0x40 else lm.SPECTRUM_PATH)
    for state in range(4):
        assert _path(ours, state, byte0) == want, state
    assert _path(ours, 4, byte0) == (lm.SPECTRUM_PATH, want[1])


def test_a_forced_waterfall_state_takes_the_waterfall_path(images: tuple[bytes, bytes]) -> None:
    _, ours = images
    offset = lm.PATH_TABLE - lm.BASE
    forced = ours[:offset] + bytes((lm.PATH_WATERFALL,)) + ours[offset + 1 :]
    for byte0 in (0x00, 0x40):
        assert _path(forced, 0, byte0)[0] == lm.WATERFALL_PATH


def _tap(image: bytes, state: int, *, code: int = 0xF0, pressed: int = 0) -> tuple[int, ...]:
    """Run our filter once: (state byte after, r2, *r11, *r10)."""
    cpu = Cpu(image)
    cpu.write(lm.STATE_BYTE, state, 1)
    cpu.write(INDEX, 2, 4)
    cpu.write(TABLE + 2 * 10 + 8, code, 1)
    cpu.write(TOUCH + 16, pressed, 4)
    cpu.write(OUT_CODE, 0x77, 1)
    cpu.r[6], cpu.r[10], cpu.r[11] = TABLE, OUT_INDEX, OUT_CODE
    cpu.call(FILTER)
    assert cpu.pc == RETURN
    return cpu.read8(lm.STATE_BYTE), cpu.r[2], cpu.read8(OUT_CODE), cpu.read(OUT_INDEX, 4)


def test_scope_taps_cycle_states_1_2_and_5(images: tuple[bytes, bytes]) -> None:
    _, ours = images
    miss = (0xFFFFFFFF, 0)
    assert _tap(ours, 0) == (1, *miss, 0)
    assert _tap(ours, 1) == (4, *miss, 0)
    assert _tap(ours, 4) == (0, *miss, 0)
    for state in (2, 3):
        assert _tap(ours, state) == (0, *miss, 0)
    assert _tap(ours, 0, pressed=1) == (0, *miss, 0)  # a held finger does not advance
    assert _tap(ours, 4, code=0x12) == (4, 0, 0x12, 2)  # any other code passes through
