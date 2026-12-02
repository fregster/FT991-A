"""Golden test: the stock MAIN V02.07 transmit-limit selection, pinned byte for byte.

Requested by WS3 (issue #17) from its D3.5 map (``analysis/main/tx_limits.md``, verified
by ``analysis/main/scripts/tx_limits.py``). WS7 D7.5 builds the opt-in extended-TX menu
item on top of this: with the flag off, every value here must be unchanged.

Only addresses, instruction bytes and band-edge numbers are asserted; no image is stored.
"""

import struct
from collections.abc import Callable

import pytest

from ft991a.main_fw import MainFirmware

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]

#: H8SX selector: two ``btst`` tests on the region byte at 0xFF2005 and the branches and
#: table loads they guard.
SELECTOR = {
    0x284E8: "6a3000ff20057370",  # btst #7,@0xFF2005
    0x284F0: "471a",  # beq
    0x284F2: "7a020002854c",  # mov.l #0x2854C,er2 (wide table A)
    0x284FA: "6a3000ff20057330",  # btst #3,@0xFF2005
    0x28502: "4708",  # beq
    0x28504: "7a020002855e",  # mov.l #0x2855E,er2 (wide table B)
}
#: Wide tables: big-endian u16 count, then (low, high) u32 pairs in Hz.
WIDE_TABLES = {
    0x2854C: ((1_800_000, 29_999_999), (50_000_000, 53_999_999)),
    0x2855E: ((137_000_000, 163_999_999), (420_000_000, 469_999_999)),
}
POINTERS = (0x28570, 0x285D2, 0x28634, 0x2869E, 0x28772, 0x287D4, 0x28836, 0x28708)


@pytest.fixture(scope="module")
def stock(firmware_file: Loader) -> MainFirmware:
    return MainFirmware.from_bytes(firmware_file("AH067_V0207.SFL", "V02.07"))


@pytest.mark.parametrize(("address", "expected"), SELECTOR.items())
def test_selector_instruction_bytes(stock: MainFirmware, address: int, expected: str) -> None:
    assert stock.read(address, len(expected) // 2).hex() == expected


@pytest.mark.parametrize(("address", "ranges"), WIDE_TABLES.items())
def test_wide_tables(
    stock: MainFirmware, address: int, ranges: tuple[tuple[int, int], ...]
) -> None:
    (count,) = struct.unpack(">H", stock.read(address, 2))
    assert count == len(ranges)
    flat = struct.unpack(f">{2 * count}I", stock.read(address + 2, 8 * count))
    assert tuple(zip(flat[::2], flat[1::2], strict=True)) == ranges


def test_limit_table_pointers(stock: MainFirmware) -> None:
    assert struct.unpack(">8I", stock.read(0x2852C, 32)) == POINTERS
