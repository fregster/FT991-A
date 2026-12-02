"""Main-CPU firmware (Renesas H8SX R5F61653) as a verified, patchable flash image."""

from __future__ import annotations

import itertools
from dataclasses import dataclass, replace
from typing import Final

from ft991a import sfl, srec
from ft991a.errors import ChecksumError, FormatError, PatchError

#: Size of the flash image the Yaesu updater builds (the space outside the records is 0xFF).
IMAGE_SIZE: Final = 0x80000
ERASED_BYTE: Final = 0xFF
#: Stock record geometry: 16 data bytes per record, ``S1`` (16-bit address) below 64 KiB.
RECORD_DATA: Final = 16
S1_LIMIT: Final = 0x10000


@dataclass(frozen=True, slots=True)
class MainFirmware:
    """A decoded ``.SFL`` file with its parsed S-records.

    Instances are immutable: :meth:`patch` returns a new object. Record layout (addresses
    and lengths) is preserved exactly, so an unmodified image re-encodes byte-for-byte.
    """

    sfl_file: sfl.SflFile
    records: tuple[srec.Record, ...]

    @classmethod
    def from_bytes(cls, raw: bytes, *, verify_checksum: bool = True) -> MainFirmware:
        """Decode and validate an ``.SFL`` file.

        Raises:
            FormatError: the records are malformed, overlap or fall outside the flash image.
            ChecksumError: a record checksum or the header ``[CHECK SUM]`` is wrong.
        """
        decoded = sfl.decode(raw)
        records = tuple(srec.parse(line) for line in decoded.records)
        _check_layout(records)
        firmware = cls(decoded, records)
        if verify_checksum:
            declared = decoded.header_checksum.value
            actual = firmware.computed_checksum()
            if declared != actual:
                msg = f"header CHECK SUM {declared:08X} != computed {actual:08X}"
                raise ChecksumError(msg)
        return firmware

    def image(self) -> bytes:
        """Return the full flash image: record data over a background of erased bytes."""
        buf = bytearray([ERASED_BYTE]) * IMAGE_SIZE
        for record in self.records:
            if record.is_data:
                buf[record.address : record.end] = record.data
        return bytes(buf)

    def computed_checksum(self) -> int:
        """32-bit byte sum over the address range named in the header ``[CHECK SUM]``."""
        declared = self.sfl_file.header_checksum
        return sum(self.image()[declared.low : declared.high + 1]) & 0xFFFFFFFF

    def read(self, address: int, length: int) -> bytes:
        """Return ``length`` bytes of the flash image starting at ``address``."""
        if address < 0 or length < 0 or address + length > IMAGE_SIZE:
            msg = f"read 0x{address:X}+{length} is outside the flash image"
            raise ValueError(msg)
        return self.image()[address : address + length]

    def patch(self, address: int, data: bytes) -> MainFirmware:
        """Return a copy with ``data`` written at ``address``.

        The range must already be covered by data records. A patch never adds records, so
        the S-record layout and the diff against stock stay minimal; new bytes in unused
        flash go through :meth:`add_section` instead.

        Raises:
            PatchError: the patch is empty or touches bytes that no record covers.
        """
        if not data:
            msg = "empty patch"
            raise PatchError(msg)
        end = address + len(data)
        records = list(self.records)
        covered = 0
        for index, record in enumerate(self.records):
            low, high = max(address, record.address), min(end, record.end)
            if not record.is_data or low >= high:
                continue
            payload = bytearray(record.data)
            payload[low - record.address : high - record.address] = data[
                low - address : high - address
            ]
            records[index] = replace(record, data=bytes(payload))
            covered += high - low
        if covered != len(data):
            msg = f"patch 0x{address:X}..0x{end:X} is not fully covered by existing records"
            raise PatchError(msg)
        return MainFirmware(self.sfl_file, tuple(records))

    def add_section(self, address: int, data: bytes) -> MainFirmware:
        """Return a copy with new data records that place ``data`` at ``address``.

        This is how new code reaches unused flash, which no stock record covers. The bytes
        must be non-empty, lie inside the address range the header ``[CHECK SUM]`` covers
        (so the recomputed sum includes them) and must not overlap any existing data
        record. They are written in the stock record geometry: records of at most
        :data:`RECORD_DATA` bytes that never cross a 16-byte boundary, ``S1`` below 64 KiB
        and ``S2`` above, inserted among the data records in address order. Whether the
        range is really unused at run time is not visible in the file: take it from the
        verified free-flash map (``analysis/main/code_placement.md``).

        Raises:
            PatchError: any of the conditions above is not met.
        """
        end = address + len(data)
        what = f"new section 0x{address:X}+{len(data)}"
        declared = self.sfl_file.header_checksum
        if not data or address < declared.low or end > declared.high + 1:
            msg = (
                f"{what} must be non-empty and inside the CHECK SUM range "
                f"0x{declared.low:X}-0x{declared.high:X}"
            )
            raise PatchError(msg)
        clash = next(
            (r for r in self.records if r.is_data and r.address < end and address < r.end), None
        )
        if clash is not None:
            msg = f"{what} overlaps the record at 0x{clash.address:X}"
            raise PatchError(msg)
        added: list[srec.Record] = []
        cursor = address
        while cursor < end:
            stop = min(end, (cursor // RECORD_DATA + 1) * RECORD_DATA)
            kind = "1" if stop <= S1_LIMIT else "2"
            added.append(srec.Record(kind, cursor, data[cursor - address : stop - address]))
            cursor = stop
        # Insert after the last data record that starts below the new bytes (or before the
        # first data record if there is none), so sorted files stay sorted.
        before = [i for i, r in enumerate(self.records) if r.is_data and r.address < address]
        first = next(i for i, r in enumerate(self.records) if r.is_data)
        at = before[-1] + 1 if before else first
        records = (*self.records[:at], *added, *self.records[at:])
        return MainFirmware(self.sfl_file, records)

    def to_bytes(self) -> bytes:
        """Encode to ``.SFL`` bytes with the header ``[CHECK SUM]`` recomputed."""
        lines = tuple(srec.format_record(record) for record in self.records)
        rebuilt = sfl.SflFile(self.sfl_file.preamble, lines)
        return sfl.encode(rebuilt.with_header_checksum(self.computed_checksum()))


def _check_layout(records: tuple[srec.Record, ...]) -> None:
    # decode() always yields an S0 header first (the 'VS' line), so only data records need checks.
    spans = sorted((r.address, r.end) for r in records if r.is_data)
    if not spans:
        msg = "no data records"
        raise FormatError(msg)
    for (_, prev_end), (start, _) in itertools.pairwise(spans):
        if start < prev_end:
            msg = f"data records overlap at 0x{start:X}"
            raise FormatError(msg)
    if spans[-1][1] > IMAGE_SIZE:
        msg = f"data record ends at 0x{spans[-1][1]:X}, beyond the 0x{IMAGE_SIZE:X} flash image"
        raise FormatError(msg)
