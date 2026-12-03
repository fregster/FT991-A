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
    for word in (nl.CTX_CELL, nl.SET_CLIP, nl.SET_COLOUR, nl.FILL_RECT, nl.FPSCR_MASK):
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
            if kind == "colour":
                calls.append((kind, c.r[5]))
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
        nl.FILL_RECT: stub("fill"),
    }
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
            *(("fill", r) for r in spans),
            ("clip", None),
        ], step
        assert [cpu.r[n] for n in SAVED] == [0x1000 + n for n in SAVED]
        assert cpu.r[15] == stack
        assert not cpu.fpscr & 0x00180000


def test_patch_set_places_the_model_needle() -> None:
    """new-layout.toml's needle sections are the model's routine and band blocks, below the art."""
    with (REPO_ROOT / "patches" / "scope-layout" / "new-layout.toml").open("rb") as handle:
        raw = tomllib.load(handle)
    placed = {s["address"]: s["data"] for s in raw["section"]}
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
    assert cursor <= nl.ART_FLOOR


def test_needle_layout_refuses_to_reach_the_art(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(nl, "ART_FLOOR", nl.NEEDLE_AT + nl.NEEDLE_CODE_MAX)
    with pytest.raises(ValueError, match="above the art"):
        nl.needle_layout(ART)
