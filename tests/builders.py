"""Builders for synthetic firmware files, so unit tests never need real Yaesu images."""

from __future__ import annotations

import struct

from ft991a import sfl, srec
from ft991a.main_fw import MainFirmware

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
