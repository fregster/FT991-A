"""The engine's New-layout states (PR 3b step 1): index, tap rule and scope path.

Emulation (``tests/sh2a_emu.py``) of our own routines in the hash-pinned stock image with S1,
S2 and the waterfall applied, and of S1 alone (``scope_layouts.md`` §7.13):

- the tap: Classic keeps S1's cycle (a byte of 5 or more goes back to 0); under NEW (menu
  159, bit 3 of the frame-0x21 record's byte 0) a tap toggles the state byte between 0
  (SPLIT) and 4 (SPECTRUM ONLY), and does nothing while transmitting; S1 without S2 never
  sees the New rule;
- the path: under NEW, state byte 4 takes the SPECTRUM path and any other the WATER FALL
  path, whatever the mode bit; Classic as before;
- the index: under NEW the engine's map gives 6 for state byte 4 and 5 for any other,
  receiving and transmitting.

The stock bytes come only from the local image, found by hash.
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
TABLE = 0x0C3E2000  # a test touch table: entries of 10 bytes, code at +8
OUT_CODE, OUT_INDEX = 0x0C3E3000, 0x0C3E3004
NEW = 0x08
TX = 0x02  # TX_BYTE bit 1


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "ft991a_layouts_engine", REPO_ROOT / "tools" / "display" / "layouts.py"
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
    """S1 alone, and S1 + S2 + the waterfall."""
    stock = firmware_file("TFT_AH067M_V02-00.bin", "V02.00")
    s1, s2, waterfall = (PatchSet.from_bytes(p.read_bytes()) for p in (S1, S2, WATERFALL))
    return apply_patch_sets(stock, [s1]).image, apply_patch_sets(stock, [s1, s2, waterfall]).image


def _cpu(image: bytes, state: int, *, style: int = 0, tx: int = 0) -> Cpu:
    cpu = Cpu(image)
    cpu.write(lm.STATE_BYTE, state, 1)
    cpu.write(lm.SCOPE_RECORD, style, 1)
    cpu.write(lm.TX_BYTE, tx, 1)
    return cpu


def _tap(image: bytes, state: int, *, style: int = 0, tx: int = 0) -> tuple[int, int]:
    """A touch-down on the scope area: (state byte after, r2)."""
    cpu = _cpu(image, state, style=style, tx=tx)
    cpu.write(lm.HIT_INDEX, 2, 4)
    cpu.write(TABLE + 2 * 10 + 8, 0xF0, 1)
    cpu.write(lm.TOUCH_RECORD + 16, 0, 4)
    cpu.r[6], cpu.r[10], cpu.r[11] = TABLE, OUT_INDEX, OUT_CODE
    for n in (8, 9, 12, 13, 14):
        cpu.r[n] = 0x1000 + n
    cpu.call(lm.FILTER)
    assert cpu.pc == RETURN
    assert [cpu.r[n] for n in (8, 9, 12, 13, 14)] == [0x1000 + n for n in (8, 9, 12, 13, 14)]
    return cpu.read8(lm.STATE_BYTE), cpu.r[2]


@pytest.mark.parametrize("which", [0, 1], ids=["s1-alone", "with-s2"])
def test_classic_taps_keep_the_cycle_and_wrap_to_state_1(
    images: tuple[bytes, bytes], which: int
) -> None:
    image = images[which]
    for tx in (0, TX):
        for state in range(256):
            want = (state + 1) % 5 if state < 5 else 0
            assert _tap(image, state, tx=tx) == (want, 0xFFFFFFFF), (state, tx)


def test_new_taps_toggle_split_and_spectrum_only(images: tuple[bytes, bytes]) -> None:
    _, ours = images
    for state in range(256):
        want = 0 if state == lm.NEW_SPECTRUM_BYTE else lm.NEW_SPECTRUM_BYTE
        assert _tap(ours, state, style=NEW) == (want, 0xFFFFFFFF), state
        assert _tap(ours, state, style=NEW | 0xF7) == (want, 0xFFFFFFFF), state


def test_new_taps_do_nothing_while_transmitting(images: tuple[bytes, bytes]) -> None:
    _, ours = images
    for state in (0, 4, 1, 9):
        assert _tap(ours, state, style=NEW, tx=TX) == (state, 0xFFFFFFFF)


def test_s1_alone_has_no_new_rule(images: tuple[bytes, bytes]) -> None:
    s1, _ = images
    assert s1[lm.TAP_CELL - lm.BASE : lm.TAP_CELL - lm.BASE + 4] == bytes(4)
    for state in range(5):
        assert _tap(s1, state, style=NEW)[0] == (state + 1) % 5


def _path(image: bytes, state: int, byte0: int, style: int) -> int:
    cpu = _cpu(image, state, style=style)
    cpu.write(RECORD, byte0, 1)
    cpu.r[4] = RECORD
    cpu.pc, cpu.pr = lm.FORCE, RETURN
    while cpu.pc not in {lm.WATERFALL_PATH, lm.SPECTRUM_PATH}:
        cpu.step()
        assert cpu.steps < 100
    assert cpu.r[4] == RECORD
    return cpu.pc


@pytest.mark.parametrize("byte0", [0x00, 0x40, 0x48, 0x08, 0xFF])
def test_new_picks_the_path_by_sub_state(images: tuple[bytes, bytes], byte0: int) -> None:
    _, ours = images
    for state in range(256):
        want = lm.SPECTRUM_PATH if state == lm.NEW_SPECTRUM_BYTE else lm.WATERFALL_PATH
        assert _path(ours, state, byte0, NEW) == want, state
    for state in range(4):  # Classic: the mode bit, as stock
        want = lm.WATERFALL_PATH if byte0 & 0x40 else lm.SPECTRUM_PATH
        assert _path(ours, state, byte0, 0) == want


def _bar_top(image: bytes, state: int, style: int, tx: int) -> int:
    """The bar-zone top the rect hook passes on (0x7777: untouched, engine index 0)."""
    cpu = _cpu(image, state, style=style, tx=tx)
    cpu.write(lm.FRAME_ID, 0x21, 1)
    seen: list[int] = []

    def rect(c: Cpu) -> None:
        seen.append(c.r[6])

    cpu.stubs[lm.RECT] = rect
    cpu.r[6] = 0x7777
    cpu.r[15] = 0x0C3F0000
    cpu.pr = lm.RECT_RETURN
    cpu.pc = lm.RECT_HOOK
    while cpu.pc != lm.RECT_RETURN:
        cpu.step()
        assert cpu.steps < 200
    (r6,) = seen
    return r6


def test_the_map_gives_the_new_indices(images: tuple[bytes, bytes]) -> None:
    _, ours = images
    table = lm.state_map(lm.STATES)
    assert table[16:] == bytes([5, 5, 5, 5, 6, 5, 5, 5]) * 2
    entry = ours[lm.STATE_MAP - lm.BASE : lm.STATE_MAP - lm.BASE + 32]
    assert entry == table
    # the emulated index agrees with the map: index 0 leaves r6, any other index writes its
    # top (the New indices carry state 1's rows until step 2, so they write 0x6A)
    rows = lm.rect_table(lm.ENGINE_STATES)
    for style in (0, NEW):
        for tx in (0, TX):
            for state in range(8):
                index = table[state + (8 if tx else 0) + (16 if style else 0)]
                want = int.from_bytes(rows[4 * index : 4 * index + 2], "big") if index else 0x7777
                assert _bar_top(ours, state, style, tx) == want, (style, tx, state)
