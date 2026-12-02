"""Golden test: new MAIN code in unused flash (``[[section]]`` on stock V02.07).

The bytes go into the gap above the stock records (0x3E000 is the recommended base in
``analysis/main/code_placement.md``). Everything else must be stock: the records before
the gap are untouched, the new records follow them in address order, and the rebuilt file
decodes with a header ``CHECK SUM`` that matches its contents.
"""

from collections.abc import Callable

import pytest

from ft991a import known_files
from ft991a.build import apply_patch_sets
from ft991a.main_fw import MainFirmware
from ft991a.patchset import PatchSet

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
STOCK_SHA = "17e24a1a96403c9e8a2075db0ccd6586a1591404fa62239178c491d7ef4622cd"
CODE = bytes(range(0x30))  # 0x30 bytes: three new records
TOML = f"""
format = 1
name = "main-section-golden"
description = "Synthetic: 0x30 bytes in unused flash at 0x3E000."
target = "main"
base = "{STOCK_SHA}"

[[region]]
name = "free-flash"
start = 0x3E000
size = 0x22000
evidence = "analysis/main/code_placement.md#1-free-flash-verified-unless-tagged"

[[section]]
address = 0x3E000
data = "{CODE.hex()}"
reason = "golden test"
evidence = "analysis/main/code_placement.md#1-free-flash-verified-unless-tagged"
""".encode()


def test_section_lands_in_unused_flash_and_nothing_else_changes(firmware_file: Loader) -> None:
    raw = firmware_file("AH067_V0207.SFL", "V02.07")
    assert known_files.sha256(raw) == STOCK_SHA
    stock = MainFirmware.from_bytes(raw)
    assert stock.read(0x3D815, 0x5FFFF - 0x3D815 + 1) == b"\xff" * (0x5FFFF - 0x3D815 + 1)

    result = apply_patch_sets(raw, [PatchSet.from_bytes(TOML)])
    built = MainFirmware.from_bytes(result.image)  # header CHECK SUM verified here
    before, after = stock.image(), built.image()
    assert after[0x3E000 : 0x3E000 + len(CODE)] == CODE
    assert after[:0x3E000] == before[:0x3E000]
    assert after[0x3E000 + len(CODE) :] == before[0x3E000 + len(CODE) :]

    old, new = stock.records, built.records
    assert new[: len(old) - 1] == old[:-1]  # every stock data record, in order
    assert [(r.kind, r.address, len(r.data)) for r in new[len(old) - 1 : -1]] == [
        ("2", 0x3E000, 16),
        ("2", 0x3E010, 16),
        ("2", 0x3E020, 16),
    ]
    assert new[-1] == old[-1]  # the terminator stays last
    assert apply_patch_sets(raw, [PatchSet.from_bytes(TOML)]) == result
