"""The FT-991A TFT (display) firmware image: a raw SH-2A image loaded at 0x0C000000.

The file has no header, no container and no whole-image checksum; the official updater
sends it unchanged (``analysis/tft/NOTES.md`` §1). An address is a CPU address: file offset
plus :data:`LOAD_ADDRESS`. Patches overwrite bytes in place, so the size never changes.

Because nothing checks the image, this model is where the safety rules live. A patch is
refused (:class:`~ft991a.errors.PatchError`) if it

* writes into a :data:`PROTECTED` range (the reset vectors, and the dead NOR-flash driver
  whose use could erase the TFT loader);
* leaves, in any aligned 32-bit word it touches, a pointer into the driver
  (:data:`POINTER_TARGETS`);
* leaves a PC-relative ``mov.l`` literal load whose value lies in a :data:`LITERAL_TARGETS`
  range (the flash window the driver writes, or the driver): either the patch writes the
  ``mov.l`` or it writes the literal word that some ``mov.l`` up to 1 KiB before it loads.
  The flash window is checked only through literal loads, because ordinary SH instructions
  (``0x20xx``-``0x23xx``: ``mov.l Rm,@Rn``, ``tst``, ``and``...) often form aligned words in
  that range, while a pointer always reaches a register through such a load;
* leaves, in any aligned 16-bit word it touches, a ``bra``/``bsr``/``bt``/``bf`` (with or
  without ``/s``) whose target lands in the driver. This is conservative: data that happens
  to decode as such a branch is refused too.

A patch written with ``code=False`` (image pixel data and headers, which the CPU never
executes) skips the two instruction checks on its own halfwords: a pixel that happens to look
like a ``mov.l`` or a branch is not one. The word check, and the check of existing ``mov.l``
loads before the patch that read a word it writes, still apply.

These checks catch accidental or careless references. They cannot see an address computed
at run time, so review of every TFT patch is still required. (SH-2A ``movi20``/``movi20s``
cannot reach either refused target: their range is below 0x08000000.)

Each range carries its evidence link (``analysis/tft/display_options.md`` §12).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from ft991a.errors import FormatError, PatchError

#: CPU address of the first byte of the file (SDRAM, CS3).
LOAD_ADDRESS: Final = 0x0C000000
_EVIDENCE: Final = "analysis/tft/display_options.md#12-ranges-a-tft-patch-must-never-touch-verified"
_VECTORS: Final = 8  # reset PC and initial SP, two big-endian longwords
_LONG_BRANCHES: Final = (0xA, 0xB)  # top nibble of ``bra`` / ``bsr`` (12-bit displacement)
_LITERAL_LOAD: Final = 0xD  # top nibble of ``mov.l @(disp,PC),Rn``
_LITERAL_REACH: Final = 1024  # a literal is at most 1020 + 4 bytes after its load
_SHORT_BRANCHES: Final = (0x89, 0x8B, 0x8D, 0x8F)  # top byte of ``bt``, ``bf``, ``bt/s``, ``bf/s``


@dataclass(frozen=True, slots=True)
class Range:
    """A refused address range, ``start`` up to (not including) ``end``."""

    start: int
    end: int
    reason: str
    evidence: str

    def overlaps(self, start: int, end: int) -> bool:
        """True if ``start``..``end`` shares at least one address with this range."""
        return start < self.end and self.start < end

    def contains(self, address: int) -> bool:
        """True if ``address`` lies in this range."""
        return self.start <= address < self.end


_DRIVER: Final = Range(0x0C002A84, 0x0C002F34, "the dead NOR-flash erase/program driver", _EVIDENCE)

#: Bytes no patch may write.
PROTECTED: Final = (
    Range(LOAD_ADDRESS, LOAD_ADDRESS + _VECTORS, "the reset PC and stack pointer", _EVIDENCE),
    _DRIVER,
)

#: Ranges no aligned 32-bit word touched by a patch may point into.
POINTER_TARGETS: Final = (_DRIVER,)

#: Ranges no ``mov.l @(disp,PC)`` literal touched by a patch may hold a value in.
LITERAL_TARGETS: Final = (
    Range(0x20000000, 0x24000000, "the non-cached CS0 flash window", _EVIDENCE),
    _DRIVER,
)

#: Ranges no ``bra``/``bsr`` written by a patch may land in.
BRANCH_TARGETS: Final = (_DRIVER,)


@dataclass(frozen=True, slots=True)
class DisplayFirmware:
    """A TFT image. Instances are immutable: :meth:`patch` returns a new object."""

    data: bytes

    @classmethod
    def from_bytes(cls, raw: bytes) -> DisplayFirmware:
        """Check that ``raw`` looks like a TFT image: whole longwords and a reset PC inside it.

        Raises:
            FormatError: the file is too short, not a multiple of 4 bytes, or its reset PC is
                outside it.
        """
        if len(raw) < _VECTORS or len(raw) % 4:
            msg = f"a TFT image is a multiple of 4 bytes, at least {_VECTORS}, not {len(raw)}"
            raise FormatError(msg)
        firmware = cls(raw)
        reset_pc = int.from_bytes(raw[:4], "big")
        if not LOAD_ADDRESS <= reset_pc < firmware.end:
            msg = f"reset PC 0x{reset_pc:08X} is outside the image"
            raise FormatError(msg)
        return firmware

    @property
    def end(self) -> int:
        """One past the last CPU address of the image."""
        return LOAD_ADDRESS + len(self.data)

    def read(self, address: int, length: int) -> bytes:
        """Return ``length`` bytes starting at CPU address ``address``."""
        if length < 0 or address < LOAD_ADDRESS or address + length > self.end:
            msg = f"read 0x{address:X}+{length} is outside the image"
            raise ValueError(msg)
        offset = address - LOAD_ADDRESS
        return self.data[offset : offset + length]

    def patch(self, address: int, data: bytes, *, code: bool = True) -> DisplayFirmware:
        """Return a copy with ``data`` written at ``address``.

        ``code=False`` marks ``data`` as never executed (image data), so its own halfwords
        are not read as instructions (see the module docstring).

        Raises:
            PatchError: the patch is empty, leaves the image, writes a protected range, or
                leaves a pointer or branch into a refused target (see the module docstring).
        """
        end = address + len(data)
        if not data:
            msg = "empty patch"
            raise PatchError(msg)
        if address < LOAD_ADDRESS or end > self.end:
            msg = f"patch 0x{address:X}..0x{end:X} is outside the image"
            raise PatchError(msg)
        for refused in PROTECTED:
            if refused.overlaps(address, end):
                msg = f"patch 0x{address:X}..0x{end:X} writes {refused.reason} ({refused.evidence})"
                raise PatchError(msg)
        buf = bytearray(self.data)
        buf[address - LOAD_ADDRESS : end - LOAD_ADDRESS] = data
        patched = DisplayFirmware(bytes(buf))
        patched.refuse_references(address, end, code=code)
        return patched

    def refuse_references(self, start: int, end: int, *, code: bool = True) -> None:
        """Refuse pointers, literals or branches into refused targets around ``start..end``.

        With ``code=False`` the halfwords inside the range are data, not instructions.

        Raises:
            PatchError: a word, literal load or branch that overlaps the range reaches a
                refused target (see the module docstring).
        """
        for word in range(start & ~3, end, 4):
            self._refuse_value(word, POINTER_TARGETS, f"the word at 0x{word:X}")
        # A literal is aligned and lies at most _LITERAL_REACH bytes after its load, so one
        # pass from _LITERAL_REACH before the range finds every load that reads a word in it.
        literals = set()
        last = end if code else start & ~1
        for half in range(max((start & ~3) - _LITERAL_REACH, LOAD_ADDRESS), last, 2):
            literal = self._literal(half)
            if literal is not None and (half >= start & ~1 or start & ~3 <= literal < end):
                literals.add(literal)
        for literal in sorted(literals):
            self._refuse_value(literal, LITERAL_TARGETS, f"the literal at 0x{literal:X}")
        for half in range(start & ~1, end if code else start & ~1, 2):
            op = int.from_bytes(self.read(half, 2), "big")
            if op >> 12 in _LONG_BRANCHES:
                displacement = (op & 0xFFF) - ((op & 0x800) << 1)
            elif op >> 8 in _SHORT_BRANCHES:
                displacement = (op & 0xFF) - ((op & 0x80) << 1)
            else:
                continue
            destination = half + 4 + 2 * displacement
            for target in BRANCH_TARGETS:
                if target.contains(destination):
                    msg = (
                        f"the halfword 0x{op:04X} at 0x{half:X} branches to 0x{destination:X} in "
                        f"{target.reason} ({target.evidence})"
                    )
                    raise PatchError(msg)

    def _literal(self, half: int) -> int | None:
        """The address a ``mov.l @(disp,PC),Rn`` at ``half`` loads from, if it is one."""
        op = int.from_bytes(self.read(half, 2), "big")
        if op >> 12 != _LITERAL_LOAD:
            return None
        address = (half & ~3) + 4 + 4 * (op & 0xFF)
        return address if address < self.end else None

    def _refuse_value(self, word: int, targets: tuple[Range, ...], what: str) -> None:
        value = int.from_bytes(self.read(word, 4), "big")
        for target in targets:
            if target.contains(value):
                msg = f"{what} points to 0x{value:08X} in {target.reason} ({target.evidence})"
                raise PatchError(msg)

    def to_bytes(self) -> bytes:
        """The image file, byte for byte."""
        return self.data
