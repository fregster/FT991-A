"""S3b tap areas: the hit test's table-0 entry 4 follows the drawn layout (§19); PR 3c's
New-layout tiles: under NEW table 0 has nine entries, the four tiles after the scope's.

Differential emulation (``tests/sh2a_emu.py``) of the whole stock hit test 0x0C01D9F0, with
S1's filter, on the hash-pinned stock image: our build (S1 + S2 + ``tft-waterfall``) against
the S1 build without S2 (``before``). States 1 and 2, transmit, and every other screen are
identical to before for every y and touch event (registers, the filter's outputs, the state
byte and all RAM, table 0 included); in states 3-5 the area is the full-screen frame. The
stock bytes come only from the local image, found by hash.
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
HIT_TEST = 0x0C01D9F0
TOUCH_RECORD = 0x0C31F1D4  # +16: the previous event (0 = not pressed: this is touch-down)
SCRATCH = range(0x0C31FC10, 0x0C31FC18)  # the scanned entry's x, y, w, h, copied by stock
STACK = 0x0C3F0000
OUT_INDEX, OUT_CODE = 0x0C3E3000, 0x0C3E3004
#: Frame bytes 1-81 as the TFT received them (0x0C01A13C / 0x0C01A150 copy them here).
COMMON = 0x0C31CF78
XS = (0, 1, 2, 160, 317, 318, 319)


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
_spec = importlib.util.spec_from_file_location(
    "ft991a_new_layout_touch", REPO_ROOT / "tools" / "display" / "new_layout.py"
)
assert _spec is not None
assert _spec.loader is not None
nl = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = nl
_spec.loader.exec_module(nl)


@pytest.fixture(name="images", scope="module")
def _images(firmware_file: Loader) -> tuple[bytes, bytes]:
    stock = firmware_file("TFT_AH067M_V02-00.bin", "V02.00")
    sets = {p: PatchSet.from_bytes(p.read_bytes()) for p in (S1, S2, WATERFALL)}
    before = apply_patch_sets(stock, [sets[S1], sets[WATERFALL]]).image
    return before, apply_patch_sets(stock, list(sets.values())).image


def hit(  # noqa: PLR0913 - one touch event and the state it meets
    image: bytes,
    x: int,
    y: int,
    *,
    state: int,
    tx: bool,
    frame: int,
    screen: int,
    held: bool,
    tiles: tuple[int, int] = (0, 0),
) -> tuple[tuple[int, ...], dict[int, int], int]:
    """One call of the hit test: the registers on return, every RAM byte that changed
    (outside the dead stack below the hit test's frame) as read back, and the state byte.

    ``tiles`` is frame bytes 36 and 37 (the New layout's tile 4 picks its code from them).
    """
    cpu = Cpu(image)
    cpu.write(COMMON + 35, tiles[0], 1)
    cpu.write(COMMON + 36, tiles[1], 1)
    cpu.write(lm.STATE_BYTE, state, 1)
    cpu.write(lm.TX_BYTE, 0x02 if tx else 0xFD, 1)
    cpu.write(lm.FRAME_ID, frame, 1)
    cpu.write(lm.SCREEN_WORD, screen, 4)
    cpu.write(TOUCH_RECORD + 16, int(held), 4)
    for k in range(16):
        cpu.r[k] = 0x1000 + k
    cpu.r[15] = STACK
    cpu.r[4], cpu.r[5], cpu.r[6], cpu.r[7] = x, y, OUT_INDEX, OUT_CODE
    start = {a: cpu.read8(a) for a in cpu.ram}
    blank = Cpu(image)
    cpu.call(HIT_TEST)
    assert cpu.pc == RETURN
    assert cpu.r[15] == STACK
    changed = {
        a: cpu.read8(a)
        for a in cpu.ram
        if cpu.read8(a) != start.get(a, blank.read8(a)) and not STACK - 0x100 <= a < STACK - 32
    }
    return (*cpu.r, cpu.t), changed, cpu.read8(lm.STATE_BYTE)


def same(images: tuple[bytes, bytes], **kwargs: int | bool) -> None:
    before, ours = images
    for y in range(240):
        for x in XS:
            assert hit(ours, x, y, **kwargs) == hit(before, x, y, **kwargs), (x, y, kwargs)  # type: ignore[arg-type]


@pytest.mark.parametrize("held", [False, True])
@pytest.mark.parametrize("frame", [0x21, 0x20])
@pytest.mark.parametrize("state", [0, 1, 255])
def test_states_1_and_2_keep_s1s_area_exactly(
    images: tuple[bytes, bytes],
    state: int,
    frame: int,
    held: bool,  # noqa: FBT001
) -> None:
    same(images, state=state, tx=False, frame=frame, screen=0, held=held)


@pytest.mark.parametrize("state", [0, 1, 2, 3, 4])
def test_transmit_keeps_s1s_area_in_every_state(images: tuple[bytes, bytes], state: int) -> None:
    """States 3-5 draw state 1 or 2 in transmit, so they take stock's area too."""
    same(images, state=state, tx=True, frame=0x21, screen=0, held=False)


@pytest.mark.parametrize(("screen", "frame"), [(1, 0x10), (2, 0x30), (0, 0x10)])
@pytest.mark.parametrize("state", [2, 4])
def test_other_screens_are_untouched(
    images: tuple[bytes, bytes], state: int, screen: int, frame: int
) -> None:
    """Rule P0: away from the scope screens table 0 keeps S1's entry, so other tables and
    pages see exactly what they saw before."""
    assert (
        int.from_bytes(images[0][lm.TOUCH_TABLES + 408 * screen - lm.BASE :][:4], "big") == screen
    )
    same(images, state=state, tx=False, frame=frame, screen=screen, held=False)


@pytest.mark.parametrize("state", [2, 3, 4])
def test_full_screen_states_take_taps_on_the_whole_frame(
    images: tuple[bytes, bytes], state: int
) -> None:
    """States 3-5: a touch-down anywhere on the frame (x 2-317, y 96-201) is the scope's and
    advances the state; elsewhere the result is as before (the soft keys, a miss). Only the
    stock scratch copy of the last scanned entry (y and h of entry 4) differs."""
    before, ours = images
    area = lm.touch_areas()[4 * state : 4 * state + 4]
    top, height = int.from_bytes(area[:2], "big"), int.from_bytes(area[2:], "big")
    assert (top, top + height) == (96, 201)
    nxt = lm.wrap_table(lm.CYCLE)[state]
    for y in range(240):
        for x in XS:
            regs, ram, byte = hit(
                ours, x, y, state=state, tx=False, frame=0x21, screen=0, held=False
            )
            inside = 2 <= x <= 317 and 96 <= y <= 201
            assert byte == (nxt if inside else state), (x, y)
            if inside:
                assert regs[2] == 0xFFFFFFFF  # the stock miss result, as for every scope tap
                assert ram.get(OUT_CODE, 0) == 0
                continue
            want = hit(before, x, y, state=state, tx=False, frame=0x21, screen=0, held=False)
            assert regs == want[0], (x, y)
            assert _keep(ram) == _keep(want[1]), (x, y)


def _keep(ram: dict[int, int]) -> dict[int, int]:
    """RAM without the stock scratch copy of the last scanned entry and entry 4 itself."""
    entry = range(lm.TOUCH_ENTRY, lm.TOUCH_ENTRY + 10)
    return {a: v for a, v in ram.items() if a not in SCRATCH and a not in entry}


def test_a_held_finger_does_not_advance_in_full_screen(images: tuple[bytes, bytes]) -> None:
    _, ours = images
    for y in (96, 120, 201):
        assert hit(ours, 160, y, state=2, tx=False, frame=0x21, screen=0, held=True)[2] == 2


def test_the_hook_replaces_the_stock_table_pointer(images: tuple[bytes, bytes]) -> None:
    before, ours = images
    at = lm.HIT_HOOK - lm.BASE
    assert before[at : at + 20] == bytes.fromhex("d618d1176712657301000198601362534280362c")
    assert ours[at : at + 20] != before[at : at + 20]
    classic = bytes.fromhex("0089003c0089003c006000690060006900600069")
    new = bytes.fromhex("00590072")  # the New frame, y 89-203 (h = H - 1: inclusive)
    assert lm.touch_areas() == classic + new * 2


# --------------------------------------------------------------------------- New layout (PR 3c)

#: Frame bytes (36, 37) covering every tile-4 role: SPLIT OFF, SPLIT, the three shifts, a
#: shift code over 4, VOX, D.VOX, VOX value 3, and VOX with SPLIT on.
TILE_BYTES = ((0x00, 0x00), (0x00, 0x01), (0x00, 0x02), (0x00, 0x03), (0x00, 0x04),
              (0x00, 0x05), (0x01, 0x00), (0x02, 0x00), (0x03, 0x00), (0x01, 0x01),
              (0x7E, 0xF8), (0xFD, 0x07))  # fmt: skip
NEW_XS = (0, 1, 2, 40, 79, 80, 81, 158, 159, 160, 237, 238, 239, 316, 317, 318, 319)
NEW_YS = (0, 51, 52, 53, 60, 79, 80, 88, 89, 150, 203, 204, 208, 209, 237, 238, 239)


def _new_cpu(image: bytes, *, state: int, tx: bool, frame: int = 0x21) -> Cpu:
    cpu = Cpu(image)
    cpu.write(lm.SCOPE_RECORD, 1 << lm.STYLE_NEW_BIT, 1)
    cpu.write(lm.STATE_BYTE, state, 1)
    cpu.write(lm.TX_BYTE, 0x02 if tx else 0xFD, 1)
    cpu.write(lm.FRAME_ID, frame, 1)
    cpu.write(lm.SCREEN_WORD, 0, 4)
    return cpu


def _tap(cpu: Cpu, x: int, y: int, *, held: bool = False) -> tuple[int, int]:
    """One hit test on ``cpu``: (r2, the code written), callee-saved registers checked."""
    cpu.write(TOUCH_RECORD + 16, int(held), 4)
    cpu.write(OUT_CODE, 0x77, 1)
    for k in range(16):
        cpu.r[k] = 0x1000 + k
    cpu.r[15] = STACK
    cpu.r[4], cpu.r[5], cpu.r[6], cpu.r[7] = x, y, OUT_INDEX, OUT_CODE
    cpu.pr = RETURN
    cpu.call(HIT_TEST)
    assert cpu.pc == RETURN
    assert cpu.r[15] == STACK
    assert cpu.r[8:15] == [0x1000 + k for k in range(8, 15)]
    return cpu.r[2], cpu.read8(OUT_CODE)


def _table0(cpu: Cpu) -> bytes:
    return bytes(cpu.read8(lm.TOUCH_TABLES + k) for k in range(lm.SCREEN_STRIDE))


@pytest.mark.parametrize("tx", [False, True])
@pytest.mark.parametrize("state", [0, 4])
@pytest.mark.parametrize(("fb36", "fb37"), TILE_BYTES)
def test_new_taps_follow_the_model_touch_table(
    images: tuple[bytes, bytes], state: int, fb36: int, fb37: int, *, tx: bool
) -> None:
    """Under NEW every touch-down gives the code of the model's table 0 (tiles 5-9, soft keys
    0-3); the scope is S1's miss, as for any scope tap; table 0 then holds the nine entries."""
    _, ours = images
    frame = nl.make_frame({36: fb36, 37: fb37})
    table = nl.touch_table(frame)
    for y in NEW_YS:
        for x in NEW_XS:
            cpu = _new_cpu(ours, state=state, tx=tx)
            cpu.write(COMMON + 35, fb36, 1)
            cpu.write(COMMON + 36, fb37, 1)
            r2, code = _tap(cpu, x, y)
            want = nl.hit(table, x, y)
            if want is None or want == nl.SCOPE_CODE:
                assert (r2, code) == (0xFFFFFFFF, 0), (x, y)
            else:
                assert (r2, code) == (0, want), (x, y)
            assert cpu.read(lm.TOUCH_COUNT, 4) == lm.NEW_ENTRIES
    entries = _table0(cpu)[8 + 10 * lm.S1_ENTRIES : 8 + 10 * lm.NEW_ENTRIES]
    tiles = [t for t in table if t.code not in {k.code for k in nl.SOFT_KEYS} | {nl.SCOPE_CODE}]
    assert entries == b"".join(
        bytes((t.code, 0)) + b"".join(v.to_bytes(2, "big") for v in (t.x, t.y, t.w, t.h))
        for t in tiles
    )
    assert lm.tile_code(fb36, fb37) == tiles[3].code


def test_new_scope_taps_toggle_and_tiles_do_not(images: tuple[bytes, bytes]) -> None:
    _, ours = images
    cpu = _new_cpu(ours, state=0, tx=False)
    assert _tap(cpu, 160, 150) == (0xFFFFFFFF, 0)
    assert cpu.read8(lm.STATE_BYTE) == lm.NEW_SPECTRUM_BYTE
    assert _tap(cpu, 40, 60) == (0, nl.ATT_CODE)
    assert cpu.read8(lm.STATE_BYTE) == lm.NEW_SPECTRUM_BYTE
    assert _tap(cpu, 160, 150, held=True) == (0xFFFFFFFF, 0)  # a held finger: no toggle
    assert cpu.read8(lm.STATE_BYTE) == lm.NEW_SPECTRUM_BYTE


def test_classic_after_new_puts_table_0_back(images: tuple[bytes, bytes]) -> None:
    """Switching back to CLASSIC (or leaving the scope screens) restores S1's five entries
    and the zeros after them, so Classic then sees exactly the table it saw before."""
    before, ours = images
    for frame, style in ((0x21, 0), (0x40, 1 << lm.STYLE_NEW_BIT), (0x20, 0)):
        cpu = _new_cpu(ours, state=0, tx=False)
        cpu.write(COMMON + 35, 0x01, 1)
        _tap(cpu, 40, 60)
        assert cpu.read(lm.TOUCH_COUNT, 4) == lm.NEW_ENTRIES
        cpu.write(lm.SCOPE_RECORD, style, 1)
        cpu.write(lm.FRAME_ID, frame, 1)
        assert _tap(cpu, 40, 60) == (0xFFFFFFFF, 0)  # no tile: a miss, as before
        reference = _new_cpu(before, state=0, tx=False)
        reference.write(lm.SCOPE_RECORD, style, 1)
        reference.write(lm.FRAME_ID, frame, 1)
        _tap(reference, 40, 60)
        stock_area = _table0(reference)
        ours_area = _table0(cpu)
        entry4 = slice(8 + 10 * 4, 8 + 10 * 5)
        assert ours_area[: entry4.start] == stock_area[: entry4.start]
        assert ours_area[entry4.stop :] == stock_area[entry4.stop :]
        assert cpu.read(lm.TOUCH_COUNT, 4) == lm.S1_ENTRIES


def test_tile_routine_writes_nothing_while_the_table_is_s1s(images: tuple[bytes, bytes]) -> None:
    """The tile routine is on every Classic hit test: with five entries and a Classic index
    it returns at once (the ``hits`` grid of test_scope_classic_unchanged pins the rest)."""
    _, ours = images
    cpu = _new_cpu(ours, state=2, tx=False)
    cpu.write(lm.SCOPE_RECORD, 0, 1)
    table = _table0(cpu)
    _tap(cpu, 40, 60)
    assert _table0(cpu)[8 + 10 * 5 :] == table[8 + 10 * 5 :]
    assert cpu.read(lm.TOUCH_COUNT, 4) == lm.S1_ENTRIES
