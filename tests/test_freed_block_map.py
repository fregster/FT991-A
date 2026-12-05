"""The freed block's allocation table (``layout_state2.md`` §20) matches the patch sets.

The repack of frames 825-832 frees 0x0C098A20-0x0C0E3F80. §20 gives every range in it an
owner. Every section and reserve a TFT release set puts in the block (the engine's code and
tables, both drawing-context save areas, the New layout's hooks) must lie wholly inside one
§20 row that is not free (the rows are in order and do not overlap), and that row's owner
must be the set's: the engine (`scope-layout-s2.toml`) or the New layout
(`new-layout.toml`). Each derived or generated
image must start inside such a row (its size is known only to the build, which refuses
any overlap itself). No two sections or reserves overlap. Host-only: the patch-set files
and the notes.
"""

import itertools
import re
import tomllib
from pathlib import Path

from ft991a.patchset import PatchSet

REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
NOTES = REPO_ROOT / "analysis" / "tft" / "layout_state2.md"
FREED = (0x0C098A20, 0x0C0E3F80)
ROW = re.compile(r"^\| (0x[0-9A-F]{8})-(0x[0-9A-F]{8}) \| (.+?) \| (.+?) \|$")
#: The set each §20 owner word means.
OWNERS = {"scope-layout-s2.toml": ("engine", "Classic"), "new-layout.toml": ("New layout",)}
#: The two save areas the stock-fill hooks use (3a's status hook, 3b's frame routine).
SAVE_AREAS = {0x0C0D5D00: "new-layout.toml", 0x0C0D5A00: "scope-layout-s2.toml"}


def table() -> list[tuple[int, int, str, str]]:
    """§20's rows: (start, end exclusive, what, owner)."""
    text = NOTES.read_text(encoding="utf-8")
    section = text.split("## 20. ", 1)[1].split("\n## ", 1)[0]
    rows = []
    for line in section.splitlines():
        if match := ROW.match(line):
            start, last, what, owner = match.groups()
            rows.append((int(start, 16), int(last, 16) + 1, what, owner))
    return rows


def _tft_sets() -> list[Path]:
    products = tomllib.loads((REPO_ROOT / "release" / "products.toml").read_text())
    paths = {
        path
        for product in products["product"]
        if product["target"] == "display"
        for path in product["patch_sets"]
    }
    return sorted(REPO_ROOT / p for p in paths)


def records() -> list[tuple[int, int, str]]:
    """(start, end, set name) of every section and reserve in the freed block."""
    out = []
    for path in _tft_sets():
        patch_set = PatchSet.from_bytes(path.read_bytes(), source=path.name)
        spans = [
            *((s.address, len(s.data)) for s in patch_set.sections),
            *((r.address, r.size) for r in patch_set.reserves),
        ]
        out += [
            (start, start + size, path.name)
            for start, size in spans
            if FREED[0] <= start < FREED[1]
        ]
    return sorted(out)


def _owns(owner: str, name: str) -> bool:
    return any(word in owner for word in OWNERS.get(name, ()))


def test_the_table_spans_the_freed_block_in_order_without_overlap() -> None:
    rows = table()
    assert rows[0][0] == FREED[0]
    assert rows[-1][1] == FREED[1]
    for (_, end, a, _), (start, _, b, _) in itertools.pairwise(rows):
        assert end <= start, (a, b)


def test_every_section_and_reserve_lies_in_its_owners_row() -> None:
    rows = table()
    found = records()
    assert {start for start, _, _ in found} >= set(SAVE_AREAS)
    for start, end, name in found:
        (row,) = [r for r in rows if r[0] <= start < r[1]]
        assert end <= row[1], (hex(start), row[2])
        assert not row[2].startswith("free"), (hex(start), row[2])
        assert _owns(row[3], name), (hex(start), name, row[3])
    for (_, a1, a), (b0, _, b) in itertools.pairwise(found):
        assert a1 <= b0, (a, b)


def test_the_save_areas_are_their_own_rows() -> None:
    rows = {start: (end, what) for start, end, what, _ in table()}
    for start, name in SAVE_AREAS.items():
        end, what = rows[start]
        assert end - start == 684, what
        assert "save area" in what, what
        assert (start, start + 684, name) in records()


def test_every_image_starts_in_its_owners_row() -> None:
    rows = table()
    count = 0
    for path in _tft_sets():
        patch_set = PatchSet.from_bytes(path.read_bytes(), source=path.name)
        for image in patch_set.images:
            if not FREED[0] <= image.address < FREED[1]:
                continue
            count += 1
            (row,) = [r for r in rows if r[0] <= image.address < r[1]]
            assert not row[2].startswith("free"), (image.name, row[2])
            assert _owns(row[3], path.name), (image.name, row[3])
    assert count
