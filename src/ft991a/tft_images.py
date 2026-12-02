"""TFT V02-00 images: the image table, the codecs for types 1, 3 and 10, and derived images.

The facts this module relies on are in ``analysis/tft/images.md`` (all tagged verified):

* a table of 1024 big-endian header addresses at :data:`TABLE` (§1);
* a 20-byte header (types 1 and 3) or 24-byte header with an 0x00RRGGBB colour key (type 10),
  laid out as data, zero padding to 4 bytes, then the header (§2);
* the row-RLE format read by the decoder at 0x0C068B94: a big-endian row-offset table, then
  rows of tokens (``0`` ends a row, ``0x80 | n`` is a run of one pixel, ``n`` is ``n`` literal
  pixels) (§3), and the rule the stock encoder used, which :func:`encode` reproduces byte for
  byte on every stock type-1 and type-10 image (§4).

On top of the codec sit the pieces derived-image patch records need. Compacted Yaesu artwork
must never be committed, so a patch set commits only a recipe: a source image index, a list of
parameterised :data:`Transform` steps and the SHA-256 of the result. The build re-derives the
bytes from the user's stock file:

* :func:`derive` decodes the source, applies the transforms and encodes the result;
* :func:`place` lays a derived image out as a pointer cell, the data and its header (the draw
  routine 0x0C025A00 takes a pointer to a cell holding a header address, so code can draw a
  derived image through its cell without using a table slot);
* :func:`repack` re-encodes stock images that tile a block (for example the raw frames 825 to
  832 in :data:`FRAME_BLOCK`) as row-RLE, which keeps their pixels and frees the rest of the
  block, after a census shows nothing else points into it;
* :func:`allocate` fits derived images into freed space, first fit, in order.

Nothing here touches files: every function takes and returns bytes.
"""

from __future__ import annotations

import bisect
import hashlib
import itertools
import struct
from dataclasses import dataclass
from enum import IntEnum
from typing import TYPE_CHECKING, Final

from ft991a.errors import FormatError, PatchError, PatchSetError

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

#: CPU address of the first byte of the TFT file.
LOAD_ADDRESS: Final = 0x0C000000
#: The image table: :data:`SLOTS` big-endian header addresses (``analysis/tft/images.md`` §1).
TABLE: Final = 0x0C0F34F8
SLOTS: Final = 1024
#: The block that stock images 825 to 832 (raw 316 x 61 frames) tile exactly (§5).
FRAME_BLOCK: Final = (0x0C098A20, 0x0C0E3F80)
FRAME_IMAGES: Final = tuple(range(825, 833))
#: The colour key of most stock type-10 images, 0x00RRGGBB (0xF81F in RGB565).
DEFAULT_KEY: Final = 0x00FF00FF
#: Largest 0x00RRGGBB colour key.
MAX_KEY: Final = 0xFFFFFF
#: Bits per pixel in every stock header: RGB565.
BPP: Final = 16
#: Longest run or literal one token can hold.
MAX_COUNT: Final = 0x7F
CELL: Final = 4
_RUN: Final = 0x80
_MIN_RUN: Final = 3
_PIXEL: Final = 2
_SHORT_HEADER: Final = 20
_KEYED_HEADER: Final = 24
#: Header types whose +12 size and +16 data fields describe pixel data (§2).
_DATA_TYPES: Final = frozenset({1, 3, 10, 12})
_KEYED_TYPES: Final = frozenset({10, 12})
_WIDE_OFFSETS: Final = 1  # flags bit 0: 16-bit row offsets
_U16: Final = 0xFFFF


class ImageType(IntEnum):
    """The header types this module can decode and encode."""

    RLE = 1
    RAW = 3
    KEYED_RLE = 10


#: Names used for :class:`ImageType` in patch sets.
ENCODINGS: Final = {
    "rle": ImageType.RLE,
    "keyed-rle": ImageType.KEYED_RLE,
    "raw": ImageType.RAW,
}


def rgb565(rgb: int) -> int:
    """The RGB565 pixel for an 0x00RRGGBB colour (keeps the top 5, 6 and 5 bits)."""
    red, green, blue = (rgb >> 16) & 0xFF, (rgb >> 8) & 0xFF, rgb & 0xFF
    return (red >> 3) << 11 | (green >> 2) << 5 | blue >> 3


def _align(value: int) -> int:
    return (value + 3) & ~3


_U16_BE: Final = struct.Struct(">H")
_U32_BE: Final = struct.Struct(">I")
_HEADER_BE: Final = struct.Struct(">6HII")
#: One past the last byte of the image table, as a file offset.
_TABLE_END: Final = TABLE - LOAD_ADDRESS + 4 * SLOTS


def _u16(raw: bytes, offset: int) -> int:
    value: int = _U16_BE.unpack_from(raw, offset)[0]
    return value


def _u32(raw: bytes, offset: int) -> int:
    value: int = _U32_BE.unpack_from(raw, offset)[0]
    return value


def _pack16(values: Iterable[int]) -> bytes:
    return b"".join(_U16_BE.pack(value) for value in values)


@dataclass(frozen=True, slots=True)
class Pixmap:
    """A decoded image: ``height`` rows of ``width`` RGB565 pixels."""

    width: int
    height: int
    rows: tuple[tuple[int, ...], ...]

    def __post_init__(self) -> None:
        """Refuse inconsistent sizes and values that are not 16-bit pixels."""
        if not (0 <= self.width <= _U16 and 0 <= self.height <= _U16):
            msg = f"image size {self.width} x {self.height} does not fit 16 bits"
            raise ValueError(msg)
        if len(self.rows) != self.height or any(len(row) != self.width for row in self.rows):
            msg = f"pixel rows do not match {self.width} x {self.height}"
            raise ValueError(msg)
        if any(not 0 <= pixel <= _U16 for row in self.rows for pixel in row):
            msg = "a pixel is not a 16-bit RGB565 value"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class Header:
    """An image header (``analysis/tft/images.md`` §2); ``key`` is set for types 10 and 12."""

    type: int
    width: int
    height: int
    bpp: int
    flags: int
    reserved: int
    size: int
    data: int
    key: int | None = None

    @property
    def length(self) -> int:
        """Bytes the header occupies: 24 with a colour key, else 20."""
        return _SHORT_HEADER if self.key is None else _KEYED_HEADER

    @classmethod
    def read(cls, image: bytes, address: int) -> Header:
        """Read the header at CPU ``address`` of the TFT file ``image``.

        Raises:
            FormatError: the header does not lie inside the image.
        """
        offset = address - LOAD_ADDRESS
        if offset < 0 or offset + _SHORT_HEADER > len(image):
            msg = f"no image header fits at 0x{address:08X}"
            raise FormatError(msg)
        kind, width, height, bpp, flags, reserved = (_u16(image, offset + 2 * k) for k in range(6))
        key = None
        if kind in _KEYED_TYPES:
            if offset + _KEYED_HEADER > len(image):
                msg = f"no keyed image header fits at 0x{address:08X}"
                raise FormatError(msg)
            key = _u32(image, offset + _SHORT_HEADER)
        size, data = _u32(image, offset + 12), _u32(image, offset + 16)
        return cls(kind, width, height, bpp, flags, reserved, size, data, key)

    def to_bytes(self) -> bytes:
        """The header as the firmware stores it."""
        out = _HEADER_BE.pack(
            self.type,
            self.width,
            self.height,
            self.bpp,
            self.flags,
            self.reserved,
            self.size,
            self.data,
        )
        return out if self.key is None else out + _U32_BE.pack(self.key)


@dataclass(frozen=True, slots=True)
class Image:
    """A stock image: the header at ``address`` and the pixel data it points to."""

    address: int
    header: Header
    data: bytes

    @property
    def sha256(self) -> str:
        """SHA-256 of the pixel data: the only form of an image a patch set may commit."""
        return hashlib.sha256(self.data).hexdigest()

    def pixmap(self) -> Pixmap:
        """Decode the pixel data.

        Raises:
            FormatError: the type is not 1, 3 or 10, or the data does not decode.
        """
        header = self.header
        if header.type not in tuple(ImageType) or header.bpp != BPP:
            msg = f"image 0x{self.address:08X}: type {header.type}, {header.bpp} bpp is not decoded"
            raise FormatError(msg)
        return decode(ImageType(header.type), header.width, header.height, header.flags, self.data)


def table_entry(image: bytes, index: int) -> int:
    """The header address in table slot ``index`` (0 for an empty slot).

    Raises:
        PatchError: ``index`` is outside the table.
        FormatError: the file is too short to hold the table.
    """
    if not 0 <= index < SLOTS:
        msg = f"image index {index} is outside the table (0 to {SLOTS - 1})"
        raise PatchError(msg)
    if len(image) < _TABLE_END:
        msg = f"a {len(image)}-byte file is too short to hold the image table"
        raise FormatError(msg)
    return _u32(image, TABLE - LOAD_ADDRESS + 4 * index)


def entries(image: bytes) -> list[tuple[int, int]]:
    """``(index, header address)`` for every used slot but 0 (which the lookup treats as NULL).

    A file too short to hold the table has none.
    """
    if len(image) < _TABLE_END:
        return []
    return [(index, address) for index in range(1, SLOTS) if (address := table_entry(image, index))]


def read_image(image: bytes, address: int) -> Image:
    """Read the header at ``address`` and its pixel data.

    Raises:
        FormatError: the header or its data does not lie inside the image.
    """
    header = Header.read(image, address)
    offset = header.data - LOAD_ADDRESS
    if header.size and (offset < 0 or offset + header.size > len(image)):
        msg = f"image 0x{address:08X}: data 0x{header.data:08X}+{header.size} is outside the file"
        raise FormatError(msg)
    return Image(address, header, image[offset : offset + header.size])


def stock_image(image: bytes, index: int) -> Image:
    """The image in table slot ``index``.

    Raises:
        PatchError: the index is outside the table or the slot is empty.
        FormatError: the header or data does not lie inside the image.
    """
    address = table_entry(image, index)
    if address == 0:
        msg = f"image {index} is an empty table slot"
        raise PatchError(msg)
    return read_image(image, address)


# --------------------------------------------------------------------------------- codec


def decode(kind: ImageType, width: int, height: int, flags: int, data: bytes) -> Pixmap:
    """Decode pixel ``data`` of type ``kind`` (row-RLE for 1 and 10, raw for 3).

    Raises:
        FormatError: the data is truncated, has bytes left over (raw), or a row does not
            decode to exactly ``width`` pixels.
    """
    if kind is ImageType.RAW:
        if len(data) != _PIXEL * width * height:
            need = _PIXEL * width * height
            msg = f"raw {width} x {height} image needs {need} bytes, not {len(data)}"
            raise FormatError(msg)
        pixels = struct.unpack(f">{width * height}H", data)
        rows = tuple(tuple(pixels[r * width : (r + 1) * width]) for r in range(height))
        return Pixmap(width, height, rows)
    step = 2 if flags & _WIDE_OFFSETS else 4
    if len(data) < step * height:
        msg = f"row-RLE data of {len(data)} bytes is shorter than its {height}-row offset table"
        raise FormatError(msg)
    read = _u16 if step == 2 else _u32  # noqa: PLR2004 (2 bytes per 16-bit offset)
    rows = tuple(_decode_row(data, read(data, step * r), width, r) for r in range(height))
    return Pixmap(width, height, rows)


def _decode_row(data: bytes, offset: int, width: int, row: int) -> tuple[int, ...]:
    pixels: list[int] = []
    try:
        while token := data[offset]:
            count = token & MAX_COUNT
            if token & _RUN:
                pixels += [_u16(data, offset + 1)] * count
                offset += 1 + _PIXEL
            else:
                pixels += [_u16(data, offset + 1 + _PIXEL * k) for k in range(count)]
                offset += 1 + _PIXEL * count
    except (IndexError, struct.error) as exc:
        msg = f"row {row} runs past the end of the data"
        raise FormatError(msg) from exc
    if len(pixels) != width:
        msg = f"row {row} decodes to {len(pixels)} pixels, not {width}"
        raise FormatError(msg)
    return tuple(pixels)


@dataclass(frozen=True, slots=True)
class Encoded:
    """Encoded pixel data and the header fields that describe it."""

    type: ImageType
    width: int
    height: int
    flags: int
    data: bytes
    key: int | None

    @property
    def sha256(self) -> str:
        """SHA-256 of the encoded data."""
        return hashlib.sha256(self.data).hexdigest()

    def header(self, data_address: int) -> Header:
        """The header for this data placed at ``data_address``."""
        size = len(self.data)
        return Header(
            self.type, self.width, self.height, BPP, self.flags, 0, size, data_address, self.key
        )


def encode(pixmap: Pixmap, kind: ImageType, key: int | None = None) -> Encoded:
    """Encode ``pixmap`` the way the stock encoder did (``analysis/tft/images.md`` §4).

    ``key`` (0x00RRGGBB) is required for type 10 and refused otherwise. Row-RLE data uses
    16-bit row offsets when they fit and 32-bit offsets (flags bit 0 clear) when they do not.

    Raises:
        PatchError: ``key`` is missing for type 10 or given for another type.
    """
    if (key is None) is (kind is ImageType.KEYED_RLE):
        msg = f"a colour key is needed for type {ImageType.KEYED_RLE} and only for it"
        raise PatchError(msg)
    if kind is ImageType.RAW:
        data = _pack16(p for row in pixmap.rows for p in row)
        return Encoded(kind, pixmap.width, pixmap.height, 0, data, None)
    key_pixel = None if key is None else rgb565(key)
    rows = [_encode_row(row, key_pixel) for row in pixmap.rows]
    flags, step = _WIDE_OFFSETS, 2
    if 2 * pixmap.height + sum(len(row) for row in rows[:-1]) > _U16:
        flags, step = 0, 4
    offsets = itertools.accumulate((len(row) for row in rows[:-1]), initial=step * pixmap.height)
    packer = _U16_BE if step == 2 else _U32_BE  # noqa: PLR2004 (2 bytes per 16-bit offset)
    table = b"".join(packer.pack(offset) for offset in offsets) if rows else b""
    return Encoded(kind, pixmap.width, pixmap.height, flags, table + b"".join(rows), key)


def _encode_row(row: Sequence[int], key_pixel: int | None) -> bytes:
    out = bytearray()
    literal: list[int] = []

    def flush() -> None:
        for start in range(0, len(literal), MAX_COUNT):
            chunk = literal[start : start + MAX_COUNT]
            out.append(len(chunk))
            out.extend(_pack16(chunk))
        literal.clear()

    for pixel, group in itertools.groupby(row):
        count = total = len(list(group))
        # Runs while 3 or more remain; a key-coloured group always starts with a run.
        while count >= _MIN_RUN or (count == total and pixel == key_pixel):
            flush()
            take = min(count, MAX_COUNT)
            out.append(_RUN | take)
            out.extend(_U16_BE.pack(pixel))
            count -= take
        literal.extend([pixel] * count)
    flush()
    out.append(0)
    return bytes(out)


# ---------------------------------------------------------------------------- transforms


@dataclass(frozen=True, slots=True)
class Band:
    """Columns ``start`` up to ``end`` that take their rows from ``rows``."""

    start: int
    end: int
    rows: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class RowMap:
    """Output row ``i`` is source row ``rows[i]``; columns in a band use the band's rows.

    Dropping, repeating and reordering rows are all row maps. Bands let one part of an image
    (say a label column) keep different rows from the rest; every band has as many rows as
    ``rows``.
    """

    rows: tuple[int, ...]
    bands: tuple[Band, ...] = ()

    def apply(self, source: Pixmap) -> Pixmap:
        """Map the rows of ``source``.

        Raises:
            PatchError: a row or band column lies outside ``source``.
        """
        for band in self.bands:
            if band.end > source.width:
                msg = f"row-map band {band.start}..{band.end} is wider than {source.width} px"
                raise PatchError(msg)
        used = (*self.rows, *(r for band in self.bands for r in band.rows))
        if any(r >= source.height for r in used):
            msg = f"row-map uses row {max(used)} of a {source.height}-row image"
            raise PatchError(msg)
        column_rows = [self.rows] * source.width
        for band in self.bands:
            column_rows[band.start : band.end] = [band.rows] * (band.end - band.start)
        rows = tuple(
            tuple(source.rows[rows[i]][x] for x, rows in enumerate(column_rows))
            for i in range(len(self.rows))
        )
        return Pixmap(source.width, len(self.rows), rows)


@dataclass(frozen=True, slots=True)
class Crop:
    """The ``width`` x ``height`` rectangle whose top-left pixel is (``x``, ``y``)."""

    x: int
    y: int
    width: int
    height: int

    def apply(self, source: Pixmap) -> Pixmap:
        """Cut the rectangle out of ``source``.

        Raises:
            PatchError: the rectangle does not lie inside ``source``.
        """
        if self.x + self.width > source.width or self.y + self.height > source.height:
            msg = (
                f"crop {self.width} x {self.height} at ({self.x}, {self.y}) leaves the "
                f"{source.width} x {source.height} image"
            )
            raise PatchError(msg)
        rows = source.rows[self.y : self.y + self.height]
        return Pixmap(self.width, self.height, tuple(r[self.x : self.x + self.width] for r in rows))


@dataclass(frozen=True, slots=True)
class Recolour:
    """Replace each RGB565 pixel ``old`` by ``new`` for every ``(old, new)`` pair."""

    pairs: tuple[tuple[int, int], ...]

    def apply(self, source: Pixmap) -> Pixmap:
        """Recolour ``source`` (all pairs at once, so swaps work)."""
        table = dict(self.pairs)
        rows = tuple(tuple(table.get(p, p) for p in row) for row in source.rows)
        return Pixmap(source.width, source.height, rows)


Transform = RowMap | Crop | Recolour


def parse_transform(table: dict[str, object], where: str) -> Transform:
    """Parse one ``transforms`` table of an ``[[image]]`` patch record.

    The forms are ``{op = "row-map", rows = [...], bands = [{start, end, rows}]}`` (bands
    optional), ``{op = "crop", x, y, width, height}`` and
    ``{op = "recolour", pairs = [[old, new], ...]}``, with RGB565 pixel values.

    Raises:
        PatchSetError: unknown or missing keys, wrong types or values out of range.
    """
    op = table.get("op")
    if op == "row-map":
        _keys(table, {"op", "rows"}, {"bands"}, where)
        rows = _counts(table, "rows", where, _U16)
        bands = tuple(
            _band(band, len(rows), f"{where}: bands[{index}]")
            for index, band in enumerate(_list(table.get("bands", []), "bands", where))
        )
        if any(a.end > b.start for a, b in itertools.pairwise(sorted(bands, key=_start))):
            msg = f"{where}: row-map bands overlap"
            raise PatchSetError(msg)
        return RowMap(rows, bands)
    if op == "crop":
        _keys(table, {"op", "x", "y", "width", "height"}, set(), where)
        x, y = (_number(table, name, where, 0, _U16) for name in ("x", "y"))
        width, height = (_number(table, name, where, 1, _U16) for name in ("width", "height"))
        return Crop(x, y, width, height)
    if op == "recolour":
        _keys(table, {"op", "pairs"}, set(), where)
        pairs = tuple(
            _pair(pair, f"{where}: pairs[{index}]")
            for index, pair in enumerate(_list(table["pairs"], "pairs", where))
        )
        if not pairs or len({old for old, _ in pairs}) != len(pairs):
            msg = f"{where}: recolour needs pairs with distinct old colours"
            raise PatchSetError(msg)
        return Recolour(pairs)
    msg = f"{where}: op must be row-map, crop or recolour, not {op!r}"
    raise PatchSetError(msg)


def _start(band: Band) -> int:
    return band.start


def _band(value: object, height: int, where: str) -> Band:
    if not isinstance(value, dict):
        msg = f"{where}: a band is a table {{start, end, rows}}"
        raise PatchSetError(msg)
    _keys(value, {"start", "end", "rows"}, set(), where)
    start = _number(value, "start", where, 0, _U16)
    end = _number(value, "end", where, start + 1, _U16)
    rows = _counts(value, "rows", where, _U16)
    if len(rows) != height:
        msg = f"{where}: a band has {len(rows)} rows but the row map has {height}"
        raise PatchSetError(msg)
    return Band(start, end, rows)


def _pair(value: object, where: str) -> tuple[int, int]:
    pair = [p for p in _list(value, "pair", where) if isinstance(p, int) and _is_int(p)]
    if len(pair) != 2 or len(_list(value, "pair", where)) != 2 or max(pair) > _U16 or min(pair) < 0:  # noqa: PLR2004
        msg = f"{where}: a pair is [old, new] RGB565 values"
        raise PatchSetError(msg)
    return pair[0], pair[1]


def _keys(table: dict[str, object], required: set[str], optional: set[str], where: str) -> None:
    unknown = sorted(set(table) - required - optional)
    missing = sorted(required - set(table))
    if unknown or missing:
        msg = f"{where}: unknown key(s) {unknown}, missing key(s) {missing}"
        raise PatchSetError(msg)


def _list(value: object, name: str, where: str) -> list[object]:
    if not isinstance(value, list):
        msg = f"{where}: {name} must be an array"
        raise PatchSetError(msg)
    return value


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _number(table: dict[str, object], name: str, where: str, low: int, high: int) -> int:
    value = table[name]
    if not _is_int(value) or not low <= value <= high:  # type: ignore[operator]
        msg = f"{where}: {name} must be an integer from {low} to {high}"
        raise PatchSetError(msg)
    return value  # type: ignore[return-value]


def _counts(table: dict[str, object], name: str, where: str, high: int) -> tuple[int, ...]:
    values = _list(table[name], name, where)
    if not values or not all(_is_int(v) and 0 <= v <= high for v in values):  # type: ignore[operator]
        msg = f"{where}: {name} must be a non-empty array of integers from 0 to {high}"
        raise PatchSetError(msg)
    return tuple(values)  # type: ignore[arg-type]


def derive(
    base: bytes,
    source: int,
    transforms: Sequence[Transform],
    kind: ImageType,
    key: int | None,
) -> Encoded:
    """Decode stock image ``source`` from ``base``, apply ``transforms`` in order, encode.

    Raises:
        PatchError: the source slot is empty or a transform does not fit the image.
        FormatError: the source cannot be decoded.
    """
    pixmap = stock_image(base, source).pixmap()
    for transform in transforms:
        pixmap = transform.apply(pixmap)
    return encode(pixmap, kind, key)


# ------------------------------------------------------------------------ placement


@dataclass(frozen=True, slots=True)
class Placed:
    """A derived image laid out at ``cell``: the cell, the data, padding, then the header."""

    cell: int
    data: int
    header: int
    block: bytes

    @property
    def end(self) -> int:
        """One past the last byte of the block."""
        return self.cell + len(self.block)


def block_size(encoded: Encoded) -> int:
    """Bytes :func:`place` needs for ``encoded``."""
    header = _KEYED_HEADER if encoded.key is not None else _SHORT_HEADER
    return CELL + _align(len(encoded.data)) + header


def place(encoded: Encoded, address: int) -> Placed:
    """Lay ``encoded`` out at ``address`` (4-byte aligned): cell, data, padding, header.

    The 4-byte cell holds the header address, so ``address`` can be passed to the draw
    routine 0x0C025A00 directly.

    Raises:
        PatchError: ``address`` is not 4-byte aligned.
    """
    if address % 4:
        msg = f"a derived image must start on a 4-byte boundary, not 0x{address:08X}"
        raise PatchError(msg)
    data = address + CELL
    header = data + _align(len(encoded.data))
    padding = bytes(header - data - len(encoded.data))
    block = _U32_BE.pack(header) + encoded.data + padding + encoded.header(data).to_bytes()
    return Placed(address, data, header, block)


def allocate(free: Sequence[tuple[int, int]], sizes: Iterable[int]) -> tuple[int, ...]:
    """First-fit addresses for blocks of ``sizes`` bytes in the ``(start, end)`` spans ``free``.

    Each block goes, in order, at the 4-byte-aligned cursor of the first span with room;
    the cursor then moves past it. The result depends only on the inputs.

    Raises:
        PatchError: a block fits in no span.
    """
    cursors = [[_align(start), end] for start, end in free]
    addresses = []
    for size in sizes:
        span = next((c for c in cursors if c[0] + size <= c[1]), None)
        if span is None:
            room = max((end - start for start, end in cursors), default=0)
            msg = f"no free span has room for a {size}-byte block (largest has {room})"
            raise PatchError(msg)
        addresses.append(span[0])
        span[0] = _align(span[0] + size)
    return tuple(addresses)


# --------------------------------------------------------------------------- repack


@dataclass(frozen=True, slots=True)
class Repacked:
    """Stock images re-encoded into the start of their block.

    ``block`` is the new content of ``start`` up to ``end``: the packed images, then zeros
    from ``free_start`` (the freed space). ``slots`` maps each image index to its new header.
    """

    start: int
    end: int
    free_start: int
    block: bytes
    slots: tuple[tuple[int, int], ...]


def repack(base: bytes, indices: Sequence[int], start: int, end: int) -> Repacked:
    """Re-encode stock images ``indices``, which must tile ``start..end``, as row-RLE.

    Raw (type 3) and type-1 images become type 1 (opaque row-RLE); type-10 images stay type
    10 with their key. Each keeps its pixels. They are packed in the order given, from
    ``start``; the rest of the block is zeroed.

    Raises:
        PatchError: an index is repeated or empty, the images do not tile the block exactly,
            re-encoding them would not fit in it, or a word outside image pixel data other
            than their table entries and data pointers points into the block.
        FormatError: an image cannot be decoded.
    """
    if len(set(indices)) != len(indices):
        msg = f"repack lists an image twice: {sorted(indices)}"
        raise PatchError(msg)
    images = [(index, stock_image(base, index)) for index in indices]
    cursor = start
    for index, image in sorted(images, key=lambda pair: pair[1].header.data):
        if image.header.data != cursor or image.address != _align(cursor + image.header.size):
            msg = f"image {index} (0x{image.address:08X}) does not continue at 0x{cursor:08X}"
            raise PatchError(msg)
        cursor = image.address + image.header.length
    if cursor != end:
        msg = f"the images end at 0x{cursor:08X}, not at the block end 0x{end:08X}"
        raise PatchError(msg)
    allowed = {TABLE + 4 * index for index in indices}
    allowed |= {image.address + 16 for _, image in images}
    stray = references(base, start, end, allowed)
    if stray:
        listed = ", ".join(f"0x{word:08X}" for word in stray[:8])
        msg = f"{len(stray)} other word(s) point into 0x{start:08X}..0x{end:08X}: {listed}"
        raise PatchError(msg)
    out = bytearray()
    slots = []
    for index, image in images:
        keyed = image.header.type == ImageType.KEYED_RLE
        kind = ImageType.KEYED_RLE if keyed else ImageType.RLE
        # Only keyed headers carry a key (type 12 is refused by pixmap()).
        encoded = encode(image.pixmap(), kind, image.header.key)
        data = start + len(out)
        out += encoded.data + bytes(_align(len(encoded.data)) - len(encoded.data))
        slots.append((index, start + len(out)))
        out += encoded.header(data).to_bytes()
    free_start = start + len(out)
    if free_start > end:
        msg = f"the re-encoded images need {len(out)} bytes, more than the block's {end - start}"
        raise PatchError(msg)
    return Repacked(start, end, free_start, bytes(out) + bytes(end - free_start), tuple(slots))


def pixel_spans(image: bytes) -> list[tuple[int, int]]:
    """Sorted ``(start, end)`` pixel-data spans of every table image with a data field."""
    spans = []
    for _, address in entries(image):
        header = Header.read(image, address)
        if header.type in _DATA_TYPES and header.size:
            spans.append((header.data, header.data + header.size))
    return sorted(spans)


def header_spans(image: bytes) -> list[tuple[int, int]]:
    """Sorted ``(start, end)`` spans of every header in the table."""
    return sorted((a, a + Header.read(image, a).length) for _, a in entries(image))


def references(image: bytes, start: int, end: int, allowed: Iterable[int] = ()) -> list[int]:
    """Aligned 32-bit words outside image pixel data whose value lies in ``start..end``.

    Words at ``allowed`` addresses are skipped. Pixel data is skipped because it is pixels,
    not pointers (``analysis/tft/images.md`` §5). Code reaches an address through such a word
    (a literal or a pointer), so this finds every static reference; it cannot see an address
    computed at run time.
    """
    spans = pixel_spans(image)
    starts = [span[0] for span in spans]
    skip = set(allowed)
    found = []
    for offset in range(0, len(image) - 3, 4):
        value = _u32(image, offset)
        word = LOAD_ADDRESS + offset
        if not start <= value < end or word in skip:
            continue
        k = bisect.bisect_right(starts, word) - 1
        if k < 0 or not word < spans[k][1]:
            found.append(word)
    return found
