"""Patch sets: declarative, auditable byte changes to one pinned stock image.

A patch set is a TOML file under ``patches/<feature>/``; the format is documented in
``patches/README.md`` and described by ``patches/schema/patch-set.schema.json``. Parsing is
strict: unknown keys, missing keys, wrong types, overlapping regions and entries outside
their declared regions are all refused here, before any firmware is touched. Checks that
need the base image (expected bytes, overlaps across patch sets) are in :mod:`ft991a.build`.
"""

from __future__ import annotations

import itertools
import re
import tomllib
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from ft991a import known_files
from ft991a.errors import PatchSetError

if TYPE_CHECKING:
    from collections.abc import Iterable

#: The only patch-set format version this tool understands.
FORMAT_VERSION: Final = 1
#: Firmware kinds a patch set may target (the display firmware has no image model yet).
TARGETS: Final = (known_files.Kind.MAIN, known_files.Kind.DSP)
#: Addresses are 32-bit on every CPU in the radio.
ADDRESS_LIMIT: Final = 1 << 32

_NAME_RE: Final = re.compile(r"[a-z0-9][a-z0-9-]*")
_SHA256_RE: Final = re.compile(r"[0-9a-f]{64}")
#: ``<repo-relative path>.md#<anchor>``: no absolute paths, no parent directories.
_EVIDENCE_RE: Final = re.compile(r"([\w.-]+(?:/[\w.-]+)*\.md)#[\w-]+")
_TOP_KEYS: Final = frozenset({"format", "name", "description", "target", "base", "region", "patch"})
_REGION_KEYS: Final = frozenset({"name", "start", "size", "evidence"})
_ENTRY_KEYS: Final = frozenset({"address", "expected", "replacement", "reason", "evidence"})


@dataclass(frozen=True, slots=True)
class Region:
    """An address range a patch set declares it may write: ``start`` up to ``end``."""

    name: str
    start: int
    size: int
    evidence: str

    @property
    def end(self) -> int:
        """One past the last address of the region."""
        return self.start + self.size

    def contains(self, address: int, length: int) -> bool:
        """True if ``length`` bytes at ``address`` lie wholly inside this region."""
        return self.start <= address and address + length <= self.end


@dataclass(frozen=True, slots=True)
class Entry:
    """One guarded change: ``expected`` must be at ``address`` before ``replacement`` is written."""

    address: int
    expected: bytes
    replacement: bytes
    reason: str
    evidence: str

    @property
    def end(self) -> int:
        """One past the last address this entry writes."""
        return self.address + len(self.replacement)


@dataclass(frozen=True, slots=True)
class PatchSet:
    """A parsed, internally consistent patch set. ``sha256`` is the hash of the TOML file."""

    name: str
    description: str
    target: known_files.Kind
    base: str
    regions: tuple[Region, ...]
    entries: tuple[Entry, ...]
    sha256: str

    @classmethod
    def from_bytes(cls, raw: bytes, source: str = "<patch set>") -> PatchSet:
        """Parse and validate a patch-set TOML file.

        Args:
            raw: the file contents (UTF-8 TOML).
            source: a name for the file, used in error messages.

        Raises:
            PatchSetError: the file is not a valid, self-consistent patch set.
        """
        try:
            doc = tomllib.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
            msg = f"{source}: not valid UTF-8 TOML: {exc}"
            raise PatchSetError(msg) from exc
        _check_keys(doc, _TOP_KEYS, source)
        if doc["format"] != FORMAT_VERSION or isinstance(doc["format"], bool):
            msg = f"{source}: format must be {FORMAT_VERSION}, not {doc['format']!r}"
            raise PatchSetError(msg)
        name = _text(doc, "name", source)
        if not _NAME_RE.fullmatch(name):
            msg = f"{source}: name {name!r} must be lower-case letters, digits and hyphens"
            raise PatchSetError(msg)
        target = _text(doc, "target", source)
        if target not in TARGETS:
            msg = f"{source}: target must be one of {', '.join(TARGETS)}, not {target!r}"
            raise PatchSetError(msg)
        base = _text(doc, "base", source)
        if not _SHA256_RE.fullmatch(base):
            msg = f"{source}: base must be a lower-case hex SHA-256, not {base!r}"
            raise PatchSetError(msg)
        regions = tuple(
            _region(table, f"{source}: region[{index}]")
            for index, table in enumerate(_tables(doc, "region", source))
        )
        _refuse_overlaps(((r.start, r.end, f"region {r.name!r}") for r in regions), source)
        entries = tuple(
            _entry(table, regions, f"{source}: patch[{index}]")
            for index, table in enumerate(_tables(doc, "patch", source))
        )
        return cls(
            name=name,
            description=_text(doc, "description", source),
            target=known_files.Kind(target),
            base=base,
            regions=regions,
            entries=entries,
            sha256=known_files.sha256(raw),
        )

    def evidence_links(self) -> tuple[str, ...]:
        """Every distinct ``evidence`` link in the set, in file order."""
        links = [r.evidence for r in self.regions] + [e.evidence for e in self.entries]
        return tuple(dict.fromkeys(links))


def find_overlap(spans: Iterable[tuple[int, int, str]]) -> tuple[str, str] | None:
    """Return the labels of the first two overlapping ``(start, end, label)`` spans, if any."""
    ordered = sorted(spans)
    for (_, prev_end, prev), (start, _, label) in itertools.pairwise(ordered):
        if start < prev_end:
            return prev, label
    return None


def _refuse_overlaps(spans: Iterable[tuple[int, int, str]], where: str) -> None:
    overlap = find_overlap(spans)
    if overlap is not None:
        msg = f"{where}: {overlap[0]} overlaps {overlap[1]}"
        raise PatchSetError(msg)


def _region(table: dict[str, object], where: str) -> Region:
    _check_keys(table, _REGION_KEYS, where)
    start = _address(table, "start", where)
    size = _integer(table, "size", where)
    if size < 1 or start + size > ADDRESS_LIMIT:
        msg = f"{where}: size {size:#x} must be positive and stay below 0x{ADDRESS_LIMIT:X}"
        raise PatchSetError(msg)
    return Region(_text(table, "name", where), start, size, _evidence(table, where))


def _entry(table: dict[str, object], regions: tuple[Region, ...], where: str) -> Entry:
    _check_keys(table, _ENTRY_KEYS, where)
    address = _address(table, "address", where)
    expected = _hex(table, "expected", where)
    replacement = _hex(table, "replacement", where)
    if len(expected) != len(replacement):
        msg = f"{where}: expected is {len(expected)} bytes but replacement is {len(replacement)}"
        raise PatchSetError(msg)
    if expected == replacement:
        msg = f"{where}: replacement is identical to expected (a no-op)"
        raise PatchSetError(msg)
    if not any(region.contains(address, len(expected)) for region in regions):
        msg = f"{where}: 0x{address:X}+{len(expected)} is outside every declared region"
        raise PatchSetError(msg)
    return Entry(
        address, expected, replacement, _text(table, "reason", where), _evidence(table, where)
    )


def _check_keys(table: dict[str, object], allowed: frozenset[str], where: str) -> None:
    unknown = sorted(set(table) - allowed)
    if unknown:
        msg = f"{where}: unknown key(s) {', '.join(unknown)}"
        raise PatchSetError(msg)
    missing = sorted(allowed - set(table))
    if missing:
        msg = f"{where}: missing key(s) {', '.join(missing)}"
        raise PatchSetError(msg)


def _tables(doc: dict[str, object], key: str, where: str) -> list[dict[str, object]]:
    value = doc[key]
    if not isinstance(value, list) or not value or not all(isinstance(t, dict) for t in value):
        msg = f"{where}: {key} must be a non-empty array of tables ([[{key}]])"
        raise PatchSetError(msg)
    return value


def _text(table: dict[str, object], key: str, where: str) -> str:
    value = table[key]
    if not isinstance(value, str) or not value.strip():
        msg = f"{where}: {key} must be a non-empty string"
        raise PatchSetError(msg)
    return value


def _integer(table: dict[str, object], key: str, where: str) -> int:
    value = table[key]
    if not isinstance(value, int) or isinstance(value, bool):
        msg = f"{where}: {key} must be an integer"
        raise PatchSetError(msg)
    return value


def _address(table: dict[str, object], key: str, where: str) -> int:
    value = _integer(table, key, where)
    if not 0 <= value < ADDRESS_LIMIT:
        msg = f"{where}: {key} {value:#x} is not a 32-bit address"
        raise PatchSetError(msg)
    return value


def _hex(table: dict[str, object], key: str, where: str) -> bytes:
    text = _text(table, key, where)
    try:
        return bytes.fromhex(text)
    except ValueError as exc:
        msg = f"{where}: {key} is not hex bytes: {text!r}"
        raise PatchSetError(msg) from exc


def _evidence(table: dict[str, object], where: str) -> str:
    link = _text(table, "evidence", where)
    match = _EVIDENCE_RE.fullmatch(link)
    if match is None or ".." in match[1].split("/"):
        msg = f"{where}: evidence {link!r} must be a repository-relative 'path.md#anchor' link"
        raise PatchSetError(msg)
    return link
