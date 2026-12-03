"""Golden test of the New layout's needle calibration (``analysis/tft/scope_layouts.md`` §7.8).

Static checks on stock TFT V02-00 (found by hash; skipped when absent) of every link in the
chain the needles rely on:

* the meter table T at 0x0C37D3C0 is .data, copied from ROM 0x0C269500 by the start-up
  section entry at 0x0C260914, and only the bar meter routine refers to it;
* the routine lights 3 (T[v] - 1) + 49 columns of the bar art, which is 75 segments, 2 px
  wide on a 3 px pitch from column 46, so T[v] segments light;
* T rises from 1 to 75;
* every labelled tick of the host model's stock scales is drawn at its column in the
  stock scale art (images 136-141);
* with the real T, the New layout's needle reaches each segment-aligned label's fraction
  exactly when the stock bar reaches that label.
"""

import importlib.util
import struct
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

from ft991a import tft_images

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "tools").is_dir())
BASE = tft_images.LOAD_ADDRESS
#: The start-up section-copy entry: (ROM start, ROM end, RAM start) of .data.
SECTION_ENTRY = 0x0C260914
DATA = (0x0C260920, 0x0C2A0010, 0x0C3747E0)
#: The two literal-pool words that hold T's address, both in 0x0C014EBE-0x0C015188.
TABLE_LITERALS = (0x0C015010, 0x0C01532C)
#: One of the two width computations (the other, 0x0C014FAA, is the same sequence):
#: mov.l @(r0,r5),r2; add #-1,r2; mov #3,r1; mov r1,r0; mov r2,r6; mulr r0,r6; add #49,r6.
WIDTH_SITE = 0x0C0150B6
WIDTH_CODE = bytes.fromhex("025e72ffe1036013662346807631")
BAR_ART = (129, 135, 143)
BAR_ROW = 16
#: Rows of the S scale's ticks and of the lower scale's ticks in images 136-141.
S_TICK_ROWS = range(10, 14)
LOWER_TICK_ROWS = range(24, 27)


def _load() -> ModuleType:
    path = REPO_ROOT / "tools" / "display" / "new_layout.py"
    spec = importlib.util.spec_from_file_location("new_layout_cal", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


nl = _load()


@pytest.fixture(name="stock")
def _stock(firmware_file: Loader) -> bytes:
    return firmware_file("TFT_AH067M_V02-00.bin", "V02.00")


def _u32(image: bytes, address: int) -> int:
    value: int = struct.unpack_from(">I", image, address - BASE)[0]
    return value


def _table(image: bytes) -> list[int]:
    return [_u32(image, nl.METER_TABLE_ROM + 4 * v) for v in range(256)]


def _lit(word: int) -> bool:
    return word not in (0x0000, tft_images.rgb565(tft_images.DEFAULT_KEY))


def test_the_table_is_data_copied_at_start_up(stock: bytes) -> None:
    assert struct.unpack_from(">III", stock, SECTION_ENTRY - BASE) == DATA
    rom, end, ram = DATA
    assert rom <= nl.METER_TABLE_ROM < end
    assert ram - rom == nl.METER_TABLE - nl.METER_TABLE_ROM
    word = nl.METER_TABLE.to_bytes(4, "big")
    found = [BASE + i for i in range(0, len(stock) - 3, 2) if stock[i : i + 4] == word]
    assert found == list(TABLE_LITERALS)


def test_the_routine_lights_t_segments(stock: bytes) -> None:
    assert stock[WIDTH_SITE - BASE : WIDTH_SITE - BASE + len(WIDTH_CODE)] == WIDTH_CODE
    starts = [nl.METER_X0 + nl.METER_PITCH * j for j in range(nl.METER_SEGMENTS)]
    for index in BAR_ART:
        row = tft_images.stock_image(stock, index).pixmap().rows[BAR_ROW]
        lit = [x for x, word in enumerate(row) if _lit(word)]
        assert lit == sorted({s + d for s in starts for d in (0, 1)}), index
        for n in range(1, nl.METER_SEGMENTS + 1):
            width = 3 * (n - 1) + 49  # the clip of the blit: columns 0 .. width - 1
            assert sum(1 for s in starts if s + 1 < width) == n


def test_the_table_rises_from_1_to_75(stock: bytes) -> None:
    table = _table(stock)
    assert table == sorted(table)
    assert (table[0], table[-1]) == (1, nl.METER_SEGMENTS)


@pytest.mark.parametrize("scale", sorted(nl.STOCK_SCALES))
def test_stock_ticks_are_where_the_model_says(stock: bytes, scale: str) -> None:
    index = nl.STOCK_SCALE_IMAGES.get(scale, 136)
    rows = tft_images.stock_image(stock, index).pixmap().rows
    tick_rows = S_TICK_ROWS if scale == "S" else LOWER_TICK_ROWS
    for label, column in nl.STOCK_SCALES[scale]:
        if scale == "ALC":  # the ALC zone: a wedge from column 44 whose top row ends here
            wedge = [x for x in range(40, 200) if _lit(rows[LOWER_TICK_ROWS[0]][x])]
            assert wedge[-1] == column, label
            continue
        if column != int(column):  # the VDD 13.8 V marker: a 14 px wedge centred there
            span = [x for x in range(200, 260) if _lit(rows[LOWER_TICK_ROWS[0]][x])]
            assert (span[0] + span[-1]) / 2 == column, label
            continue
        for y in tick_rows:
            assert _lit(rows[y][int(column)]), (scale, label, y)


def test_needle_reaches_each_label_with_the_stock_bar(stock: bytes) -> None:
    table = _table(stock)
    for scale, labels in nl.STOCK_SCALES.items():
        for label, column in labels:
            offset = column - nl.METER_X0
            if offset % nl.METER_PITCH:
                continue  # not on a segment (ID ticks, the VDD marker)
            segments = int(offset) // nl.METER_PITCH + 1
            values = [v for v in range(256) if table[v] == segments]
            assert values, (scale, label)  # the stock bar can end on this label
            step = nl.needle_step(table[values[0]])
            assert step / (nl.NEEDLE_STEPS - 1) == nl.fraction(column), (scale, label)


def test_the_meter_literals_are_only_called_through(stock: bytes) -> None:
    """Each word the hook replaces holds the stock meter routine and is loaded once only.

    Its one ``mov.l @(disp,PC),Rn`` load is followed by ``jsr/n @Rn``, so routing the word
    to the hook changes that call and nothing else; no other word holds the routine.
    """
    assert {_u32(stock, w) for w in nl.METER_LITERALS} == {nl.STOCK_METER}
    target = nl.STOCK_METER.to_bytes(4, "big")
    holders = [BASE + i for i in range(0, len(stock) - 3, 2) if stock[i : i + 4] == target]
    assert holders == list(nl.METER_LITERALS)
    loads: dict[int, list[int]] = {w: [] for w in nl.METER_LITERALS}
    for offset in range(0, len(stock) - 1, 2):
        op = int.from_bytes(stock[offset : offset + 2], "big")
        if op >> 12 == 0xD:
            address = BASE + offset
            word = (address & ~3) + 4 + 4 * (op & 0xFF)
            if word in loads:
                loads[word].append(address)
    for word, sites in loads.items():
        assert len(sites) == 1, (hex(word), [hex(s) for s in sites])
        site = sites[0] - BASE
        register = (int.from_bytes(stock[site : site + 2], "big") >> 8) & 0xF
        assert int.from_bytes(stock[site + 2 : site + 4], "big") == 0x404B | register << 8
