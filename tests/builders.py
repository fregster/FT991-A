"""Builders for synthetic firmware files, so unit tests never need real Yaesu images."""

from __future__ import annotations

import struct
from typing import TYPE_CHECKING

from ft991a import sfl, srec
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
    return ("\n".join(lines) + "\n").encode()
