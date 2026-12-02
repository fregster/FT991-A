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
    ("tft-waterfall.toml",): "363789e987ddcd6997ac68ff9a61712b1f096a4f726a1b79e4fc7ca5ff734c06",
    ("tft-waterfall.toml", "bench-averaged.toml"): (
        "2d3c1b656bd15353a49abd10ab2a15f617dd2043d4bb8961263c59e301b315b6"
    ),
    ("tft-waterfall.toml", "bench-window.toml"): (
        "18531014755de3e0361e88a3c3d478fec0d8b51e25b78ec196f4b04dec438573"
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
    overlays = {
        "bench-averaged.toml": b"\x00\x00\x01\x01",  # full range, averaged, locked
        "bench-window.toml": b"\x20\x10\x02\x01",  # ref 32, k 16, peak-hold, locked
    }
    assert settings == (overlays[names[1]] if len(names) == 2 else bytes(4))
