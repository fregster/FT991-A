"""The TFT image model against the real stock TFT V02-00 image.

Re-checks the facts behind the refused ranges (``analysis/tft/display_options.md`` §12): the
reset vectors, the driver's own bytes and literals, and that nothing outside the driver
points or branches into it. Also checks that a harmless patch builds and a patch into the
driver is refused.
"""

from collections.abc import Callable

import pytest

from ft991a.display_fw import LOAD_ADDRESS, PROTECTED, DisplayFirmware
from ft991a.errors import PatchError

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
DRIVER = PROTECTED[1]


@pytest.fixture(scope="module")
def stock(firmware_file: Loader) -> DisplayFirmware:
    return DisplayFirmware.from_bytes(firmware_file("TFT_AH067M_V02-00.bin", "V02.00"))


def word(firmware: DisplayFirmware, address: int) -> int:
    return int.from_bytes(firmware.read(address, 4), "big")


def test_vectors_and_driver_bytes(stock: DisplayFirmware) -> None:
    assert len(stock.to_bytes()) == 0x2A0010
    assert (word(stock, LOAD_ADDRESS), word(stock, LOAD_ADDRESS + 4)) == (0x0C000800, 0xFFF80400)
    assert stock.read(DRIVER.start, 6).hex() == "006b4f227ff0"  # rts/n; driver prologue
    assert word(stock, 0x0C002D4C) == 0x20000000  # flash base
    assert (word(stock, 0x0C002F14), word(stock, 0x0C002F18)) == (0x20000AAA, 0x20000554)
    assert word(stock, 0x0C06D1A8) == 0x20000000  # the tst bit mask (not an address)


def test_nothing_outside_the_driver_points_or_branches_into_it(stock: DisplayFirmware) -> None:
    raw = stock.to_bytes()
    words = [
        LOAD_ADDRESS + offset
        for offset in range(0, len(raw), 4)
        if DRIVER.contains(int.from_bytes(raw[offset : offset + 4], "big"))
    ]
    assert words == []
    branches = []
    for offset in range(0, len(raw), 2):
        here = LOAD_ADDRESS + offset
        op = int.from_bytes(raw[offset : offset + 2], "big")
        if op >> 12 in {0xA, 0xB}:
            displacement = (op & 0xFFF) - ((op & 0x800) << 1)
        elif op >> 8 in {0x89, 0x8B, 0x8D, 0x8F}:
            displacement = (op & 0xFF) - ((op & 0x80) << 1)
        else:
            continue
        if DRIVER.contains(here + 4 + 2 * displacement) and not DRIVER.contains(here):
            branches.append(here)
    # Data halfwords may decode as branches; any that do are listed in §12 (none today).
    assert branches == []


def test_patches_build_or_are_refused(stock: DisplayFirmware) -> None:
    palette = 0x0C0989CC  # the default waterfall palette (display_options.md §4)
    colour = stock.read(palette, 2)
    assert stock.patch(palette, b"\xf8\x1f").read(palette, 2) == b"\xf8\x1f"
    assert stock.patch(palette, colour) == stock
    with pytest.raises(PatchError, match="writes the dead NOR-flash"):
        stock.patch(0x0C002B00, b"\x00\x09")
    with pytest.raises(PatchError, match="points to 0x20000000 in the non-cached CS0"):
        stock.patch(0x0C06D1A8, b"\x20")  # rewriting the mask literal is refused too
