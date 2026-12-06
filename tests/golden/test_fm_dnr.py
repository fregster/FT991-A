"""Golden test for DNR in the FM modes (``patches/fm-dnr/``).

Built on stock MAIN V02.07. The H8SX interpreter (``tests/h8sx_emu.py``) runs, in the stock
and the patched image:

- the DNR key's mode switch, from ``and.b #0xf,r0l`` at 0xF8CE through the stock switch
  helper 0x2C38E, for every mode nibble. Stock sends FM (5), DATA-FM (10) and C4FM (11) to
  the exit 0xF93E and every other mode to the toggle path 0xF906; patched, all twelve
  modes reach 0xF906. Nibbles 12-15 leave through the helper's range check in both;
- the CAT ``NR`` FM test's branch at 0x22E26, with Z set (the FM test 0x9A5C matched) and
  clear, for the read and the set length. Stock rejects (0x203FA) with Z set; patched,
  both go on to the length test at 0x22E2A, as a non-FM mode does in stock.

Only the declared bytes change, and the stock bytes around both sites are pinned, so the
result cannot depend on code outside the model (``analysis/main/rx_state.md`` section 4.1).
"""

from collections.abc import Callable
from pathlib import Path

import pytest

from ft991a import evidence, known_files
from ft991a.build import apply_patch_sets
from ft991a.main_fw import MainFirmware
from ft991a.patchset import PatchSet
from h8sx_emu import Cpu, Z

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
SET = REPO_ROOT / "patches" / "fm-dnr" / "fm-dnr.toml"
PIN = ("3b8c1be7bfd15be529d34650b0f1a4dcb326a382bf1a75d00920f52a4accce95", 716_524)

SWITCH, TOGGLE, EXIT = 0xF8CE, 0xF906, 0xF93E
FM_MODES = (5, 10, 11)
NR_BRANCH, NR_LENGTH, REJECT = 0x22E26, 0x22E2A, 0x203FA
STACK, SENTINEL = 0xFFC000, 0x7FFF0


@pytest.fixture(scope="module")
def built(firmware_file: Loader) -> tuple[bytes, bytes, PatchSet]:
    patch_set = PatchSet.from_bytes(SET.read_bytes(), source=SET.name)
    evidence.check(patch_set.evidence_links(), REPO_ROOT)
    raw = firmware_file("AH067_V0207.SFL", "V02.07")
    result = apply_patch_sets(raw, [patch_set])
    assert (known_files.sha256(result.image), len(result.image)) == PIN
    assert apply_patch_sets(raw, [patch_set]) == result  # reproducible
    stock = MainFirmware.from_bytes(raw).image()
    return stock, MainFirmware.from_bytes(result.image).image(), patch_set


def key_target(image: bytes, mode: int) -> int:
    """Where the DNR key goes for mode nibble ``mode`` (the switch's r0l input)."""
    cpu = Cpu(image, SWITCH, er=[mode, 0, 0, 0, 0, 0, 0, STACK])
    cpu.push(SENTINEL)  # the key routine's own return, reached by the helper's range check
    return cpu.run_until({TOGGLE, EXIT, SENTINEL})


def nr_target(image: bytes, *, fm: bool, length: int) -> int:
    """Where CAT NR goes after the FM test, with r3l = ``length``."""
    cpu = Cpu(image, NR_BRANCH, er=[0, 0, 0, length, 0, 0, 0, STACK], ccr=Z if fm else 0)
    return cpu.run_until({NR_LENGTH, REJECT})


def test_only_declared_bytes_change(built: tuple[bytes, bytes, PatchSet]) -> None:
    stock, patched, patch_set = built
    declared = {e.address + i for e in patch_set.entries for i in range(len(e.replacement))}
    changed = {a for a in range(len(stock)) if stock[a] != patched[a]}
    assert changed <= declared
    assert patch_set.sections == ()


def test_stock_context_is_pinned(built: tuple[bytes, bytes, PatchSet]) -> None:
    stock = built[0]
    assert stock[0xF8CA:0xF8D6].hex() == "5e0281a4e80f5e02c38e000b"  # jsr mode; and; jsr switch
    assert stock[0xF91E:0xF922].hex() == "6a3800ff"  # 0xF906's path ends in bnot #4,@0xFF2070
    assert stock[0x22E1E:0x22E2C].hex() == "5e0097465e009a5c5870d5d0ab01"  # .. beq; cmp.b #1,r3l


@pytest.mark.parametrize("mode", range(16))
def test_dnr_key(built: tuple[bytes, bytes, PatchSet], mode: int) -> None:
    stock, patched, _ = built
    if mode > 11:
        expected_stock = expected_patched = SENTINEL
    else:
        expected_stock = EXIT if mode in FM_MODES else TOGGLE
        expected_patched = TOGGLE
    assert key_target(stock, mode) == expected_stock
    assert key_target(patched, mode) == expected_patched


@pytest.mark.parametrize("length", [1, 2])
@pytest.mark.parametrize("fm", [False, True])
def test_cat_nr(built: tuple[bytes, bytes, PatchSet], *, fm: bool, length: int) -> None:
    stock, patched, _ = built
    assert nr_target(stock, fm=fm, length=length) == (REJECT if fm else NR_LENGTH)
    assert nr_target(patched, fm=fm, length=length) == NR_LENGTH
