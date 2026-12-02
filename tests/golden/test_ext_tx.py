"""Golden test for WS7 D7.5: opt-in extended TX, MAIN core (``patches/ext-tx/``).

Builds on ``test_stock_tx_limits.py``. The real bytes of the stock and the patched table
selector run in a small H8SX model (``tests/h8sx_model.py``) from the band-class test at
0x284DC to the selector's exits, for **every** configuration byte value and band class:

- with the flag byte at anything other than 0xA5, the patched selection equals stock;
- with 0xA5, it is the firmware's own wide table (A, or B for classes 3 and 4), and
  class 2 still cannot transmit.

The image is pinned, only the declared bytes change, the wide tables and region tables are
untouched, and the YX handler answers ``YX0;`` / ``YX1;`` / ``?;`` in the model.
"""

from collections.abc import Callable
from pathlib import Path

import pytest

from ft991a import evidence, known_files
from ft991a.build import apply_patch_sets
from ft991a.main_fw import MainFirmware
from ft991a.patchset import PatchSet
from h8sx_model import Cpu

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
SET = REPO_ROOT / "patches" / "ext-tx" / "ext-tx-core.toml"
PIN = ("3f82591b3cdf591c4f0057e3a3c3b62addefbe79cd4b10d69856511a8566ec22", 716_818)

CONFIG, FLAG, MAGIC = 0xFF2005, 0xFFB468, 0xA5
START = 0x284DC  # cmp.b #2,r2l: r2l holds the band class (0x281FE & 7)
REGION, TABLE, NO_TX = 0x2850C, 0x28522, 0x28528
WIDE_A, WIDE_B = 0x2854C, 0x2855E
CODES, PORT1, PORT2 = 0x20626, 0x20462, 0x2551E
YX_HANDLER, ANSWER, REJECT, PARAMS = 0x3E140, 0x2040C, 0x203FA, 0xFF8FF6


def select(image: bytes, band_class: int, config: int, flag: int) -> tuple[str, int]:
    """The selector's outcome: (``region``, index), (``table``, pointer) or (``none``, 0)."""
    cpu = Cpu(image, START, memory={CONFIG: config, FLAG: flag}, r8={0xA: band_class})
    stop = cpu.run_until({REGION, TABLE, NO_TX})
    assert not cpu.stack  # every helper call returned
    if stop == REGION:
        return "region", config & 7
    if stop == TABLE:
        return "table", cpu.er[2]
    return "none", 0


@pytest.fixture(scope="module")
def images(firmware_file: Loader) -> tuple[bytes, bytes, PatchSet]:
    patch_set = PatchSet.from_bytes(SET.read_bytes(), source=SET.name)
    evidence.check(patch_set.evidence_links(), REPO_ROOT)
    raw = firmware_file("AH067_V0207.SFL", "V02.07")
    result = apply_patch_sets(raw, [patch_set])
    assert (known_files.sha256(result.image), len(result.image)) == PIN
    assert apply_patch_sets(raw, [patch_set]) == result  # reproducible
    stock = MainFirmware.from_bytes(raw).image()
    return stock, MainFirmware.from_bytes(result.image).image(), patch_set


def test_only_declared_bytes_change(images: tuple[bytes, bytes, PatchSet]) -> None:
    stock, patched, patch_set = images
    declared = {e.address + i for e in patch_set.entries for i in range(len(e.replacement))}
    declared |= {s.address + i for s in patch_set.sections for i in range(len(s.data))}
    changed = {a for a in range(len(stock)) if stock[a] != patched[a]}
    assert changed <= declared
    # The tables themselves (pointers, region tables, wide tables, special) are untouched.
    assert stock[0x2852C:0x28900] == patched[0x2852C:0x28900]


@pytest.mark.parametrize("band_class", range(8))
def test_flag_off_selection_is_stock_for_every_configuration(
    images: tuple[bytes, bytes, PatchSet], band_class: int
) -> None:
    stock, patched, _ = images
    flags = [f for f in range(256) if f != MAGIC] if band_class in {0, 3} else [0, 1, 0xFF, 0x5A]
    for config in range(256):
        expected = select(stock, band_class, config, 0)
        assert all(select(stock, band_class, config, f) == expected for f in (0xFF, MAGIC))
        for flag in flags:
            assert select(patched, band_class, config, flag) == expected, (config, flag)


@pytest.mark.parametrize("band_class", range(8))
def test_flag_on_selects_only_the_firmware_wide_tables(
    images: tuple[bytes, bytes, PatchSet], band_class: int
) -> None:
    _, patched, _ = images
    wide = WIDE_B if band_class in {3, 4} else WIDE_A
    expected = ("none", 0) if band_class == 2 else ("table", wide)
    for config in range(256):
        assert select(patched, band_class, config, MAGIC) == expected, config


def test_stock_selection_matches_the_published_map(images: tuple[bytes, bytes, PatchSet]) -> None:
    stock, _, _ = images
    assert select(stock, 0, 0x80, 0) == ("table", WIDE_A)
    assert select(stock, 3, 0x08, 0) == ("table", WIDE_B)
    assert select(stock, 3, 0x80, 0) == ("region", 0)
    assert select(stock, 0, 0x0D, 0) == ("region", 5)
    assert select(stock, 2, 0xFF, 0) == ("none", 0)


def run_yx(image: bytes, length: int, flag: int) -> tuple[int, bytes, int]:
    cpu = Cpu(image, YX_HANDLER, memory={FLAG: flag}, r8={0xB: length})
    stop = cpu.run_until({ANSWER, REJECT})
    text = bytes(cpu.memory.get(PARAMS + i, 0) for i in range(2))
    return stop, text, cpu.r8.get(8, 0)


def test_yx_answers_the_flag_read_only(images: tuple[bytes, bytes, PatchSet]) -> None:
    _, patched, _ = images
    assert run_yx(patched, 0, 0) == (ANSWER, b"0;", 4)
    assert run_yx(patched, 0, 0xFF) == (ANSWER, b"0;", 4)
    assert run_yx(patched, 0, MAGIC) == (ANSWER, b"1;", 4)
    assert run_yx(patched, 1, MAGIC)[0] == REJECT  # `YX1;` cannot set anything
    codes = [patched[CODES + 2 * i : CODES + 2 * i + 2] for i in range(113)]
    assert b"FK" not in codes
    assert codes.index(b"YX") == 33
    for table in (PORT1, PORT2):
        assert int.from_bytes(patched[table + 4 * 33 : table + 4 * 34], "big") == YX_HANDLER
