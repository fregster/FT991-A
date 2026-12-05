"""Start state from menu 158 (``analysis/tft/layout_state2.md`` §22).

MAIN sends layout - 1 of item 158 in frame-0x21 (and frame 'p') byte 0x52, bits 1-2 and 4,
with item 159 in bit 3. Our hook in the two scope-byte copies of the receive routine
0x0C01A00A sets the Classic state byte on receipt when those bits change.

Differential emulation (``tests/sh2a_emu.py``) of the whole stock receive routine on the
hash-pinned stock image: for every value of byte 0x52 the 19-byte record, all other RAM and
the callee-saved registers are exactly stock's; the state byte follows the model
``start_state`` (first frame after power-on, a change applied at once, an unchanged value
keeping a tap's state, NEW never touching it). A census shows each repurposed pool word has
one reader. The stock bytes come only from the local image, found by hash.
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
BASE = 0x0C000000
CODE_END = 0x0C070000  # the code area (analysis/tft/NOTES.md, memory map)
RECEIVE = 0x0C01A00A
FRAMES = {0x21: 101, 0x70: 113}  # frame ID -> bytes the routine reads (ID included)
BUFFER = 0x0C3E0000
STACK = 0x0C3F0000
CLASSIC = {value: (value - 1) << 1 & 6 | (value - 1) << 2 & 0x10 for value in range(1, 6)}
OLDS = (0x00, 0x02, 0x04, 0x10, 0x1E, 0x40, 0x41)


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
    sets = {p: PatchSet.from_bytes(p.read_bytes()) for p in (S1, S2, WATERFALL)}
    before = apply_patch_sets(stock, [sets[S1], sets[WATERFALL]]).image
    return before, apply_patch_sets(stock, list(sets.values())).image


def readers(image: bytes, word: int) -> list[int]:
    """Every ``mov.l @(disp,pc),Rn`` in the code area that loads ``word``."""
    found = []
    for pc in range(BASE, CODE_END, 2):
        op = int.from_bytes(image[pc - BASE : pc - BASE + 2], "big")
        if op >> 12 == 0xD and (pc & ~3) + 4 + 4 * (op & 0xFF) == word:
            found.append(pc)
    return found


def receive(
    image: bytes, frame: int, byte52: int, *, old: int, state: int
) -> tuple[tuple[int, ...], dict[int, int], int]:
    """One call of the receive routine with a frame whose byte 0x52 is ``byte52``, after a
    record whose byte 0x52 was ``old``: r0 and r8-r15 on return, every other RAM byte that
    changed (outside the dead stack), and the state byte."""
    cpu = Cpu(image)
    cpu.write(lm.STATE_BYTE, state, 1)
    cpu.write(lm.SCOPE_RECORD, old, 1)
    payload = bytes((frame, *((k * 37 + 11) & 0xFF for k in range(1, FRAMES[frame]))))
    payload = payload[:82] + bytes((byte52,)) + payload[83:]
    for k, b in enumerate(payload):
        cpu.write(BUFFER + k, b, 1)
    for k in range(16):
        cpu.r[k] = 0x1000 + k
    cpu.r[15] = STACK
    cpu.r[4], cpu.r[5] = frame, BUFFER
    start = {a: cpu.read8(a) for a in cpu.ram}
    blank = Cpu(image)
    cpu.call(RECEIVE)
    assert cpu.pc == RETURN
    assert cpu.r[15] == STACK
    changed = {
        a: cpu.read8(a)
        for a in cpu.ram
        if a != lm.STATE_BYTE
        and cpu.read8(a) != start.get(a, blank.read8(a))
        and not STACK - 0x100 <= a < STACK
    }
    assert cpu.read8(lm.SCOPE_RECORD) == byte52
    return (cpu.r[0], *cpu.r[8:16]), changed, cpu.read8(lm.STATE_BYTE)


def test_each_repurposed_pool_word_has_one_reader(firmware_file: Loader) -> None:
    stock = firmware_file("TFT_AH067M_V02-00.bin", "V02.00")
    for load, _, pool, *_ in lm.START_SITES:
        assert readers(stock, pool) == [load]
        assert int.from_bytes(stock[pool - BASE : pool - BASE + 4], "big") == lm.SCOPE_RECORD


@pytest.mark.parametrize("frame", sorted(FRAMES))
@pytest.mark.parametrize("old", OLDS)
def test_the_copy_is_stocks_and_the_state_follows_the_model(
    images: tuple[bytes, bytes], frame: int, old: int
) -> None:
    """Every byte-0x52 value: the record, all other RAM, r0 and r8-r15 are as before our
    hook; the state byte is ``start_state`` (a tapped state 3 to start from)."""
    before, ours = images
    for byte52 in range(256):
        regs, changed, state = receive(ours, frame, byte52, old=old, state=3)
        assert (regs, changed, 3) == receive(before, frame, byte52, old=old, state=3), byte52
        assert state == lm.start_state(old, byte52, 3), (old, byte52)


@pytest.mark.parametrize("frame", sorted(FRAMES))
@pytest.mark.parametrize("value", sorted(CLASSIC))
def test_first_frame_after_power_on_sets_menu_158(
    images: tuple[bytes, bytes], frame: int, value: int
) -> None:
    """BSS starts at zero, so the first frame sets state byte value - 1 (states 1-5), with
    menu 115 (bit 6) and the extended-TX bit (bit 0) either way."""
    for extra in (0x00, 0x01, 0x40, 0x41):
        *_, state = receive(images[1], frame, CLASSIC[value] | extra, old=0, state=0)
        assert state == value - 1


def test_a_change_applies_at_once_and_an_unchanged_value_keeps_a_tap(
    images: tuple[bytes, bytes],
) -> None:
    ours = images[1]
    for old in CLASSIC.values():
        for new_value, new in CLASSIC.items():
            for tapped in range(5):
                *_, state = receive(ours, 0x21, new, old=old, state=tapped)
                assert state == (tapped if old == new else new_value - 1)


def test_new_style_applies_menu_158_too(images: tuple[bytes, bytes]) -> None:
    """PR 3b: under NEW a 158 change applies at once, as in Classic, so 158 = 1-4 powers on
    in SPLIT (state byte 0-3, which the engine shows as SPLIT) and 158 = 5 in SPECTRUM ONLY
    (state byte 4); an unchanged value keeps a tap's state (0 or 4)."""
    ours = images[1]
    for frame in FRAMES:
        for value, byte52 in CLASSIC.items():
            new = byte52 | lm.STYLE_NEW
            for tapped in (0, 4):
                assert receive(ours, frame, new, old=0, state=tapped)[2] == value - 1
                assert receive(ours, frame, new, old=new, state=tapped)[2] == tapped


def test_a_style_change_re_applies_menu_158_both_ways(images: tuple[bytes, bytes]) -> None:
    """159 CLASSIC -> NEW and NEW -> CLASSIC each land on 158's state (bit 3 is compared)."""
    ours = images[1]
    for value, byte52 in CLASSIC.items():
        new = byte52 | lm.STYLE_NEW
        for tapped in range(5):
            assert receive(ours, 0x21, new, old=byte52, state=tapped)[2] == value - 1
            assert receive(ours, 0x21, byte52, old=new, state=tapped)[2] == value - 1


def test_a_tap_after_the_start_state_still_cycles(images: tuple[bytes, bytes]) -> None:
    """The start state is an ordinary state byte: the next tap follows S1's cycle table."""
    ours = images[1]
    cycle = ours[lm.STATE_BYTE + 1 - BASE : lm.STATE_BYTE + 6 - BASE]
    for value, byte52 in CLASSIC.items():
        *_, state = receive(ours, 0x21, byte52, old=0, state=0)
        assert state == value - 1
        assert cycle[state] == value % 5
