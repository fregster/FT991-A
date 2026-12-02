"""Golden test for WS8's scope-span patch set (``patches/scope-spans/``).

The set builds on stock MAIN V02-07 into a pinned image, its evidence resolves to sections
tagged verified, and the flash image differs from stock only inside the bytes the set
declares. The pin is the one in ``patches/scope-spans/README.md``.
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
SETS = REPO_ROOT / "patches" / "scope-spans"

#: patch-set file -> (output SHA-256, output size)
PINS = {
    "scope-spans.toml": (
        "29d9cfb3163acbdb03a100e3486e7c482d5ee26c2bdb8bafea50ab12ac0bb7fc",
        716_524,
    ),
}


def test_every_set_is_pinned() -> None:
    assert sorted(p.name for p in SETS.glob("*.toml")) == sorted(PINS)


@pytest.mark.parametrize("name", sorted(PINS))
def test_scope_spans_builds_to_the_pinned_image(firmware_file: Loader, name: str) -> None:
    patch_set = PatchSet.from_bytes((SETS / name).read_bytes(), source=name)
    evidence.check(patch_set.evidence_links(), REPO_ROOT)
    stock_raw = firmware_file("AH067_V0207.SFL", "V02.07")
    result = apply_patch_sets(stock_raw, [patch_set])
    assert (known_files.sha256(result.image), len(result.image)) == PINS[name]
    assert apply_patch_sets(stock_raw, [patch_set]) == result  # reproducible

    declared = {e.address + i for e in patch_set.entries for i in range(len(e.replacement))}
    stock = MainFirmware.from_bytes(stock_raw).image()
    built = MainFirmware.from_bytes(result.image).image()
    differs = {a for a, (s, b) in enumerate(zip(stock, built, strict=True)) if s != b}
    assert differs
    assert differs <= declared
