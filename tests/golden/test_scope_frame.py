"""Golden test for WS8's MAIN scope-frame patch set (``patches/scope-frame/``).

The set, alone and with the bench-defaults overlay, builds on stock MAIN V02-07 into pinned
files. Its evidence resolves to verified sections, the image differs from stock only in the
declared bytes, and the two new records follow the stock records. The pins are the ones in
``patches/scope-frame/README.md``.
"""

from collections.abc import Callable
from pathlib import Path

import pytest

from ft991a import evidence, known_files
from ft991a.build import apply_patch_sets
from ft991a.main_fw import MainFirmware
from ft991a.patchset import PatchSet

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
SETS = REPO_ROOT / "patches" / "scope-frame"
SIZE = 716_616

#: patch-set files built together -> output SHA-256
PINS = {
    ("scope-frame.toml",): "eaa6fb05333452c2e867c9adb8fcb9409ec46e9c947b7a08a0b373cf0451886d",
    ("scope-frame.toml", "bench-defaults.toml"): (
        "94c62790f862d76c1ce7492b318c20a9d9f3ea55589bb89b0413fd85aab51083"
    ),
}
HOOK = 0x3E200
CALL = bytes.fromhex("5e03e200")  # jsr @0x3E200:24 at 0x2F936


def test_every_set_is_pinned() -> None:
    assert sorted(p.name for p in SETS.glob("*.toml")) == sorted({n for k in PINS for n in k})


@pytest.mark.parametrize("names", sorted(PINS))
def test_scope_frame_builds_to_the_pinned_image(
    firmware_file: Loader, names: tuple[str, ...]
) -> None:
    sets = [PatchSet.from_bytes((SETS / n).read_bytes(), source=n) for n in names]
    for patch_set in sets:
        evidence.check(patch_set.evidence_links(), REPO_ROOT)
    raw = firmware_file("AH067_V0207.SFL", "V02.07")
    result = apply_patch_sets(raw, sets)
    assert (known_files.sha256(result.image), len(result.image)) == (PINS[names], SIZE)
    assert apply_patch_sets(raw, list(reversed(sets))) == result  # order-independent

    stock = MainFirmware.from_bytes(raw)
    built = MainFirmware.from_bytes(result.image)  # header CHECK SUM verified here
    declared = {e.address + i for s in sets for e in s.entries for i in range(len(e.replacement))}
    code = sets[0].sections[0].data
    declared |= set(range(HOOK, HOOK + len(code)))
    before, after = stock.image(), built.image()
    differs = {a for a, (s, b) in enumerate(zip(before, after, strict=True)) if s != b}
    assert differs <= declared
    assert after[0x2F936:0x2F93B] == CALL + b"\x54"  # the stock rts at 0x2F93A stays
    assert after[HOOK : HOOK + len(code)] == code
    assert after[0x74FF:0x7502] == (bytes.fromhex("201002") if len(sets) == 2 else bytes(3))

    old, new = stock.records, built.records
    shape = [(r.kind, r.address, len(r.data)) for r in old[:-1]]
    assert [(r.kind, r.address, len(r.data)) for r in new[: len(old) - 1]] == shape
    assert [(r.address, len(r.data)) for r in new[len(old) - 1 : -1]] == [
        (0x3E200, 16),
        (0x3E210, 16),
    ]
    assert new[-1] == old[-1]
