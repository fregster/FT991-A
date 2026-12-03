"""Golden test for the AGC, NB and DNR bits in the common status block (``patches/rx-state-bits/``).

Built on stock MAIN V02.07. The H8SX interpreter (``tests/h8sx_emu.py``) runs the store of
frame byte 39 at 0x2D270 in the stock and the patched image, from the same state, up to
0x2D274, for every value of the AGC byte 0xFF2044, both values of the NB and DNR bits, and
bytes 35, 37 and 38 already holding several patterns (some callers reuse a buffer without
clearing it):

- byte 39 and every other buffer byte are as stock; er1-er7 are as stock. r0l and C may
  differ: 0x2D274 reloads r0l, and nothing reads C before 0x9858, which sets it on every
  return (the stock bytes from 0x2D274 to that call are pinned below);
- byte 35 bits 2-0 = 0xFF2044 bits 2-0, with OFF (0) sent as 4 so 0 means "no data"; byte 38
  bit 5 = NB, byte 38 bit 4 = DNR; every one written both ways, and every other bit of those
  bytes, byte 37 included, as stock.
"""

from collections.abc import Callable
from pathlib import Path

import pytest

from ft991a import evidence, known_files
from ft991a.build import apply_patch_sets
from ft991a.main_fw import MainFirmware
from ft991a.patchset import PatchSet
from h8sx_emu import Cpu

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
SETS = [REPO_ROOT / "patches" / "rx-state-bits" / "rx-state-bits.toml"]
PIN = ("ee64a4cd724cf59a8934c479fd15a030931fcd160618d5a52c14cbbb650de1b0", 716_822)

HOOK, NEXT = 0x2D270, 0x2D274
AGC, NB, DNR = 0xFF2044, 0xFF206C, 0xFF2070
FRAME = 0xFF25EA  # the frame 0x20 buffer; frame byte n is at FRAME + n
STACK = 0xFFC000
PATTERNS = (0x00, 0xFF, 0xA5, 0x5A)


@pytest.fixture(scope="module")
def stock(firmware_file: Loader) -> bytes:
    return MainFirmware.from_bytes(firmware_file("AH067_V0207.SFL", "V02.07")).image()


@pytest.fixture(scope="module")
def image(firmware_file: Loader) -> bytes:
    sets = [PatchSet.from_bytes(p.read_bytes(), source=p.name) for p in SETS]
    for patch_set in sets:
        evidence.check(patch_set.evidence_links(), REPO_ROOT)
    raw = firmware_file("AH067_V0207.SFL", "V02.07")
    result = apply_patch_sets(raw, sets)
    assert (known_files.sha256(result.image), len(result.image)) == PIN
    assert apply_patch_sets(raw, sets) == result  # reproducible
    return MainFirmware.from_bytes(result.image).image()


def run(image: bytes, ram: dict[int, int], carry: int) -> Cpu:
    regs = [0x11111122, 0x2222, FRAME + 39, 0x3333, 0x4444, 0x5555, 0x6666]
    cpu = Cpu(image, HOOK, ram=dict(ram), er=[*regs, STACK], ccr=carry)
    cpu.run_until({NEXT})
    return cpu


def test_r0l_and_carry_are_dead_after_the_hook(stock: bytes) -> None:
    # mov.b @0xFFB3EA,r0l; mov.b r0l,@er2; inc.l #1,er2; mov.b #0x20 to r6h, r6l, r5h;
    # jsr 0x9858, whose every return is orc #1,ccr or andc #0xfe,ccr before rts.
    assert stock[NEXT:0x2D288] == bytes.fromhex("6a2800ffb3ea68a80b72f620fe20f5205e009858")
    assert stock[0x98D8:0x98E0] == bytes.fromhex("0401547006fe5470")


def test_bits_against_stock(stock: bytes, image: bytes) -> None:
    for agc in range(256):
        for flags in range(4):
            nb, dnr = flags & 1, flags >> 1
            for pattern in PATTERNS:
                ram = {AGC: agc, NB: (0xFD | nb << 1) if pattern else nb << 1}
                ram[DNR] = (0xEF | dnr << 4) if pattern else dnr << 4
                ram |= {FRAME + n: pattern ^ n for n in range(1, 40)}
                old, new = run(stock, ram, agc & 1), run(image, ram, agc & 1)
                assert new.er[1:] == old.er[1:]
                assert new.er[0] >> 8 == old.er[0] >> 8
                want = dict(old.ram)
                want[FRAME + 35] = (want[FRAME + 35] & ~7) | (agc & 7 or 4)
                want[FRAME + 38] = (want[FRAME + 38] & ~0x30) | nb << 5 | dnr << 4
                assert {k: v for k, v in new.ram.items() if k < STACK - 8} == {
                    k: v for k, v in want.items() if k < STACK - 8
                }, (agc, flags, pattern)
