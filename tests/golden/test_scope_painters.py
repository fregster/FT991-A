"""Differential emulation of the scope painters: ours (S2b piece b2a) against stock.

Both stock painters (SPECTRUM 0x0C015A12, WATER FALL 0x0C015C54) and the image built with
``scope-layout-s2.toml`` run in our SH-2A interpreter (``tests/sh2a_emu.py``) on the same
inputs: every level byte, the column index cases (not positive, even, odd), the column
variable at the start, middle and wrap, and every sprite selection (no frame, styles 0-15).
They must write exactly the same bytes and return with the same callee-saved registers,
MACH, MACL, FPSCR and stack pointer. This is the differential-emulation gate of
``docs/PROGRAM.md`` phase 3d, as ``tests/h8sx_emu.py`` and ``tests/c674x_emu.py``. The stock
bytes come only from the local image, found by hash.
"""

import importlib.util
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Protocol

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


class PainterLike(Protocol):
    """The fields of ``layouts.Painter`` the runs use."""

    name: str
    entry: int
    column: int
    level: int


S2 = REPO_ROOT / "patches" / "scope-layout" / "scope-layout-s2.toml"
WATERFALL = REPO_ROOT / "patches" / "tft-waterfall" / "tft-waterfall.toml"
S1 = REPO_ROOT / "patches" / "scope-layout" / "scope-layout.toml"
FRAME_LOOKUP = 0x0C019D02
LEVELS = 0x0C3E0000
FRAME = 0x0C3E1000
STACK = 0x0C3F0000


@pytest.fixture(name="images", scope="module")
def _images(firmware_file: Loader) -> tuple[bytes, bytes]:
    stock = firmware_file("TFT_AH067M_V02-00.bin", "V02.00")
    sets = [PatchSet.from_bytes(p.read_bytes()) for p in (S1, S2, WATERFALL)]
    return stock, apply_patch_sets(stock, sets).image


def run(  # noqa: PLR0913, PLR0917 - one test case
    image: bytes,
    painter: PainterLike,
    level: int,
    index: int,
    column: int,
    style: int | None,
) -> tuple[dict[int, int], tuple[int, ...]]:
    cpu = Cpu(image)
    cpu.r[4], cpu.r[5], cpu.r[15] = LEVELS, index & 0xFFFFFFFF, STACK
    for k in range(8, 15):
        cpu.r[k] = 0x11110000 * (k - 7) & 0xFFFFFFFF
    cpu.mach, cpu.macl = 0x12345678, 0x9ABCDEF0
    cpu.write((LEVELS + index) & 0xFFFFFFFF, level, 1)
    cpu.write(painter.column, column, 4)
    cpu.write(painter.level, 0x55, 4)
    if style is not None:
        cpu.write(FRAME + 15, style << 4 | 0x0A, 1)

    def lookup(c: Cpu) -> None:
        assert c.r[4] & 0xFF == 0x21
        c.r[0] = 0 if style is None else FRAME

    cpu.stubs[FRAME_LOOKUP] = lookup
    cpu.call(painter.entry)
    assert cpu.pc == RETURN
    written = {a: v for a, v in cpu.ram.items() if not STACK - 0x100 <= a < STACK}
    state = (*cpu.r[8:16], cpu.mach, cpu.macl, cpu.fpscr)
    return written, state


@pytest.mark.parametrize("painter", lm.PAINTERS, ids=lambda p: p.name)
def test_our_painter_writes_what_stock_writes_for_every_level(
    images: tuple[bytes, bytes], painter: PainterLike
) -> None:
    stock, ours = images
    for level in range(256):
        args = (painter, level, 3, 10, 2)
        assert run(ours, *args) == run(stock, *args), level


@pytest.mark.parametrize("painter", lm.PAINTERS, ids=lambda p: p.name)
def test_our_painter_matches_stock_on_columns_and_sprites(
    images: tuple[bytes, bytes], painter: PainterLike
) -> None:
    stock, ours = images
    cases = [
        (level, index, column, style)
        for level in (0, 4, 5, 128, 255)
        for index in (-1, 0, 1, 2, 7)
        for column in (0, 150, 297, 298, 299, 400)
        for style in (None, 0, 1, 6)
    ]
    cases += [(200, 5, 20, style) for style in range(16)]
    for case in cases:
        assert run(ours, painter, *case) == run(stock, painter, *case), case


def test_painter_constants_are_the_stock_literals(images: tuple[bytes, bytes]) -> None:
    """The parameter blocks hold what the stock painters load (layout_state2.md §8)."""
    stock, _ = images

    def word(address: int) -> int:
        return int.from_bytes(stock[address - lm.BASE : address - lm.BASE + 4], "big")

    spectrum, waterfall = lm.PAINTERS
    assert [word(0x0C015AC4 + 4 * k) for k in range(6)] == list(spectrum.sprites)
    assert word(0x0C015ADC) == word(0x0C015D38) == spectrum.default
    assert word(0x0C015D48) == spectrum.buffer
    assert (word(0x0C015D3C), word(0x0C015D44)) == (spectrum.column, spectrum.level)
    assert [word(0x0C015D54 + 4 * k) for k in range(6)] == list(waterfall.sprites)
    assert word(0x0C015D6C) == waterfall.default
    assert word(0x0C015FC8) == waterfall.buffer
    assert (word(0x0C015D70), word(0x0C015D74)) == (waterfall.column, waterfall.level)
