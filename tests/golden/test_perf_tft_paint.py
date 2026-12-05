"""Golden tests for WS10 D10.8 (``patches/perf-tft-paint/``): faster scope column painters.

The set replaces only the column loops of the stock SPECTRUM painter 0x0C015A12 and the
stock WATER FALL painter 0x0C015C54 (from the instruction after the level clamp up to the
shared epilogue). Everything before the loops (sprite selection, x reset, level clamp) and
the epilogue are stock bytes, so both images reach the loop region in the same state.
The proof, by differential emulation in our SH-2A interpreter (``tests/sh2a_emu.py``):

1. the built image differs from stock only inside the two loop regions;
2. the stock prefix, run for every level byte (0-255), every sprite selection (no frame
   record, menu-117 styles 0-15) and point indexes -1, 0, 1, 2 and 7, reaches the loop
   region only with one of the painter's seven sprites in r1 and a level 0..N-1;
3. from every such (sprite, level) pair, on an even and an odd point, and from every x
   0..298 (and a few out-of-range values), the stock loops and ours write exactly the same
   bytes and leave the same callee-saved registers, MACH, MACL, FPSCR and stack;
4. whole calls agree as in ``test_scope_painters.py``, and the set composes with tft-final.

The full product (every pair x every x x parity) runs in
``analysis/perf/scripts/d108_exhaustive.py`` (NOTES §6.4). The stock bytes come only from
the user's local image, found by hash.
"""

import tomllib
from collections.abc import Callable
from pathlib import Path

import combined_pins
import pytest

from ft991a import fonts, known_files, tft_generated
from ft991a.build import apply_patch_sets
from ft991a.patchset import PatchSet
from sh2a_emu import LOAD, RETURN, Cpu

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
SET = REPO_ROOT / "patches" / "perf-tft-paint" / "perf-tft-paint.toml"
LEVELS, FRAME, STACK = 0x0C3E0000, 0x0C3E1000, 0x0C3F0000
FRAME_LOOKUP = 0x0C019D02
#: name: (entry, loop region start, epilogue, rows, &x, &level, default sprite, six sprites)
PAINTERS = {
    "SPECTRUM": (
        0x0C015A12,
        0x0C015B42,
        0x0C015C4A,
        59,
        0x0C31CE6C,
        0x0C31CE68,
        (0x0C08B4B4, 0x0C08D000, 0x0C08EB4C, 0x0C090698, 0x0C0921E4, 0x0C093D30, 0x0C09587C),
    ),
    "WATER FALL": (
        0x0C015C54,
        0x0C015D86,
        0x0C015E8E,
        29,
        0x0C31CE74,
        0x0C31CE70,
        (0x0C0E3F80, 0x0C0E4874, 0x0C0E4F1C, 0x0C0E55C4, 0x0C0E5C6C, 0x0C0E6314, 0x0C0E69BC),
    ),
}
#: The bytes the set replaces: the loops after the first instruction (``mov #0,r2``).
REGIONS = ((0x0C015B44, 0x0C015C4A), (0x0C015D88, 0x0C015E8E))
#: Pins (TFT V02-00): the set alone; with other sets in ``combined_pins.toml``.
PIN = "9b172b4c356cf9d1b9b086afef645b6daf5d3d22940b363a881bc37299972366"
PINS = combined_pins.section("perf-tft-paint")


def _build(stock: bytes, paths: list[Path]) -> bytes:
    sets = [PatchSet.from_bytes(p.read_bytes(), source=str(p)) for p in paths]
    used = sorted(
        {
            name
            for s in sets
            for image in s.images
            if image.generator is not None
            for name in tft_generated.fonts_used(image.generator)
        }
    )
    return apply_patch_sets(stock, sets, fonts.load(REPO_ROOT, used)).image


@pytest.fixture(name="images", scope="module")
def _images(firmware_file: Loader) -> tuple[bytes, bytes]:
    stock = firmware_file("TFT_AH067M_V02-00.bin", "V02.00")
    return stock, _build(stock, [SET])


def _final_sets() -> list[Path]:
    products = tomllib.loads((REPO_ROOT / "release" / "products.toml").read_text())
    final = next(p for p in products["product"] if p["name"] == "tft-final")
    return [REPO_ROOT / p for p in final["patch_sets"]]


def frame_setup(cpu: Cpu, style: int | None) -> None:
    if style is not None:
        cpu.write(FRAME + 15, style << 4 | 0x0A, 1)

    def lookup(c: Cpu) -> None:
        c.r[0] = 0 if style is None else FRAME

    cpu.stubs[FRAME_LOOKUP] = lookup


def call(  # noqa: PLR0913, PLR0917 - one test case
    image: bytes, name: str, level: int, index: int, column: int, style: int | None
) -> tuple[dict[int, int], tuple[int, ...], int]:
    """A whole painter call: (bytes written outside the stack, saved state, steps)."""
    entry, _, _, _, x_var, level_var, _ = PAINTERS[name]
    cpu = Cpu(image)
    cpu.r[4], cpu.r[5], cpu.r[15] = LEVELS, index & 0xFFFFFFFF, STACK
    for k in range(8, 15):
        cpu.r[k] = 0x11110000 * (k - 7) & 0xFFFFFFFF
    cpu.mach, cpu.macl = 0x12345678, 0x9ABCDEF0
    cpu.write((LEVELS + index) & 0xFFFFFFFF, level, 1)
    cpu.write(x_var, column & 0xFFFFFFFF, 4)
    cpu.write(level_var, 0x55, 4)
    frame_setup(cpu, style)
    cpu.call(entry)
    assert cpu.pc == RETURN
    ram = {a: v for a, v in cpu.ram.items() if not STACK - 0x100 <= a < STACK}
    return ram, (*cpu.r[8:16], cpu.mach, cpu.macl, cpu.fpscr), cpu.steps


def loop_entry(image: bytes, name: str, level: int, index: int, style: int | None) -> Cpu:
    """Run the painter's (stock) prefix until it reaches the loop region."""
    entry, start, *_ = PAINTERS[name]
    cpu = Cpu(image)
    cpu.r[4], cpu.r[5], cpu.r[15] = LEVELS, index & 0xFFFFFFFF, STACK
    cpu.write((LEVELS + index) & 0xFFFFFFFF, level, 1)
    frame_setup(cpu, style)
    cpu.pc, cpu.pr = entry, RETURN
    while cpu.pc != start:
        assert cpu.pc != RETURN, "returned before the loops"
        cpu.step()
    return cpu


def loops(  # noqa: PLR0913, PLR0917 - one region state
    image: bytes, name: str, sprite: int, level: int, index: int, column: int
) -> tuple[dict[int, int], tuple[int, ...], int]:
    """Run the loop region alone, from its first instruction to the stock epilogue."""
    _, start, epilogue, _, x_var, level_var, _ = PAINTERS[name]
    cpu = Cpu(image)
    cpu.r[1], cpu.r[13], cpu.r[15] = sprite, index & 0xFFFFFFFF, STACK
    for k in (8, 9, 10, 11):
        cpu.r[k] = 0x11110000 * (k - 7) & 0xFFFFFFFF
    cpu.mach, cpu.macl = 0x12345678, 0x9ABCDEF0
    cpu.write(x_var, column & 0xFFFFFFFF, 4)
    cpu.write(level_var, level, 4)
    cpu.pc = start
    while cpu.pc != epilogue:
        cpu.step()
        assert cpu.steps < 20_000
    state = (*cpu.r[8:12], cpu.r[13], cpu.r[15], cpu.mach, cpu.macl, cpu.fpscr, cpu.t)
    return dict(cpu.ram), state[:-1], cpu.steps


def test_only_the_loop_regions_change(images: tuple[bytes, bytes]) -> None:
    stock, ours = images
    changed = [LOAD + k for k in range(len(stock)) if stock[k] != ours[k]]
    assert changed
    assert all(any(lo <= a < hi for lo, hi in REGIONS) for a in changed)
    assert known_files.sha256(ours) == PIN


@pytest.mark.parametrize("name", PAINTERS)
def test_the_prefix_reaches_the_loops_only_with_a_sprite_and_a_clamped_level(
    images: tuple[bytes, bytes], name: str
) -> None:
    """Every level byte x every sprite selection x index: r1 is one of the seven sprites and
    the stored level is 0..N-1; the same state is reached in both images."""
    stock, ours = images
    _, _, _, rows, _, level_var, sprites = PAINTERS[name]
    seen = set()
    for style in (None, *range(16)):
        for level in range(256):
            for index in (-1, 0, 1, 2, 7):
                cpu = loop_entry(stock, name, level, index, style)
                pair = (cpu.r[1], cpu.read(level_var, 4))
                assert pair[0] in sprites
                assert 0 <= pair[1] < rows
                seen.add(pair)
    assert len(seen) == len(sprites) * rows
    cpu = loop_entry(ours, name, 200, 1, 3)
    assert (cpu.r[1], cpu.read(level_var, 4)) == (sprites[3], (rows * 200 // 255) - 1)


@pytest.mark.parametrize("which", range(7))
@pytest.mark.parametrize("name", PAINTERS)
def test_every_sprite_and_level_paints_as_stock(
    images: tuple[bytes, bytes], name: str, which: int
) -> None:
    """Every (sprite, level) the prefix can produce, on an even and an odd point, at x at
    the start, middle and last two columns (one sprite per case)."""
    stock, ours = images
    _, _, _, rows, *_, sprites = PAINTERS[name]
    for sprite in sprites[which : which + 1]:
        for level in range(rows):
            for index, column in ((2, 0), (1, 150), (3, 297), (1, 298), (4, 298)):
                case = (name, sprite, level, index, column)
                want = loops(stock, *case)
                got = loops(ours, *case)
                assert got[:2] == want[:2], case


@pytest.mark.parametrize("index", [2, 1, -1])
@pytest.mark.parametrize("name", PAINTERS)
def test_every_column_paints_as_stock(images: tuple[bytes, bytes], name: str, index: int) -> None:
    """Every x 0..298 on an even and an odd point (and negative-index points, whose x the
    prefix has reset), plus out-of-range x values the loops never see from the prefix."""
    stock, ours = images
    _, _, _, rows, *_, sprites = PAINTERS[name]
    for column in (*range(299), -1, -2, -300, 1000):
        case = (name, sprites[(column + index) % 7], (column * 7) % rows, index, column)
        assert loops(ours, *case)[:2] == loops(stock, *case)[:2], case


@pytest.mark.parametrize("name", PAINTERS)
def test_whole_calls_match_stock(images: tuple[bytes, bytes], name: str) -> None:
    """Whole calls, prefix and epilogue included: same bytes, same saved state."""
    stock, ours = images
    for style in (None, 0, 1, 6, 9):
        for level in (0, 4, 5, 128, 254, 255):
            for index, column in ((-1, 77), (0, 0), (1, 10), (2, 150), (7, 298), (5, 299)):
                case = (name, level, index, column, style)
                assert call(ours, *case)[:2] == call(stock, *case)[:2], case


@pytest.mark.parametrize("name", PAINTERS)
def test_instruction_counts(images: tuple[bytes, bytes], name: str) -> None:
    """Instructions per call (the interpreter's steps; the key pixels add one each): one
    column on an even point, two on an odd point."""
    stock, ours = images
    rows = PAINTERS[name][3]
    for index in (2, 1):
        columns = 1 if index == 2 else 2
        before = call(stock, name, 128, index, 10, 1)[2]
        after = call(ours, name, 128, index, 10, 1)[2]
        assert before > 35 * columns * rows
        assert after < 10 * rows + 120


def test_composes_with_tft_final(images: tuple[bytes, bytes]) -> None:
    """With tft-final's sets the build has no overlap in either order, and differs from
    tft-final only in our regions. There scope-layout-s2's entry stubs jump to WS8's
    painter, so the stock loops (ours included) are not reached: whole calls run the same."""
    stock, _ = images
    sets = _final_sets()
    final = _build(stock, sets)
    both = _build(stock, [*sets, SET])
    assert _build(stock, [SET, *reversed(sets)]) == both
    changed = [LOAD + k for k in range(len(final)) if final[k] != both[k]]
    assert changed
    assert all(any(lo <= a < hi for lo, hi in REGIONS) for a in changed)
    pin = next(sha for key, sha in PINS.items() if set(key) == {*sets, SET})
    assert known_files.sha256(both) == pin
    for name in PAINTERS:
        for index in (1, 2):
            assert call(both, name, 128, index, 10, 1) == call(final, name, 128, index, 10, 1)


def test_combined_pins(images: tuple[bytes, bytes]) -> None:
    """Every combined build of ``combined_pins.toml``'s section, among them tft-bundle's
    ``tft-waterfall`` with this set (bench image PW)."""
    stock, _ = images
    for paths, sha in PINS.items():
        assert known_files.sha256(_build(stock, list(paths))) == sha, paths
