"""The New layout's needle routine (``analysis/tft/scope_layouts.md`` §7.8).

Host checks of the band data block (always run), and an emulation of our SH-2A routine
in ``tests/sh2a_emu.py`` (skipped without the pinned SH toolchain): the stock drawing calls
are stubs that record what they are given, so the run is our code only. Every call must
match the host model's spans, in order, with the registers and FPSCR as the contract says.
"""

import importlib.util
import sys
import tomllib
from pathlib import Path
from types import ModuleType

import pytest

from sh2a_emu import LOAD, Cpu

REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "tools").is_dir())


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


nl = _load("new_layout_needle", REPO_ROOT / "tools" / "display" / "new_layout.py")
asm = _load("ft991a_assemble_needle", REPO_ROOT / "tools" / "toolchain" / "assemble.py")
ART = nl.load_art()
needs_sh2a = pytest.mark.skipif(not asm.available("sh2a"), reason="sh binutils not built")

CODE, BLOCK, CTX = 0x0C001000, 0x0C002000, 0x0C3F1000
BANDS = (("nl-arc-s", nl.ARC_OUTER_AT), ("nl-arc-po-inner", nl.ARC_INNER_AT))
SAVED = range(8, 15)
JUNK = 0x5A5A5A5A


def _s16(raw: bytes) -> tuple[int, ...]:
    return tuple(int.from_bytes(raw[i : i + 2], "big", signed=True) for i in range(0, len(raw), 2))


def _spans(block: bytes, step: int) -> list[bytes]:
    at = nl.BLOCK_HEADER + 2 * step
    offset = int.from_bytes(block[at : at + 2], "big")
    count = int.from_bytes(block[offset : offset + 2], "big")
    start = offset + 2
    return [
        block[start + i * nl.RECT_BYTES : start + (i + 1) * nl.RECT_BYTES] for i in range(count)
    ]


@pytest.mark.parametrize(("name", "at"), BANDS)
def test_band_block_holds_the_model_spans(name: str, at: tuple[int, int]) -> None:
    spec = ART.specs[name]
    block = nl.band_block(spec, at, nl.NEEDLE)
    x, y = at
    assert _s16(block[:8]) == (x, y, x + spec.width - 1, y + spec.height - 1)  # inclusive
    assert int.from_bytes(block[8:12], "big") == nl.NEEDLE
    for step in range(nl.NEEDLE_STEPS):
        expected = [
            (a + x, row + y, b + x, row + y) for row, a, b in nl.needle_spans(nl.needle(spec, step))
        ]
        assert [_s16(r) for r in _spans(block, step)] == expected
    exclusive = nl.band_block(spec, at, nl.NEEDLE, far=1)
    assert _s16(exclusive[:8]) == (x, y, x + spec.width, y + spec.height)


def test_needle_source_names_the_stock_calls() -> None:
    source = nl.needle_asm()
    for word in (nl.CTX_CELL, nl.SET_CLIP, nl.SET_COLOUR, nl.SET_FILL, nl.FILL_RECT, nl.FPSCR_MASK):
        assert f"0x{word:08X}" in source


def _run(code: bytes, block: bytes, step: int) -> tuple[Cpu, list[tuple[str, object]]]:
    image = bytearray(BLOCK - LOAD + len(block))
    image[CODE - LOAD : CODE - LOAD + len(code)] = code
    image[BLOCK - LOAD :] = block
    cpu = Cpu(bytes(image))
    cpu.write(nl.CTX_CELL, CTX, 4)
    calls: list[tuple[str, object]] = []

    def stub(kind: str):  # type: ignore[no-untyped-def]  # noqa: ANN202
        def run(c: Cpu) -> None:
            assert c.r[4] == CTX
            if kind in {"colour", "interior"}:
                calls.append((kind, c.r[5]))
                if kind == "interior":  # as 0x0C055950 stores it (ctx + 60, + 648)
                    c.write(CTX + nl.FILL_WORD, JUNK, 4)
                    c.write(CTX + nl.FILL_GIVEN, JUNK, 4)
            elif c.r[5] == 0:
                calls.append((kind, None))
            else:
                calls.append((kind, bytes(c.read8(c.r[5] + i) for i in range(nl.RECT_BYTES))))
            for n in range(8):  # a callee may use r0-r7 freely
                c.r[n] = JUNK
            c.fpscr |= 0x00180000

        return run

    cpu.stubs = {
        nl.SET_CLIP: stub("clip"),
        nl.SET_COLOUR: stub("colour"),
        nl.SET_FILL: stub("interior"),
        nl.FILL_RECT: stub("fill"),
    }
    cpu.write(CTX + nl.FILL_WORD, 0x0200FFFF, 4)  # what stock's MULTI bar leaves: white
    cpu.write(CTX + nl.FILL_GIVEN, 0x00FFFFFF, 4)
    for n in SAVED:
        cpu.r[n] = 0x1000 + n
    cpu.r[4], cpu.r[5] = BLOCK, step
    cpu.call(CODE)
    return cpu, calls


@needs_sh2a
@pytest.mark.parametrize(("name", "at"), BANDS)
def test_routine_draws_the_model_spans(name: str, at: tuple[int, int]) -> None:
    code = asm.assemble("sh2a", nl.needle_asm(), CODE)
    block = nl.band_block(ART.specs[name], at, nl.NEEDLE)
    stack = Cpu(b"").r[15]
    for step in (*range(nl.NEEDLE_STEPS), nl.NEEDLE_STEPS, 200):
        cpu, calls = _run(code, block, step)
        spans = _spans(block, min(step, nl.NEEDLE_STEPS - 1))
        assert calls == [
            ("clip", block[:8]),
            ("colour", nl.NEEDLE),
            ("interior", nl.NEEDLE),
            *(("fill", r) for r in spans),
            ("clip", None),
        ], step
        # the interior colour put back as found
        assert cpu.read(CTX + nl.FILL_WORD, 4) == 0x0200FFFF
        assert cpu.read(CTX + nl.FILL_GIVEN, 4) == 0x00FFFFFF
        assert [cpu.r[n] for n in SAVED] == [0x1000 + n for n in SAVED]
        assert cpu.r[15] == stack
        assert not cpu.fpscr & 0x00180000


def test_patch_set_places_the_model_needle() -> None:
    """new-layout.toml's needle sections are the model's routine and band blocks, below the art."""
    with (REPO_ROOT / "patches" / "scope-layout" / "new-layout.toml").open("rb") as handle:
        raw = tomllib.load(handle)
    hooks = (nl.METER_AT, nl.DIGITS_AT, nl.CTX_SAVE_AT, *nl.status_sections(ART))
    placed = {s["address"]: s["data"] for s in raw["section"] if s["address"] not in hooks}
    layout = nl.needle_layout(ART)
    assert len(placed) == len(layout)
    for name, address, source in layout:
        data = placed[address]
        assert data["arch"] == "sh2a"
        assert data["asm"] == source, name
    code = bytes.fromhex(placed[nl.NEEDLE_AT]["bytes"])
    assert len(code) <= nl.NEEDLE_CODE_MAX
    at = {"outer": nl.ARC_OUTER_AT, "inner": nl.ARC_INNER_AT}
    parts = sorted(placed.items())[1:]
    cursor = nl.NEEDLE_AT + nl.NEEDLE_CODE_MAX
    for name, where in nl.NEEDLE_BANDS:
        block = nl.band_block(ART.specs[name], at[where], nl.NEEDLE)
        joined = b""
        while len(joined) < len(block):
            address, data = parts.pop(0)
            assert address == cursor + len(joined)
            piece = bytes.fromhex(data["bytes"])
            assert len(piece) <= nl.SECTION_MAX
            joined += piece
        assert joined == block
        assert cursor % 4 == 0
        cursor += (len(block) + 3) & ~3
    assert not parts
    assert nl.NEW_TAIL_FLOOR <= nl.NEEDLE_AT
    assert cursor <= nl.ART_FLOOR


def test_needle_layout_refuses_to_reach_the_art(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(nl, "ART_FLOOR", nl.NEEDLE_AT + nl.NEEDLE_CODE_MAX)
    with pytest.raises(ValueError, match="above the art"):
        nl.needle_layout(ART)


# --------------------------------------------------------------------------- meter hook

COMMON, RECORD_AT = 0x0C3F3000, 0x0C3F3400
CELLS = {d.name: d.address for d in nl.PatchSet.from_bytes(nl.PATCH_SET.read_bytes()).images}
Call = tuple[object, ...]


def _meter_image() -> bytes:
    """Our meter hook, needle routine and band blocks at their addresses (nothing stock)."""
    meter = asm.assemble("sh2a", nl.meter_asm(ART, CELLS), nl.METER_AT)
    assert len(meter) <= nl.METER_CODE_MAX
    sections = [(nl.METER_AT, meter)] + [
        (address, asm.assemble("sh2a", source, address))
        for _, address, source in nl.needle_layout(ART)
    ]
    image = bytearray(nl.ART_FLOOR - LOAD)
    for address, data in sections:
        image[address - LOAD : address - LOAD + len(data)] = data
    return bytes(image)


class _Stubs:
    """The stock calls the hook makes, recording their arguments; each clobbers r0-r7."""

    def __init__(self, meter: int, record: int | None, *, saved: bool = True) -> None:
        self.meter, self.record, self.saved = meter, record, saved
        self.calls: list[Call] = []

    @staticmethod
    def _done(c: Cpu) -> None:
        for n in range(8):
            c.r[n] = JUNK
        c.fpscr |= 0x00180000

    def lookup(self, c: Cpu) -> None:
        self.calls.append(("record", c.r[4]))
        self._done(c)
        c.r[0] = 0 if self.record is None else RECORD_AT

    def adc(self, c: Cpu) -> None:
        self.calls.append(("adc", c.r[4]))
        self._done(c)
        c.r[0] = 0xFFFFFF00 | self.meter  # a sign-extended byte

    def blit(self, c: Cpu) -> None:
        w, h, flag = (c.read(c.r[15] + 4 * i, 4) for i in range(3))
        self.calls.append(("blit", c.r[4], c.r[5], c.r[6], c.r[7], w, h, flag))
        self._done(c)

    def stock(self, c: Cpu) -> None:
        self.calls.append(("stock", c.r[4]))
        self._done(c)

    def begin(self, c: Cpu) -> None:
        """The status hook's context save (r0 = 1 saved, 0 a word did not stick)."""
        self.calls.append(("begin",))
        self._done(c)
        c.r[0] = int(self.saved)

    def text(self, c: Cpu) -> None:
        """The status hook's meter labels: r4 = the outer scale, r5 = transmitting."""
        self.calls.append(("text", c.r[4], c.r[5]))
        self._done(c)

    def colour(self, c: Cpu) -> None:
        self.calls.append(("colour", c.r[5]))
        self._done(c)

    def interior(self, c: Cpu) -> None:
        self.calls.append(("interior", c.r[5]))
        self._done(c)

    def rect(self, kind: str, c: Cpu) -> None:
        rect = bytes(c.read8(c.r[5] + i) for i in range(nl.RECT_BYTES)) if c.r[5] else None
        self.calls.append((kind, rect))
        self._done(c)


def _run_meter(
    frame: bytes, meter: int, record: int | None, *, saved: bool = True, frame_id: int = 0x20
) -> tuple[Cpu, list[Call]]:
    """Run the hook on frame 0x20 ``frame`` with ADC value ``meter`` (T = the host stand-in).

    ``frame_id`` is the screen frame the TFT shows (rule P0).
    """
    cpu = Cpu(_meter_image())
    cpu.write(nl.CTX_CELL, CTX, 4)
    cpu.write(nl.FRAME_ID_ADDRESS, frame_id, 1)
    for v, segments in enumerate(nl.STAND_IN_TABLE):
        cpu.write(nl.METER_T + 4 * v, segments, 4)
    for i, byte in enumerate(frame[1:]):
        cpu.write(COMMON + i, byte, 1)
    if record is not None:
        cpu.write(RECORD_AT, record, 1)
    stubs = _Stubs(meter, record, saved=saved)
    cpu.stubs = {
        nl.RECORD: stubs.lookup,
        nl.METER_BEGIN_AT: stubs.begin,
        nl.METER_TEXT_AT: stubs.text,
        nl.ADC_READ: stubs.adc,
        nl.BLIT: stubs.blit,
        nl.STOCK_METER: stubs.stock,
        nl.SET_CLIP: lambda c: stubs.rect("clip", c),
        nl.SET_COLOUR: stubs.colour,
        nl.SET_FILL: stubs.interior,
        nl.FILL_RECT: lambda c: stubs.rect("fill", c),
    }
    for n in SAVED:
        cpu.r[n] = 0x1000 + n
    cpu.r[4] = COMMON
    cpu.call(nl.METER_AT)
    return cpu, stubs.calls


def _expected_needle(block: bytes, step: int) -> list[Call]:
    return [("clip", block[:8]), ("colour", nl.NEEDLE), ("interior", nl.NEEDLE),
            *(("fill", r) for r in _spans(block, step)), ("clip", None)]  # fmt: skip


def _frame(mode: str, selector: int, po7: int | None) -> bytes:
    fields: dict[int, int | bytes] = {2: 0x02 if mode == "tx" else 0, 3: selector << 4}
    fields |= {10: 0x21, 14: 0x45}
    if po7 is not None:
        fields[10] = ((po7 >> 4) & 7) << 5 | nl.PO_MARKER | 0x01
        fields[14] = 0x40 | (po7 & 0xF)
    frame: bytes = nl.make_frame(fields)
    return frame


CASES = [
    ("rx", 0, None, 0), ("rx", 2, None, 150), ("rx", 0, None, 255),  # receive: S, no PO
    ("tx", 0, None, 150),  # TX, METER = PO, stage N2: both needles at T[v] - 1
    ("tx", 2, None, 150),  # TX, METER = SWR, no PO value: the PO needle parked
    ("tx", 5, 0, 99), ("tx", 3, 127, 99), ("tx", 1, 0x5A, 0),  # #172's PO7
    ("tx", 9, None, 200),  # unknown selection: shows PO (and N2 does not apply)
]  # fmt: skip


@needs_sh2a
@pytest.mark.parametrize(("mode", "selector", "po7", "v"), CASES)
def test_meter_hook_draws_the_model_meter(
    mode: str, selector: int, po7: int | None, v: int
) -> None:
    frame = _frame(mode, selector, po7)
    screen = nl.Screen(frame, meter=v)
    assert screen.table == nl.STAND_IN_TABLE
    cpu, calls = _run_meter(frame, v, record=nl.STYLE_NEW_BIT | 0x40)
    outer = nl.band_block(ART.specs["nl-arc-s"], nl.ARC_OUTER_AT, nl.NEEDLE)
    inner = nl.band_block(ART.specs["nl-arc-po-inner"], nl.ARC_INNER_AT, nl.NEEDLE)
    shown = (nl.METERS[selector] if selector < len(nl.METERS) else "PO") if mode == "tx" else "S"
    name = nl.ARC_IMAGES[shown]
    spec_o, spec_i = ART.specs[name], ART.specs["nl-arc-po-inner"]
    inner_step = nl.po_step(screen)
    outer_index = (nl.METERS.index(shown) + 1) if mode == "tx" else 0
    assert calls == [
        ("record", nl.FRAME_21),
        ("begin",),
        ("adc", 0),
        ("blit", CTX, CELLS[name], *nl.ARC_OUTER_AT, spec_o.width, spec_o.height, 0),
        *_expected_needle(outer, nl.needle_step(screen.table[v])),
        ("blit", CTX, CELLS["nl-arc-po-inner"], *nl.ARC_INNER_AT, spec_i.width, spec_i.height, 0),
        *([] if inner_step is None else _expected_needle(inner, inner_step)),
        ("text", outer_index, 2 if mode == "tx" else 0),
    ]
    assert cpu.read8(nl.METER_V) == v
    assert [cpu.r[n] for n in SAVED] == [0x1000 + n for n in SAVED]
    assert cpu.r[15] == Cpu(b"").r[15]


@needs_sh2a
@pytest.mark.parametrize("record", [None, 0x00, 0x40, 0xF7])
def test_meter_hook_leaves_classic_to_stock(record: int | None) -> None:
    """No record, or bit 3 clear: one lookup, then the stock routine with r4 unchanged."""
    cpu, calls = _run_meter(_frame("tx", 0, 5), 7, record)
    assert calls == [("record", nl.FRAME_21), ("stock", COMMON)]
    assert [cpu.r[n] for n in SAVED] == [0x1000 + n for n in SAVED]
    assert cpu.r[15] == Cpu(b"").r[15]


#: Screen frames other than the main screen's (rule P0): no frame yet, MENU, the F menu,
#: the memory list, GM; and 0x22, which the 0xFE mask must not take for 0x20.
OTHER_FRAMES = [0x00, 0x22, 0x30, 0x41, 0x42, 0x72, 0x32, 0xFF]


@needs_sh2a
@pytest.mark.parametrize("frame_id", OTHER_FRAMES)
def test_meter_hook_leaves_other_pages_to_stock(frame_id: int) -> None:
    """Rule P0: on any page but frames 0x20 / 0x21 / 0x40, the stock meter, before any lookup."""
    cpu, calls = _run_meter(_frame("tx", 0, 5), 7, nl.STYLE_NEW_BIT, frame_id=frame_id)
    assert calls == [("stock", COMMON)]
    assert [cpu.r[n] for n in SAVED] == [0x1000 + n for n in SAVED]
    assert cpu.r[15] == Cpu(b"").r[15]


@needs_sh2a
@pytest.mark.parametrize("frame_id", [0x21, 0x40])
def test_meter_hook_draws_on_frame_0x21_and_the_menu_page(frame_id: int) -> None:
    _, calls = _run_meter(_frame("rx", 0, None), 150, nl.STYLE_NEW_BIT, frame_id=frame_id)
    assert calls[:2] == [("record", nl.FRAME_21), ("begin",)]


@needs_sh2a
def test_meter_hook_falls_back_to_stock_when_the_context_is_not_saved() -> None:
    """If the save area does not keep a word, the stock meter, and nothing of ours."""
    cpu, calls = _run_meter(_frame("tx", 0, 5), 7, nl.STYLE_NEW_BIT | 0x40, saved=False)
    assert calls == [("record", nl.FRAME_21), ("begin",), ("stock", COMMON)]
    assert [cpu.r[n] for n in SAVED] == [0x1000 + n for n in SAVED]
    assert cpu.r[15] == Cpu(b"").r[15]


def test_meter_source_names_the_stock_calls_and_cells() -> None:
    source = nl.meter_asm(ART, CELLS)
    words = (nl.STOCK_METER, nl.RECORD, nl.ADC_READ, nl.BLIT, nl.CTX_CELL, nl.METER_V)
    for word in words:
        assert f"0x{word:08X}" in source
    assert f"movi20 #{nl.METER_T - nl.METER_V},r1" in source
    for name in (*(nl.ARC_IMAGES[n] for n in nl.OUTER_ARCS), "nl-arc-po-inner"):
        assert f"0x{CELLS[name] - nl.NEEDLE_AT:04X}" in source


def test_patch_set_places_the_model_meter_hook() -> None:
    with (REPO_ROOT / "patches" / "scope-layout" / "new-layout.toml").open("rb") as handle:
        raw = tomllib.load(handle)
    (section,) = [s for s in raw["section"] if s["address"] == nl.METER_AT]
    assert section["data"]["asm"] == nl.meter_asm(ART, CELLS)
    assert len(bytes.fromhex(section["data"]["bytes"])) <= nl.METER_CODE_MAX
    assert nl.NEW_TAIL_FLOOR <= nl.METER_AT
    assert nl.METER_AT + nl.METER_CODE_MAX <= nl.NEEDLE_AT
    others = (nl.DIGITS_LITERAL, nl.SUB_LITERAL, nl.DGID_LITERAL, nl.MENU_LITERAL, nl.CLOCK_LITERAL)
    patches = {p["address"]: p for p in raw["patch"] if p["address"] not in others}
    assert sorted(patches) == list(nl.METER_LITERALS)
    for patch in patches.values():
        assert patch["expected"] == f"{nl.STOCK_METER:08x}"
        assert patch["replacement"] == {"u32_be": nl.METER_AT}


# ------------------------------------------------------------------ VFO-A digits hook (§7.5)


def _digits_image() -> bytes:
    """Our digits hook and needle routine at their addresses (nothing stock)."""
    image = bytearray(nl.ART_FLOOR - LOAD)
    for address, source in (
        (nl.DIGITS_AT, nl.digits_asm(ART, CELLS)),
        (nl.NEEDLE_AT, nl.needle_asm()),
    ):
        data = asm.assemble("sh2a", source, address)
        image[address - LOAD : address - LOAD + len(data)] = data
    return bytes(image)


def _run_digits(frame: bytes, record: int | None, frame_id: int = 0x20) -> tuple[Cpu, list[Call]]:
    cpu = Cpu(_digits_image())
    cpu.write(nl.CTX_CELL, CTX, 4)
    cpu.write(nl.FRAME_ID_ADDRESS, frame_id, 1)
    for i, byte in enumerate(frame[1:]):
        cpu.write(COMMON + i, byte, 1)
    if record is not None:
        cpu.write(RECORD_AT, record, 1)
    stubs = _Stubs(0, record)
    cpu.stubs = {
        nl.RECORD: stubs.lookup,
        nl.BLIT: stubs.blit,
        nl.STOCK_DIGITS: stubs.stock,
        nl.SET_CLIP: lambda c: stubs.rect("clip", c),
        nl.SET_COLOUR: stubs.colour,
        nl.SET_FILL: stubs.interior,
        nl.FILL_RECT: lambda c: stubs.rect("fill", c),
    }
    for n in SAVED:
        cpu.r[n] = 0x1000 + n
    cpu.r[4] = COMMON
    cpu.call(nl.DIGITS_AT)
    return cpu, stubs.calls


def _blitted(calls: list[Call]) -> set[tuple[int, int]]:
    """The pixels the recorded glyph blits draw: every non-key pixel of each glyph."""
    by_cell = {CELLS[nl.vfo_a_glyph(c)]: ART.strips[nl.vfo_a_glyph(c)] for c in nl.VFO_A_CHARS}
    out = set()
    for call in calls:
        if call[0] != "blit":
            continue
        _, _, cell, x, y, w, h, _ = call
        strip = by_cell[cell]
        assert (w, h) == (strip.pixmap.width, strip.pixmap.height)
        for row, pixels in enumerate(strip.pixmap.rows):
            out |= {(x + col, y + row) for col, word in enumerate(pixels) if word != strip.key}  # type: ignore[operator]
    return out


DIGIT_FRAMES = [
    b"\x00\x14\x07\x40\x05",  # 14.074.00: one leading MHz zero blank
    b"\x00\x07\x07\x40\x00",  # 7.074.00: two leading zeros blank
    b"\x04\x30\x00\x00\x00",  # 430.000.00: no blank
    b"\x00\x00\x13\x57\x00",  # 0.135.70: the units-of-MHz zero stays
    b"\x09\x99\x99\x99\x99",  # every digit 9 (the 1 GHz and 1 Hz nibbles are not shown)
    b"\x00\x1a\xaa\xaa\xa0",  # keypad entry: blanks after a digit
    b"\x0a\xa4\x5a\xaa\xaa",  # keypad blanks in the leading slots
    b"\x00\x0a\x12\x34\x56",  # a keypad blank in the second leading slot
]


@needs_sh2a
@pytest.mark.parametrize("raw", DIGIT_FRAMES)
@pytest.mark.parametrize("tx", [False, True])
def test_digits_hook_draws_the_model_digits(raw: bytes, *, tx: bool) -> None:
    fields: dict[int, int | bytes] = {2: 0x02 if tx else 0, 10: raw}
    if tx:  # po-in-tx nibbles (#172) in the 1 GHz and 1 Hz places: never shown
        fields[10] = bytes([raw[0] | 0xB0, *raw[1:4], raw[4] | 0x0D])
    frame = nl.make_frame(fields)
    cpu, calls = _run_digits(frame, record=nl.STYLE_NEW_BIT)
    box = nl.rect(*nl.BOXES["vfo-a"])
    assert calls[:6] == [("record", nl.FRAME_21), ("clip", box), ("colour", nl.BLACK),
                         ("interior", nl.BLACK), ("fill", box), ("clip", None)]  # fmt: skip
    baseline, expected = nl.vfo_a_baseline(ART), []
    for char, pen in zip(nl.vfo_a_slots(nl.vfo_a_bytes(frame)), nl.vfo_a_pens(ART), strict=True):
        if char != " ":
            glyph = ART.strips[nl.vfo_a_glyph(char)]
            expected.append(("blit", CTX, CELLS[nl.vfo_a_glyph(char)], pen + glyph.left,
                             baseline - glyph.baseline_row, glyph.pixmap.width,
                             glyph.pixmap.height, 0))  # fmt: skip
    assert calls[6:] == expected
    canvas = nl.render(nl.Screen(frame), ART)
    drawn = {
        (x, y)
        for y, row in enumerate(canvas.roles)
        for x, r in enumerate(row)
        if r == "digits:vfo-a"
    }
    assert _blitted(calls) == drawn
    assert [cpu.r[n] for n in SAVED] == [0x1000 + n for n in SAVED]
    assert cpu.r[15] == Cpu(b"").r[15]


@needs_sh2a
@pytest.mark.parametrize("record", [None, 0x00, 0x40, 0xF7])
def test_digits_hook_leaves_classic_to_stock(record: int | None) -> None:
    cpu, calls = _run_digits(nl.make_frame({10: DIGIT_FRAMES[0]}), record)
    assert calls == [("record", nl.FRAME_21), ("stock", COMMON)]
    assert [cpu.r[n] for n in SAVED] == [0x1000 + n for n in SAVED]
    assert cpu.r[15] == Cpu(b"").r[15]


@needs_sh2a
@pytest.mark.parametrize("frame_id", OTHER_FRAMES)
def test_digits_hook_leaves_other_pages_to_stock(frame_id: int) -> None:
    """Rule P0: other pages keep the stock digits (maintainer, 2026-12-05)."""
    frame = nl.make_frame({10: DIGIT_FRAMES[0]})
    cpu, calls = _run_digits(frame, nl.STYLE_NEW_BIT, frame_id=frame_id)
    assert calls == [("stock", COMMON)]
    assert [cpu.r[n] for n in SAVED] == [0x1000 + n for n in SAVED]
    assert cpu.r[15] == Cpu(b"").r[15]


@needs_sh2a
@pytest.mark.parametrize("frame_id", [0x21, 0x40])
def test_digits_hook_draws_on_frame_0x21_and_the_menu_page(frame_id: int) -> None:
    frame = nl.make_frame({10: DIGIT_FRAMES[0]})
    _, calls = _run_digits(frame, nl.STYLE_NEW_BIT, frame_id=frame_id)
    assert calls[:2] == [("record", nl.FRAME_21), ("clip", nl.rect(*nl.BOXES["vfo-a"]))]


def test_digits_source_names_the_stock_calls_and_glyphs() -> None:
    source = nl.digits_asm(ART, CELLS)
    for word in (nl.STOCK_DIGITS, nl.RECORD, nl.BLIT, nl.CTX_CELL, nl.NEEDLE_AT, nl.GLYPHS_AT):
        assert f"0x{word:08X}" in source
    for char in nl.VFO_A_CHARS:
        assert f".word 0x{CELLS[nl.vfo_a_glyph(char)] - nl.GLYPHS_AT:04X}," in source
    assert nl.vfo_a_slot_table()[3] == (0, nl.SLOT_POINT)
    assert nl.vfo_a_slot_table()[:2] == ((9, nl.SLOT_LOW | nl.SLOT_LEADING), (10, nl.SLOT_LEADING))


def test_patch_set_places_the_model_digits_hook() -> None:
    with (REPO_ROOT / "patches" / "scope-layout" / "new-layout.toml").open("rb") as handle:
        raw = tomllib.load(handle)
    (section,) = [s for s in raw["section"] if s["address"] == nl.DIGITS_AT]
    assert section["data"]["asm"] == nl.digits_asm(ART, CELLS)
    assert len(bytes.fromhex(section["data"]["bytes"])) <= nl.DIGITS_CODE_MAX
    glyph_end = max(CELLS[nl.vfo_a_glyph(c)] for c in nl.VFO_A_CHARS)
    assert nl.NEW_TAIL_FLOOR == nl.GLYPHS_AT <= glyph_end < nl.DIGITS_AT
    assert nl.DIGITS_AT + nl.DIGITS_CODE_MAX <= nl.METER_AT
    (patch,) = [p for p in raw["patch"] if p["address"] == nl.DIGITS_LITERAL]
    assert patch["expected"] == f"{nl.STOCK_DIGITS:08x}"
    assert patch["replacement"] == {"u32_be": nl.DIGITS_AT}
