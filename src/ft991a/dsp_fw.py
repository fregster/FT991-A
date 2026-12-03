"""DSP firmware (TI TMS320C674x) container: ``AH067_Vxxxx.dat``.

Layout (all little-endian u32):

========  ===========================================================
offset    field
========  ===========================================================
0x00      total file size in bytes
0x04      checksum: 32-bit sum of every byte from offset 0x08 to EOF
0x08      entry point (DSP address)
0x0C...   sections: ``byte_count, load_address, data[byte_count]``
...       terminator: ``byte_count == 0`` (four zero bytes) at EOF
========  ===========================================================

Recovered from the stock V01.12 image and verified on stock and patched files; see
``analysis/dsp/NOTES.md``.
"""

from __future__ import annotations

import itertools
import struct
from dataclasses import dataclass, replace
from typing import Final

from ft991a.errors import ChecksumError, FormatError, PatchError

_HEADER: Final = struct.Struct("<III")
_SECTION: Final = struct.Struct("<II")
_TERMINATOR: Final = b"\x00\x00\x00\x00"
#: The C674x L2 RAM window every observed section loads into.
L2_START: Final = 0x11800000
L2_END: Final = 0x11840000
#: FW-DSP.exe reads the file into a 256 KiB buffer and refuses anything larger.
MAX_FILE_SIZE: Final = 0x40000
#: Every stock section starts on, and spans, whole 32-bit words; new sections must too.
SECTION_ALIGN: Final = 4


@dataclass(frozen=True, slots=True)
class Section:
    """One block of bytes the bootloader copies to ``load_address``."""

    load_address: int
    data: bytes

    @property
    def end(self) -> int:
        """One past the last address this section writes."""
        return self.load_address + len(self.data)


def checksum(raw: bytes) -> int:
    """The container checksum: a 32-bit sum of every byte after the 8-byte size/checksum header."""
    return sum(raw[8:]) & 0xFFFFFFFF


@dataclass(frozen=True, slots=True)
class DspFirmware:
    """A parsed, validated DSP container. Immutable: :meth:`patch` returns a new object."""

    entry_point: int
    sections: tuple[Section, ...]

    @classmethod
    def from_bytes(cls, raw: bytes) -> DspFirmware:
        """Parse and fully validate a ``.dat`` container.

        Raises:
            FormatError: truncated, wrong size, bad terminator or bad section layout.
            ChecksumError: the stored checksum does not match.
        """
        if len(raw) < _HEADER.size + len(_TERMINATOR):
            msg = "file too short for a DSP container"
            raise FormatError(msg)
        size, stored, entry = _HEADER.unpack_from(raw, 0)
        if size != len(raw):
            msg = f"header size {size} != file length {len(raw)}"
            raise FormatError(msg)
        actual = checksum(raw)
        if stored != actual:
            msg = f"stored checksum {stored:08X} != computed {actual:08X}"
            raise ChecksumError(msg)

        sections: list[Section] = []
        offset = _HEADER.size
        while True:
            if offset + len(_TERMINATOR) > len(raw):
                msg = "container ends without a terminator"
                raise FormatError(msg)
            if raw[offset : offset + len(_TERMINATOR)] == _TERMINATOR:
                break
            if offset + _SECTION.size > len(raw):
                msg = f"truncated section header at 0x{offset:X}"
                raise FormatError(msg)
            length, address = _SECTION.unpack_from(raw, offset)
            start = offset + _SECTION.size
            if start + length > len(raw):
                msg = f"section at 0x{offset:X} runs past end of file"
                raise FormatError(msg)
            sections.append(Section(address, raw[start : start + length]))
            offset = start + length
        if offset + len(_TERMINATOR) != len(raw):
            msg = f"{len(raw) - offset - len(_TERMINATOR)} trailing bytes after the terminator"
            raise FormatError(msg)
        firmware = cls(entry, tuple(sections))
        firmware.validate()
        return firmware

    def validate(self) -> None:
        """Check sections are non-empty, inside L2 and disjoint, and the entry point is mapped.

        Raises:
            FormatError: the layout would not load safely.
        """
        if not self.sections:
            msg = "no sections"
            raise FormatError(msg)
        spans = sorted((s.load_address, s.end) for s in self.sections)
        for start, end in spans:
            if not L2_START <= start < end <= L2_END:
                msg = f"section 0x{start:08X}..0x{end:08X} is empty or outside L2 RAM"
                raise FormatError(msg)
        for (_, prev_end), (start, _) in itertools.pairwise(spans):
            if start < prev_end:
                msg = f"sections overlap at 0x{start:08X}"
                raise FormatError(msg)
        if not any(s.load_address <= self.entry_point < s.end for s in self.sections):
            msg = f"entry point 0x{self.entry_point:08X} is not inside any section"
            raise FormatError(msg)

    def read(self, address: int, length: int) -> bytes:
        """Return ``length`` bytes at DSP ``address``. The range must lie inside one section."""
        for section in self.sections:
            if section.load_address <= address and address + length <= section.end:
                offset = address - section.load_address
                return section.data[offset : offset + length]
        msg = f"0x{address:08X}+{length} is not inside a single section"
        raise ValueError(msg)

    def patch(self, address: int, data: bytes) -> DspFirmware:
        """Return a copy with ``data`` written at ``address``, which must lie inside one section.

        Raises:
            PatchError: the patch is empty or not contained in a single section.
        """
        if not data:
            msg = "empty patch"
            raise PatchError(msg)
        for index, section in enumerate(self.sections):
            if section.load_address <= address and address + len(data) <= section.end:
                offset = address - section.load_address
                payload = bytearray(section.data)
                payload[offset : offset + len(data)] = data
                sections = list(self.sections)
                sections[index] = replace(section, data=bytes(payload))
                return replace(self, sections=tuple(sections))
        msg = f"patch 0x{address:08X}+{len(data)} is not inside a single section"
        raise PatchError(msg)

    def add_section(self, load_address: int, data: bytes) -> DspFirmware:
        """Return a copy with a new section that loads ``data`` at ``load_address``.

        The new section is appended after the existing ones. It must be non-empty,
        word-aligned in address and length (as every stock section is), inside L2, clear
        of every existing section, and the container must still fit the flasher's
        256 KiB buffer. Whether the range is really unused at run time is not visible in
        the container: choose it from the verified free-space map
        (``analysis/dsp/NOTES.md`` section 7).

        Raises:
            PatchError: any of the conditions above is not met.
        """
        if not data or load_address % SECTION_ALIGN or len(data) % SECTION_ALIGN:
            msg = (
                f"new section 0x{load_address:08X}+{len(data)} must be non-empty and "
                f"{SECTION_ALIGN}-byte aligned in address and length"
            )
            raise PatchError(msg)
        added = replace(self, sections=(*self.sections, Section(load_address, bytes(data))))
        what = f"0x{load_address:08X}+{len(data)}"
        return self._checked(added, f"cannot add section {what}", f"adding {what}")

    def extend_section(self, load_address: int, data: bytes) -> DspFirmware:
        """Return a copy where the section loading at ``load_address`` also loads ``data``.

        ``data`` is appended to that section, so it loads from the section's current end.
        Same rules as :meth:`add_section`: non-empty and word-aligned, inside L2, clear of
        every other section, and within the flasher's 256 KiB. The section count and order
        do not change.

        Raises:
            PatchError: no section loads at ``load_address``, or a rule above is broken.
        """
        index = next(
            (i for i, s in enumerate(self.sections) if s.load_address == load_address), None
        )
        if index is None:
            msg = f"no section loads at 0x{load_address:08X}"
            raise PatchError(msg)
        section = self.sections[index]
        if not data or len(data) % SECTION_ALIGN:
            msg = (
                f"extension of 0x{load_address:08X} by {len(data)} bytes must be non-empty "
                f"and a multiple of {SECTION_ALIGN} bytes"
            )
            raise PatchError(msg)
        sections = list(self.sections)
        sections[index] = replace(section, data=section.data + bytes(data))
        what = f"0x{load_address:08X} by {len(data)} bytes"
        extended = replace(self, sections=tuple(sections))
        return self._checked(extended, f"cannot extend {what}", f"extending {what}")

    @staticmethod
    def _checked(candidate: DspFirmware, refused: str, change: str) -> DspFirmware:
        try:
            candidate.validate()
        except FormatError as exc:
            msg = f"{refused}: {exc}"
            raise PatchError(msg) from exc
        if candidate.file_size > MAX_FILE_SIZE:
            msg = (
                f"{change} makes the container {candidate.file_size} bytes; "
                f"the flasher accepts at most {MAX_FILE_SIZE}"
            )
            raise PatchError(msg)
        return candidate

    @property
    def file_size(self) -> int:
        """Size in bytes of the serialised container."""
        headers = _HEADER.size + _SECTION.size * len(self.sections) + len(_TERMINATOR)
        return headers + sum(len(section.data) for section in self.sections)

    def to_bytes(self) -> bytes:
        """Serialise with size and checksum recomputed.

        Raises:
            FormatError: the layout is invalid or the file exceeds what the flasher accepts.
        """
        self.validate()
        body = bytearray(struct.pack("<I", self.entry_point))
        for section in self.sections:
            body += _SECTION.pack(len(section.data), section.load_address) + section.data
        body += _TERMINATOR
        size = 8 + len(body)
        if size > MAX_FILE_SIZE:
            msg = f"container is {size} bytes; the flasher accepts at most {MAX_FILE_SIZE}"
            raise FormatError(msg)
        total = (sum(body) & 0xFFFFFFFF).to_bytes(4, "little")
        return size.to_bytes(4, "little") + total + bytes(body)
