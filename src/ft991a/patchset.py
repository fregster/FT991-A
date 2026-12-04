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

from ft991a import known_files, tft_generated, tft_images, values
from ft991a.errors import PatchSetError

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

#: The only patch-set format version this tool understands.
FORMAT_VERSION: Final = 1
#: Firmware kinds a patch set may target.
TARGETS: Final = (known_files.Kind.MAIN, known_files.Kind.DSP, known_files.Kind.DISPLAY)
#: Addresses are 32-bit on every CPU in the radio.
ADDRESS_LIMIT: Final = 1 << 32

_NAME_RE: Final = re.compile(r"[a-z0-9][a-z0-9-]*")
_SHA256_RE: Final = re.compile(r"[0-9a-f]{64}")
#: ``<repo-relative path>.md#<anchor>``: no absolute paths, no parent directories.
_EVIDENCE_RE: Final = re.compile(r"([\w.-]+(?:/[\w.-]+)*\.md)#[\w-]+")
_TOP_KEYS: Final = frozenset({"format", "name", "description", "target", "base", "region"})
#: At least one of these must be present: guarded changes, new bytes, or derived TFT images.
_CHANGE_KEYS: Final = frozenset({"patch", "section", "image", "generated", "repack"})
_PLACED_KEYS: Final = frozenset({"name", "address", "sha256", "reason", "evidence"})
_IMAGE_KEYS: Final = _PLACED_KEYS | {"source", "transforms"}
_GENERATED_KEYS: Final = _PLACED_KEYS | {"generator", "params"}
_IMAGE_OPTIONAL: Final = frozenset({"encoding", "key", "slot", "retarget"})
_REPACK_KEYS: Final = frozenset({"images", "start", "size", "reason", "evidence"})
_SECTION_KEYS: Final = frozenset({"address", "data", "reason", "evidence"})
#: A display section's ``kind`` for byte tables that hold no addresses (preflight T7).
SECTION_BYTES: Final = "bytes"
#: Optional: RAM the set's code uses at run time but the image does not load (DSP only).
_RESERVE_KEYS: Final = frozenset({"address", "size", "reason", "evidence"})
#: Word alignment for new DSP bytes and reservations (as every stock section).
_DSP_ALIGN: Final = 4
_REGION_KEYS: Final = frozenset({"name", "start", "size", "evidence"})
_ENTRY_KEYS: Final = frozenset({"address", "replacement", "reason", "evidence"})
#: Exactly one of these: the stock bytes themselves, or (for more than EXPECTED_MAX bytes)
#: their SHA-256, so a patch set never carries a whole stock function (CLAUDE.md rule 1).
_EXPECTED_KEYS: Final = frozenset({"expected", "expected_sha256"})
#: The longest ``expected`` a patch set may spell out; longer ones use ``expected_sha256``.
EXPECTED_MAX: Final = 32
_SYMBOL_RE: Final = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_ASM_KEYS: Final = frozenset({"asm", "arch", "bytes", "assembler"})
#: GNU assembler targets, and the firmware each one may patch.
ARCHES: Final = {
    "tic6x": known_files.Kind.DSP,
    "h8300-sx": known_files.Kind.MAIN,
    "sh2a": known_files.Kind.DISPLAY,
}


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
class Assembly:
    """Instructions assembled by GNU ``as``, locked into the patch set as ``data``.

    The build uses ``data`` and never runs an assembler; ``tools/toolchain/assemble.py``
    produces and re-checks it, linked at ``address`` with each of ``symbols`` (absolute
    addresses the code refers to, such as branch targets) defined for the linker.
    """

    address: int
    arch: str
    source: str
    data: bytes
    assembler: str
    symbols: tuple[tuple[str, int], ...] = ()


@dataclass(frozen=True, slots=True)
class Entry:
    """One guarded change: ``expected`` must be at ``address`` before ``replacement`` is written.

    ``expected`` is ``None`` when the set gives only ``expected_sha256``: the SHA-256 of the
    stock bytes the replacement overwrites (as many as it has).
    """

    address: int
    expected: bytes | None
    replacement: bytes
    reason: str
    evidence: str
    assemblies: tuple[Assembly, ...] = ()
    expected_sha256: str | None = None

    @property
    def expected_digest(self) -> str:
        """The SHA-256 of the expected stock bytes, given or computed."""
        if self.expected is None:
            assert self.expected_sha256 is not None  # noqa: S101 - the parser gives one
            return self.expected_sha256
        return known_files.sha256(self.expected)

    def holds(self, actual: bytes) -> bool:
        """True if ``actual`` (the base's bytes at ``address``) is what the entry expects."""
        if self.expected is None:
            return known_files.sha256(actual) == self.expected_sha256
        return actual == self.expected

    @property
    def end(self) -> int:
        """One past the last address this entry writes."""
        return self.address + len(self.replacement)


@dataclass(frozen=True, slots=True)
class NewSection:
    """Bytes the stock file does not load or hold today, placed at ``address``.

    DSP: with ``extends`` set, the record that loads at ``extends`` grows: it must end
    exactly at ``address`` in the base, which also pins its length (``address - extends``).
    Without it, a new record is added. MAIN: new S-records in unused flash (``extends`` is
    refused). Either way the bytes may not overlap anything loaded. Display (TFT): our own
    read-only bytes in the space a ``[[repack]]`` in the same build frees (``extends`` is
    refused); the build writes them after the repack.
    """

    address: int
    data: bytes
    extends: int | None
    reason: str
    evidence: str
    assemblies: tuple[Assembly, ...] = ()
    #: Display only: ``"bytes"`` marks byte tables that hold no addresses (preflight T7
    #: does not read their words as pointers); ``None`` for code and pointer tables.
    kind: str | None = None

    @property
    def end(self) -> int:
        """One past the last address the new bytes load at."""
        return self.address + len(self.data)


@dataclass(frozen=True, slots=True)
class DerivedImage:
    """A TFT image the build re-derives or draws (no image bytes are committed).

    An ``[[image]]`` decodes stock image ``source`` and applies ``transforms`` in order; a
    ``[[generated]]`` record draws ``generator`` instead (:mod:`ft991a.tft_generated`, with
    ``source`` None). The result is encoded as ``encoding`` (with colour ``key`` for keyed
    row-RLE), then laid out at ``address`` as a pointer cell, the data and the header
    (:func:`ft991a.tft_images.place`). ``sha256`` pins the encoded data. With ``slot`` the
    header also fills that empty table entry; with ``retarget`` it replaces a used one. The
    stock image itself is left in place.
    """

    name: str
    source: int | None
    transforms: tuple[tft_images.Transform, ...]
    encoding: tft_images.ImageType | None
    key: int | None
    address: int
    slot: int | None
    retarget: int | None
    sha256: str
    reason: str
    evidence: str
    generator: tft_generated.Generator | None = None

    @property
    def table_word(self) -> int | None:
        """The table entry this image writes, if any."""
        index = self.slot if self.slot is not None else self.retarget
        return None if index is None else tft_images.TABLE + 4 * index


@dataclass(frozen=True, slots=True)
class Repack:
    """Stock TFT images that tile ``start``..``end``, re-encoded as row-RLE to free space."""

    images: tuple[int, ...]
    start: int
    size: int
    reason: str
    evidence: str

    @property
    def end(self) -> int:
        """One past the last byte of the block."""
        return self.start + self.size


@dataclass(frozen=True, slots=True)
class Reserve:
    """DSP RAM the set's code uses at run time (state, buffers) that the image does not load.

    The build refuses a reservation that overlaps anything loaded, any patched or new byte,
    or another reservation, in this or any other patch set built with it. Without it, two
    patch sets could put run-time state at the same address and nothing would notice.
    """

    address: int
    size: int
    reason: str
    evidence: str

    @property
    def end(self) -> int:
        """One past the last reserved address."""
        return self.address + self.size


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
    sections: tuple[NewSection, ...] = ()
    images: tuple[DerivedImage, ...] = ()
    repacks: tuple[Repack, ...] = ()
    reserves: tuple[Reserve, ...] = ()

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
        _check_keys(doc, _TOP_KEYS, source, optional=_CHANGE_KEYS | {"reserve"})
        if not _CHANGE_KEYS & set(doc):
            msg = (
                f"{source}: needs at least one [[patch]], [[section]], [[image]], "
                "[[generated]] or [[repack]]"
            )
            raise PatchSetError(msg)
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
        kind = known_files.Kind(target)
        entries = tuple(
            _entry(table, regions, kind, f"{source}: patch[{index}]")
            for index, table in enumerate(_tables(doc, "patch", source) if "patch" in doc else ())
        )
        sections = tuple(
            _section(table, regions, kind, f"{source}: section[{index}]")
            for index, table in enumerate(
                _tables(doc, "section", source) if "section" in doc else ()
            )
        )
        images = tuple(
            _image(table, regions, kind, f"{source}: image[{index}]")
            for index, table in enumerate(_tables(doc, "image", source) if "image" in doc else ())
        ) + tuple(
            _generated(table, regions, kind, f"{source}: generated[{index}]")
            for index, table in enumerate(
                _tables(doc, "generated", source) if "generated" in doc else ()
            )
        )
        repacks = tuple(
            _repack(table, regions, kind, f"{source}: repack[{index}]")
            for index, table in enumerate(_tables(doc, "repack", source) if "repack" in doc else ())
        )
        _refuse_duplicates([i.name for i in images], "image name", source)
        reserves = tuple(
            _reserve(table, regions, kind, f"{source}: reserve[{index}]")
            for index, table in enumerate(
                _tables(doc, "reserve", source) if "reserve" in doc else ()
            )
        )
        return cls(
            name=name,
            description=_text(doc, "description", source),
            target=known_files.Kind(target),
            base=base,
            regions=regions,
            entries=entries,
            sha256=known_files.sha256(raw),
            sections=sections,
            images=images,
            repacks=repacks,
            reserves=reserves,
        )

    def assemblers(self) -> tuple[str, ...]:
        """Every distinct assembler version the set's instruction bytes came from, sorted."""
        assemblies = [a for e in self.entries for a in e.assemblies]
        assemblies += [a for s in self.sections for a in s.assemblies]
        return tuple(sorted({a.assembler for a in assemblies}))

    def evidence_links(self) -> tuple[str, ...]:
        """Every distinct ``evidence`` link in the set, in file order."""
        links = [r.evidence for r in self.regions] + [e.evidence for e in self.entries]
        links += [s.evidence for s in self.sections] + [r.evidence for r in self.reserves]
        links += [i.evidence for i in self.images] + [r.evidence for r in self.repacks]
        return tuple(dict.fromkeys(links))


def find_overlap(spans: Iterable[tuple[int, int, str]]) -> tuple[str, str] | None:
    """Return the labels of the first two overlapping ``(start, end, label)`` spans, if any."""
    ordered = sorted(spans)
    for (_, prev_end, prev), (start, _, label) in itertools.pairwise(ordered):
        if start < prev_end:
            return prev, label
    return None


def distinct_repacks(patch_sets: Sequence[PatchSet]) -> list[tuple[Repack, str]]:
    """Every ``[[repack]]`` of a build with its set's name, identical records counted once.

    Records with the same images, start and size (in several sets, so that each set builds
    alone, or repeated in one set) are one repack, applied and checked once under the first
    set that names it: the result depends only on the base and those three fields, so the
    bytes are identical too. Records that differ are all kept, and the build's overlap check
    refuses any two whose blocks overlap.
    """
    seen: set[tuple[tuple[int, ...], int, int]] = set()
    out = []
    for p in patch_sets:
        for repack in p.repacks:
            key = (repack.images, repack.start, repack.size)
            if key not in seen:
                seen.add(key)
                out.append((repack, p.name))
    return out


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


def _entry(
    table: dict[str, object], regions: tuple[Region, ...], target: known_files.Kind, where: str
) -> Entry:
    _check_keys(table, _ENTRY_KEYS, where, optional=_EXPECTED_KEYS)
    if len(_EXPECTED_KEYS & set(table)) != 1:
        msg = f"{where}: give expected or expected_sha256 (exactly one)"
        raise PatchSetError(msg)
    address = _address(table, "address", where)
    replacement, new_asm = _value(table, "replacement", address, target, where)
    expected: bytes | None = None
    old_asm = digest = None
    if "expected" in table:
        expected, old_asm = _value(table, "expected", address, target, where)
        if len(expected) != len(replacement):
            msg = (
                f"{where}: expected is {len(expected)} bytes but replacement is {len(replacement)}"
            )
            raise PatchSetError(msg)
        if len(expected) > EXPECTED_MAX:
            msg = (
                f"{where}: expected spells out {len(expected)} stock bytes, more than "
                f"{EXPECTED_MAX}: give expected_sha256 (their SHA-256) instead"
            )
            raise PatchSetError(msg)
    else:
        digest = _text(table, "expected_sha256", where)
        if not _SHA256_RE.fullmatch(digest):
            msg = f"{where}: expected_sha256 must be a lower-case hex SHA-256, not {digest!r}"
            raise PatchSetError(msg)
    if (expected or b"") == replacement or digest == known_files.sha256(replacement):
        msg = f"{where}: replacement is identical to expected (a no-op)"
        raise PatchSetError(msg)
    if not any(region.contains(address, len(replacement)) for region in regions):
        msg = f"{where}: 0x{address:X}+{len(replacement)} is outside every declared region"
        raise PatchSetError(msg)
    assemblies = tuple(a for a in (old_asm, new_asm) if a is not None)
    return Entry(
        address,
        expected,
        replacement,
        _text(table, "reason", where),
        _evidence(table, where),
        assemblies,
        digest,
    )


def _section(
    table: dict[str, object], regions: tuple[Region, ...], target: known_files.Kind, where: str
) -> NewSection:
    if "extends" in table and target is not known_files.Kind.DSP:
        msg = f"{where}: extends is DSP-only; MAIN and display sections always add new bytes"
        raise PatchSetError(msg)
    if "kind" in table and target is not known_files.Kind.DISPLAY:
        msg = f"{where}: kind is display-only"
        raise PatchSetError(msg)
    _check_keys(table, _SECTION_KEYS, where, optional=frozenset({"extends", "kind"}))
    kind = _text(table, "kind", where) if "kind" in table else None
    if kind not in {None, SECTION_BYTES}:
        msg = f'{where}: kind {kind!r} is not "{SECTION_BYTES}"'
        raise PatchSetError(msg)
    address = _address(table, "address", where)
    data, assembly = _value(table, "data", address, target, where)
    if target is known_files.Kind.DISPLAY and assembly is None:
        msg = (
            f"{where}: display section data must be an asm value (sh2a code, or .long/.word "
            "tables), so the Rebuild check can re-assemble every byte"
        )
        raise PatchSetError(msg)
    if not any(region.contains(address, len(data)) for region in regions):
        msg = f"{where}: 0x{address:X}+{len(data)} is outside every declared region"
        raise PatchSetError(msg)
    extends = _address(table, "extends", where) if "extends" in table else None
    if extends is not None and extends >= address:
        msg = f"{where}: extends 0x{extends:X} must be below the new bytes at 0x{address:X}"
        raise PatchSetError(msg)
    return NewSection(
        address,
        data,
        extends,
        _text(table, "reason", where),
        _evidence(table, where),
        () if assembly is None else (assembly,),
        kind,
    )


def _display_only(target: known_files.Kind, what: str, where: str) -> None:
    if target is not known_files.Kind.DISPLAY:
        msg = f"{where}: [[{what}]] records are for the display (TFT) image only"
        raise PatchSetError(msg)


def _in_regions(address: int, length: int, regions: tuple[Region, ...], where: str) -> None:
    if not any(region.contains(address, length) for region in regions):
        msg = f"{where}: 0x{address:X}+{length} is outside every declared region"
        raise PatchSetError(msg)


def _index(table: dict[str, object], key: str, where: str) -> int:
    value = _integer(table, key, where)
    if not 1 <= value < tft_images.SLOTS:
        msg = f"{where}: {key} {value} is not an image index (1 to {tft_images.SLOTS - 1})"
        raise PatchSetError(msg)
    return value


def _image(
    table: dict[str, object], regions: tuple[Region, ...], target: known_files.Kind, where: str
) -> DerivedImage:
    _display_only(target, "image", where)
    _check_keys(table, _IMAGE_KEYS, where, optional=_IMAGE_OPTIONAL)
    transforms = table["transforms"]
    if not isinstance(transforms, list) or not all(isinstance(t, dict) for t in transforms):
        msg = f"{where}: transforms must be an array of tables (it may be empty)"
        raise PatchSetError(msg)
    steps = tuple(
        tft_images.parse_transform(step, f"{where}: transforms[{index}]")
        for index, step in enumerate(transforms)
    )
    return _placed(table, regions, where, _index(table, "source", where), steps, None)


def _generated(
    table: dict[str, object], regions: tuple[Region, ...], target: known_files.Kind, where: str
) -> DerivedImage:
    _display_only(target, "generated", where)
    _check_keys(table, _GENERATED_KEYS, where, optional=_IMAGE_OPTIONAL)
    params = table["params"]
    if not isinstance(params, dict):
        msg = f"{where}: params must be a table"
        raise PatchSetError(msg)
    generator = tft_generated.parse(_text(table, "generator", where), params, where)
    return _placed(table, regions, where, None, (), generator)


def _placed(  # noqa: PLR0913, PLR0917 - the record's parsed parts
    table: dict[str, object],
    regions: tuple[Region, ...],
    where: str,
    source: int | None,
    steps: tuple[tft_images.Transform, ...],
    generator: tft_generated.Generator | None,
) -> DerivedImage:
    """The keys ``[[image]]`` and ``[[generated]]`` share: name, encoding, placement."""
    name = _text(table, "name", where)
    if not _NAME_RE.fullmatch(name):
        msg = f"{where}: name {name!r} must be lower-case letters, digits and hyphens"
        raise PatchSetError(msg)
    encoding = None
    if "encoding" in table:
        text = _text(table, "encoding", where)
        if text not in tft_images.ENCODINGS:
            msg = f"{where}: encoding must be one of {', '.join(tft_images.ENCODINGS)}"
            raise PatchSetError(msg)
        encoding = tft_images.ENCODINGS[text]
    key = None
    if "key" in table:
        key = _integer(table, "key", where)
        if encoding is not tft_images.ImageType.KEYED_RLE or not 0 <= key <= tft_images.MAX_KEY:
            msg = f"{where}: key is an 0x00RRGGBB colour, given only with encoding keyed-rle"
            raise PatchSetError(msg)
    if "slot" in table and "retarget" in table:
        msg = f"{where}: give slot (an empty entry) or retarget (a used one), not both"
        raise PatchSetError(msg)
    address = _address(table, "address", where)
    _in_regions(address, tft_images.CELL, regions, where)
    sha256 = _text(table, "sha256", where)
    if not _SHA256_RE.fullmatch(sha256):
        msg = f"{where}: sha256 must be a lower-case hex SHA-256, not {sha256!r}"
        raise PatchSetError(msg)
    image = DerivedImage(
        name=name,
        source=source,
        transforms=steps,
        encoding=encoding,
        key=key,
        address=address,
        slot=_index(table, "slot", where) if "slot" in table else None,
        retarget=_index(table, "retarget", where) if "retarget" in table else None,
        sha256=sha256,
        reason=_text(table, "reason", where),
        evidence=_evidence(table, where),
        generator=generator,
    )
    if image.table_word is not None:
        _in_regions(image.table_word, 4, regions, where)
    return image


def _repack(
    table: dict[str, object], regions: tuple[Region, ...], target: known_files.Kind, where: str
) -> Repack:
    _display_only(target, "repack", where)
    _check_keys(table, _REPACK_KEYS, where)
    images = table["images"]
    if not isinstance(images, list) or not images:
        msg = f"{where}: images must be a non-empty array of image indices"
        raise PatchSetError(msg)
    indices = tuple(_index({"image": i}, "image", where) for i in images)
    _refuse_duplicates([str(i) for i in indices], "image", where)
    start = _address(table, "start", where)
    size = _integer(table, "size", where)
    if size < 1:
        msg = f"{where}: size must be positive"
        raise PatchSetError(msg)
    _in_regions(start, size, regions, where)
    for index in indices:
        _in_regions(tft_images.TABLE + 4 * index, 4, regions, where)
    return Repack(indices, start, size, _text(table, "reason", where), _evidence(table, where))


def _refuse_duplicates(items: list[str], what: str, where: str) -> None:
    repeated = sorted({item for item in items if items.count(item) > 1})
    if repeated:
        msg = f"{where}: {what} repeated: {', '.join(repeated)}"
        raise PatchSetError(msg)


def _reserve(
    table: dict[str, object], regions: tuple[Region, ...], target: known_files.Kind, where: str
) -> Reserve:
    if target is not known_files.Kind.DSP:
        msg = f"{where}: reserve is DSP-only (run-time RAM for new DSP code)"
        raise PatchSetError(msg)
    _check_keys(table, _RESERVE_KEYS, where)
    address = _address(table, "address", where)
    size = _integer(table, "size", where)
    if size < _DSP_ALIGN or address % _DSP_ALIGN or size % _DSP_ALIGN:
        msg = f"{where}: 0x{address:X}+{size:#x} must be non-empty and word-aligned"
        raise PatchSetError(msg)
    if not any(region.contains(address, size) for region in regions):
        msg = f"{where}: 0x{address:X}+{size:#x} is outside every declared region"
        raise PatchSetError(msg)
    return Reserve(address, size, _text(table, "reason", where), _evidence(table, where))


def _value(
    table: dict[str, object], key: str, address: int, target: known_files.Kind, where: str
) -> tuple[bytes, Assembly | None]:
    """Bytes from hex text, a typed value (``{f32_le = [...]}``) or an ``asm`` table."""
    value = table[key]
    if not isinstance(value, dict):
        return _hex(table, key, where), None
    where = f"{where}: {key}"
    if "asm" in value:
        return _assembly(value, address, target, where)
    if len(value) != 1:
        msg = f"{where}: a typed value has exactly one type key, not {', '.join(sorted(value))}"
        raise PatchSetError(msg)
    ((type_name, items),) = value.items()
    numbers = items if isinstance(items, list) else [items]
    try:
        return values.encode(type_name, numbers), None
    except PatchSetError as exc:
        msg = f"{where}: {exc}"
        raise PatchSetError(msg) from exc


def _assembly(
    table: dict[str, object], address: int, target: known_files.Kind, where: str
) -> tuple[bytes, Assembly]:
    _check_keys(table, _ASM_KEYS, where, optional=frozenset({"symbols"}))
    arch = _text(table, "arch", where)
    if ARCHES.get(arch) is not target:
        allowed = [name for name, kind in ARCHES.items() if kind is target]
        msg = f"{where}: arch {arch!r} cannot patch {target} firmware (use {', '.join(allowed)})"
        raise PatchSetError(msg)
    assembler = _text(table, "assembler", where)
    if not assembler.startswith("GNU assembler "):
        msg = f"{where}: assembler {assembler!r} must be the first line of 'as --version'"
        raise PatchSetError(msg)
    data = _hex(table, "bytes", where)
    symbols = table.get("symbols", {})
    if not isinstance(symbols, dict) or not all(_SYMBOL_RE.fullmatch(k) for k in symbols):
        msg = f"{where}: symbols must be a table of NAME = address"
        raise PatchSetError(msg)
    resolved = tuple(
        sorted((name, _address(symbols, name, f"{where}: symbols")) for name in symbols)
    )
    source = _text(table, "asm", where)
    return data, Assembly(address, arch, source, data, assembler, resolved)


def _check_keys(
    table: dict[str, object],
    required: frozenset[str],
    where: str,
    optional: frozenset[str] = frozenset(),
) -> None:
    unknown = sorted(set(table) - required - optional)
    if unknown:
        msg = f"{where}: unknown key(s) {', '.join(unknown)}"
        raise PatchSetError(msg)
    missing = sorted(required - set(table))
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
