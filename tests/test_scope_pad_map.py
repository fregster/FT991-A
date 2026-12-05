"""The pad map: no two TFT patch records in the pad overlap, and the engine's lie in verified pad.

The pad (0x0C001174-0x0C001FFF) is zero in stock and has no stock reference
(``layout_state2.md`` §13). Every record a TFT release patch set writes there, from every
``[[patch]]``, ``[[section]]`` and ``[[reserve]]``, is checked against every other (in one
set and across sets), and the tap and path records beside the state byte (S1's wrap table
and tap step, S2's path table, tap-rule word and path routine) lie in the census range
0x0C001B81-0x0C001BFF, below S1's filter at 0x0C001C00. Host-only: the patch-set files.
"""

import itertools
import tomllib
from pathlib import Path

from ft991a.patchset import PatchSet

REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
PAD = (0x0C001174, 0x0C002000)
#: §13's free range after the state byte 0x0C001B80, verified zero and unreferenced.
BESIDE_STATE = (0x0C001B81, 0x0C001C00)
#: The records that must lie in it, by (start, size).
ENGINE_PAD_RECORDS = {
    "wrap table": (0x0C001B81, 5),
    "path table": (0x0C001B88, 5),
    "tap step": (0x0C001B90, 34),
    "tap-rule word": (0x0C001BBC, 4),
    "path routine": (0x0C001BC0, 44),
}
FILTER = 0x0C001C00


def _tft_sets() -> list[Path]:
    products = tomllib.loads((REPO_ROOT / "release" / "products.toml").read_text())
    paths = {
        path
        for product in products["product"]
        if product["target"] == "display"
        for path in product["patch_sets"]
    }
    return sorted(REPO_ROOT / p for p in paths)


def pad_records() -> list[tuple[int, int, str]]:
    """``(start, end, what)`` of every record a TFT release set writes in the pad."""
    out = []
    for path in _tft_sets():
        patch_set = PatchSet.from_bytes(path.read_bytes(), source=path.name)
        spans = [
            *((e.address, len(e.replacement)) for e in patch_set.entries),
            *((s.address, len(s.data)) for s in patch_set.sections),
            *((r.address, r.size) for r in patch_set.reserves),
        ]
        out += [
            (start, start + size, f"{path.name} 0x{start:08X}")
            for start, size in spans
            if PAD[0] <= start < PAD[1]
        ]
    return sorted(out)


def test_the_release_sets_include_the_engine() -> None:
    names = {p.name for p in _tft_sets()}
    assert {"scope-layout.toml", "scope-layout-s2.toml"} <= names


def test_no_two_pad_records_overlap() -> None:
    records = pad_records()
    assert len(records) > len(ENGINE_PAD_RECORDS)
    for (_, a1, a), (b0, _, b) in itertools.pairwise(records):
        assert a1 <= b0, (a, b)
    assert all(end <= PAD[1] for _, end, _ in records)


def test_the_engine_records_beside_the_state_byte_lie_in_verified_pad() -> None:
    records = {start: end - start for start, end, _ in pad_records()}
    for what, (start, size) in ENGINE_PAD_RECORDS.items():
        assert records.get(start) == size, what
        assert BESIDE_STATE[0] <= start, what
        assert start + size <= BESIDE_STATE[1], what
    assert BESIDE_STATE[1] == FILTER
