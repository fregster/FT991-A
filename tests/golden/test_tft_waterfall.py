"""Golden test for WS8's TFT waterfall patch sets (``patches/tft-waterfall/``).

The base set alone, and with the bench overlay, build on stock TFT V02-00 into pinned images.
The evidence resolves to verified sections, the size is unchanged, and the image differs from
stock only inside the declared bytes. The pins are in ``patches/tft-waterfall/README.md``.
"""

from collections.abc import Callable
from pathlib import Path

import pytest

from ft991a import evidence, known_files
from ft991a.build import apply_patch_sets
from ft991a.patchset import PatchSet

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
SETS = REPO_ROOT / "patches" / "tft-waterfall"
SIZE = 0x2A0010

#: patch-set files built together -> output SHA-256
PINS = {
    ("tft-waterfall.toml",): "1428beb644eedc59cbfce709aa726e283ab1b98e855f3d74a54918b01c83dc5a",
    ("tft-waterfall.toml", "bench-window.toml"): (
        "fe60a8142531e1a9bd9898baa76bc197bd33eebe671c2b0a7e3e532688419420"
    ),
}


def test_every_set_is_pinned() -> None:
    assert sorted(p.name for p in SETS.glob("*.toml")) == sorted({n for k in PINS for n in k})


@pytest.mark.parametrize("names", sorted(PINS))
def test_tft_waterfall_builds_to_the_pinned_image(
    firmware_file: Loader, names: tuple[str, ...]
) -> None:
    sets = [PatchSet.from_bytes((SETS / n).read_bytes(), source=n) for n in names]
    for patch_set in sets:
        evidence.check(patch_set.evidence_links(), REPO_ROOT)
    stock = firmware_file("TFT_AH067M_V02-00.bin", "V02.00")
    result = apply_patch_sets(stock, sets)
    assert (known_files.sha256(result.image), len(result.image)) == (PINS[names], SIZE)
    assert apply_patch_sets(stock, list(reversed(sets))) == result  # order-independent

    declared = {
        e.address - 0x0C000000 + i
        for s in sets
        for e in s.entries
        for i in range(len(e.replacement))
    }
    differs = {i for i, (a, b) in enumerate(zip(stock, result.image, strict=True)) if a != b}
    assert differs
    assert differs <= declared
    settings = result.image[0x1800:0x1804]
    assert settings == (b"\x20\x40\x01\x00" if len(sets) == 2 else bytes(4))
