"""Builders for synthetic firmware files, so unit tests never need real Yaesu images."""

from __future__ import annotations

import struct
from typing import TYPE_CHECKING

from ft991a import sfl, srec, tft_images
from ft991a.main_fw import MainFirmware

if TYPE_CHECKING:
    from collections.abc import Sequence

SYNTHETIC_PREAMBLE: tuple[bytes, ...] = (
    b"; ******************************************",
    b"; ** [FILENAME]     TEST.SFL              **",
    b"; ** [CHECK SUM]    00000000(00000-5FFFF) **",
    b"; ******************************************",
    b"",
)


def make_sfl(chunks: list[tuple[int, bytes]], *, kind: str = "2") -> bytes:
    """Build a synthetic .SFL file whose header checksum is correct for ``chunks``."""
    records = [srec.Record("0", 0, b"HEW     mot")]
    records += [srec.Record(kind, address, data) for address, data in chunks]
    records.append(srec.Record("9" if kind == "1" else "8", 0, b""))
    lines = tuple(srec.format_record(r) for r in records)
    draft = sfl.encode(sfl.SflFile(SYNTHETIC_PREAMBLE, lines))
    return MainFirmware.from_bytes(draft, verify_checksum=False).to_bytes()


def seal_dat(body: bytes) -> bytes:
    """Prefix ``body`` (entry point onwards) with a correct size and checksum header."""
    return struct.pack("<II", 8 + len(body), sum(body) & 0xFFFFFFFF) + body


def make_dat(entry: int, sections: list[tuple[int, bytes]]) -> bytes:
    """Build a synthetic DSP .dat container with correct size and checksum."""
    body = struct.pack("<I", entry)
    for address, data in sections:
        body += struct.pack("<II", len(data), address) + data
    return seal_dat(body + b"\x00\x00\x00\x00")


SHA_A = "a" * 64


def patch_set_toml(  # noqa: PLR0913 - keyword-only knobs for test data
    *,
    base: str = SHA_A,
    target: str = "dsp",
    name: str = "test-set",
    regions: list[tuple[int, int]] | None = None,
    entries: list[tuple[int, str, str]] | None = None,
    evidence: str = "notes/N.md#verified-section",
    sections: Sequence[tuple[int, str, int | None]] = (),
    reserves: Sequence[tuple[int, int]] = (),
    extra: str = "",
) -> bytes:
    """Build patch-set TOML.

    ``regions`` are ``(start, size)``, ``entries`` ``(address, old, new)`` and ``sections``
    ``(address, data, extends)``, ``reserves`` ``(address, size)``. An empty ``entries``
    list omits ``[[patch]]``.
    """
    lines = [
        "format = 1",
        f'name = "{name}"',
        'description = "A synthetic patch set."',
        f'target = "{target}"',
        f'base = "{base}"',
    ]
    for start, size in regions if regions is not None else [(0x1000, 0x10)]:
        lines += [
            "[[region]]",
            f'name = "r{start:x}"',
            f"start = {start}",
            f"size = {size}",
            f'evidence = "{evidence}"',
        ]
    for address, old, new in entries if entries is not None else [(0x1004, "0102", "0a0b")]:
        lines += [
            "[[patch]]",
            f"address = {address}",
            f'expected = "{old}"',
            f'replacement = "{new}"',
            'reason = "test"',
            f'evidence = "{evidence}"',
        ]
    for address, data, extends in sections:
        lines += ["[[section]]", f"address = {address}", f'data = "{data}"']
        lines += [] if extends is None else [f"extends = {extends}"]
        lines += ['reason = "new code"', f'evidence = "{evidence}"']
    for address, size in reserves:
        lines += ["[[reserve]]", f"address = {address}", f"size = {size}"]
        lines += ['reason = "state"', f'evidence = "{evidence}"']
    return ("\n".join(lines) + "\n" + extra).encode()


#: A synthetic TFT file just long enough to hold the image table.
TFT_SIZE = tft_images.TABLE + 4 * tft_images.SLOTS - tft_images.LOAD_ADDRESS + 0x100
#: Where :func:`make_tft` puts images that are not in a block.
TFT_LOOSE = 0x0C010000


def tft_header(  # noqa: PLR0913, PLR0917 - one argument per header field
    kind: int, width: int, height: int, size: int, data: int, key: int | None = None, flags: int = 1
) -> bytes:
    """A TFT image header (20 bytes, or 24 with a key)."""
    head = struct.pack(">6HII", kind, width, height, 16, flags, 0, size, data)
    return head if key is None else head + struct.pack(">I", key)


def make_tft(
    blocks: Sequence[tuple[int, Sequence[tuple[int, tft_images.Encoded]]]],
) -> bytes:
    """A TFT file with reset vectors and the given images, each laid out as stock does.

    ``blocks`` are ``(start, [(index, encoded), ...])``: each block's images are packed from
    ``start`` as data, zero padding to 4 bytes, then the header, and entered in the table.
    """
    raw = bytearray(TFT_SIZE)
    raw[:8] = struct.pack(">II", 0x0C000800, 0xFFF80400)
    for start, images in blocks:
        cursor = start
        for index, encoded in images:
            offset = cursor - tft_images.LOAD_ADDRESS
            raw[offset : offset + len(encoded.data)] = encoded.data
            header = (cursor + len(encoded.data) + 3) & ~3
            data = encoded.header(cursor).to_bytes()
            raw[header - tft_images.LOAD_ADDRESS : header - tft_images.LOAD_ADDRESS + len(data)] = (
                data
            )
            table = tft_images.TABLE - tft_images.LOAD_ADDRESS + 4 * index
            raw[table : table + 4] = struct.pack(">I", header)
            cursor = header + len(data)
    return bytes(raw)


def _glyph(contours: Sequence[Sequence[tuple[int, int, bool]]]) -> bytes:
    """A simple TrueType glyph: flags compressed with REPEAT, coordinates as short, same or long."""
    points = [p for contour in contours for p in contour]
    ends, total = [], -1
    for contour in contours:
        total += len(contour)
        ends.append(total)
    flags, xs, ys = [], b"", b""
    last_x = last_y = 0
    for x, y, on in points:
        flag = 0x01 if on else 0
        for value, last, short, same in ((x, last_x, 0x02, 0x10), (y, last_y, 0x04, 0x20)):
            delta = value - last
            if delta == 0:
                flag |= same
            elif -255 <= delta <= 255:
                flag |= short | (same if delta > 0 else 0)
            encoded = (
                b""
                if delta == 0
                else bytes([abs(delta)])
                if -255 <= delta <= 255
                else struct.pack(">h", delta)
            )
            if short == 0x02:
                xs += encoded
            else:
                ys += encoded
        last_x, last_y = x, y
        flags.append(flag)
    packed = b""
    k = 0
    while k < len(flags):
        run = 1
        while k + run < len(flags) and flags[k + run] == flags[k] and run < 256:
            run += 1
        packed += bytes([flags[k] | 0x08, run - 1]) if run > 1 else bytes([flags[k]])
        k += run
    head = struct.pack(">h4h", len(contours), 0, 0, 0, 0)
    return head + b"".join(struct.pack(">H", e) for e in ends) + b"\x00\x00" + packed + xs + ys


def make_font(  # noqa: PLR0913 - keyword knobs for test data
    glyphs: Sequence[Sequence[Sequence[tuple[int, int, bool]]] | bytes],
    chars: dict[int, int],
    *,
    advances: Sequence[int] = (),
    long_loca: bool = False,
    ranged: dict[int, int] | None = None,
    ranged_delta: int = 0,
    mac_first: bool = False,
    skip: Sequence[str] = (),
    platform: tuple[int, int] = (3, 1),
    version: int = 0x00010000,
) -> bytes:
    """A minimal TrueType font: glyph 0 is empty; ``glyphs`` follow (contours, or raw bytes).

    ``chars`` map code points to glyph indices through idDelta segments; ``ranged`` maps
    consecutive code points through the glyphIdArray (idRangeOffset), adding
    ``ranged_delta``. ``mac_first`` puts a (1, 0) record first. ``advances`` give the
    leading hmtx metrics (the rest repeat the last). Tables in ``skip`` are left out.
    """
    bodies = [b""] + [g if isinstance(g, bytes) else _glyph(g) for g in glyphs]
    offsets, glyf = [0], b""
    for body in bodies:
        glyf += body + b"\x00" * (len(body) % 2)
        offsets.append(len(glyf))
    count = len(bodies)
    loca = b"".join(
        struct.pack(">I", o) if long_loca else struct.pack(">H", o // 2) for o in offsets
    )
    metrics = list(advances) or [500] * count
    hmtx = b"".join(struct.pack(">Hh", a, 0) for a in metrics)
    head = bytearray(54)
    struct.pack_into(">H", head, 18, 1000)
    struct.pack_into(">h", head, 50, 1 if long_loca else 0)
    hhea = bytearray(36)
    struct.pack_into(">hh", hhea, 4, 800, -200)
    struct.pack_into(">H", hhea, 34, len(metrics))
    maxp = struct.pack(">IH", 0x00005000, count)
    segments = [(c, c, (g - c) & 0xFFFF, 0) for c, g in sorted(chars.items())]
    ranged = ranged or {}
    if ranged:
        first, last = min(ranged), max(ranged)
        segments.append((first, last, ranged_delta & 0xFFFF, -1))
    segments.append((0xFFFF, 0xFFFF, 1, 0))
    n = len(segments)
    ids = [ranged.get(c, 0) for c in range(min(ranged), max(ranged) + 1)] if ranged else []
    sub = struct.pack(">HHHHHHH", 4, 0, 0, 2 * n, 0, 0, 0)
    sub += b"".join(struct.pack(">H", s[1]) for s in segments) + b"\x00\x00"
    sub += b"".join(struct.pack(">H", s[0]) for s in segments)
    sub += b"".join(struct.pack(">H", s[2]) for s in segments)
    # idRangeOffset for the ranged segment: from its own word to glyphIdArray[0]
    sub += b"".join(
        struct.pack(">H", 2 * (n - k) if s[3] == -1 else 0) for k, s in enumerate(segments)
    )
    sub += b"".join(struct.pack(">H", i) for i in ids)
    if mac_first:  # a Macintosh record first, pointing at the same subtable
        cmap = struct.pack(">HHHHIHHI", 0, 2, 1, 0, 20, *platform, 20) + sub
    else:
        cmap = struct.pack(">HHHHI", 0, 1, *platform, 12) + sub
    tables = {"cmap": cmap, "glyf": glyf, "head": bytes(head), "hhea": bytes(hhea)}
    tables |= {"hmtx": hmtx, "loca": loca, "maxp": maxp}
    tables = {k: v for k, v in tables.items() if k not in skip}
    out = struct.pack(">IHHHH", version, len(tables), 0, 0, 0)
    offset = 12 + 16 * len(tables)
    directory, data = b"", b""
    for tag, body in tables.items():
        directory += tag.encode() + struct.pack(">III", 0, offset + len(data), len(body))
        data += body + b"\x00" * (-len(body) % 4)
    return out + directory + data
