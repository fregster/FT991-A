"""Motorola S-record parsing and formatting (strict: upper-case hex, verified checksums)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

from ft991a.errors import ChecksumError, FormatError

#: Number of address bytes for each S-record type.
ADDRESS_BYTES: Final[dict[str, int]] = {
    "0": 2,
    "1": 2,
    "2": 3,
    "3": 4,
    "5": 2,
    "6": 3,
    "7": 4,
    "8": 3,
    "9": 2,
}
DATA_KINDS: Final = frozenset("123")
_MAX_COUNT: Final = 0xFF
_LINE_RE: Final = re.compile(r"S([0-9])((?:[0-9A-F]{2})+)")


@dataclass(frozen=True, slots=True)
class Record:
    """One S-record: its type digit, address and payload bytes."""

    kind: str
    address: int
    data: bytes

    def __post_init__(self) -> None:
        """Reject records that cannot be represented as a valid S-record line."""
        width = ADDRESS_BYTES.get(self.kind)
        if width is None:
            msg = f"unsupported S-record type S{self.kind!r}"
            raise ValueError(msg)
        if not 0 <= self.address < 1 << (8 * width):
            msg = f"address 0x{self.address:X} does not fit in an S{self.kind} record"
            raise ValueError(msg)
        if width + len(self.data) + 1 > _MAX_COUNT:
            msg = f"payload of {len(self.data)} bytes is too long for one S-record"
            raise ValueError(msg)

    @property
    def is_data(self) -> bool:
        """True for S1/S2/S3 records, which carry memory contents."""
        return self.kind in DATA_KINDS

    @property
    def end(self) -> int:
        """One past the last address covered by this record's payload."""
        return self.address + len(self.data)


def _checksum(payload: bytes) -> int:
    return ~sum(payload) & 0xFF


def parse(line: str) -> Record:
    """Parse a single S-record line (no line terminator).

    Raises:
        FormatError: the line is malformed.
        ChecksumError: the record checksum is wrong.
    """
    match = _LINE_RE.fullmatch(line)
    if match is None:
        msg = f"not an S-record line: {line[:60]!r}"
        raise FormatError(msg)
    kind = match.group(1)
    width = ADDRESS_BYTES.get(kind)
    if width is None:
        msg = f"unsupported S-record type S{kind}"
        raise FormatError(msg)
    raw = bytes.fromhex(match.group(2))
    count = raw[0]
    if count != len(raw) - 1:
        msg = f"byte count {count} does not match line length in {line[:60]!r}"
        raise FormatError(msg)
    if count < width + 1:
        msg = f"S{kind} record too short: {line!r}"
        raise FormatError(msg)
    if _checksum(raw[:-1]) != raw[-1]:
        msg = f"S-record checksum mismatch in {line[:60]!r}"
        raise ChecksumError(msg)
    address = int.from_bytes(raw[1 : 1 + width], "big")
    return Record(kind, address, raw[1 + width : -1])


def format_record(record: Record) -> str:
    """Render a record as an upper-case S-record line (no line terminator)."""
    width = ADDRESS_BYTES[record.kind]
    body = bytes([width + len(record.data) + 1]) + record.address.to_bytes(width, "big")
    body += record.data
    return f"S{record.kind}{body.hex().upper()}{_checksum(body):02X}"
