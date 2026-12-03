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
  or branch into a refused target (:mod:`ft991a.display_fw`);
* for the display image, a ``[[repack]]`` whose images do not tile its block or whose block
  something else points into, or an ``[[image]]`` that does not derive to its pinned
  SHA-256, lies outside its patch set's regions or outside space a repack freed, fills a
  used table slot (``slot``) or retargets an empty one (:mod:`ft991a.tft_images`);
* for the display image, a ``[[section]]`` that does not lie inside space a ``[[repack]]``
  of the same build frees, or that overlaps a derived image there.

Entries are applied first, then new sections in address order, then repacks and derived
images. Display sections are written last, into the freed space, after the repack that
zeroed it. Derived images are always built from the stock originals in ``base``.

Writes outside declared regions are refused earlier, when the patch set is parsed
(:mod:`ft991a.patchset`). The result is deterministic: the same inputs always give the same
image and manifest bytes.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Protocol, Self

from ft991a import __version__, known_files, tft_generated, tft_images
from ft991a.display_fw import DisplayFirmware
from ft991a.dsp_fw import L2_END, L2_START, DspFirmware
from ft991a.errors import FormatError, PatchError, PatchSetError
from ft991a.main_fw import MainFirmware
from ft991a.patchset import find_overlap

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from ft991a import glyphs
    from ft991a.patchset import DerivedImage, Entry, NewSection, PatchSet, Repack, Reserve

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


def apply_patch_sets(
    base: bytes, patch_sets: Sequence[PatchSet], fonts: Mapping[str, glyphs.Font] | None = None
) -> BuildResult:
    """Apply ``patch_sets`` to the stock file ``base``.

    ``fonts`` (by name, :mod:`ft991a.fonts`) are what ``[[generated]]`` records draw with.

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
    plan = _tft_plan(base, patch_sets, fonts or {})
    overlap = find_overlap(
        [(e.address, e.end, f"patch {name} 0x{e.address:X}") for e, name in entries]
        + [(s.address, s.end, f"section {name} 0x{s.address:X}") for s, name in sections]
        + [(r.address, r.end, f"reserve {name} 0x{r.address:X}") for r, name in reserves]
        + plan.spans()
    ) or find_overlap(
        [(e.address, e.end, f"patch {name} 0x{e.address:X}") for e, name in entries]
        + [(r.start, r.end, f"repack {name} block 0x{r.start:X}") for r, name, _ in plan.repacks]
    )
    if overlap is not None:
        msg = f"{overlap[0]} overlaps {overlap[1]}"
        raise PatchError(msg)

    firmware = _apply_entries(_parse(known.kind, base), entries)

    records: list[dict[str, object]] = []
    for section, name in sections if known.kind is not known_files.Kind.DISPLAY else ():
        if not isinstance(firmware, DspFirmware | MainFirmware):  # pragma: no cover
            raise TypeError(known.kind)
        firmware = _load_section(firmware, section, name, records)

    extra: dict[str, object] = {}
    if plan.repacks or plan.derived or plan.sections:
        if not isinstance(firmware, DisplayFirmware):  # pragma: no cover
            raise TypeError(known.kind)
        firmware = plan.apply(base, firmware)
        extra["images"] = plan.records()

    if isinstance(firmware, DspFirmware):  # the parser allows reserves in DSP sets only
        for reserve, name in reserves:
            _check_reserve(firmware, reserve, name)

    image = firmware.to_bytes()
    rebuilt = _parse(known.kind, image)
    written = [(e.address, e.replacement) for e, _ in entries]
    written += [(s.address, s.data) for s, _ in sections]
    written += plan.written()
    msg = "a patch did not survive re-encoding"
    if any(rebuilt.read(address, len(data)) != data for address, data in written):
        raise AssertionError(msg)
    extra["reserved"] = [
        {"patch_set": name, "address": f"0x{r.address:08X}", "size": r.size} for r, name in reserves
    ]
    return BuildResult(known.name, image, _manifest(known, patch_sets, image, records, extra))


def _apply_entries(firmware: _Image, entries: Sequence[tuple[Entry, str]]) -> _Image:
    """Check each entry's ``expected`` bytes against the base, then write its replacement."""
    for entry, name in entries:
        try:
            actual = firmware.read(entry.address, len(entry.replacement))
        except ValueError as exc:
            msg = f"{name}: cannot read the base at 0x{entry.address:X}: {exc}"
            raise PatchError(msg) from exc
        if not entry.holds(actual):
            if entry.expected is None:
                msg = (
                    f"{name}: the base's {len(actual)} bytes at 0x{entry.address:X} have "
                    f"SHA-256 {known_files.sha256(actual)}, not the expected_sha256 "
                    f"{entry.expected_sha256}"
                )
            else:
                msg = (
                    f"{name}: the base holds {actual.hex()} at 0x{entry.address:X}, "
                    f"not the expected {entry.expected.hex()}"
                )
            raise PatchError(msg)
        firmware = firmware.patch(entry.address, entry.replacement)
    return firmware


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


@dataclass(frozen=True, slots=True)
class _TftPlan:
    """Every TFT ``[[repack]]`` and ``[[image]]`` of a build, derived from the stock file."""

    repacks: list[tuple[Repack, str, tft_images.Repacked]]
    derived: list[tuple[DerivedImage, PatchSet, tft_images.Placed]]
    #: ``(table word, header address, label)`` for every table entry the records write.
    table_writes: list[tuple[int, int, str]]
    #: Display ``[[section]]`` records: our own bytes in freed space.
    sections: list[tuple[NewSection, str]]

    def spans(self) -> list[tuple[int, int, str]]:
        """Every range the records write, labelled, for the overlap check.

        A repack counts only up to its freed space, which derived images may fill.
        """
        spans = [
            (r.start, result.free_start, f"repack {name} 0x{r.start:X}")
            for r, name, result in self.repacks
        ]
        spans += [(d.cell, d.end, f"image {p.name}/{i.name}") for i, p, d in self.derived]
        spans += [
            (word, word + 4, f"table entry 0x{word:X} ({label})")
            for word, _, label in self.table_writes
        ]
        return spans

    def apply(self, base: bytes, firmware: DisplayFirmware) -> DisplayFirmware:
        """Check every derived image's placement, then write repacks, images and table words."""
        repacked = [result for _, _, result in self.repacks]
        for image, patch_set, placed in self.derived:
            _check_derived(base, image, patch_set, placed, repacked)
        # Each derived image lies in a repack's freed space (checked above), so every block is
        # written once, with its images spliced in: image data is never read as code.
        blocks = {result.start: bytearray(result.block) for result in repacked}
        for _, _, placed in self.derived:
            home = next(r for r in repacked if r.start <= placed.cell < r.end)
            offset = placed.cell - home.start
            blocks[home.start][offset : offset + len(placed.block)] = placed.block
        for result in repacked:
            firmware = firmware.patch(result.start, bytes(blocks[result.start]), code=False)
        for word, header, _ in sorted(self.table_writes):
            firmware = firmware.patch(word, header.to_bytes(4, "big"))
        for section, name in self.sections:
            if not any(r.free_start <= section.address and section.end <= r.end for r in repacked):
                msg = (
                    f"{name}: section 0x{section.address:X}..0x{section.end:X} is not inside "
                    "space freed by a [[repack]]"
                )
                raise PatchError(msg)
            firmware = firmware.patch(section.address, section.data)
        return firmware

    def written(self) -> list[tuple[int, bytes]]:
        """The bytes the records leave in the image (a repack's freed tail may be reused)."""
        written = [
            (r.start, result.block[: result.free_start - r.start]) for r, _, result in self.repacks
        ]
        written += [(placed.cell, placed.block) for _, _, placed in self.derived]
        written += [(word, header.to_bytes(4, "big")) for word, header, _ in self.table_writes]
        return written

    def records(self) -> dict[str, object]:
        """The ``images`` part of the manifest (``sections`` only when there are any)."""
        records: dict[str, object] = {
            "repacks": [
                {
                    "patch_set": name,
                    "images": list(r.images),
                    "block": [f"0x{r.start:08X}", f"0x{r.end:08X}"],
                    "free": [f"0x{result.free_start:08X}", f"0x{r.end:08X}"],
                }
                for r, name, result in self.repacks
            ],
            "derived": [
                {
                    "patch_set": p.name,
                    "name": image.name,
                    "source": image.source,
                    "generator": _generator_name(image.generator),
                    "cell": f"0x{placed.cell:08X}",
                    "header": f"0x{placed.header:08X}",
                    "data": f"0x{placed.data:08X}",
                    "sha256": image.sha256,
                    "table_slot": image.slot if image.slot is not None else image.retarget,
                }
                for image, p, placed in self.derived
            ],
        }
        if self.sections:
            records["sections"] = [
                {"patch_set": name, "address": f"0x{s.address:08X}", "size": len(s.data)}
                for s, name in self.sections
            ]
        return records


def _generator_name(generator: tft_generated.Generator | None) -> str | None:
    if generator is None:
        return None
    return "glyph-strip" if isinstance(generator, tft_generated.GlyphStrip) else "arc-scale"


def _tft_plan(
    base: bytes, patch_sets: Sequence[PatchSet], fonts: Mapping[str, glyphs.Font]
) -> _TftPlan:
    repacks = [
        (repack, name, _repacked(base, repack, name)) for repack, name in _repacks(patch_sets)
    ]
    derived = [
        (image, p, _derived(base, image, p.name, fonts)) for p in patch_sets for image in p.images
    ]
    table_writes = [
        (tft_images.TABLE + 4 * index, header, f"repack {name} image {index}")
        for _, name, result in repacks
        for index, header in result.slots
    ]
    table_writes += [
        (image.table_word, placed.header, f"image {p.name}/{image.name}")
        for image, p, placed in derived
        if image.table_word is not None
    ]
    sections = [
        (section, p.name)
        for p in patch_sets
        if p.target is known_files.Kind.DISPLAY
        for section in p.sections
    ]
    return _TftPlan(repacks, derived, table_writes, sections)


def layout(
    base: bytes, patch_sets: Sequence[PatchSet], fonts: Mapping[str, glyphs.Font] | None = None
) -> list[tuple[str, int, str]]:
    """Fit every ``[[image]]`` into the space the ``[[repack]]`` records free, first fit.

    Returns ``(name, address, sha256)`` per image, in file order: the values an author puts
    in the patch set. The records' own ``address`` and ``sha256`` are ignored here.

    Raises:
        PatchError: a repack or derivation is refused, or the images do not fit.
    """
    free = [
        (result.free_start, result.end)
        for result in (_repacked(base, r, name) for r, name in _repacks(patch_sets))
    ]
    images = [image for p in patch_sets for image in p.images]
    encoded = [derive(base, image, fonts or {}) for image in images]
    addresses = tft_images.allocate(free, [tft_images.block_size(e) for e in encoded])
    return [(i.name, a, e.sha256) for i, a, e in zip(images, addresses, encoded, strict=True)]


def _repacks(patch_sets: Sequence[PatchSet]) -> list[tuple[Repack, str]]:
    """Every ``[[repack]]`` of a build with its set's name, identical records counted once.

    Records with the same images, start and size in several sets (so that the sets can be
    built alone or together) are one repack, applied once: the result depends only on the
    base and those three fields, so the bytes are identical too. Records that differ are all
    kept, and the build's overlap check refuses any two whose blocks overlap.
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


def _repacked(base: bytes, repack: Repack, name: str) -> tft_images.Repacked:
    try:
        return tft_images.repack(base, repack.images, repack.start, repack.end)
    except (PatchError, FormatError) as exc:
        msg = f"{name}: repack 0x{repack.start:X}: {exc}"
        raise PatchError(msg) from exc


def derive(
    base: bytes, image: DerivedImage, fonts: Mapping[str, glyphs.Font] | None = None
) -> tft_images.Encoded:
    """Re-derive the encoded data of ``image`` from the stock file ``base``.

    A ``[[generated]]`` image is drawn with ``fonts`` instead; its default encoding is opaque
    row-RLE, and keyed row-RLE takes :data:`~ft991a.tft_images.DEFAULT_KEY` unless ``key``
    is given.

    Without an ``encoding`` the source's own row-RLE type is kept (raw sources become
    opaque row-RLE); without a ``key`` a keyed image takes the source's key, or
    :data:`~ft991a.tft_images.DEFAULT_KEY`.

    Raises:
        PatchError: the source is empty, not decodable, or a transform does not fit it; or a
            generated image cannot be drawn or breaks its generator's rules.
    """
    try:
        if image.generator is not None:
            return _drawn(image, fonts or {})
        assert image.source is not None  # noqa: S101 - set for every [[image]] record
        source = tft_images.stock_image(base, image.source)
        keyed = source.header.type == tft_images.ImageType.KEYED_RLE
        default = tft_images.ImageType.KEYED_RLE if keyed else tft_images.ImageType.RLE
        kind = image.encoding or default
        key = image.key
        if kind is tft_images.ImageType.KEYED_RLE and key is None:
            key = source.header.key if keyed else tft_images.DEFAULT_KEY
        return tft_images.derive(base, image.source, image.transforms, kind, key)
    except (PatchError, PatchSetError, FormatError) as exc:
        msg = f"image {image.name}: {exc}"
        raise PatchError(msg) from exc


def drawn_key(image: DerivedImage) -> int | None:
    """The colour key a ``[[generated]]`` image is encoded with: ``None`` unless keyed-rle.

    Keyed-rle without a ``key`` uses :data:`~ft991a.tft_images.DEFAULT_KEY`.
    """
    if image.encoding is not tft_images.ImageType.KEYED_RLE:
        return None
    return tft_images.DEFAULT_KEY if image.key is None else image.key


def _drawn(image: DerivedImage, fonts: Mapping[str, glyphs.Font]) -> tft_images.Encoded:
    assert image.generator is not None  # noqa: S101 - the caller checks
    kind = image.encoding or tft_images.ImageType.RLE
    key = drawn_key(image)
    return tft_images.encode(tft_generated.draw(image.generator, fonts, key), kind, key)


def _derived(
    base: bytes, image: DerivedImage, name: str, fonts: Mapping[str, glyphs.Font]
) -> tft_images.Placed:
    encoded = derive(base, image, fonts)
    if encoded.sha256 != image.sha256:
        msg = (
            f"{name}: image {image.name} derives to data with SHA-256 {encoded.sha256}, "
            f"but the patch set pins {image.sha256}"
        )
        raise PatchError(msg)
    try:
        return tft_images.place(encoded, image.address)
    except PatchError as exc:
        msg = f"{name}: image {image.name}: {exc}"
        raise PatchError(msg) from exc


def _check_derived(
    base: bytes,
    image: DerivedImage,
    patch_set: PatchSet,
    placed: tft_images.Placed,
    repacked: Sequence[tft_images.Repacked],
) -> None:
    where = f"{patch_set.name}: image {image.name} 0x{placed.cell:X}..0x{placed.end:X}"
    if not any(r.contains(placed.cell, len(placed.block)) for r in patch_set.regions):
        msg = f"{where} is outside every declared region"
        raise PatchError(msg)
    if not any(r.free_start <= placed.cell and placed.end <= r.end for r in repacked):
        msg = f"{where} is not inside space freed by a [[repack]]"
        raise PatchError(msg)
    if image.slot is not None and tft_images.table_entry(base, image.slot):
        msg = f"{where}: table slot {image.slot} is not empty (use retarget to replace it)"
        raise PatchError(msg)
    if image.retarget is not None and not tft_images.table_entry(base, image.retarget):
        msg = f"{where}: table slot {image.retarget} is empty (use slot to fill it)"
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
    extra: dict[str, object],
) -> bytes:
    document: dict[str, object] = {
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
        "output": {"name": known.name, "sha256": known_files.sha256(image), "size": len(image)},
    }
    document.update(extra)
    return (json.dumps(document, indent=2, sort_keys=True) + "\n").encode("utf-8")
