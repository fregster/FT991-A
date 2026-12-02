"""Build a patched image from a pinned, verified stock file and one or more patch sets.

A build is a fold over the patch entries, sorted by address, on an immutable firmware
model. It refuses, with :class:`~ft991a.errors.PatchError`:

* a base that is not pinned in :mod:`ft991a.known_files`, is not an FT-991A file (other
  radios are pinned for analysis only), is not a Yaesu file, or whose provenance is not
  verified;
* a base file whose SHA-256 differs from the one the patch sets name, or patch sets that
  name different bases or a target that does not match the base;
* entries, new sections or run-time reservations that overlap (within or across patch
  sets);
* any entry whose ``expected`` bytes are not what the base holds at that address;
* a new DSP section that overlaps loaded bytes, leaves L2, would make the container too
  big for the flasher, or ``extends`` a record that does not end exactly where it starts;
* a DSP run-time reservation (``[[reserve]]``) that leaves L2 or overlaps any byte the
  built image loads;
* a new MAIN section that overlaps a data record or leaves the header ``[CHECK SUM]``
  range;
* for the display (TFT) image, a write into a protected range or one that leaves a pointer
  or branch into a refused target (:mod:`ft991a.display_fw`).

Entries are applied first, then new sections in address order.

Writes outside declared regions are refused earlier, when the patch set is parsed
(:mod:`ft991a.patchset`). The result is deterministic: the same inputs always give the same
image and manifest bytes.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Protocol, Self

from ft991a import __version__, known_files
from ft991a.display_fw import DisplayFirmware
from ft991a.dsp_fw import L2_END, L2_START, DspFirmware
from ft991a.errors import PatchError
from ft991a.main_fw import MainFirmware
from ft991a.patchset import find_overlap

if TYPE_CHECKING:
    from collections.abc import Sequence

    from ft991a.patchset import NewSection, PatchSet, Reserve

#: Version of the ``manifest.json`` layout.
MANIFEST_FORMAT: Final = 1
MANIFEST_NAME: Final = "manifest.json"


class _Image(Protocol):
    def read(self, address: int, length: int) -> bytes: ...  # pragma: no cover
    def patch(self, address: int, data: bytes) -> Self: ...  # pragma: no cover
    def to_bytes(self) -> bytes: ...  # pragma: no cover


@dataclass(frozen=True, slots=True)
class BuildResult:
    """A built image, the file name the flasher expects, and the canonical manifest."""

    name: str
    image: bytes
    manifest: bytes


def apply_patch_sets(base: bytes, patch_sets: Sequence[PatchSet]) -> BuildResult:
    """Apply ``patch_sets`` to the stock file ``base``.

    Raises:
        PatchError: the build is refused (see the module docstring for every case).
        FormatError: the base or the rebuilt image does not parse.
    """
    known = _check_base(base, patch_sets)
    entries = sorted(
        ((entry, patch_set.name) for patch_set in patch_sets for entry in patch_set.entries),
        key=lambda pair: pair[0].address,
    )
    sections = sorted(
        ((section, p.name) for p in patch_sets for section in p.sections),
        key=lambda pair: pair[0].address,
    )
    reserves = sorted(
        ((reserve, p.name) for p in patch_sets for reserve in p.reserves),
        key=lambda pair: pair[0].address,
    )
    overlap = find_overlap(
        [(e.address, e.end, f"patch {name} 0x{e.address:X}") for e, name in entries]
        + [(s.address, s.end, f"section {name} 0x{s.address:X}") for s, name in sections]
        + [(r.address, r.end, f"reserve {name} 0x{r.address:X}") for r, name in reserves]
    )
    if overlap is not None:
        msg = f"{overlap[0]} overlaps {overlap[1]}"
        raise PatchError(msg)

    firmware = _parse(known.kind, base)
    for entry, name in entries:
        try:
            actual = firmware.read(entry.address, len(entry.expected))
        except ValueError as exc:
            msg = f"{name}: cannot read the base at 0x{entry.address:X}: {exc}"
            raise PatchError(msg) from exc
        if actual != entry.expected:
            msg = (
                f"{name}: the base holds {actual.hex()} at 0x{entry.address:X}, "
                f"not the expected {entry.expected.hex()}"
            )
            raise PatchError(msg)
        firmware = firmware.patch(entry.address, entry.replacement)

    records: list[dict[str, object]] = []
    for section, name in sections:
        if not isinstance(firmware, DspFirmware | MainFirmware):  # pragma: no cover
            raise TypeError(known.kind)
        firmware = _load_section(firmware, section, name, records)

    if isinstance(firmware, DspFirmware):  # the parser allows reserves in DSP sets only
        for reserve, name in reserves:
            _check_reserve(firmware, reserve, name)

    image = firmware.to_bytes()
    rebuilt = _parse(known.kind, image)
    written = [(e.address, e.replacement) for e, _ in entries]
    written += [(s.address, s.data) for s, _ in sections]
    msg = "a patch did not survive re-encoding"
    if any(rebuilt.read(address, len(data)) != data for address, data in written):
        raise AssertionError(msg)
    reserved = [
        {"patch_set": name, "address": f"0x{r.address:08X}", "size": r.size} for r, name in reserves
    ]
    return BuildResult(known.name, image, _manifest(known, patch_sets, image, records, reserved))


def _check_reserve(firmware: DspFirmware, reserve: Reserve, name: str) -> None:
    """Refuse a reservation outside L2 or over any byte the built DSP image loads."""
    where = f"{name}: reserve 0x{reserve.address:X}+{reserve.size:#x}"
    if reserve.address < L2_START or reserve.end > L2_END:
        msg = f"{where}: outside L2 RAM 0x{L2_START:08X}..0x{L2_END:08X}"
        raise PatchError(msg)
    loaded = next(
        (s for s in firmware.sections if s.load_address < reserve.end and reserve.address < s.end),
        None,
    )
    if loaded is not None:
        msg = f"{where}: overlaps the record loaded at 0x{loaded.load_address:X}..0x{loaded.end:X}"
        raise PatchError(msg)


def _load_section(
    firmware: DspFirmware | MainFirmware,
    section: NewSection,
    name: str,
    records: list[dict[str, object]],
) -> DspFirmware | MainFirmware:
    """Add or grow a record for ``section``; append its manifest entry to ``records``."""
    where = f"{name}: section 0x{section.address:X}+{len(section.data)}"
    if section.extends is None or isinstance(firmware, MainFirmware):
        record, old_size = section.address, 0
        change = firmware.add_section
    else:
        found = next((s for s in firmware.sections if s.load_address == section.extends), None)
        if found is None:
            msg = f"{where}: no record loads at 0x{section.extends:X} in the base"
            raise PatchError(msg)
        if found.end != section.address:
            msg = (
                f"{where}: record 0x{found.load_address:X} is 0x{len(found.data):X} bytes and "
                f"ends at 0x{found.end:X}, so it cannot grow from 0x{section.address:X}"
            )
            raise PatchError(msg)
        record, old_size = found.load_address, len(found.data)
        change = firmware.extend_section
    try:
        firmware = change(record, section.data)
    except PatchError as exc:
        msg = f"{where}: {exc}"
        raise PatchError(msg) from exc
    records.append(
        {
            "patch_set": name,
            "address": f"0x{section.address:08X}",
            "size": len(section.data),
            "record": f"0x{record:08X}",
            "record_size": [old_size, old_size + len(section.data)],
        }
    )
    return firmware


def _check_base(base: bytes, patch_sets: Sequence[PatchSet]) -> known_files.KnownFile:
    if not patch_sets:
        msg = "no patch sets given"
        raise PatchError(msg)
    named = sorted({patch_set.base for patch_set in patch_sets})
    if len(named) != 1:
        msg = f"the patch sets name different bases: {', '.join(named)}"
        raise PatchError(msg)
    digest = known_files.sha256(base)
    if digest != named[0]:
        msg = f"the base file's SHA-256 is {digest}, but the patch sets need {named[0]}"
        raise PatchError(msg)
    known = known_files.identify(base)
    if known is None:
        msg = f"base {digest} is not pinned in known_files"
        raise PatchError(msg)
    if known.model is not known_files.Model.FT991A:
        msg = f"base {known.name} {known.version} is {known.model} firmware, not FT-991A"
        raise PatchError(msg)
    if known.origin is not known_files.Origin.YAESU:
        msg = f"base {known.name} {known.version} is not Yaesu stock firmware ({known.origin})"
        raise PatchError(msg)
    if not known.provenance_verified:
        msg = f"base {known.name} {known.version} has unverified provenance"
        raise PatchError(msg)
    for patch_set in patch_sets:
        if patch_set.target is not known.kind:
            msg = f"{patch_set.name} targets {patch_set.target}, but the base is {known.kind}"
            raise PatchError(msg)
    return known


def _parse(kind: known_files.Kind, raw: bytes) -> _Image:
    if kind is known_files.Kind.MAIN:
        return MainFirmware.from_bytes(raw)
    if kind is known_files.Kind.DISPLAY:
        return DisplayFirmware.from_bytes(raw)
    return DspFirmware.from_bytes(raw)


def _manifest(
    known: known_files.KnownFile,
    patch_sets: Sequence[PatchSet],
    image: bytes,
    records: list[dict[str, object]],
    reserved: list[dict[str, object]],
) -> bytes:
    document = {
        "format": MANIFEST_FORMAT,
        "tool": {"name": "ft991a", "version": __version__},
        "target": str(known.kind),
        "base": {"name": known.name, "version": known.version, "sha256": known.sha256},
        "patch_sets": [
            {"name": p.name, "sha256": p.sha256, "entries": len(p.entries)}
            for p in sorted(patch_sets, key=lambda p: (p.name, p.sha256))
        ],
        "assemblers": sorted({a for p in patch_sets for a in p.assemblers()}),
        "sections": records,
        "reserved": reserved,
        "output": {"name": known.name, "sha256": known_files.sha256(image), "size": len(image)},
    }
    return (json.dumps(document, indent=2, sort_keys=True) + "\n").encode("utf-8")
