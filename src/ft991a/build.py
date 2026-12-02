"""Build a patched image from a pinned, verified stock file and one or more patch sets.

A build is a fold over the patch entries, sorted by address, on an immutable firmware
model. It refuses, with :class:`~ft991a.errors.PatchError`:

* a base that is not pinned in :mod:`ft991a.known_files`, is not a Yaesu file, or whose
  provenance is not verified;
* a base file whose SHA-256 differs from the one the patch sets name, or patch sets that
  name different bases or a target that does not match the base;
* entries that overlap (within or across patch sets);
* any entry whose ``expected`` bytes are not what the base holds at that address.

Writes outside declared regions are refused earlier, when the patch set is parsed
(:mod:`ft991a.patchset`). The result is deterministic: the same inputs always give the same
image and manifest bytes.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Protocol, Self

from ft991a import __version__, known_files
from ft991a.dsp_fw import DspFirmware
from ft991a.errors import PatchError
from ft991a.main_fw import MainFirmware
from ft991a.patchset import find_overlap

if TYPE_CHECKING:
    from collections.abc import Sequence

    from ft991a.patchset import PatchSet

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
    overlap = find_overlap((e.address, e.end, f"{name} 0x{e.address:X}") for e, name in entries)
    if overlap is not None:
        msg = f"patch {overlap[0]} overlaps patch {overlap[1]}"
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

    image = firmware.to_bytes()
    rebuilt = _parse(known.kind, image)
    msg = "a patch did not survive re-encoding"
    if any(rebuilt.read(e.address, len(e.replacement)) != e.replacement for e, _ in entries):
        raise AssertionError(msg)
    return BuildResult(known.name, image, _manifest(known, patch_sets, image))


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
    return DspFirmware.from_bytes(raw)


def _manifest(known: known_files.KnownFile, patch_sets: Sequence[PatchSet], image: bytes) -> bytes:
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
        "output": {"name": known.name, "sha256": known_files.sha256(image), "size": len(image)},
    }
    return (json.dumps(document, indent=2, sort_keys=True) + "\n").encode("utf-8")
