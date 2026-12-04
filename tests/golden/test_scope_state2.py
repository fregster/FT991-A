"""Pieces c2 and S3b: states 2-5 through the engine (``layout_state2.md`` §17, §19).

Differential emulation (``tests/sh2a_emu.py``) against the hash-pinned stock image, with the
blit 0x0C025A00 and the rectangle routine 0x0C03740C as recording stubs:

- the stock scope blit routine 0x0C01584C and the meter routine 0x0C014EBE make exactly the
  stock calls (cell, x, y, w, h, flag, and the RAM descriptor the cell points at) in state 1,
  in every state byte the engine counts as state 1, and in state 2 on any screen but the
  two scope frames (rule P0);
- in states 2-5 they make the calls the host model gives: the record's y, w and h, the
  state's derived cells, the descriptors' h and buffer (§15), a split part's extra blit,
  and no meter blits where the meter is hidden; while transmitting (#85's bit) states 3-5
  make the calls of states 1, 2 and 1 (state 5 with its SPECTRUM path still forced);
- the hook passes an unknown call through, swaps r5 only for the image calls, and keeps
  every register and stack word the blit reads other than the ones the table names;
- the bar-zone clear takes the compact meter's rows in state 2, row 205 where the meter is
  hidden, and is stock otherwise.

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
STACK = 0x0C3F0000
SCOPE_BLITS = 0x0C01584C
METER = 0x0C014EBE
#: Calls of the meter routine that draw text or present: stubbed on both sides.
METER_STUBS = (0x0C0287BC, 0x0C0288B0, 0x0C025B1C)
#: RAM cells and descriptors (``.data``) and the ROM image ``_INITSCT`` copies them from.
DESCRIPTORS = (0x0C37D25C, 0x0C37D274, 0x0C37D28C)
CELLS_END = 0x0C37D2B0
DATA_ROM = 0x0C2693E4 - 0x0C37D2A4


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
Call = tuple[object, ...]


@pytest.fixture(name="images", scope="module")
def _images(firmware_file: Loader) -> tuple[bytes, bytes]:
    stock = firmware_file("TFT_AH067M_V02-00.bin", "V02.00")
    sets = [PatchSet.from_bytes(p.read_bytes()) for p in (S1, S2, WATERFALL)]
    return stock, apply_patch_sets(stock, sets).image


def _cpu(image: bytes, stock: bytes, state: int, frame_id: int, *, tx: bool = False) -> Cpu:
    cpu = Cpu(image)
    for a in range(DESCRIPTORS[0], CELLS_END, 4):
        at = a + DATA_ROM - lm.BASE
        cpu.write(a, int.from_bytes(stock[at : at + 4], "big"), 4)
    cpu.write(lm.STATE_BYTE, state, 1)
    cpu.write(lm.FRAME_ID, frame_id, 1)
    cpu.write(lm.TX_BYTE, 0x02 if tx else 0xFD, 1)  # only bit 1 counts
    cpu.r[15] = STACK
    return cpu


def _descriptor(cpu: Cpu, cell: int) -> tuple[int, int, int] | None:
    desc = cpu.read(cell, 4) if cell % 4 == 0 else 0
    if desc not in DESCRIPTORS:
        return None
    return cpu.read(desc + 4, 2), cpu.read(desc + 12, 4), cpu.read(desc + 16, 4)


def _record_calls(cpu: Cpu) -> list[Call]:
    calls: list[Call] = []

    def blit(c: Cpu) -> None:
        stack = tuple(c.read(c.r[15] + k, 4) for k in (0, 4, 8))
        ret = "hook" if lm.HOOK <= c.pr < lm.HOOK + 0x150 else c.pr  # an extra blit
        calls.append((ret, c.r[4], c.r[5], c.r[6], c.r[7], *stack, _descriptor(c, c.r[5])))

    def rect(c: Cpu) -> None:
        calls.append(("rect", c.pr, c.r[4], c.r[5], c.r[6], c.r[7], c.read(c.r[15], 4)))

    cpu.stubs[lm.BLIT] = blit
    cpu.stubs[lm.RECT] = rect
    return calls


def scope_calls(  # noqa: PLR0913 - the routine's inputs
    images: tuple[bytes, bytes],
    image: bytes,
    state: int,
    byte0: int,
    frame_id: int = 0x21,
    *,
    tx: bool = False,
) -> list[Call]:
    cpu = _cpu(image, images[0], state, frame_id, tx=tx)
    cpu.write(RECORD, byte0, 1)
    calls = _record_calls(cpu)
    cpu.r[4] = RECORD
    cpu.call(SCOPE_BLITS)
    assert cpu.r[15] == STACK
    return calls


def meter_calls(  # noqa: PLR0913 - the routine's inputs
    images: tuple[bytes, bytes],
    image: bytes,
    state: int,
    fill: int,
    frame_id: int = 0x21,
    *,
    tx: bool = False,
) -> list[Call]:
    cpu = _cpu(image, images[0], state, frame_id, tx=tx)
    for k in range(64):
        cpu.write(RECORD + k, fill, 1)
    calls = _record_calls(cpu)
    for address in METER_STUBS:
        cpu.stubs[address] = lambda _: None
    cpu.r[4] = cpu.r[5] = RECORD
    cpu.call(METER)
    assert cpu.r[15] == STACK
    return calls


#: Each state index's cells (the host model of its cell map).
STATE_CELLS: tuple[dict[int, int], ...] = (
    {},
    lm.DERIVED_CELLS,
    lm.S3_FRAMES | lm.FULL_CELLS,
    lm.S4_FRAMES | lm.FULL_CELLS,
    lm.FULL_CELLS,
)


def extra(address: int) -> tuple[int, int, int, int, int]:
    """The extra record at ``address``: main buffer, cell, y, h, buffer."""
    raw = lm.extra_records()[address - lm.EXTRA_SPECTRUM :][:16]
    words = [int.from_bytes(raw[k : k + 4], "big") for k in (0, 4, 12)]
    y, h = (int.from_bytes(raw[k : k + 2], "big") for k in (8, 10))
    return words[0], words[1], y, h, words[2]


def model(call: Call, state: int) -> list[Call]:
    """The calls state index ``state`` makes in place of the stock ``call`` (host model)."""
    if call[0] == "rect":
        _, pr, r4, r5, r6, r7, bottom = call
        rows = lm.rect_table(5)[4 * state : 4 * state + 4]
        if state and pr == lm.RECT_RETURN:
            r6, bottom = (int.from_bytes(rows[k : k + 2], "big") for k in (0, 2))
        return [("rect", pr, r4, r5, r6, r7, bottom)]
    ret, r4, cell, x, y, w, h, flag, desc = call
    assert isinstance(ret, int)
    assert isinstance(cell, int)
    new_y, new_w, new_h, kind, word = lm.call_entry(ret, dict(lm.BLIT_CALLS)[ret], state)
    if kind == lm.KIND_SKIP:
        return []
    y, w, h = (v if v != lm.KEEP else old for v, old in ((new_y, y), (new_w, w), (new_h, h)))
    if kind == lm.KIND_CELLS:
        cell = STATE_CELLS[state].get((cell - lm.IMAGE_TABLE) // 4, cell)
    if kind == lm.KIND_BUFFER:
        assert isinstance(desc, tuple)
        return [(ret, r4, cell, x, y, w, h, flag, (h, desc[1], word))]
    if kind == lm.KIND_EXTRA:
        assert isinstance(desc, tuple)
        main, cell2, y2, h2, buffer = extra(word)
        first = ("hook", r4, cell2, x, y2, w, h2, flag, (h2, desc[1], buffer))
        return [first, (ret, r4, cell, x, y, w, h, flag, (h, desc[1], main))]
    return [(ret, r4, cell, x, y, w, h, flag, desc)]


def modelled(calls: list[Call], state: int) -> list[Call]:
    return [c for call in calls for c in model(call, state)]


@pytest.mark.parametrize("byte0", [0x0A, 0x4A, 0x00, 0xFF])
def test_scope_blits_in_each_state_follow_the_model(
    images: tuple[bytes, bytes], byte0: int
) -> None:
    """State 1, and anything the engine counts as state 1, is stock; states 2-5 follow the
    model (state 5 forces the SPECTRUM path); transmitting, states 3-5 draw as 1, 2, 1."""
    stock, ours = images
    want = scope_calls(images, stock, 0, byte0)
    assert len(want) == (3 if byte0 & 0x40 else 2)
    spectrum = scope_calls(images, stock, 0, byte0 & ~0x40)
    stock_like = ((0, 0x21), (5, 0x21), (255, 0x20), (1, 0x05), (2, 0x22), (3, 0x10), (4, 0x30))
    for state, frame_id in stock_like:
        got = scope_calls(images, ours, state, byte0, frame_id)
        assert got == (spectrum if state == 4 else want), (state, frame_id)
    for state in (1, 2, 3, 4):
        base = spectrum if state == 4 else want
        for frame_id in (0x20, 0x21):
            got = scope_calls(images, ours, state, byte0, frame_id)
            assert got == modelled(base, state), (state, frame_id)
    for state, shown in ((0, 0), (1, 1), (2, 0), (3, 1), (4, 0)):
        base = spectrum if state == 4 else want
        got = scope_calls(images, ours, state, byte0, tx=True)
        assert got == modelled(base, shown), state


def test_state_2_draws_the_derived_frames_and_the_buffers_in_a_and_c(
    images: tuple[bytes, bytes],
) -> None:
    """Spelled out: WATER FALL mode, frame 73 rows at y 129, spectrum 20 rows of C at y 130,
    waterfall 50 rows of A at y 151; SPECTRUM mode, frame 159 at 73 rows and 59 rows of C at
    y 142. The descriptors' size words stay stock."""
    _, ours = images
    rows = [(c[2], c[4], c[6], c[8]) for c in scope_calls(images, ours, 1, 0x4A)]
    assert rows == [
        (lm.DERIVED_CELLS[826], 129, 73, None),
        (0x0C37D2AC, 130, 20, (20, 59 * lm.ROW_BYTES, lm.BUFFER_C)),
        (0x0C37D2A8, 151, 50, (50, 59 * lm.ROW_BYTES, lm.BUFFER_A)),
    ]
    rows = [(c[2], c[4], c[6], c[8]) for c in scope_calls(images, ours, 1, 0x0A)]
    assert rows == [
        (lm.DERIVED_CELLS[159], 129, 73, None),
        (0x0C37D2A4, 142, 59, (59, 59 * lm.ROW_BYTES, lm.BUFFER_C)),
    ]


def test_full_screen_states_draw_their_frames_and_split_buffers(
    images: tuple[bytes, bytes],
) -> None:
    """Spelled out (§15): state 3 WATER FALL: 106-row frame at y 96, 51 spectrum rows of C at
    y 97, 52 waterfall rows of A at y 149. State 4 WATER FALL: spectrum 29 rows of C, then
    the waterfall's tail (C rows 29-44) through the idle SPECTRUM cell at y 185, then A + B
    (58 rows) at y 127. SPECTRUM mode in states 3-5: A + B rows 1-45 through the idle
    waterfall cell at y 97, then C (59 rows) at y 142; state 5 also in WATER FALL mode."""
    _, ours = images
    size = 59 * lm.ROW_BYTES
    a1, tail = lm.BUFFER_A + lm.ROW_BYTES, lm.BUFFER_C + 29 * lm.ROW_BYTES
    rows = [(c[2], c[4], c[6], c[8]) for c in scope_calls(images, ours, 2, 0x4A)]
    assert rows == [
        (lm.S3_FRAMES[826], 96, 106, None),
        (0x0C37D2AC, 97, 51, (51, size, lm.BUFFER_C)),
        (0x0C37D2A8, 149, 52, (52, size, lm.BUFFER_A)),
    ]
    rows = [(c[2], c[4], c[6], c[8]) for c in scope_calls(images, ours, 3, 0x4A)]
    assert rows == [
        (lm.S4_FRAMES[826], 96, 106, None),
        (0x0C37D2AC, 97, 29, (29, size, lm.BUFFER_C)),
        (0x0C37D2A4, 185, 16, (16, size, tail)),
        (0x0C37D2A8, 127, 58, (58, size, lm.BUFFER_A)),
    ]
    for state, byte0 in ((2, 0x0A), (3, 0x0A), (4, 0x0A), (4, 0x4A)):
        rows = [(c[2], c[4], c[6], c[8]) for c in scope_calls(images, ours, state, byte0)]
        assert rows == [
            (lm.FULL_CELLS[159], 96, 106, None),
            (0x0C37D2A8, 97, 45, (45, size, a1)),
            (0x0C37D2A4, 142, 59, (59, size, lm.BUFFER_C)),
        ], (state, byte0)


@pytest.mark.parametrize("fill", [0x00, 0x11, 0x5A, 0xFF])
def test_meter_in_each_state_follows_the_model(images: tuple[bytes, bytes], fill: int) -> None:
    """Stock in state 1 and on other screens; the compact meter in state 2; in states 3-5
    no blit at all and the bar-zone clear moved to row 205; transmitting, 3-5 as 1, 2, 1."""
    stock, ours = images
    want = meter_calls(images, stock, 0, fill)
    assert want
    for state, frame_id in ((0, 0x21), (5, 0x21), (1, 0x06), (3, 0x30)):
        assert meter_calls(images, ours, state, fill, frame_id) == want
    for state in (1, 2, 3, 4):
        assert meter_calls(images, ours, state, fill) == modelled(want, state)
    for state, shown in ((2, 0), (3, 1), (4, 0)):
        assert meter_calls(images, ours, state, fill, tx=True) == modelled(want, shown)
    hidden = meter_calls(images, ours, 2, fill)
    assert all(c[0] == "rect" for c in hidden)
    assert [(c[4], c[6]) for c in hidden if c[1] == lm.RECT_RETURN] in ([], [(205, 205)])


def hook_run(image: bytes, state: int, ret: int, r5: int, frame_id: int = 0x21) -> Cpu:
    """Enter the hook as a call returning at ``ret``; stop at the blit or back at ``ret``."""
    cpu = Cpu(image)
    cpu.write(lm.STATE_BYTE, state, 1)
    cpu.write(lm.FRAME_ID, frame_id, 1)
    cpu.r = [0x01010101 * k for k in range(15)] + [STACK]
    cpu.r[5] = r5
    for k in range(4):
        cpu.write(STACK + 4 * k, 0x7770 + k, 4)
    cpu.mach, cpu.macl = 0x12345678, 0x9ABCDEF0
    cpu.pc, cpu.pr = lm.HOOK, ret
    while cpu.pc not in {lm.BLIT, ret}:
        cpu.step()
        assert cpu.steps < 400
    return cpu


def test_the_hook_swaps_every_mapped_cell_only_for_image_calls(images: tuple[bytes, bytes]) -> None:
    _, ours = images
    for state in (1, 2, 3, 4):
        cells = STATE_CELLS[state]
        calls = {r for r, p in lm.BLIT_CALLS if lm.call_entry(r, p, state)[3] == lm.KIND_CELLS}
        for index, cell in cells.items():
            stock_cell = lm.IMAGE_TABLE + 4 * index
            for ret in calls:
                assert hook_run(ours, state, ret, stock_cell).r[5] == cell
                assert hook_run(ours, 0, ret, stock_cell).r[5] == stock_cell
                assert hook_run(ours, state, ret, stock_cell, frame_id=0x10).r[5] == stock_cell
            for ret in (0x0C015750, 0x0C0153B2):  # markers, labels
                assert hook_run(ours, state, ret, stock_cell).r[5] == stock_cell
    unmapped = lm.IMAGE_TABLE + 4 * 133
    assert hook_run(ours, 1, 0x0C014FEC, unmapped).r[5] == unmapped


@pytest.mark.parametrize("state", [2, 3, 4])
def test_a_hidden_meter_blit_returns_to_its_caller_untouched(
    images: tuple[bytes, bytes], state: int
) -> None:
    """Kind 4: the hook returns to the caller without the blit; the registers the caller
    keeps (r8-r14), r0, r4-r7, MACH/MACL, the stack and its words are as they were."""
    _, ours = images
    for ret in lm.METER_CALLS:
        cpu = hook_run(ours, state, ret, 0x0C3E2000)
        assert cpu.pc == ret
        assert cpu.r[6:] == [0x01010101 * k for k in range(6, 15)] + [STACK]
        assert cpu.r[4] == 0x04040404
        assert cpu.r[0] == 0
        assert cpu.r[5] == 0x0C3E2000
        assert (cpu.mach, cpu.macl) == (0x12345678, 0x9ABCDEF0)
        assert [cpu.read(STACK + 4 * k, 4) for k in range(4)] == [0x7770 + k for k in range(4)]
        assert hook_run(ours, state, ret, 0x0C3E2000, frame_id=0x30).pc == lm.BLIT


@pytest.mark.parametrize("state", [0, 1, 2, 3])
def test_the_hook_keeps_every_other_register_and_slot(
    images: tuple[bytes, bytes], state: int
) -> None:
    """r0, r4, r6, MACH/MACL, PR and the flag word reach the blit as the caller set them, r3
    is the blit address, r15 does not move; an unknown PR changes nothing at all."""
    _, ours = images
    for ret, params in (*lm.BLIT_CALLS, (0x0C000100, {})):
        kind = lm.call_entry(ret, params, state)[3] if params else lm.KIND_NONE
        if kind in {lm.KIND_SKIP, lm.KIND_EXTRA}:
            continue  # tested on their own
        cell = lm.IMAGE_TABLE + 4 * 826 if ret in lm.IMAGE_CALLS else 0x0C3E2000
        cpu = hook_run(ours, state, ret, cell)
        assert (cpu.r[0], cpu.r[4], cpu.r[6]) == (0, 0x04040404, 0x06060606)
        assert (cpu.r[3], cpu.r[15], cpu.pr) == (lm.BLIT, STACK, ret)
        assert (cpu.mach, cpu.macl) == (0x12345678, 0x9ABCDEF0)
        assert [cpu.read(STACK + 4 * k, 4) for k in (2, 3)] == [0x7772, 0x7773]
        if not params:
            assert (cpu.r[5], cpu.r[7]) == (cell, 0x07070707)
            assert [cpu.read(STACK + 4 * k, 4) for k in (0, 1)] == [0x7770, 0x7771]


def rect_run(image: bytes, state: int, ret: int, frame_id: int = 0x21) -> Cpu:
    cpu = Cpu(image)
    cpu.write(lm.STATE_BYTE, state, 1)
    cpu.write(lm.FRAME_ID, frame_id, 1)
    cpu.r = [0x01010101 * k for k in range(15)] + [STACK]
    cpu.write(STACK, 112, 4)
    cpu.write(STACK + 4, 0x5555, 4)
    cpu.pc, cpu.pr = lm.RECT_HOOK, ret
    while cpu.pc != lm.RECT:
        cpu.step()
        assert cpu.steps < 100
    return cpu


def test_the_bar_zone_clear_follows_the_meter_style(images: tuple[bytes, bytes]) -> None:
    """State 2: top 103, bottom 107 (the compact meter's bar zone); states 3-5 (hidden
    meter): row 205; otherwise stock."""
    stock, ours = images
    at = lm.RECT_LITERAL - lm.BASE
    assert stock[at : at + 4] == lm.RECT.to_bytes(4, "big")
    assert ours[at : at + 4] == lm.RECT_HOOK.to_bytes(4, "big")
    sites = lm.meter_style_sites(lm.COMPACT_LABEL_DROP, lm.COMPACT_SCALE_DROP)
    top, bottom = (sites[a] for a in lm.BAR_CLEAR_SITES)
    assert (top, bottom) == (103, 107)
    cpu = rect_run(ours, 1, lm.RECT_RETURN)
    assert (cpu.r[6], cpu.read(STACK, 4), cpu.read(STACK + 4, 4)) == (top, bottom, 0x5555)
    assert (cpu.r[4], cpu.r[5], cpu.r[7], cpu.r[15]) == (0x04040404, 0x05050505, 0x07070707, STACK)
    for state in (2, 3, 4):
        cpu = rect_run(ours, state, lm.RECT_RETURN)
        assert (cpu.r[6], cpu.read(STACK, 4), cpu.read(STACK + 4, 4)) == (205, 205, 0x5555)
    for state, ret, frame_id in (
        (0, lm.RECT_RETURN, 0x21),
        (5, lm.RECT_RETURN, 0x21),
        (1, lm.RECT_RETURN, 0x30),
        (1, 0x0C0151B2, 0x21),  # the routine's other call
    ):
        cpu = rect_run(ours, state, ret, frame_id)
        assert (cpu.r[6], cpu.read(STACK, 4)) == (0x06060606, 112), (state, ret, frame_id)
    assert cpu.r[3] == lm.RECT


def test_only_the_two_meter_calls_load_the_rectangle_literal(images: tuple[bytes, bytes]) -> None:
    _, ours = images

    def half(address: int) -> int:
        return int.from_bytes(ours[address - lm.BASE : address - lm.BASE + 2], "big")

    loads = [
        a
        for a in range(lm.BASE, 0x0C070000, 2)
        if half(a) >> 12 == 0xD and (a & ~3) + 4 + 4 * (half(a) & 0xFF) == lm.RECT_LITERAL
    ]
    assert loads == [0x0C015148, 0x0C0151AE]
    for a in loads:
        assert half(a + 2) == 0x404B | (half(a) & 0x0F00)
    assert loads[0] + 4 == lm.RECT_RETURN
    pointing = [
        lm.BASE + o
        for o in range(0, len(ours) - 3, 4)
        if int.from_bytes(ours[o : o + 4], "big") == lm.RECT_HOOK
    ]
    assert pointing == [lm.RECT_LITERAL]


def test_descriptors_and_cells_are_written_by_no_stock_code(images: tuple[bytes, bytes]) -> None:
    """No literal in stock code holds an address in the descriptors (only the three cells, in
    the scope blit routine's pool), so the stock values the hook writes in state 1 are the
    values the descriptors always hold [computed addresses: inferred absent]."""
    stock, _ = images
    words = {lm.BASE + o: int.from_bytes(stock[o : o + 4], "big") for o in range(0, 0x8B000, 4)}
    hits = {a: v for a, v in words.items() if DESCRIPTORS[0] <= v < CELLS_END}
    assert hits == {0x0C015AB4: 0x0C37D2AC, 0x0C015AB8: 0x0C37D2A8, 0x0C015ABC: 0x0C37D2A4}
    assert RETURN not in hits


EXTRA = 0x0C3E8000  # a test-only extra record (S3a)
TAIL = 0x0C3E9000  # a test-only tail buffer


def test_kind_3_issues_one_more_blit_through_the_idle_cell(images: tuple[bytes, bytes]) -> None:
    """S3a: a test-only state-2 entry of kind 3 on the waterfall call draws the tail part
    first through the idle SPECTRUM cell (its descriptor pointed at the tail with the extra
    h), then the main part as before; registers and stack are as the caller left them."""
    _, ours = images
    entry = lm.hook_entry_size(lm.ENGINE_STATES)
    k = next(i for i, (ret, _) in enumerate(lm.BLIT_CALLS) if ret == 0x0C015974)
    at = lm.HOOK_TABLE + k * entry + 4 + 12 * 1 + 6  # state 2: kind and word
    patched = bytearray(ours)
    patched[at - lm.BASE : at - lm.BASE + 6] = lm.KIND_EXTRA.to_bytes(2, "big") + EXTRA.to_bytes(
        4, "big"
    )
    image = bytes(patched)
    record = lm.extra_record(lm.BUFFER_A, 0x0C37D2A4, 180, 16, TAIL)
    cpu = _cpu(image, images[0], 1, 0x21)
    for i, byte in enumerate(record):
        cpu.write(EXTRA + i, byte, 1)
    cpu.write(RECORD, 0x4A, 1)
    calls = _record_calls(cpu)
    cpu.r[4] = RECORD
    cpu.r[15] = STACK
    cpu.call(SCOPE_BLITS)
    assert cpu.r[15] == STACK
    plain = scope_calls(images, ours, 1, 0x4A)
    assert len(calls) == len(plain) + 1
    assert calls[:2] == plain[:2]
    first, main = calls[2], calls[3]
    assert main == plain[2]
    ret, r4, cell, x, y, w, h, flag, desc = first
    assert ret == "hook"  # called from the hook itself
    assert (r4, x, w, flag) == (main[1], main[3], main[5], main[7])
    assert (cell, y, h, desc) == (0x0C37D2A4, 180, 16, (16, 59 * lm.ROW_BYTES, TAIL))


CTX = 0x0C3E2000  # a test-only drawing context
TARGET = 0x0C3E3000  # its target record (context +72)
DRAW = 0x0C3E4000  # the target's draw callback (+92), a recording stub
RECT_AT = 0x0C3EF000


@pytest.mark.parametrize(("top", "bottom"), [(106, 112), (103, 107), (205, 205)])
def test_the_stock_fill_includes_the_far_edges(
    images: tuple[bytes, bytes], top: int, bottom: int
) -> None:
    """The bar-zone clear's stock chain, emulated: the rectangle routine 0x0C03740C stores
    (x0, top, x1, bottom) as given, the fill 0x0C025B1C clips it and calls 0x0C053AC8, which
    hands the target's draw callback w = x1 - x0 + 1 and h = bottom - top + 1. So both far
    edges are inclusive: stock's (106, 112) clears 7 rows, y 106-112."""
    stock, _ = images
    cpu = Cpu(stock)
    cpu.r[15] = STACK - 4
    cpu.write(cpu.r[15], bottom, 4)
    cpu.r[4], cpu.r[5], cpu.r[6], cpu.r[7] = RECT_AT, 20, top, 60
    cpu.call(lm.RECT)
    assert [cpu.read(RECT_AT + 2 * k, 2) for k in range(4)] == [20, top, 60, bottom]
    for k, v in enumerate((0, 0, 320, 240)):  # the context's clip: the screen
        cpu.write(CTX + 24 + 2 * k, v, 2)
    cpu.write(CTX + 54, 0xFFFD, 2)  # -3: the path that calls 0x0C053AC8
    cpu.write(CTX + 72, TARGET, 4)
    cpu.write(TARGET, 0xFFFF, 2)
    cpu.write(TARGET + 92, DRAW, 4)
    drawn: list[tuple[int, int, int, int]] = []

    def draw(c: Cpu) -> None:
        drawn.append((c.r[6], c.r[7], c.read(c.r[15], 4), c.read(c.r[15] + 4, 4)))

    cpu.stubs[DRAW] = draw
    cpu.r[15] = STACK
    cpu.r[4], cpu.r[5] = CTX, RECT_AT
    cpu.call(0x0C025B1C)
    assert drawn == [(20, top, 60 - 20 + 1, bottom - top + 1)]


MAIN_SCREEN = 0x0C00AC28
#: A frame-0x21 record with a span (bytes 1-2, kHz) and frequencies, so the R/T marker
#: arithmetic in 0x0C015588 onwards does not divide by zero.
MAIN_RECORD = bytes.fromhex("000064" + "006b9310" * 3)


def main_screen(image: bytes, stock: bytes, state: int, frame_id: int) -> tuple[object, ...]:
    """Run the whole main-screen routine 0x0C00AC28 with only the blit stubbed: its calls,
    every RAM byte it changes outside the stack, and r8-r15 on return."""
    cpu = _cpu(image, stock, state, frame_id)
    for k in range(64):
        cpu.write(RECORD + k, MAIN_RECORD[k] if k < len(MAIN_RECORD) else 0, 1)
    calls = _record_calls(cpu)
    del cpu.stubs[lm.RECT]  # the rectangle routine runs as stock code too
    start = dict(cpu.ram)
    cpu.r[4] = cpu.r[5] = RECORD
    cpu.call(MAIN_SCREEN, limit=1_000_000)
    assert cpu.pc == RETURN
    changed = {
        a: v for a, v in cpu.ram.items() if start.get(a) != v and not STACK - 0x8000 <= a < STACK
    }
    return calls, changed, cpu.r[8:]


@pytest.mark.parametrize(("state", "frame_id"), [(0, 0x21), (0, 0x20), (255, 0x21), (1, 0x10)])
def test_the_whole_main_screen_in_state_1_is_stock(
    images: tuple[bytes, bytes], state: int, frame_id: int
) -> None:
    """§17: 0x0C00AC28 whole (box 124, meter, scope frame, labels, markers), emulated now that
    the interpreter models the SH-2A disp12 moves and divu: in state 1 (and with state 2's
    byte on another screen, rule P0) our image makes exactly stock's 11 blits and changes
    exactly the RAM stock changes."""
    stock, ours = images
    want = main_screen(stock, stock, state, frame_id)
    assert len(want[0]) == 11  # type: ignore[arg-type]
    assert main_screen(ours, stock, state, frame_id) == want
