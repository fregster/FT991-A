"""Golden test for WS8's MAIN PO-in-TX patch set (``patches/po-in-tx/``).

The set builds on stock MAIN V02-07 into the pinned file, its evidence resolves to verified
sections, and only the declared bytes change. Then the H8SX interpreter
(``tests/h8sx_emu.py``) runs the changed part of the common-block builder, the VFO-A
frequency copy 0x2CE78-0x2CEB6, in the stock and the patched image:

- in receive (0xFF200B bit 7 clear) the result is identical: RAM, registers and carry;
- in transmit only the two nibbles the stock TFT never reads change (frame byte 10 bits 7-4,
  frame byte 14 bits 3-0), and they decode to 0xFF242A >> 1 with the marker bit set.

The pin is the one in ``patches/po-in-tx/README.md``.
"""

from collections.abc import Callable
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ft991a import evidence, known_files
from ft991a.build import apply_patch_sets
from ft991a.main_fw import MainFirmware
from ft991a.patchset import PatchSet
from h8sx_emu import Cpu

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
PATCHES = REPO_ROOT / "patches"
SET = PATCHES / "po-in-tx" / "po-in-tx.toml"
PIN = ("77656f7550f1a27e6b9c95bbaad7fd41c6d6fbde0a53aecede733b5d3d0da628", 716_726)
HOOK, CODE_SIZE = 0x3E280, 66
CALL = bytes.fromhex("5e03e280")  # jsr @0x3E280:24 at 0x2CEB2

START, END = 0x2CE78, 0x2CEB6  # mov.l #0xFF239C,er1 ... the stock mov.w @er7+,r0
TX_FLAG, KEYPAD_FLAGS, PO = 0xFF200B, 0xFF2016, 0xFF242A
VFO_A, KEYPAD = 0xFF239C, 0xFFB1F8
FRAME = 0xFF25F4  # frame byte 10 in the frame 0x20 buffer (0xFF25EA + 10)
STACK = 0xFFC000
SENTINEL = 0x5A5A0000  # er0 high word must survive


@pytest.fixture(scope="module")
def images(firmware_file: Loader) -> tuple[bytes, bytes, PatchSet]:
    patch_set = PatchSet.from_bytes(SET.read_bytes(), source=SET.name)
    evidence.check(patch_set.evidence_links(), REPO_ROOT)
    raw = firmware_file("AH067_V0207.SFL", "V02.07")
    result = apply_patch_sets(raw, [patch_set])
    assert (known_files.sha256(result.image), len(result.image)) == PIN
    stock = MainFirmware.from_bytes(raw).image()
    patched = MainFirmware.from_bytes(result.image).image()  # header CHECK SUM verified here
    return stock, patched, patch_set


def test_only_one_set_in_the_directory() -> None:
    assert [p.name for p in SET.parent.glob("*.toml")] == [SET.name]


def test_only_declared_bytes_change(images: tuple[bytes, bytes, PatchSet]) -> None:
    stock, patched, patch_set = images
    # mov.b @er1+,r0l; mov.b r0l,@er2+ (byte 14); mov.w @er7+,r0; and.b #0xF,r0l; cmp.b #1,r0l
    assert stock[0x2CEB0:0x2CEBC].hex() == "6c1801736ca86d70e80fa801"
    assert stock[HOOK : HOOK + 0x80] == b"\xff" * 0x80
    declared = {e.address + i for e in patch_set.entries for i in range(len(e.replacement))}
    declared |= {s.address + i for s in patch_set.sections for i in range(len(s.data))}
    changed = {a for a, (s, p) in enumerate(zip(stock, patched, strict=True)) if s != p}
    assert changed <= declared
    assert patched[0x2CEB2:0x2CEB6] == CALL
    assert patched[0x2CEB6:0x2CEBC] == stock[0x2CEB6:0x2CEBC]
    assert len(patch_set.sections[0].data) == CODE_SIZE
    assert patched[HOOK + CODE_SIZE : HOOK + 0x80] == b"\xff" * (0x80 - CODE_SIZE)


def test_builds_with_the_other_ws8_main_sets(firmware_file: Loader) -> None:
    sets = [
        PatchSet.from_bytes(path.read_bytes(), source=path.name)
        for path in (
            PATCHES / "scope-frame" / "scope-frame.toml",
            PATCHES / "tx-status-bit" / "tx-status-bit.toml",
            SET,
        )
    ]
    image = MainFirmware.from_bytes(
        apply_patch_sets(firmware_file("AH067_V0207.SFL", "V02.07"), sets).image
    ).image()
    assert image[0x2CEB2:0x2CEB6] == CALL
    assert image[0x2CC74:0x2CC78] == bytes.fromhex("5e03e220")  # tx-status-bit kept


def run(image: bytes, ram: dict[int, int]) -> Cpu:
    cpu = Cpu(image, START, ram=dict(ram), er=[SENTINEL | 0x1234, 0, FRAME, 0, 0, 0, 0, STACK])
    cpu.ccr = 0x01  # carry in: a stale value the stock path leaves alone
    cpu.run_until({END})
    assert cpu.er[7] == STACK
    return cpu


def ram_for(*, tx: bool, keypad: int, freq: bytes, pad: bytes, po: int) -> dict[int, int]:
    ram = {TX_FLAG: 0x80 if tx else 0x01, KEYPAD_FLAGS: keypad, PO: po}
    ram |= {VFO_A + i: b for i, b in enumerate(freq)}
    ram |= {KEYPAD + i: b for i, b in enumerate(pad)}
    ram |= {FRAME + i: 0xEE for i in range(5)}  # a reused, uncleared buffer
    return ram


def data(cpu: Cpu) -> dict[int, int]:
    """RAM outside the stack slots the hook's ``jsr`` and push use below ``STACK``."""
    return {a: v for a, v in cpu.ram.items() if not STACK - 16 <= a < STACK}


def frame(cpu: Cpu) -> bytes:
    return bytes(cpu.read8(FRAME + i) for i in range(5))


KEYPAD_STATES = [0x00, 0x40, 0x60, 0x20]  # bit 6 = keypad entry, bit 5 = keep VFO digits
BCD = st.binary(min_size=5, max_size=5)


@given(freq=BCD, pad=BCD, po=st.integers(0, 255), keypad=st.sampled_from(KEYPAD_STATES))
def test_receive_is_stock(
    images: tuple[bytes, bytes, PatchSet], freq: bytes, pad: bytes, po: int, keypad: int
) -> None:
    stock, patched, _ = images
    ram = ram_for(tx=False, keypad=keypad, freq=freq, pad=pad, po=po)
    before, after = run(stock, ram), run(patched, ram)
    assert data(after) == data(before)
    assert after.er == before.er
    assert after.c == before.c


@pytest.mark.parametrize("keypad", KEYPAD_STATES)
def test_transmit_changes_only_the_unread_nibbles(
    images: tuple[bytes, bytes, PatchSet], keypad: int
) -> None:
    stock, patched, _ = images
    freq, pad = bytes.fromhex("0014250789"), bytes.fromhex("0a07012345")
    for po in range(256):
        ram = ram_for(tx=True, keypad=keypad, freq=freq, pad=pad, po=po)
        before, after = run(stock, ram), run(patched, ram)
        want, got = frame(before), frame(after)
        assert got[1:4] == want[1:4]
        assert got[0] & 0x0F == want[0] & 0x0F  # the TFT shows fb10 bits 3-0
        assert got[4] & 0xF0 == want[4] & 0xF0  # and fb14 bits 7-4
        assert got[0] & 0x10  # marker
        assert ((got[0] >> 5) & 7) << 4 | (got[4] & 0x0F) == po >> 1
        changed = {a for a, v in data(after).items() if v != before.ram.get(a)}
        assert changed <= {FRAME, FRAME + 4}
        assert after.er[1:] == before.er[1:]  # er1 restored, er2 advanced as stock
        assert after.er[0] >> 16 == SENTINEL >> 16  # e0 kept; r0 is popped next
