"""Codec for the newer Yaesu ``.SFL`` container (FTDX10, FTDX101, FTX-1 and accessories).

Layout (``analysis/ftdx10/NOTES.md`` §1, ``analysis/ftdx101/NOTES.md`` §1,
``analysis/ftx1/NOTES.md`` §1, verified on every pinned file):

==========  ==================================================================
offset      content
==========  ==================================================================
0x000       eight 64-byte text lines (62 characters and CRLF): a ``*`` box with the title,
            file name, product, version and date. Kept verbatim; not checksummed.
0x200       the ID line, 64 bytes: the two-letter tag left-aligned in 16 columns, the
            decimal file size in the next 16, the upper-case hex CRC in the next 30 (no
            leading zeros: FTDX101 IFDSP V01.20 stores ``1A3A902``), CRLF
0x240       the body: ``encoded = (plain + KEY[k]) mod 256`` with the FT-991A key
            (:data:`ft991a.sfl.KEY`), ``k = (offset - 0x240) mod 43``. Line breaks inside
            the payload are encoded like any other byte.
==========  ==================================================================

The CRC is the standard CRC-32 (reflected polynomial 0xEDB88320) of the still-encoded body
followed by a 4-byte salt that depends on the product (:data:`SALTS`). This module only
decodes and re-encodes the container; what the payload is (S-records, raw images, hex text)
is up to the caller. None of these files is ever a build base (:mod:`ft991a.build`).
"""

from __future__ import annotations

import re
import zlib
from dataclasses import dataclass
from typing import Final

from ft991a.errors import ChecksumError, FormatError
from ft991a.sfl import KEY

LINE: Final = 64
#: The eight text lines of the box header.
HEADER_SIZE: Final = 8 * LINE
BODY_OFFSET: Final = HEADER_SIZE + LINE
_LINE_END: Final = b"\r\n"
_TAG_RE: Final = re.compile(r"[A-Z]{2}")
_ID_RE: Final = re.compile(rb"([A-Z]{2}) +([0-9]+) +([0-9A-F]{1,8}) *\r\n")
_EVIDENCE_FTDX10: Final = (
    "analysis/ftdx10/NOTES.md#12-id-line-checksum-acceptance-test-passed-verified"
)
_EVIDENCE_FTDX101: Final = "analysis/ftdx101/NOTES.md#12-id-line-checksum-verified"
_EVIDENCE_FTX1: Final = "analysis/ftx1/NOTES.md#1-the-new-sfl-container--verified"
#: Each body offset modulo 43 has its own byte translation, so a whole body shifts at once.
_DECODE: Final = tuple(bytes((i - key) & 0xFF for i in range(256)) for key in KEY)
_ENCODE: Final = tuple(bytes((i + key) & 0xFF for i in range(256)) for key in KEY)


@dataclass(frozen=True, slots=True)
class Salt:
    """The 4 bytes appended to the body for the CRC of one product's files with these tags."""

    model: str
    tags: frozenset[str]
    value: bytes
    evidence: str


#: Every known salt. A product's tags never overlap within the same model.
SALTS: Final = (
    Salt(
        "FTDX10",
        frozenset({"MC", "PC", "ID", "SR", "AD"}),
        bytes.fromhex("a6ec9e13"),
        _EVIDENCE_FTDX10,
    ),
    Salt("FTX-1", frozenset({"MC", "PC", "ID", "SR"}), bytes.fromhex("8f93c635"), _EVIDENCE_FTX1),
    Salt("SPA-1", frozenset({"CR"}), bytes.fromhex("c86d6186"), _EVIDENCE_FTX1),
    Salt(
        "FTDX101",
        frozenset({"MC", "PC", "MD", "SR", "AD"}),
        bytes.fromhex("0437d495"),
        _EVIDENCE_FTDX101,
    ),
)


@dataclass(frozen=True, slots=True)
class Sfl2File:
    """A decoded file: the header box verbatim, the ID-line tag and the decoded payload."""

    header: bytes
    tag: str
    body: bytes

    def __post_init__(self) -> None:
        """Refuse a header or tag that cannot be written back in the container layout.

        Raises:
            FormatError: the header is not eight 64-byte lines ending in CRLF, or the tag is
                not two upper-case letters.
        """
        lines = [self.header[i : i + LINE] for i in range(0, len(self.header), LINE)]
        if len(self.header) != HEADER_SIZE or not all(x.endswith(_LINE_END) for x in lines):
            msg = f"the header must be 8 lines of {LINE} bytes, each ending in CRLF"
            raise FormatError(msg)
        if not _TAG_RE.fullmatch(self.tag):
            msg = f"tag {self.tag!r} must be two upper-case letters"
            raise FormatError(msg)


def crc(encoded_body: bytes, salt: bytes) -> int:
    """The ID-line value: CRC-32 of the encoded body followed by the salt."""
    return zlib.crc32(salt, zlib.crc32(encoded_body))


def id_line(tag: str, size: int, value: int) -> bytes:
    """The 64-byte ID line in the exact layout Yaesu's files use (CRC hex without padding)."""
    text = f"{tag:<16}{size:<16}{value:X}".ljust(LINE - len(_LINE_END))
    return text.encode("ascii") + _LINE_END


def _shift(data: bytes, tables: tuple[bytes, ...]) -> bytes:
    out = bytearray(len(data))
    for k, table in enumerate(tables):
        out[k :: len(tables)] = data[k :: len(tables)].translate(table)
    return bytes(out)


def parse_id_line(raw: bytes) -> tuple[str, int, int]:
    """``(tag, size, crc)`` from a file's ID line.

    Raises:
        FormatError: the file is too short or the ID line is not in the exact layout.
    """
    if len(raw) < BODY_OFFSET:
        msg = f"a newer .SFL file has at least {BODY_OFFSET} bytes, not {len(raw)}"
        raise FormatError(msg)
    line = raw[HEADER_SIZE:BODY_OFFSET]
    match = _ID_RE.fullmatch(line)
    if match is None:
        msg = f"ID line {line!r} is not 'TAG SIZE CRC'"
        raise FormatError(msg)
    tag, size, value = match[1].decode("ascii"), int(match[2]), int(match[3], 16)
    if id_line(tag, size, value) != line:
        msg = f"ID line {line!r} is not in the 16/16/30-column layout"
        raise FormatError(msg)
    return tag, size, value


def salt_for(raw: bytes) -> Salt:
    """The known salt whose CRC matches this file.

    Raises:
        FormatError: the ID line is malformed.
        ChecksumError: no known salt for the file's tag gives the stored CRC.
    """
    tag, _, value = parse_id_line(raw)
    for salt in SALTS:
        if tag in salt.tags and crc(raw[BODY_OFFSET:], salt.value) == value:
            return salt
    msg = f"no known salt gives the stored CRC {value:08X} for tag {tag}"
    raise ChecksumError(msg)


def decode(raw: bytes, salt: Salt) -> Sfl2File:
    """Check and decode a file with the given salt.

    Raises:
        FormatError: the layout is wrong, the size field is not the file size, or the tag is
            not one ``salt`` covers.
        ChecksumError: the stored CRC does not match.
    """
    tag, size, value = parse_id_line(raw)
    if size != len(raw):
        msg = f"the ID line says {size} bytes, but the file has {len(raw)}"
        raise FormatError(msg)
    if tag not in salt.tags:
        msg = f"tag {tag} is not a {salt.model} file tag ({', '.join(sorted(salt.tags))})"
        raise FormatError(msg)
    actual = crc(raw[BODY_OFFSET:], salt.value)
    if actual != value:
        msg = f"stored CRC {value:08X} != computed {actual:08X} ({salt.model} salt)"
        raise ChecksumError(msg)
    return Sfl2File(raw[:HEADER_SIZE], tag, _shift(raw[BODY_OFFSET:], _DECODE))


def encode(sfl2: Sfl2File, salt: Salt) -> bytes:
    """Encode a file, with the size and CRC recomputed (exact inverse of :func:`decode`).

    Raises:
        FormatError: the tag is not one ``salt`` covers.
    """
    if sfl2.tag not in salt.tags:
        msg = f"tag {sfl2.tag} is not a {salt.model} file tag ({', '.join(sorted(salt.tags))})"
        raise FormatError(msg)
    body = _shift(sfl2.body, _ENCODE)
    size = BODY_OFFSET + len(body)
    return sfl2.header + id_line(sfl2.tag, size, crc(body, salt.value)) + body
