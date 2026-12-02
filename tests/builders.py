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
