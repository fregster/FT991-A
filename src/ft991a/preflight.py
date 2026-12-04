"""Pre-flight checks on a built image, run before the maintainer flashes it.

``ft991a preflight`` re-derives the static checks that the bench procedures require before
a modified image is flashed (``docs/bench/flash-tft.md``, ``flash-main.md`` and
``flash-dsp.md``, section 4). It does not trust how the image was made: it identifies the
stock file, rebuilds the image from stock and the patch sets, compares the result with the
image and its manifest, and checks the image against stock on its own terms. It writes
nothing; :meth:`Report.to_markdown` is the text that goes into the bench log.

Every check is always reported. One ``FAIL`` means the image is not flashed. ``WARN`` is
reported but does not fail the run; only check T6 produces it (:data:`LOW_WINDOW_SEVERITY`).

The reference census for the display (TFT) image covers the whole image and counts only
what is not in stock: an aligned word, a ``mov.l @(disp,PC)`` literal or a branch that
stock already has (at the same place, with the same value) is not new. Like the build's
own refusals (:mod:`ft991a.display_fw`), it cannot see addresses computed at run time, so
review of every TFT patch is still required.
"""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Final

from ft991a import (
    __version__,
    build,
    display_fw,
    dsp_fw,
    known_files,
    main_fw,
    sfl,
    srec,
    tft_images,
)
from ft991a.errors import Ft991aError, PatchError
from ft991a.patchset import SECTION_BYTES, distinct_repacks

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence

    from ft991a import glyphs
    from ft991a.patchset import DerivedImage, NewSection, PatchSet, Region


class Status(StrEnum):
    """The result of one check."""

    PASS = "PASS"  # noqa: S105 - a check result, not a password
    WARN = "WARN"
    FAIL = "FAIL"


_FLASH_TFT: Final = "docs/bench/flash-tft.md#4-before-you-start"

#: The cached CS0 window. ``analysis/tft/display_options.md`` section 12 does not refuse
#: literals in it, because small constants (sizes, masks, counts) are literals in this range
#: all over the code; a NOR flash ignores plain writes.
LOW_WINDOW: Final = display_fw.Range(0x00000000, 0x04000000, "the cached CS0 window", _FLASH_TFT)

#: How check T6 (a new ``mov.l`` literal in :data:`LOW_WINDOW`) is reported: every such
#: literal is listed for review by hand, but does not fail the run (maintainer decision,
#: 2026-12-02; ``flash-tft.md`` section 4 step 3). Set it to ``Status.FAIL`` to refuse them;
#: nothing else needs to change.
LOW_WINDOW_SEVERITY: Final = Status.WARN

#: Stock TFT V02.00 reset PC and initial stack pointer (``display_options.md`` section 12).
TFT_VECTORS: Final = (0x0C000800, 0xFFF80400)
#: MAIN reset vector and the two vectors after it (``analysis/main/NOTES.md`` section 2).
MAIN_VECTOR_BYTES: Final = 12
#: How many items a failing check or the change list shows before it summarises the rest.
SHOWN: Final = 8

#: The change list in the report joins changed ranges closer together than this.
MERGE_GAP: Final = 16

_LONG_BRANCHES: Final = (0xA, 0xB)  # bra, bsr
_SHORT_BRANCHES: Final = (0x89, 0x8B, 0x8D, 0x8F)  # bt, bf, bt/s, bf/s
_LITERAL_LOAD: Final = 0xD  # mov.l @(disp,PC),Rn
_CHUNK: Final = 4096


@dataclass(frozen=True, slots=True)
class Check:
    """One reported check: an ID such as ``T4``, what it checks, where the rule comes from."""

    ident: str
    title: str
    source: str
    status: Status
    detail: str


@dataclass(frozen=True, slots=True)
class Report:
    """Every check on one image, with the hashes of the inputs and the changed byte ranges.

    ``changes`` lists ``(start, end)`` address ranges where the image differs from stock
    (including bytes that only one of them loads), or is ``None`` if either file did not
    parse far enough to compare.
    """

    target: known_files.Kind
    image_sha256: str
    stock_sha256: str
    patch_sets: tuple[tuple[str, str], ...]
    manifest_sha256: str
    checks: tuple[Check, ...]
    changes: tuple[tuple[int, int], ...] | None

    @property
    def passed(self) -> bool:
        """True if no check failed (warnings allowed)."""
        return all(check.status is not Status.FAIL for check in self.checks)

    def to_markdown(self, image_name: str, stock_name: str) -> str:
        """The report as Markdown for the bench log, naming the two files as given."""
        lines = [
            f"## ft991a preflight: {'PASS' if self.passed else 'FAIL'}",
            "",
            "| input | value |",
            "|---|---|",
            f"| tool | ft991a {__version__} |",
            f"| target | {self.target} |",
            f"| image | `{_cell(image_name)}` `{self.image_sha256}` |",
            f"| stock | `{_cell(stock_name)}` `{self.stock_sha256}` |",
        ]
        lines += [f"| patch set | `{name}` `{sha}` |" for name, sha in self.patch_sets]
        lines += [
            f"| manifest | `{self.manifest_sha256}` |",
            "",
            "| ID | check | source | result | detail |",
            "|---|---|---|---|---|",
        ]
        lines += [
            f"| {c.ident} | {c.title} | {c.source} | **{c.status}** | {_cell(c.detail)} |"
            for c in self.checks
        ]
        lines.append("")
        if self.changes is None:
            lines.append("Changed byte ranges: not available (a file did not parse).")
        else:
            total = sum(end - start for start, end in self.changes)
            lines += [
                (
                    f"Changed byte ranges: {total} bytes in {len(self.changes)} ranges. Ranges "
                    f"less than {MERGE_GAP} bytes apart are shown merged, with the count of "
                    "changed bytes in each."
                ),
                "",
            ]
            lines += [
                f"- `0x{start:08X}`-`0x{end - 1:08X}`: {changed} of {end - start} bytes changed"
                for start, end, changed in _merged(self.changes)
            ]
        return "\n".join(lines) + "\n"


def _merged(spans: Sequence[tuple[int, int]]) -> list[tuple[int, int, int]]:
    """``(start, end, changed bytes)``, joining spans less than :data:`MERGE_GAP` bytes apart."""
    merged: list[tuple[int, int, int]] = []
    for start, end in spans:
        if merged and start - merged[-1][1] < MERGE_GAP:
            first, _, changed = merged[-1]
            merged[-1] = (first, end, changed + end - start)
        else:
            merged.append((start, end, end - start))
    return merged


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


@dataclass(frozen=True, slots=True)
class _Inputs:
    image: bytes
    stock: bytes
    patch_sets: Sequence[PatchSet]
    manifest: bytes
    kind: known_files.Kind
    #: The changed ranges, or why they could not be found.
    changes: tuple[tuple[int, int], ...] | str
    #: The fonts ``[[generated]]`` records draw with, by name.
    fonts: Mapping[str, glyphs.Font] = field(default_factory=dict)


def run(
    image: bytes,
    stock: bytes,
    patch_sets: Sequence[PatchSet],
    manifest: bytes,
    fonts: Mapping[str, glyphs.Font] | None = None,
) -> Report:
    """Run every check for the image's target and return the report.

    ``fonts`` are what ``[[generated]]`` records draw with (:mod:`ft991a.fonts`).

    Raises:
        PatchError: no patch sets were given, or the target cannot be told from the stock
            file or the patch sets.
    """
    if not patch_sets:
        msg = "no patch sets given"
        raise PatchError(msg)
    kind = _kind(stock, patch_sets)
    try:
        changes: tuple[tuple[int, int], ...] | str = _changes(kind, stock, image)
    except (Ft991aError, ValueError) as exc:
        changes = str(exc)
    inputs = _Inputs(image, stock, patch_sets, manifest, kind, changes, fonts or {})
    checks = tuple(
        _checked(inputs, ident, title, source, body)
        for ident, title, source, body in (*_COMMON, *_BY_KIND[kind])
    )
    return Report(
        target=kind,
        image_sha256=known_files.sha256(image),
        stock_sha256=known_files.sha256(stock),
        patch_sets=tuple(sorted((p.name, p.sha256) for p in patch_sets)),
        manifest_sha256=known_files.sha256(manifest),
        checks=checks,
        changes=None if isinstance(changes, str) else changes,
    )


def _kind(stock: bytes, patch_sets: Sequence[PatchSet]) -> known_files.Kind:
    known = known_files.identify(stock)
    if known is not None and known.kind in _BY_KIND:
        return known.kind
    targets = sorted({p.target for p in patch_sets})
    if len(targets) != 1:
        msg = f"cannot tell the target: the patch sets name {', '.join(targets)}"
        raise PatchError(msg)
    return targets[0]


def _checked(
    inputs: _Inputs,
    ident: str,
    title: str,
    source: str,
    body: Callable[[_Inputs], tuple[Status, str]],
) -> Check:
    try:
        status, detail = body(inputs)
    except (Ft991aError, ValueError) as exc:
        status, detail = Status.FAIL, f"could not check: {exc}"
    return Check(ident, title, source, status, detail)


# --- comparison


def _flat(kind: known_files.Kind, raw: bytes) -> tuple[int, bytes, bytes]:
    """``(first address, bytes, covered)``: the memory a file loads, with a 0/1 coverage map."""
    if kind is known_files.Kind.DISPLAY:
        return display_fw.LOAD_ADDRESS, raw, b"\x01" * len(raw)
    if kind is known_files.Kind.MAIN:
        main = main_fw.MainFirmware.from_bytes(raw, verify_checksum=False)
        covered = bytearray(main_fw.IMAGE_SIZE)
        for record in main.records:
            if record.is_data:
                covered[record.address : record.end] = b"\x01" * len(record.data)
        return 0, main.image(), bytes(covered)
    dsp = dsp_fw.DspFirmware.from_bytes(raw)
    data = bytearray(dsp_fw.L2_END - dsp_fw.L2_START)
    covered = bytearray(len(data))
    for section in dsp.sections:
        offset = section.load_address - dsp_fw.L2_START
        data[offset : offset + len(section.data)] = section.data
        covered[offset : offset + len(section.data)] = b"\x01" * len(section.data)
    return dsp_fw.L2_START, bytes(data), bytes(covered)


def _changes(kind: known_files.Kind, stock: bytes, image: bytes) -> tuple[tuple[int, int], ...]:
    """Address ranges where ``image`` differs from ``stock`` in content or coverage."""
    base, old, old_cov = _flat(kind, stock)
    _, new, new_cov = _flat(kind, image)
    size = min(len(old), len(new))  # only a TFT image can differ in size from stock
    spans: list[tuple[int, int]] = []
    start: int | None = None
    for chunk in range(0, size, _CHUNK):
        stop = min(chunk + _CHUNK, size)
        if old[chunk:stop] == new[chunk:stop] and old_cov[chunk:stop] == new_cov[chunk:stop]:
            if start is not None:
                spans.append((start, chunk))
                start = None
            continue
        for offset in range(chunk, stop):
            differs = old[offset] != new[offset] or old_cov[offset] != new_cov[offset]
            if differs and start is None:
                start = offset
            elif not differs and start is not None:
                spans.append((start, offset))
                start = None
    end = max(len(old), len(new))
    if start is None and end > size:
        start = size  # bytes only one of the files has are changed
    if start is not None:
        spans.append((start, end))
    return tuple((base + s, base + e) for s, e in spans)


def _outside(spans: Iterable[tuple[int, int]], regions: Iterable[Region]) -> list[tuple[int, int]]:
    """The parts of ``spans`` that no region covers."""
    cuts = sorted((region.start, region.end) for region in regions)
    out: list[tuple[int, int]] = []
    for start, end in spans:
        cursor = start
        for low, high in cuts:
            if high <= cursor or low >= end:
                continue
            if low > cursor:
                out.append((cursor, low))
            cursor = max(cursor, high)
        if cursor < end:
            out.append((cursor, end))
    return out


def _listed(items: Sequence[str]) -> str:
    shown = ", ".join(items[:SHOWN])
    more = len(items) - SHOWN
    return shown if more <= 0 else f"{shown} and {more} more"


def _span(start: int, end: int) -> str:
    return f"0x{start:08X}-0x{end - 1:08X}"


# --- every target


def _base(inputs: _Inputs) -> tuple[Status, str]:
    digest = known_files.sha256(inputs.stock)
    known = known_files.identify(inputs.stock)
    problems: list[str] = []
    if known is None:
        problems.append(f"stock {digest} is not pinned in known_files")
    else:
        if known.model is not known_files.Model.FT991A:
            problems.append(f"stock {known.name} {known.version} is {known.model} firmware")
        if known.origin is not known_files.Origin.YAESU:
            problems.append(f"stock {known.name} {known.version} is not a Yaesu file")
        if not known.provenance_verified:
            problems.append(f"stock {known.name} {known.version} has unverified provenance")
        if known.kind is not inputs.kind:
            problems.append(f"stock is {known.kind}, but the patch sets target {inputs.kind}")
    wrong = sorted({p.name for p in inputs.patch_sets if p.base != digest})
    if wrong:
        problems.append(f"patch sets {', '.join(wrong)} name a different base")
    targets = sorted({p.name for p in inputs.patch_sets if p.target is not inputs.kind})
    if targets:
        problems.append(f"patch sets {', '.join(targets)} do not target {inputs.kind}")
    if problems:
        return Status.FAIL, "; ".join(problems)
    assert known is not None  # noqa: S101 - problems is non-empty when it is None
    return Status.PASS, f"Yaesu {known.name} {known.version}, provenance verified, {digest}"


def _rebuild(inputs: _Inputs) -> tuple[Status, str]:
    rebuilt = build.apply_patch_sets(inputs.stock, inputs.patch_sets, inputs.fonts).image
    digest = known_files.sha256(rebuilt)
    if rebuilt != inputs.image:
        image = known_files.sha256(inputs.image)
        return Status.FAIL, f"the rebuild is {digest}, but the image is {image}"
    return Status.PASS, f"rebuilt byte for byte: {digest}"


def _manifest(inputs: _Inputs) -> tuple[Status, str]:
    try:
        document = json.loads(inputs.manifest)
        output = document["output"]["sha256"]
        base = document["base"]["sha256"]
        listed = sorted(entry["sha256"] for entry in document["patch_sets"])
        tool = document["tool"]["version"]
    except (KeyError, TypeError, ValueError) as exc:
        return Status.FAIL, f"not a build manifest: {exc!r}"
    problems: list[str] = []
    if output != known_files.sha256(inputs.image):
        problems.append(f"output.sha256 is {output}, not the image's hash")
    if base != known_files.sha256(inputs.stock):
        problems.append(f"base.sha256 is {base}, not the stock file's hash")
    if listed != sorted(p.sha256 for p in inputs.patch_sets):
        problems.append("its patch_sets are not the patch sets given")
    if problems:
        return Status.FAIL, "; ".join(problems)
    return Status.PASS, f"output, base and patch-set hashes match (built by ft991a {tool})"


def _confined(inputs: _Inputs) -> tuple[Status, str]:
    changes = _need_changes(inputs)
    regions = [region for p in inputs.patch_sets for region in p.regions]
    outside = _outside(changes, regions)
    if outside:
        return Status.FAIL, "outside every declared region: " + _listed(
            [_span(start, end) for start, end in outside]
        )
    total = sum(end - start for start, end in changes)
    return (
        Status.PASS,
        f"{total} bytes in {len(changes)} ranges, all inside the {len(regions)} declared regions",
    )


def _need_changes(inputs: _Inputs) -> tuple[tuple[int, int], ...]:
    if isinstance(inputs.changes, str):
        raise PatchError(inputs.changes)
    return inputs.changes


# --- display image (TFT)


def _words(raw: bytes) -> tuple[int, ...]:
    count = len(raw) // 4
    return struct.unpack(f">{count}I", raw[: 4 * count])


def _halfwords(raw: bytes) -> tuple[int, ...]:
    count = len(raw) // 2
    return struct.unpack(f">{count}H", raw[: 2 * count])


def _hits(value: int, targets: Iterable[display_fw.Range]) -> bool:
    return any(target.contains(value) for target in targets)


def _pointers(raw: bytes, targets: Sequence[display_fw.Range]) -> set[str]:
    """Every aligned word whose value lies in ``targets``."""
    return {
        f"word at 0x{display_fw.LOAD_ADDRESS + 4 * index:08X} = 0x{value:08X}"
        for index, value in enumerate(_words(raw))
        if _hits(value, targets)
    }


def _literals(raw: bytes, targets: Sequence[display_fw.Range]) -> set[str]:
    """Every ``mov.l @(disp,PC),Rn`` whose literal lies in ``targets``."""
    words = _words(raw)
    found: set[str] = set()
    for index, op in enumerate(_halfwords(raw)):
        if op >> 12 != _LITERAL_LOAD:
            continue
        slot = index // 2 + 1 + (op & 0xFF)
        if slot < len(words) and _hits(words[slot], targets):
            here = display_fw.LOAD_ADDRESS + 2 * index
            found.add(
                f"mov.l at 0x{here:08X} loads 0x{words[slot]:08X} "
                f"(literal at 0x{display_fw.LOAD_ADDRESS + 4 * slot:08X})"
            )
    return found


def _branches(raw: bytes, targets: Sequence[display_fw.Range]) -> set[str]:
    """Every ``bra``/``bsr``/``bt``/``bf`` (with or without ``/s``) landing in ``targets``."""
    found: set[str] = set()
    for index, op in enumerate(_halfwords(raw)):
        if op >> 12 in _LONG_BRANCHES:
            displacement = (op & 0xFFF) - ((op & 0x800) << 1)
        elif op >> 8 in _SHORT_BRANCHES:
            displacement = (op & 0xFF) - ((op & 0x80) << 1)
        else:
            continue
        here = display_fw.LOAD_ADDRESS + 2 * index
        destination = here + 4 + 2 * displacement
        if _hits(destination, targets):
            found.add(f"0x{op:04X} at 0x{here:08X} branches to 0x{destination:08X}")
    return found


def _new(
    inputs: _Inputs,
    census: Callable[[bytes, Sequence[display_fw.Range]], set[str]],
    targets: Sequence[display_fw.Range],
) -> list[str]:
    return sorted(census(inputs.image, targets) - census(inputs.stock, targets))


def _tft_size(inputs: _Inputs) -> tuple[Status, str]:
    size, stock = len(inputs.image), len(inputs.stock)
    if size != stock:
        return Status.FAIL, f"0x{size:X} bytes; stock is 0x{stock:X}"
    return Status.PASS, f"0x{size:X} bytes, the same as stock"


def _tft_vectors(inputs: _Inputs) -> tuple[Status, str]:
    found = _words(inputs.image)[:2]
    shown = ", ".join(f"0x{word:08X}" for word in found)
    if found != TFT_VECTORS or inputs.image[:8] != inputs.stock[:8]:
        return Status.FAIL, f"PC, SP are {shown or 'missing'}; stock is 0x0C000800, 0xFFF80400"
    return Status.PASS, f"PC, SP = {shown}, as stock"


def _tft_protected(inputs: _Inputs) -> tuple[Status, str]:
    touched = [
        f"{_span(r.start, r.end)} ({r.reason})"
        for r in display_fw.PROTECTED
        for start, end in _need_changes(inputs)
        if r.overlaps(start, end)
    ]
    if touched:
        return Status.FAIL, "changed: " + _listed(touched)
    driver = display_fw.BRANCH_TARGETS[0]
    return Status.PASS, f"no byte changed in {_span(driver.start, driver.end)}"


def _tft_driver(inputs: _Inputs) -> tuple[Status, str]:
    new = _new(inputs, _pointers, display_fw.POINTER_TARGETS)
    new += _new(inputs, _branches, display_fw.BRANCH_TARGETS)
    new += _new(inputs, _literals, display_fw.POINTER_TARGETS)
    if new:
        return Status.FAIL, "new: " + _listed(new)
    return Status.PASS, "no new aligned word, branch or mov.l literal reaches the driver"


def _tft_flash_window(inputs: _Inputs) -> tuple[Status, str]:
    new = _new_code_literals(inputs, display_fw.LITERAL_TARGETS)
    if new:
        return Status.FAIL, "new: " + _listed(new)
    return Status.PASS, "no new mov.l literal in 0x20000000-0x23FFFFFF or the driver"


def _data_spans(raw: bytes, derived: Sequence[DerivedImage]) -> list[tuple[int, int]]:
    """Image pixel data and headers in ``raw`` (not code): table images and derived cells."""
    spans = tft_images.pixel_spans(raw) + tft_images.header_spans(raw)
    for item in derived:
        address = _word(raw, item.address)
        header = tft_images.Header.read(raw, address)
        spans += [
            (item.address, item.address + 4),
            (header.data, header.data + header.size),
            (address, address + header.length),
        ]
    return spans


def _code_literals(
    raw: bytes, targets: Sequence[display_fw.Range], derived: Sequence[DerivedImage]
) -> set[str]:
    """:func:`_literals`, without ``mov.l`` sites in image pixel data or headers (not code)."""
    spans = _data_spans(raw, derived)
    return {
        site
        for site in _literals(raw, targets)
        if not any(start <= int(site.split()[2], 16) < end for start, end in spans)
    }


def _new_code_literals(inputs: _Inputs, targets: Sequence[display_fw.Range]) -> list[str]:
    """New :func:`_code_literals` sites; the image's derived cells exist only in the image."""
    derived = [item for p in inputs.patch_sets for item in p.images]
    image = _code_literals(inputs.image, targets, derived)
    return sorted(image - _code_literals(inputs.stock, targets, ()))


def _tft_low_window(inputs: _Inputs) -> tuple[Status, str]:
    tables = [
        s
        for p in inputs.patch_sets
        if p.target is known_files.Kind.DISPLAY
        for s in p.sections
        if s.kind == SECTION_BYTES
    ]

    def inside(site: str, section: NewSection) -> bool:
        return section.address <= int(site.split()[2], 16) < section.end

    found = _new_code_literals(inputs, (LOW_WINDOW,))
    new = [site for site in found if not any(inside(site, s) for s in tables)]
    # a bytes section holds byte tables, not code: its mov.l-shaped halfwords are not loads
    skipped = "".join(
        f"; bytes section 0x{s.address:08X} ({len(s.data)} bytes): "
        f"{sum(inside(site, s) for site in found)} mov.l-shaped halfword(s) not checked"
        for s in tables
    )
    if new:
        return LOW_WINDOW_SEVERITY, f"{len(new)} new, review each: " + ", ".join(new) + skipped
    return (
        Status.PASS,
        "no new mov.l literal in 0x00000000-0x03FFFFFF outside image data" + skipped,
    )


def _tft_images(inputs: _Inputs) -> tuple[Status, str]:
    repacks = [r for r, _ in distinct_repacks(inputs.patch_sets)]
    derived = [i for p in inputs.patch_sets for i in p.images]
    if not repacks and not derived:
        return Status.PASS, "no [[image]], [[generated]] or [[repack]] records"
    image, stock = inputs.image, inputs.stock
    problems = [
        f"repacked image {index} does not decode to its stock pixels"
        for r in repacks
        for index in r.images
        if tft_images.stock_image(image, index).pixmap()
        != tft_images.stock_image(stock, index).pixmap()
    ]
    targets: set[int] = set()
    allowed: set[int] = set()
    for item in derived:
        header = _word(image, item.address)
        # the cell, the header, and the pixel data, which tft_images.place puts right after
        # the cell: stock painters keep sprite data addresses in their literal pools
        # (images.md §2). The header's +16 word must say the same (checked before decoding).
        data = item.address + tft_images.CELL
        if (pointer := _word(image, header + 16)) != data:
            problems.append(f"image {item.name}: header data 0x{pointer:08X} is not 0x{data:08X}")
        elif tft_images.read_image(image, header).pixmap() != tft_images.decode(
            *_expected(stock, item, inputs.fonts)
        ):
            problems.append(f"image {item.name} at 0x{item.address:08X} does not decode as derived")
        if item.table_word is not None and _word(image, item.table_word) != header:
            problems.append(f"image {item.name}: table entry 0x{item.table_word:08X} is not set")
        targets |= {item.address, header, data}
        allowed |= {item.address, header + 16} | {w for w in (item.table_word,) if w is not None}
    declared = [
        s for p in inputs.patch_sets if p.target is known_files.Kind.DISPLAY for s in p.sections
    ]
    problems += [
        f"section 0x{s.address:08X} does not hold its {len(s.data)} declared bytes"
        for s in declared
        if image[s.address - tft_images.LOAD_ADDRESS : s.end - tft_images.LOAD_ADDRESS] != s.data
    ]
    sections = [(s.address, s.end) for s in declared]
    problems += _bytes_sections(image, declared, targets | {s.address for s in declared})
    allowed |= {
        word for s in declared if s.kind == SECTION_BYTES for word in range(s.address, s.end - 3, 4)
    }
    freed = [
        (tft_images.repack(stock, r.images, r.start, r.end).free_start, r.end) for r in repacks
    ]
    for free, end in freed:
        stray = [
            word
            for word in tft_images.references(image, free, end, allowed)
            if (value := _word(image, word)) not in targets
            and not any(start <= value < end for start, end in sections)
        ]
        problems += [
            f"0x{word:08X} points into freed space, not at a derived image or a section"
            for word in stray
        ]
    if problems:
        return Status.FAIL, _listed(problems)
    return Status.PASS, (
        f"{sum(len(r.images) for r in repacks)} repacked image(s) keep their pixels; "
        f"{len(derived)} derived image(s) decode as derived; references into freed space "
        "land only on derived cells, headers and pixel data"
        + (f" or {len(sections)} declared section(s)" if sections else "")
        + "".join(_skipped(image, declared, freed))
    )


def _skipped(
    image: bytes, declared: Sequence[NewSection], freed: Sequence[tuple[int, int]]
) -> list[str]:
    """What T7 did not check: per bytes section, its words that read as freed-space addresses."""
    return [
        f"; bytes section 0x{s.address:08X} ({len(s.data)} bytes): "
        f"{_in_freed(image, s, freed)} word(s) read as freed-space addresses, not checked"
        for s in declared
        if s.kind == SECTION_BYTES
    ]


def _in_freed(image: bytes, section: NewSection, freed: Sequence[tuple[int, int]]) -> int:
    words = range(section.address, section.end - 3, 4)
    return sum(any(free <= _word(image, w) < end for free, end in freed) for w in words)


def _bytes_sections(image: bytes, declared: Sequence[NewSection], known: set[int]) -> list[str]:
    """Problems: a ``kind = "bytes"`` section holding a word equal to a known address.

    T7 does not read a bytes section's words as pointers, so this keeps one from hiding a
    pointer: any aligned word equal to a derived cell, header, pixel-data address or section
    start fails.
    """
    return [
        f"bytes section 0x{s.address:08X} holds the address 0x{value:08X} at 0x{word:08X}"
        for s in declared
        if s.kind == SECTION_BYTES
        for word in range(s.address, s.end - 3, 4)
        if (value := _word(image, word)) in known
    ]


def _word(image: bytes, address: int) -> int:
    offset = address - tft_images.LOAD_ADDRESS
    return int.from_bytes(image[offset : offset + 4], "big")


def _expected(
    stock: bytes, item: DerivedImage, fonts: Mapping[str, glyphs.Font]
) -> tuple[tft_images.ImageType, int, int, int, bytes]:
    encoded = build.derive(stock, item, fonts)
    return encoded.type, encoded.width, encoded.height, encoded.flags, encoded.data


# --- MAIN


def _main(raw: bytes) -> main_fw.MainFirmware:
    return main_fw.MainFirmware.from_bytes(raw, verify_checksum=False)


def _main_structure(inputs: _Inputs) -> tuple[Status, str]:
    main = main_fw.MainFirmware.from_bytes(inputs.image)
    if main.to_bytes() != inputs.image:
        return Status.FAIL, "decodes, but does not re-encode byte for byte"
    return (
        Status.PASS,
        (
            f"record checksums and CHECK SUM {main.computed_checksum():08X} valid; "
            "re-encodes byte for byte"
        ),
    )


def _main_preamble(inputs: _Inputs) -> tuple[Status, str]:
    old = sfl.decode(inputs.stock).with_header_checksum(0).preamble
    new = sfl.decode(inputs.image).with_header_checksum(0).preamble
    if old != new:
        return Status.FAIL, "the preamble differs from stock beyond the CHECK SUM value"
    return Status.PASS, f"{len(new)} lines, as stock apart from the CHECK SUM value"


def _main_records(inputs: _Inputs) -> tuple[list[str], list[srec.Record]]:
    """Problems with the stock records in the image, and the records the image adds.

    A record is matched by type, address and length. Every stock record must be in the
    image, in stock order; any other record in the image is added.
    """
    old = [_shape(r) for r in _main(inputs.stock).records]
    records = _main(inputs.image).records
    stock, new = set(old), {_shape(r) for r in records}
    problems = [
        f"S{kind} 0x{address:X}+{length}"
        for kind, address, length in old
        if (kind, address, length) not in new
    ]
    if not problems and [_shape(r) for r in records if _shape(r) in stock] != old:
        problems.append("stock records out of order")
    return problems, [r for r in records if _shape(r) not in stock]


def _shape(record: srec.Record) -> tuple[str, int, int]:
    return record.kind, record.address, len(record.data)


def _main_kept(inputs: _Inputs) -> tuple[Status, str]:
    missing, _ = _main_records(inputs)
    if missing:
        return Status.FAIL, "stock records missing, moved or resized: " + _listed(missing)
    count = len(_main(inputs.stock).records)
    return Status.PASS, f"all {count} stock records kept in order (type, address, length)"


def _main_added(inputs: _Inputs) -> tuple[Status, str]:
    _, added = _main_records(inputs)
    declared = _main(inputs.stock).sfl_file.header_checksum
    bad = [
        f"S{r.kind} 0x{r.address:X}+{len(r.data)}"
        for r in added
        if not r.is_data or r.address < declared.low or r.end > declared.high + 1
    ]
    limits = f"0x{declared.low:X}-0x{declared.high:X}"
    if bad:
        return Status.FAIL, f"not a data record inside the CHECK SUM range {limits}: " + _listed(
            bad
        )
    return Status.PASS, f"{len(added)} added data records, all inside {limits}"


def _main_vectors(inputs: _Inputs) -> tuple[Status, str]:
    old = _main(inputs.stock).image()[:MAIN_VECTOR_BYTES]
    new = _main(inputs.image).image()[:MAIN_VECTOR_BYTES]
    shown = ", ".join(f"0x{word:08X}" for word in _words(new))
    if old != new:
        return Status.FAIL, f"vectors are {shown}; stock differs"
    return Status.PASS, f"{shown}, as stock"


# --- DSP


def _dsp_structure(inputs: _Inputs) -> tuple[Status, str]:
    dsp = dsp_fw.DspFirmware.from_bytes(inputs.image)
    if dsp.to_bytes() != inputs.image:
        return Status.FAIL, "parses, but does not re-serialise byte for byte"
    return (
        Status.PASS,
        (
            f"{len(inputs.image)} bytes (limit {dsp_fw.MAX_FILE_SIZE}), checksum "
            f"{dsp_fw.checksum(inputs.image):08X}, {len(dsp.sections)} sections inside L2, "
            "no overlaps, terminator present"
        ),
    )


def _dsp_entry(inputs: _Inputs) -> tuple[Status, str]:
    old = dsp_fw.DspFirmware.from_bytes(inputs.stock).entry_point
    new = dsp_fw.DspFirmware.from_bytes(inputs.image).entry_point
    if old != new:
        return Status.FAIL, f"entry 0x{new:08X}; stock is 0x{old:08X}"
    return Status.PASS, f"entry 0x{new:08X}, as stock"


def _dsp_sections(inputs: _Inputs) -> tuple[Status, str]:
    old = dsp_fw.DspFirmware.from_bytes(inputs.stock).sections
    new = dsp_fw.DspFirmware.from_bytes(inputs.image).sections
    bad = [
        f"0x{before.load_address:08X}+{len(before.data)}"
        for index, before in enumerate(old)
        if index >= len(new)
        or new[index].load_address != before.load_address
        or len(new[index].data) < len(before.data)
    ]
    if bad:
        return Status.FAIL, "stock sections missing, moved or shrunk: " + _listed(bad)
    grown = sum(len(new[index].data) > len(before.data) for index, before in enumerate(old))
    added = len(new) - len(old)
    return Status.PASS, f"all {len(old)} stock sections kept in order; {grown} grown, {added} added"


# --- check tables

_Row = tuple[str, str, str, "Callable[[_Inputs], tuple[Status, str]]"]
_TFT_SOURCE: Final = "flash-tft §4.3; display_options §12"

_COMMON: Final[tuple[_Row, ...]] = (
    ("G1", "base identified", "flash-* §2; known_files", _base),
    ("G2", "rebuild matches", "flash-main/dsp §2 (`ft991a build`)", _rebuild),
    ("G3", "manifest matches", "flash-main/dsp §2 (manifest)", _manifest),
    ("G4", "diff confined to declared regions", "flash-tft §4.3; display_options §6.4", _confined),
)

_BY_KIND: Final[dict[known_files.Kind, tuple[_Row, ...]]] = {
    known_files.Kind.DISPLAY: (
        ("T1", "size equals stock", _TFT_SOURCE, _tft_size),
        ("T2", "reset vectors intact", _TFT_SOURCE, _tft_vectors),
        ("T3", "vectors and flash driver unchanged", _TFT_SOURCE, _tft_protected),
        ("T4", "no new reference into the flash driver", _TFT_SOURCE, _tft_driver),
        ("T5", "no new literal into 0x20000000-0x23FFFFFF", _TFT_SOURCE, _tft_flash_window),
        ("T6", "new literals into 0x00000000-0x03FFFFFF", _TFT_SOURCE, _tft_low_window),
        ("T7", "derived and repacked images", "analysis/tft/images.md", _tft_images),
    ),
    known_files.Kind.MAIN: (
        ("M1", "structure and checksums", "flash-main §4.3 (`ft991a verify`)", _main_structure),
        ("M2", "preamble unchanged but CHECK SUM", "flash-main §4.3", _main_preamble),
        ("M3", "stock records kept", "flash-main §4.3", _main_kept),
        ("M4", "added records inside CHECK SUM range", "main NOTES §1", _main_added),
        ("M5", "reset vectors unchanged", "main NOTES §2", _main_vectors),
    ),
    known_files.Kind.DSP: (
        ("D1", "structure and checksum", "flash-dsp §4.2; dsp_fw", _dsp_structure),
        ("D2", "entry point unchanged", "flash-dsp §4.2", _dsp_entry),
        ("D3", "stock sections kept", "flash-dsp §4.2", _dsp_sections),
    ),
}
