"""Unit tests for ft991a.tft_images on synthetic images (no Yaesu files needed)."""

from __future__ import annotations

import hashlib
import struct

import pytest

from builders import TFT_LOOSE, TFT_SIZE, make_tft, tft_header
from ft991a import tft_images as t
from ft991a.errors import FormatError, PatchError, PatchSetError

KEY = 0x00FF00FF
MAGENTA = 0xF81F


def pixmap(rows: list[list[int]]) -> t.Pixmap:
    return t.Pixmap(len(rows[0]) if rows else 0, len(rows), tuple(tuple(r) for r in rows))


def gradient(width: int, height: int) -> t.Pixmap:
    return pixmap([[(x // 3 + 7 * y) & 0xFFFF for x in range(width)] for y in range(height)])


def row(pixels: list[int], key: int | None = None) -> bytes:
    kind = t.ImageType.RLE if key is None else t.ImageType.KEYED_RLE
    return t.encode(pixmap([pixels]), kind, key).data[2:]


def px(*values: int) -> bytes:
    return b"".join(v.to_bytes(2, "big") for v in values)


# ------------------------------------------------------------------------------- basics


@pytest.mark.parametrize(
    ("rgb", "pixel"),
    [
        (0x00FF00FF, 0xF81F),
        (0x00666666, 0x632C),
        (0xFFFFFF, 0xFFFF),
        (0x070307, 0),
        (0x080408, 0x0821),
    ],
)
def test_rgb565(rgb: int, pixel: int) -> None:
    assert t.rgb565(rgb) == pixel


@pytest.mark.parametrize(
    ("width", "height", "rows", "message"),
    [
        (0x10000, 0, (), "does not fit 16 bits"),
        (0, 0x10000, (), "does not fit 16 bits"),
        (-1, 0, (), "does not fit 16 bits"),
        (0, -1, (), "does not fit 16 bits"),
        (2, 1, ((1,),), "do not match 2 x 1"),
        (1, 2, ((1,),), "do not match 1 x 2"),
        (1, 1, ((0x10000,),), "^a pixel is not a 16-bit RGB565 value$"),
        (1, 1, ((-1,),), "^a pixel is not a 16-bit RGB565 value$"),
    ],
)
def test_pixmap_refuses(
    width: int, height: int, rows: tuple[tuple[int, ...], ...], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        t.Pixmap(width, height, rows)


def test_pixmap_limits() -> None:
    assert t.Pixmap(0, 0xFFFF, ((),) * 0xFFFF).height == 0xFFFF
    assert t.Pixmap(0xFFFF, 0, ()).width == 0xFFFF
    assert t.Pixmap(1, 1, ((0xFFFF,),)).rows == ((0xFFFF,),)
    assert t.Pixmap(1, 1, ((0,),)).rows == ((0,),)


def test_header_round_trip_and_lengths() -> None:
    raw = (
        bytes(8)
        + tft_header(10, 3, 4, 5, 0x0C000040, KEY)
        + tft_header(3, 1, 2, 4, 0x0C000060, flags=0)
    )
    keyed = t.Header.read(raw, t.LOAD_ADDRESS + 8)
    assert keyed == t.Header(10, 3, 4, 16, 1, 0, 5, 0x0C000040, KEY)
    assert keyed.length == 24
    assert keyed.to_bytes() == raw[8:32]
    short = t.Header.read(raw, t.LOAD_ADDRESS + 32)
    assert short == t.Header(3, 1, 2, 16, 0, 0, 4, 0x0C000060)
    assert short.length == 20
    assert short.to_bytes() == raw[32:52]
    twelve = t.Header.read(tft_header(12, 1, 1, 2, 0, 0x00666666), t.LOAD_ADDRESS)
    assert twelve.key == 0x00666666


@pytest.mark.parametrize(
    ("raw", "address", "message"),
    [
        (bytes(20), t.LOAD_ADDRESS - 1, "no image header fits at 0x0BFFFFFF"),
        (bytes(19), t.LOAD_ADDRESS, "no image header fits at 0x0C000000"),
        (tft_header(10, 1, 1, 0, 0), t.LOAD_ADDRESS, "no keyed image header fits at 0x0C000000"),
        (tft_header(12, 1, 1, 0, 0) + bytes(3), t.LOAD_ADDRESS, "no keyed image header fits"),
    ],
)
def test_header_read_refuses(raw: bytes, address: int, message: str) -> None:
    with pytest.raises(FormatError, match=message):
        t.Header.read(raw, address)


def test_header_read_at_the_very_end() -> None:
    assert t.Header.read(tft_header(1, 2, 3, 4, 5), t.LOAD_ADDRESS).data == 5
    assert t.Header.read(tft_header(10, 2, 3, 4, 5, 6), t.LOAD_ADDRESS).key == 6


# ------------------------------------------------------------------------------- table


def loose(*images: tuple[int, t.Encoded]) -> bytes:
    return make_tft([(TFT_LOOSE, list(images))])


def test_table_entry_and_stock_image() -> None:
    encoded = t.encode(gradient(5, 4), t.ImageType.RAW)
    raw = loose((7, encoded))
    header = t.table_entry(raw, 7)
    assert header == TFT_LOOSE + 40
    assert t.table_entry(raw, 6) == 0
    image = t.stock_image(raw, 7)
    assert image.address == header
    assert image.data == encoded.data
    assert image.sha256 == hashlib.sha256(encoded.data).hexdigest()
    assert image.pixmap() == gradient(5, 4)
    assert t.table_entry(raw, t.SLOTS - 1) == 0


@pytest.mark.parametrize("index", [-1, t.SLOTS])
def test_table_entry_refuses_bad_index(index: int) -> None:
    with pytest.raises(
        PatchError, match=rf"^image index {index} is outside the table \(0 to 1023\)$"
    ):
        t.table_entry(bytes(TFT_SIZE), index)


def test_stock_image_refuses_an_empty_slot() -> None:
    with pytest.raises(PatchError, match=r"^image 5 is an empty table slot$"):
        t.stock_image(bytes(TFT_SIZE), 5)


def test_read_image_without_data() -> None:
    raw = bytes(8) + tft_header(1, 0, 0, 0, 0)
    image = t.read_image(raw, t.LOAD_ADDRESS + 8)
    assert image.data == b""


@pytest.mark.parametrize(
    ("data", "size", "message"),
    [
        (t.LOAD_ADDRESS - 1, 1, "data 0x0BFFFFFF\\+1 is outside the file"),
        (t.LOAD_ADDRESS + 20, 1, "data 0x0C000014\\+1 is outside the file"),
        (t.LOAD_ADDRESS + 19, 2, "data 0x0C000013\\+2 is outside the file"),
    ],
)
def test_read_image_refuses_data_outside(data: int, size: int, message: str) -> None:
    raw = tft_header(3, 1, 1, size, data)
    with pytest.raises(FormatError, match=f"^image 0x0C000000: {message}$"):
        t.read_image(raw, t.LOAD_ADDRESS)


def test_table_entry_slot_zero_and_short_files() -> None:
    raw = bytearray(TFT_SIZE)
    struct.pack_into(">I", raw, t.TABLE - t.LOAD_ADDRESS, 0x0C000100)
    assert t.table_entry(bytes(raw), 0) == 0x0C000100
    assert t.entries(bytes(raw)) == []
    struct.pack_into(">I", raw, t.TABLE - t.LOAD_ADDRESS + 4, 0x0C000200)
    struct.pack_into(">I", raw, t.TABLE - t.LOAD_ADDRESS + 4 * 1023, 0x0C000300)
    assert t.entries(bytes(raw)) == [(1, 0x0C000200), (1023, 0x0C000300)]
    short = bytes(raw[: t.TABLE - t.LOAD_ADDRESS + 4 * t.SLOTS - 1])
    with pytest.raises(
        FormatError, match=f"^a {len(short)}-byte file is too short to hold the image table$"
    ):
        t.table_entry(short, 1)
    assert t.entries(short) == []
    assert t.pixel_spans(short) == []
    assert t.header_spans(short) == []
    exact = bytes(raw[: t.TABLE - t.LOAD_ADDRESS + 4 * t.SLOTS])
    assert t.table_entry(exact, 1023) == 0x0C000300
    assert t.entries(exact) == [(1, 0x0C000200), (1023, 0x0C000300)]


def test_read_image_data_at_the_start() -> None:
    raw = tft_header(3, 1, 1, 2, t.LOAD_ADDRESS)
    assert t.read_image(raw, t.LOAD_ADDRESS).data == raw[:2]


def test_read_image_data_at_the_end() -> None:
    raw = tft_header(3, 1, 1, 2, t.LOAD_ADDRESS + 20) + b"\x12\x34"
    assert t.read_image(raw, t.LOAD_ADDRESS).data == b"\x12\x34"


@pytest.mark.parametrize(("kind", "bpp"), [(12, 16), (1, 8)])
def test_pixmap_refuses_other_types(kind: int, bpp: int) -> None:
    header = t.Header(kind, 1, 1, bpp, 1, 0, 0, 0, 0 if kind == 12 else None)
    image = t.Image(0x0C001234, header, b"")
    with pytest.raises(
        FormatError, match=f"^image 0x0C001234: type {kind}, {bpp} bpp is not decoded$"
    ):
        image.pixmap()


# ------------------------------------------------------------------------------- codec


def test_raw_round_trip() -> None:
    encoded = t.encode(gradient(3, 2), t.ImageType.RAW)
    assert encoded.flags == 0
    assert encoded.key is None
    assert encoded.data == px(0, 0, 0, 7, 7, 7)
    assert t.decode(t.ImageType.RAW, 3, 2, 0, encoded.data) == gradient(3, 2)


def test_raw_refuses_the_wrong_length() -> None:
    with pytest.raises(FormatError, match=r"^raw 2 x 2 image needs 8 bytes, not 6$"):
        t.decode(t.ImageType.RAW, 2, 2, 0, bytes(6))


def test_row_tokens() -> None:
    assert row([1, 1, 1]) == bytes([0x83]) + px(1) + b"\0"
    assert row([1, 1, 2]) == bytes([3]) + px(1, 1, 2) + b"\0"
    assert (
        row([1, 2, 2, 2, 3])
        == bytes([1]) + px(1) + bytes([0x83]) + px(2) + bytes([1]) + px(3) + b"\0"
    )
    assert row([]) == b"\0"
    assert row([5] * 130) == bytes([0xFF]) + px(5) + bytes([0x83]) + px(5) + b"\0"
    assert row([5] * 129) == bytes([0xFF]) + px(5) + bytes([2]) + px(5, 5) + b"\0"
    assert row([5] * 128 + [6]) == bytes([0xFF]) + px(5) + bytes([2]) + px(5, 6) + b"\0"
    assert row([5] * 254) == bytes([0xFF]) + px(5) + bytes([0xFF]) + px(5) + b"\0"
    literal = list(range(1, 130, 1))
    assert row(literal) == bytes([127]) + px(*literal[:127]) + bytes([2]) + px(128, 129) + b"\0"


def test_keyed_row_tokens() -> None:
    assert row([MAGENTA, 1], KEY) == bytes([0x81]) + px(MAGENTA) + bytes([1]) + px(1) + b"\0"
    assert row([1, MAGENTA, MAGENTA, 2], KEY) == (
        bytes([1]) + px(1) + bytes([0x82]) + px(MAGENTA) + bytes([1]) + px(2) + b"\0"
    )
    # a key remainder after a full run joins the literal, as the stock encoder did
    assert row([MAGENTA] * 128 + [3], KEY) == (
        bytes([0xFF]) + px(MAGENTA) + bytes([2]) + px(MAGENTA, 3) + b"\0"
    )
    # without a key, magenta is just a colour
    assert row([MAGENTA, 1]) == bytes([2]) + px(MAGENTA, 1) + b"\0"


def test_rle_image_layout_and_round_trip() -> None:
    source = pixmap([[1, 1, 1], [2, 3, 4]])
    encoded = t.encode(source, t.ImageType.RLE)
    assert encoded.flags == 1
    assert (
        encoded.data == px(4, 8) + bytes([0x83]) + px(1) + b"\0" + bytes([3]) + px(2, 3, 4) + b"\0"
    )
    assert t.decode(t.ImageType.RLE, 3, 2, 1, encoded.data) == source
    keyed = t.encode(source, t.ImageType.KEYED_RLE, KEY)
    assert keyed.key == KEY
    assert keyed.type is t.ImageType.KEYED_RLE
    assert t.decode(t.ImageType.KEYED_RLE, 3, 2, 1, keyed.data) == source


def test_empty_rle_image() -> None:
    encoded = t.encode(t.Pixmap(0, 0, ()), t.ImageType.RLE)
    assert encoded.data == b""
    assert t.decode(t.ImageType.RLE, 0, 0, 1, b"") == t.Pixmap(0, 0, ())


def test_wide_offsets_when_16_bits_do_not_fit() -> None:
    noisy = pixmap([[(x * 7919 + y * 104729) & 0xFFFF for x in range(300)] for y in range(110)])
    encoded = t.encode(noisy, t.ImageType.RLE)
    assert encoded.flags == 0
    assert encoded.data[:4] == (4 * 110).to_bytes(4, "big")
    assert t.decode(t.ImageType.RLE, 300, 110, 0, encoded.data) == noisy
    fits = pixmap([[(x * 7919 + y * 104729) & 0xFFFF for x in range(300)] for y in range(100)])
    assert t.encode(fits, t.ImageType.RLE).flags == 1


def test_offsets_fit_16_bits_up_to_0xffff() -> None:
    # the last row starts at 2h + 11 + 4(h - 2) = 0xFFFF for h = 10922
    rows = [[1, 2, 3, 4, 4, 4]] + [[1] * 6] * 10921
    encoded = t.encode(pixmap(rows), t.ImageType.RLE)
    assert encoded.flags == 1
    assert encoded.data[2 * 10921 : 2 * 10922] == b"\xff\xff"
    assert t.decode(t.ImageType.RLE, 6, 10922, 1, encoded.data) == pixmap(rows)


def test_offsets_switch_exactly_at_the_16_bit_limit() -> None:
    # every row is a 1-pixel literal: 4 bytes; offsets of the last row = 2h + 4(h-1)
    def size(height: int) -> int:
        return t.encode(pixmap([[0]] * height), t.ImageType.RLE).flags

    limit = (0xFFFF + 4) // 6  # 2h + 4(h - 1) <= 0xFFFF
    assert size(limit) == 1
    assert size(limit + 1) == 0


@pytest.mark.parametrize(
    ("kind", "key"),
    [(t.ImageType.KEYED_RLE, None), (t.ImageType.RLE, KEY), (t.ImageType.RAW, KEY)],
)
def test_encode_refuses_a_wrong_key(kind: t.ImageType, key: int | None) -> None:
    with pytest.raises(PatchError, match=r"^a colour key is needed for type 10 and only for it$"):
        t.encode(gradient(1, 1), kind, key)


@pytest.mark.parametrize(
    ("data", "width", "message"),
    [
        (px(2), 1, "^row-RLE data of 2 bytes is shorter than its 2-row offset table$"),
        (px(4, 4) + bytes([0x81]) + px(1), 1, "^row 0 runs past the end of the data$"),
        (px(4, 4) + bytes([0x81]) + b"\x01", 1, "^row 0 runs past the end of the data$"),
        (px(4, 4) + bytes([2]) + px(1) + b"\x01", 2, "^row 0 runs past the end of the data$"),
        (px(4, 4) + bytes([0x81]) + px(1) + b"\0", 2, "^row 0 decodes to 1 pixels, not 2$"),
        (px(4, 8) + bytes([0x81]) + px(1) + b"\0" + b"\0", 1, "^row 1 decodes to 0 pixels, not 1$"),
    ],
)
def test_decode_refuses(data: bytes, width: int, message: str) -> None:
    with pytest.raises(FormatError, match=message):
        t.decode(t.ImageType.RLE, width, 2, 1, data)


def test_decode_32_bit_offsets_and_shared_rows() -> None:
    data = struct.pack(">II", 8, 8) + bytes([0x82]) + px(9) + b"\0"
    assert t.decode(t.ImageType.RLE, 2, 2, 0, data) == pixmap([[9, 9], [9, 9]])
    assert t.decode(t.ImageType.RLE, 2, 2, 2, data) == pixmap([[9, 9], [9, 9]])


def test_decode_short_32_bit_table() -> None:
    with pytest.raises(FormatError, match="shorter than its 2-row offset table"):
        t.decode(t.ImageType.RLE, 1, 2, 0, bytes(7))


def test_encoded_header() -> None:
    encoded = t.encode(gradient(2, 1), t.ImageType.KEYED_RLE, KEY)
    assert encoded.header(0x0C001000) == t.Header(
        10, 2, 1, 16, 1, 0, len(encoded.data), 0x0C001000, KEY
    )
    assert encoded.sha256 == hashlib.sha256(encoded.data).hexdigest()


# --------------------------------------------------------------------------- transforms


def test_row_map_with_bands() -> None:
    source = pixmap([[10 * y + x for x in range(4)] for y in range(3)])
    mapped = t.RowMap((0, 2), (t.Band(1, 3, (1, 1)),)).apply(source)
    assert mapped == pixmap([[0, 11, 12, 3], [20, 11, 12, 23]])
    assert t.RowMap((2, 2, 0)).apply(source).rows == (
        source.rows[2],
        source.rows[2],
        source.rows[0],
    )


@pytest.mark.parametrize(
    ("transform", "message"),
    [
        (t.RowMap((0, 3)), "^row-map uses row 3 of a 3-row image$"),
        (t.RowMap((0,), (t.Band(0, 1, (3,)),)), "^row-map uses row 3 of a 3-row image$"),
        (t.RowMap((0,), (t.Band(2, 5, (0,)),)), r"^row-map band 2\.\.5 is wider than 4 px$"),
        (t.Crop(1, 0, 4, 1), r"^crop 4 x 1 at \(1, 0\) leaves the 4 x 3 image$"),
        (t.Crop(0, 1, 1, 3), r"^crop 1 x 3 at \(0, 1\) leaves the 4 x 3 image$"),
    ],
)
def test_transforms_refuse_out_of_range(transform: t.Transform, message: str) -> None:
    with pytest.raises(PatchError, match=message):
        transform.apply(gradient(4, 3))


def test_row_map_band_to_the_edge() -> None:
    source = gradient(4, 2)
    assert t.RowMap((0,), (t.Band(0, 4, (1,)),)).apply(source).rows == (source.rows[1],)
    assert t.RowMap((1,)).apply(source).height == 1


def test_crop_and_recolour() -> None:
    source = pixmap([[1, 2, 3], [4, 5, 6]])
    assert t.Crop(1, 1, 2, 1).apply(source) == pixmap([[5, 6]])
    assert t.Crop(0, 0, 3, 2).apply(source) == source
    assert t.Recolour(((1, 2), (2, 1))).apply(source) == pixmap([[2, 1, 3], [4, 5, 6]])


@pytest.mark.parametrize(
    ("table", "expected"),
    [
        ({"op": "row-map", "rows": [0, 2]}, t.RowMap((0, 2))),
        (
            {
                "op": "row-map",
                "rows": [0, 1],
                "bands": [
                    {"start": 3, "end": 5, "rows": [1, 1]},
                    {"start": 0, "end": 3, "rows": [0, 0]},
                ],
            },
            t.RowMap((0, 1), (t.Band(3, 5, (1, 1)), t.Band(0, 3, (0, 0)))),
        ),
        ({"op": "row-map", "rows": [0xFFFF], "bands": []}, t.RowMap((0xFFFF,))),
        (
            {"op": "crop", "x": 0, "y": 0xFFFF, "width": 1, "height": 0xFFFF},
            t.Crop(0, 0xFFFF, 1, 0xFFFF),
        ),
        (
            {"op": "recolour", "pairs": [[0, 0xFFFF], [0xFFFF, 0]]},
            t.Recolour(((0, 0xFFFF), (0xFFFF, 0))),
        ),
    ],
)
def test_parse_transform(table: dict[str, object], expected: t.Transform) -> None:
    assert t.parse_transform(table, "w") == expected


@pytest.mark.parametrize(
    ("table", "message"),
    [
        ({"op": "spin"}, "^w: op must be row-map, crop or recolour, not 'spin'$"),
        ({"rows": [1]}, "^w: op must be row-map, crop or recolour, not None$"),
        ({"op": "row-map"}, r"^w: unknown key\(s\) \[\], missing key\(s\) \['rows'\]$"),
        (
            {"op": "row-map", "rows": [1], "x": 1},
            r"^w: unknown key\(s\) \['x'\], missing key\(s\) \[\]$",
        ),
        ({"op": "row-map", "rows": 1}, "^w: rows must be an array$"),
        (
            {"op": "row-map", "rows": []},
            "^w: rows must be a non-empty array of integers from 0 to 65535$",
        ),
        ({"op": "row-map", "rows": [0x10000]}, "^w: rows must be a non-empty array of integers"),
        ({"op": "row-map", "rows": [-1]}, "^w: rows must be a non-empty array of integers"),
        ({"op": "row-map", "rows": [True]}, "^w: rows must be a non-empty array of integers"),
        ({"op": "row-map", "rows": [1], "bands": {}}, "^w: bands must be an array$"),
        (
            {"op": "row-map", "rows": [1], "bands": [1]},
            r"^w: bands\[0\]: a band is a table \{start, end, rows\}$",
        ),
        (
            {"op": "row-map", "rows": [1], "bands": [{"start": 0, "end": 1}]},
            r"^w: bands\[0\]: unknown key\(s\) \[\], missing key\(s\) \['rows'\]$",
        ),
        (
            {"op": "row-map", "rows": [1], "bands": [{"start": 2, "end": 2, "rows": [1]}]},
            r"^w: bands\[0\]: end must be an integer from 3 to 65535$",
        ),
        (
            {"op": "row-map", "rows": [1], "bands": [{"start": 0, "end": 1, "rows": [1, 2]}]},
            r"^w: bands\[0\]: a band has 2 rows but the row map has 1$",
        ),
        (
            {
                "op": "row-map",
                "rows": [1],
                "bands": [{"start": 0, "end": 3, "rows": [1]}, {"start": 2, "end": 4, "rows": [1]}],
            },
            "^w: row-map bands overlap$",
        ),
        (
            {"op": "crop", "x": 0, "y": 0, "width": 0, "height": 1},
            "^w: width must be an integer from 1 to 65535$",
        ),
        (
            {"op": "crop", "x": -1, "y": 0, "width": 1, "height": 1},
            "^w: x must be an integer from 0 to 65535$",
        ),
        ({"op": "crop", "x": 0, "y": 0x10000, "width": 1, "height": 1}, "^w: y must be an integer"),
        (
            {"op": "crop", "x": 0, "y": 0, "width": 1, "height": 0x10000},
            "^w: height must be an integer",
        ),
        ({"op": "crop", "x": False, "y": 0, "width": 1, "height": 1}, "^w: x must be an integer"),
        ({"op": "recolour", "pairs": []}, "^w: recolour needs pairs with distinct old colours$"),
        (
            {"op": "recolour", "pairs": [[1, 2], [1, 3]]},
            "^w: recolour needs pairs with distinct old colours$",
        ),
        ({"op": "recolour", "pairs": "x"}, "^w: pairs must be an array$"),
        ({"op": "recolour", "pairs": [7]}, r"^w: pairs\[0\]: pair must be an array$"),
        (
            {"op": "recolour", "pairs": [[1]]},
            r"^w: pairs\[0\]: a pair is \[old, new\] RGB565 values$",
        ),
        ({"op": "recolour", "pairs": [[1, 2, 3]]}, r"a pair is \[old, new\]"),
        ({"op": "recolour", "pairs": [[1, "2"]]}, r"a pair is \[old, new\]"),
        ({"op": "recolour", "pairs": [[1, True]]}, r"a pair is \[old, new\]"),
        ({"op": "recolour", "pairs": [[1, 0x10000]]}, r"a pair is \[old, new\]"),
        ({"op": "recolour", "pairs": [[-1, 2]]}, r"a pair is \[old, new\]"),
        ({"op": "recolour", "pairs": [[1, 2]], "rows": 1}, r"^w: unknown key\(s\) \['rows'\]"),
        (
            {"op": "crop", "x": 0, "y": 0, "width": 1},
            r"^w: unknown key\(s\) \[\], missing key\(s\) \['height'\]$",
        ),
        (
            {"op": "row-map", "rows": [1], "bands": [{"start": -1, "end": 2, "rows": [1]}]},
            r"^w: bands\[0\]: start must be an integer from 0 to 65535$",
        ),
        (
            {"op": "row-map", "rows": [1], "bands": [{"start": 0, "end": 2, "rows": []}]},
            r"^w: bands\[0\]: rows must be a non-empty array of integers from 0 to 65535$",
        ),
    ],
)
def test_parse_transform_refuses(table: dict[str, object], message: str) -> None:
    with pytest.raises(PatchSetError, match=message):
        t.parse_transform(table, "w")


def test_derive() -> None:
    raw = loose((3, t.encode(gradient(6, 4), t.ImageType.RAW)))
    encoded = t.derive(raw, 3, [t.Crop(1, 1, 3, 2), t.RowMap((1, 0))], t.ImageType.RLE, None)
    expected = t.RowMap((1, 0)).apply(t.Crop(1, 1, 3, 2).apply(gradient(6, 4)))
    assert t.decode(t.ImageType.RLE, 3, 2, encoded.flags, encoded.data) == expected


# ---------------------------------------------------------------------------- placement


def test_place_and_block_size() -> None:
    encoded = t.encode(pixmap([[1, 2, 3]]), t.ImageType.KEYED_RLE, KEY)
    assert len(encoded.data) == 10
    assert t.block_size(encoded) == 4 + 12 + 24
    placed = t.place(encoded, 0x0C001000)
    assert (placed.cell, placed.data, placed.header, placed.end) == (
        0x0C001000,
        0x0C001004,
        0x0C001010,
        0x0C001028,
    )
    assert placed.block == (
        (0x0C001010).to_bytes(4, "big")
        + encoded.data
        + bytes(2)
        + encoded.header(0x0C001004).to_bytes()
    )
    assert len(placed.block) == t.block_size(encoded)
    aligned = t.encode(pixmap([[1, 2, 3, 4, 5]]), t.ImageType.RLE)
    assert len(aligned.data) == 14
    assert t.block_size(t.encode(pixmap([[1, 2, 3, 4, 5, 6]]), t.ImageType.RLE)) == 4 + 16 + 20


@pytest.mark.parametrize("address", [0x0C001001, 0x0C001002, 0x0C001003])
def test_place_refuses_misalignment(address: int) -> None:
    with pytest.raises(
        PatchError, match=f"^a derived image must start on a 4-byte boundary, not 0x{address:08X}$"
    ):
        t.place(t.encode(gradient(1, 1), t.ImageType.RLE), address)


def test_allocate() -> None:
    assert t.allocate([(0x101, 0x120), (0x200, 0x300)], [10, 0x14, 5, 0xEC]) == (
        0x104,
        0x200,
        0x110,
        0x214,
    )
    assert t.allocate([(0x100, 0x10C)], [12]) == (0x100,)
    assert t.allocate([], []) == ()


def test_allocate_refuses() -> None:
    with pytest.raises(
        PatchError, match=r"^no free span has room for a 13-byte block \(largest has 12\)$"
    ):
        t.allocate([(0x100, 0x104), (0x200, 0x20C)], [13])
    with pytest.raises(PatchError, match="largest has 0"):
        t.allocate([], [1])


# ------------------------------------------------------------------------------- repack

BLOCK = 0x0C020000


def frames() -> list[tuple[int, t.Encoded]]:
    return [
        (30, t.encode(gradient(9, 5), t.ImageType.RAW)),
        (31, t.encode(pixmap([[MAGENTA, 1, 1, 1]] * 3), t.ImageType.KEYED_RLE, KEY)),
        (32, t.encode(pixmap([[4] * 7] * 2), t.ImageType.RLE)),
    ]


def block_end(images: list[tuple[int, t.Encoded]]) -> int:
    raw = make_tft([(BLOCK, images)])
    last = t.table_entry(raw, images[-1][0])
    return last + t.Header.read(raw, last).length


def test_repack() -> None:
    images = frames()
    raw = make_tft([(BLOCK, images)])
    end = block_end(images)
    result = t.repack(raw, [32, 30, 31], BLOCK, end)
    assert (result.start, result.end) == (BLOCK, end)
    assert len(result.block) == end - BLOCK
    out = bytearray(raw)
    out[BLOCK - t.LOAD_ADDRESS : end - t.LOAD_ADDRESS] = result.block
    for index, header in result.slots:
        struct.pack_into(">I", out, t.TABLE - t.LOAD_ADDRESS + 4 * index, header)
    packed = bytes(out)
    assert [index for index, _ in result.slots] == [32, 30, 31]
    assert t.stock_image(packed, 32).data == images[2][1].data
    assert t.stock_image(packed, 32).header.data == BLOCK
    assert t.stock_image(packed, 30).header.type == 1
    assert t.stock_image(packed, 30).pixmap() == gradient(9, 5)
    keyed = t.stock_image(packed, 31)
    assert (keyed.header.type, keyed.header.key) == (10, KEY)
    assert keyed.data == images[1][1].data
    assert result.free_start == keyed.address + 24
    assert result.block[result.free_start - BLOCK :] == bytes(end - result.free_start)
    assert result.free_start < end


def test_repack_refuses_a_repeat() -> None:
    with pytest.raises(PatchError, match=r"^repack lists an image twice: \[30, 30\]$"):
        t.repack(bytes(TFT_SIZE), [30, 30], BLOCK, BLOCK + 4)


def test_repack_refuses_images_that_do_not_tile() -> None:
    early = BLOCK - 4
    images = frames()
    raw = make_tft([(BLOCK, images)])
    end = block_end(images)
    with pytest.raises(
        PatchError, match=f"^the images end at 0x{end:08X}, not at the block end 0x{end + 4:08X}$"
    ):
        t.repack(raw, [30, 31, 32], BLOCK, end + 4)
    with pytest.raises(
        PatchError,
        match=rf"^image 30 \(0x{t.table_entry(raw, 30):08X}\) does not continue at 0x{early:08X}",
    ):
        t.repack(raw, [30, 31, 32], early, end)
    with pytest.raises(PatchError, match=r"^image 32 .* does not continue at"):
        t.repack(raw, [30, 32], BLOCK, end)
    moved = bytearray(raw)
    header = t.table_entry(raw, 30)
    struct.pack_into(">I", moved, t.TABLE - t.LOAD_ADDRESS + 4 * 30, header + 4)
    moved[header + 4 - t.LOAD_ADDRESS : header + 24 - t.LOAD_ADDRESS] = raw[
        header - t.LOAD_ADDRESS : header + 20 - t.LOAD_ADDRESS
    ]
    with pytest.raises(PatchError, match=r"^image 30 .* does not continue at"):
        t.repack(bytes(moved), [30, 31, 32], BLOCK, end)


def test_repack_refuses_images_that_grow() -> None:
    noisy = pixmap([[(x * 7919) & 0xFFFF for x in range(4)]])
    raw = make_tft([(BLOCK, [(30, t.encode(noisy, t.ImageType.RAW))])])
    end = block_end([(30, t.encode(noisy, t.ImageType.RAW))])
    with pytest.raises(
        PatchError, match=r"^the re-encoded images need 32 bytes, more than the block's 28$"
    ):
        t.repack(raw, [30], BLOCK, end)


def test_repack_refuses_a_stray_reference() -> None:
    images = frames()
    end = block_end(images)
    raw = bytearray(make_tft([(BLOCK, images)]))
    for k, address in enumerate(
        (
            0x0C000100,
            0x0C000108,
            0x0C00010C,
            0x0C000110,
            0x0C000114,
            0x0C000118,
            0x0C00011C,
            0x0C000120,
            0x0C000124,
        )
    ):
        struct.pack_into(">I", raw, address - t.LOAD_ADDRESS, BLOCK + 4 * k)
    with pytest.raises(
        PatchError,
        match=(
            f"^9 other word\\(s\\) point into 0x{BLOCK:08X}..0x{end:08X}: 0x0C000100, 0x0C000108, "
            "0x0C00010C, 0x0C000110, 0x0C000114, 0x0C000118, 0x0C00011C, 0x0C000120$"
        ),
    ):
        t.repack(bytes(raw), [30, 31, 32], BLOCK, end)


def test_references_and_spans() -> None:
    other = t.encode(pixmap([[0x0C02, 0x0004, 0x0C02, 0x0008]]), t.ImageType.RAW)
    raw = bytearray(make_tft([(BLOCK, frames()), (TFT_LOOSE, [(5, other)])]))
    struct.pack_into(">I", raw, 0x0C000200 - t.LOAD_ADDRESS, BLOCK + 8)
    struct.pack_into(">I", raw, 0x0C000204 - t.LOAD_ADDRESS, BLOCK)
    struct.pack_into(">I", raw, 0x0C000208 - t.LOAD_ADDRESS, BLOCK - 1)
    struct.pack_into(">I", raw, 0x0C000210 - t.LOAD_ADDRESS, BLOCK + 0x10)
    # an empty image and a type the census ignores
    struct.pack_into(">I", raw, t.TABLE - t.LOAD_ADDRESS + 4 * 6, 0x0C000300)
    raw[0x300:0x314] = tft_header(1, 0, 0, 0, 0)
    struct.pack_into(">I", raw, t.TABLE - t.LOAD_ADDRESS + 4 * 7, 0x0C000320)
    raw[0x320:0x334] = tft_header(26, 1, 1, 0x100, 0x0C000000)
    image = bytes(raw)
    spans = t.pixel_spans(image)
    assert (TFT_LOOSE, TFT_LOOSE + 8) in spans
    assert all(start != 0x0C000000 for start, _ in spans)
    assert len(spans) == 4
    found = t.references(image, BLOCK, BLOCK + 0x10, allowed=[0x0C000204])
    table_hits = [t.TABLE + 4 * i for i in (30,)]
    assert 0x0C000200 in found
    assert 0x0C000204 not in found
    assert 0x0C000208 not in found
    assert 0x0C000210 not in found
    assert TFT_LOOSE not in found  # inside pixel data of image 5
    assert all(word not in found for word in table_hits)
    headers = t.header_spans(image)
    assert (0x0C000300, 0x0C000314) in headers
    assert (t.table_entry(image, 31), t.table_entry(image, 31) + 24) in headers
    assert headers == sorted(headers)
    assert len(headers) == 6


def test_repack_follows_address_order_not_index_order() -> None:
    images = [
        (32, t.encode(pixmap([[4] * 7] * 2), t.ImageType.RLE)),
        (30, t.encode(gradient(9, 5), t.ImageType.RAW)),
    ]
    raw = make_tft([(BLOCK, images)])
    result = t.repack(raw, [30, 32], BLOCK, block_end(images))
    assert [index for index, _ in result.slots] == [30, 32]


def test_repack_that_frees_nothing() -> None:
    images = [(33, t.encode(pixmap([[4] * 7] * 2), t.ImageType.RLE))]
    raw = make_tft([(BLOCK, images)])
    end = block_end(images)
    result = t.repack(raw, [33], BLOCK, end)
    assert result.free_start == end
    assert result.block == raw[BLOCK - t.LOAD_ADDRESS : end - t.LOAD_ADDRESS]


def test_references_at_edges() -> None:
    raw = bytearray(make_tft([(BLOCK, frames())]))
    struct.pack_into(">I", raw, t.TABLE - t.LOAD_ADDRESS + 4 * 8, 0x0C000400)
    raw[0x400:0x414] = tft_header(3, 2, 2, 8, 0x0C000500)
    struct.pack_into(">I", raw, 0x504, BLOCK)  # inside image 8's pixels
    struct.pack_into(">I", raw, 0x508, BLOCK)  # just after them
    struct.pack_into(">I", raw, 0x602, BLOCK)  # not aligned
    struct.pack_into(">I", raw, len(raw) - 4, BLOCK)  # the last word
    found = t.references(bytes(raw), BLOCK, BLOCK + 1)
    assert 0x0C000508 in found
    assert 0x0C000504 not in found
    assert 0x0C000602 not in found
    assert 0x0C000600 not in found
    assert t.LOAD_ADDRESS + len(raw) - 4 in found


def test_references_before_the_first_span() -> None:
    raw = bytearray(make_tft([(BLOCK, frames())]))
    struct.pack_into(">I", raw, 8, BLOCK)
    assert 0x0C000008 in t.references(bytes(raw), BLOCK, BLOCK + 1)
