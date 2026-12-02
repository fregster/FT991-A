"""The TFT image codec and repack against the real stock TFT V02-00 image.

Re-checks ``analysis/tft/images.md``: every type-1, type-3 and type-10 image decodes and
re-encodes to exactly its stock bytes (the stock encoder rule, §4), the stock layout of data,
padding and header (§2), and that images 825 to 832 tile the frame block, that nothing else
points into it, and that a repack keeps their pixels (§5). Nothing here is written to disk.
"""

import collections
from collections.abc import Callable

import pytest

from ft991a import tft_images as t

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]


@pytest.fixture(scope="module")
def stock(firmware_file: Loader) -> bytes:
    return firmware_file("TFT_AH067M_V02-00.bin", "V02.00")


def test_table_census(stock: bytes) -> None:
    headers = {i: t.Header.read(stock, a) for i in range(t.SLOTS) if (a := t.table_entry(stock, i))}
    assert sorted(set(range(t.SLOTS)) - set(headers)) == [0, 1019, 1020, 1021, 1022, 1023]
    assert collections.Counter(h.type for h in headers.values()) == {
        10: 527,
        1: 347,
        12: 124,
        3: 16,
        26: 4,
    }
    assert {h.bpp for h in headers.values()} == {16}
    keys = collections.Counter(h.key for h in headers.values() if h.type == 10)
    assert keys == {0x00FF00FF: 504, 0x00666666: 23}


def test_every_image_re_encodes_byte_for_byte(stock: bytes) -> None:
    checked: collections.Counter[int] = collections.Counter()
    for index in range(1, t.SLOTS):
        address = t.table_entry(stock, index)
        if not address:
            continue
        image = t.read_image(stock, address)
        header = image.header
        if header.type not in tuple(t.ImageType):
            continue
        # the stock layout: data, zero padding to 4 bytes, then the header
        if header.size:
            end = header.data + header.size
            assert address == (end + 3) & ~3, index
            assert stock[end - t.LOAD_ADDRESS : address - t.LOAD_ADDRESS] == bytes(address - end)
        encoded = t.encode(image.pixmap(), t.ImageType(header.type), header.key)
        assert encoded.data == image.data, index
        if header.type != t.ImageType.RAW and header.size:
            assert encoded.flags == header.flags, index
        checked[header.type] += 1
    assert checked == {10: 527, 1: 347, 3: 16}


def test_the_frame_block(stock: bytes) -> None:
    start, end = t.FRAME_BLOCK
    for index in t.FRAME_IMAGES:
        image = t.stock_image(stock, index)
        assert (image.header.type, image.header.width, image.header.height) == (3, 316, 61)
        assert image.header.size == 38552
        assert start <= image.header.data < end
    allowed = {t.TABLE + 4 * i for i in t.FRAME_IMAGES}
    allowed |= {t.table_entry(stock, i) + 16 for i in t.FRAME_IMAGES}
    assert t.references(stock, start, end, allowed) == []
    assert len(t.references(stock, start, end)) == 16
    result = t.repack(stock, t.FRAME_IMAGES, start, end)
    assert end - result.free_start == 284068
    packed = bytearray(stock)
    packed[start - t.LOAD_ADDRESS : end - t.LOAD_ADDRESS] = result.block
    for index, header in result.slots:
        offset = t.TABLE - t.LOAD_ADDRESS + 4 * index
        packed[offset : offset + 4] = header.to_bytes(4, "big")
    for index in t.FRAME_IMAGES:
        image = t.stock_image(bytes(packed), index)
        assert image.header.type == t.ImageType.RLE
        assert image.pixmap() == t.stock_image(stock, index).pixmap()
