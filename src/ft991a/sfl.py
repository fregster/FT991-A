"""Codec for Yaesu ``.SFL`` main-CPU firmware files.

An ``.SFL`` file is a Renesas HEW Motorola S-record file with:

* a preamble of ``;`` comment lines (filename, date, CPU, version, checksum) and blank lines;
* data lines whose characters are shifted by a rolling 43-entry key:
  ``encoded = (srec_char + KEY[k]) mod 256``, where ``k`` advances by one for every
  shifted character across the whole file (it does not reset at line breaks);
* a first data line that starts with a literal ``VS`` instead of ``S0``. Those two
  characters are not shifted and do not advance ``k``.

Lines end with CRLF, including the last one. Recovered by static analysis of
Yaesu's ``YFSW024.exe`` (decoder at VA 0x48492C, key table at VA 0x48CB38);
see ``analysis/main/NOTES.md``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

from ft991a.errors import FormatError

KEY: Final[tuple[int, ...]] = (
    30, 39, 27, 18, 17, 22, 25, 23, 36, 37, 41, 28, 13, 11, 6, 4, 3, 1, 2, 5, 7, 12,
    14, 15, 24, 29, 32, 34, 42, 43, 8, 9, 10, 16, 19, 20, 21, 26, 31, 33, 40, 35, 38,
)  # fmt: skip
LINE_END: Final = b"\r\n"
_VERSION_PREFIX: Final = b"VS"
_HEADER_RECORD_PREFIX: Final = "S0"
_CHECKSUM_RE: Final = re.compile(
    rb"(?P<lead>\[CHECK SUM\]\s+)(?P<value>[0-9A-F]{8})"
    rb"(?P<range>\((?P<lo>[0-9A-F]+)-(?P<hi>[0-9A-F]+)\))"
)
#: Every character an S-record line can contain. Restricting encode() to these keeps the
#: shifted output clear of CR/LF, so line boundaries survive the round trip.
_SREC_ALPHABET: Final = frozenset("S0123456789ABCDEF")


def _shift(data: bytes, k: int, sign: int) -> tuple[bytes, int]:
    out = bytearray(len(data))
    for i, byte in enumerate(data):
        out[i] = (byte + sign * KEY[k]) & 0xFF
        k = (k + 1) % len(KEY)
    return bytes(out), k


@dataclass(frozen=True, slots=True)
class HeaderChecksum:
    """The ``[CHECK SUM]`` declaration in the preamble: a value over an inclusive address range."""

    value: int
    low: int
    high: int


@dataclass(frozen=True, slots=True)
class SflFile:
    """A decoded ``.SFL`` file: preamble lines kept verbatim, data lines as S-record text."""

    preamble: tuple[bytes, ...]
    records: tuple[str, ...]

    @property
    def header_checksum(self) -> HeaderChecksum:
        """Parse the ``[CHECK SUM]`` line from the preamble.

        Raises:
            FormatError: the preamble has no checksum line, or more than one.
        """
        matches = [m for line in self.preamble if (m := _CHECKSUM_RE.search(line))]
        if len(matches) != 1:
            msg = f"expected exactly one [CHECK SUM] line, found {len(matches)}"
            raise FormatError(msg)
        m = matches[0]
        return HeaderChecksum(int(m["value"], 16), int(m["lo"], 16), int(m["hi"], 16))

    def with_header_checksum(self, value: int) -> SflFile:
        """Return a copy whose ``[CHECK SUM]`` value is ``value`` (range and layout unchanged)."""
        _ = self.header_checksum  # validates there is exactly one checksum line
        digits = f"{value & 0xFFFFFFFF:08X}".encode("ascii")
        preamble = tuple(
            _CHECKSUM_RE.sub(lambda m: m["lead"] + digits + m["range"], line)
            for line in self.preamble
        )
        return SflFile(preamble, self.records)


def decode(raw: bytes) -> SflFile:
    """Decode the bytes of an ``.SFL`` file.

    Raises:
        FormatError: the file structure is not a valid ``.SFL`` file.
    """
    if not raw.endswith(LINE_END):
        msg = "file does not end with CRLF"
        raise FormatError(msg)
    lines = raw[: -len(LINE_END)].split(LINE_END)
    split = 0
    while split < len(lines) and (not lines[split] or lines[split].startswith(b";")):
        split += 1
    preamble, data = lines[:split], lines[split:]
    if not data:
        msg = "no data lines after the preamble"
        raise FormatError(msg)
    if not data[0].startswith(_VERSION_PREFIX):
        msg = "first data line does not start with 'VS'"
        raise FormatError(msg)

    k = 0
    records: list[str] = []
    for index, line in enumerate(data):
        if not line:
            msg = f"empty data line {index}"
            raise FormatError(msg)
        prefix, body = (b"S0", line[2:]) if index == 0 else (b"", line)
        plain, k = _shift(body, k, -1)
        try:
            records.append((prefix + plain).decode("ascii"))
        except UnicodeDecodeError as exc:
            msg = f"data line {index} does not decode to ASCII"
            raise FormatError(msg) from exc
    return SflFile(tuple(preamble), tuple(records))


def encode(sfl: SflFile) -> bytes:
    """Encode an :class:`SflFile` back to ``.SFL`` bytes (exact inverse of :func:`decode`).

    Raises:
        FormatError: the content cannot be represented as an ``.SFL`` file.
    """
    if not sfl.records or not sfl.records[0].startswith(_HEADER_RECORD_PREFIX):
        msg = "the first record must be an S0 header record"
        raise FormatError(msg)
    for line in sfl.preamble:
        if line and not line.startswith(b";"):
            msg = "preamble lines must be blank or start with ';'"
            raise FormatError(msg)
    k = 0
    out: list[bytes] = list(sfl.preamble)
    for index, record in enumerate(sfl.records):
        if not record or not _SREC_ALPHABET.issuperset(record):
            msg = f"record {index} is empty or contains non S-record characters"
            raise FormatError(msg)
        text = record.encode("ascii")
        prefix, body = (_VERSION_PREFIX, text[2:]) if index == 0 else (b"", text)
        shifted, k = _shift(body, k, +1)
        out.append(prefix + shifted)
    return LINE_END.join(out) + LINE_END
