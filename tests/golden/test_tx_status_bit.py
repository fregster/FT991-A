"""Golden test for WS8's MAIN TX-status-bit patch set (``patches/tx-status-bit/``).

The set builds on stock MAIN V02-07 into the pinned file. Its evidence resolves to verified
sections, the image differs from stock only in the declared bytes, the hook sits at the end
of frame byte 2 in the common-block builder, and the new records follow the stock records.
The pin is the one in ``patches/tx-status-bit/README.md``.
"""

from collections.abc import Callable
from pathlib import Path

import pytest

from ft991a import evidence, known_files
from ft991a.build import apply_patch_sets
from ft991a.main_fw import MainFirmware
from ft991a.patchset import PatchSet

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
SET = REPO_ROOT / "patches" / "tx-status-bit" / "tx-status-bit.toml"
PIN = "adabc7141bb1cdef30598dcc017b97c6d13cc1c45d12f64e3dd3907914666674"
SIZE = 716_588
HOOK = 0x3E220
CALL = bytes.fromhex("5e03e220")  # jsr @0x3E220:24 at 0x2CC74
#: bld #7,@0xFF200B:32; bst #1,@er2; inc.l #1,er2; mov.b #2,r0l; rts
CODE = bytes.fromhex("6a3000ff200b77707d2067100b72f8025470")


def test_only_one_set_in_the_directory() -> None:
    assert [p.name for p in SET.parent.glob("*.toml")] == [SET.name]


def test_tx_status_bit_builds_to_the_pinned_image(firmware_file: Loader) -> None:
    patch_set = PatchSet.from_bytes(SET.read_bytes(), source=SET.name)
    evidence.check(patch_set.evidence_links(), REPO_ROOT)
    raw = firmware_file("AH067_V0207.SFL", "V02.07")
    result = apply_patch_sets(raw, [patch_set])
    assert (known_files.sha256(result.image), len(result.image)) == (PIN, SIZE)

    stock = MainFirmware.from_bytes(raw)
    built = MainFirmware.from_bytes(result.image)  # header CHECK SUM verified here
    before, after = stock.image(), built.image()
    # beq .+4; bset #2,@er2; inc.l #1,er2; mov.b #2,r0l; btst #5,@0xFF204E:32 (start)
    assert before[0x2CC6E:0x2CC7C].hex() == "47047d2070200b72f8026a3000ff"
    assert patch_set.sections[0].data == CODE
    declared = {e.address + i for e in patch_set.entries for i in range(len(e.replacement))}
    declared |= set(range(HOOK, HOOK + len(CODE)))
    differs = {a for a, (s, b) in enumerate(zip(before, after, strict=True)) if s != b}
    assert differs <= declared
    assert after[0x2CC74:0x2CC78] == CALL
    assert after[0x2CC78:0x2CC7C] == before[0x2CC78:0x2CC7C]  # the stock btst follows
    assert after[HOOK : HOOK + len(CODE)] == CODE
    assert after[HOOK + len(CODE) : HOOK + 0x20] == b"\xff" * (0x20 - len(CODE))

    old, new = stock.records, built.records
    shape = [(r.kind, r.address, len(r.data)) for r in old[:-1]]
    assert [(r.kind, r.address, len(r.data)) for r in new[: len(old) - 1]] == shape
    assert [(r.address, len(r.data)) for r in new[len(old) - 1 : -1]] == [
        (0x3E220, 16),
        (0x3E230, 2),
    ]
    assert new[-1] == old[-1]
