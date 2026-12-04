"""Golden test for WS8's scope-layout stage S2: the state-2 images and the engine.

``scope-layout-s2.toml`` repacks the WATER FALL frame images 825-832 as row-RLE and places
25 state-2 images and seven 20-row WATER FALL fill sprites (piece c1), all derived from
stock (row maps, ``analysis/tft/layout_state2.md`` §4-§5, §13), in the freed space, then
the engine's tables and bar-zone hook after them (piece c2, §17). It builds on stock TFT
V02-00 into a pinned image, alone, with the S1 set and with ``tft-waterfall`` (no overlap,
order-independent). The image differs from stock only inside the declared regions, every
repacked image keeps its stock pixels and every derived image decodes to its row map of
the stock image. The engine itself is checked by ``tests/golden/test_scope_state2.py`` and
``tests/test_layouts_model.py``. The pins are in the README.
"""

from collections.abc import Callable
from pathlib import Path

import combined_pins
import pytest

from ft991a import evidence, known_files
from ft991a import tft_images as t
from ft991a.build import apply_patch_sets, derive
from ft991a.patchset import PatchSet

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
SIZE = 0x2A0010

S1 = REPO_ROOT / "patches" / "scope-layout" / "scope-layout.toml"
S2 = REPO_ROOT / "patches" / "scope-layout" / "scope-layout-s2.toml"
WATERFALL = REPO_ROOT / "patches" / "tft-waterfall" / "tft-waterfall.toml"

#: patch-set files built together -> output SHA-256 (tests/golden/combined_pins.toml)
PINS = combined_pins.section("scope-layout-s2")


def _sets(paths: tuple[Path, ...]) -> list[PatchSet]:
    return [PatchSet.from_bytes(p.read_bytes(), source=p.name) for p in paths]


@pytest.mark.parametrize("paths", sorted(PINS))
def test_scope_layout_s2_builds_to_the_pinned_image(
    firmware_file: Loader, paths: tuple[Path, ...]
) -> None:
    sets = _sets(paths)
    for patch_set in sets:
        evidence.check(patch_set.evidence_links(), REPO_ROOT)
    stock = firmware_file("TFT_AH067M_V02-00.bin", "V02.00")
    result = apply_patch_sets(stock, sets)
    assert (known_files.sha256(result.image), len(result.image)) == (PINS[paths], SIZE)
    assert apply_patch_sets(stock, list(reversed(sets))) == result

    declared = {
        e.address - t.LOAD_ADDRESS + i
        for s in sets
        for e in s.entries
        for i in range(len(e.replacement))
    }
    declared |= {
        r.start - t.LOAD_ADDRESS + i for s in sets for r in s.regions for i in range(r.size)
    }
    differs = {i for i, (a, b) in enumerate(zip(stock, result.image, strict=True)) if a != b}
    assert differs
    assert differs <= declared


def test_images_keep_or_derive_their_pixels(firmware_file: Loader) -> None:
    stock = firmware_file("TFT_AH067M_V02-00.bin", "V02.00")
    (s2,) = _sets((S2,))
    image = apply_patch_sets(stock, [s2]).image
    (repack,) = s2.repacks
    assert repack.images == tuple(range(825, 833))
    for index in repack.images:
        assert t.stock_image(image, index).pixmap() == t.stock_image(stock, index).pixmap()
    # S2's art, S3b's 106- and 104-row images, then PR 3b's four New marker lines
    assert len(s2.images) == 32 + 19 + 4
    for item in s2.images:
        header = int.from_bytes(image[item.address - t.LOAD_ADDRESS :][:4], "big")
        built = t.read_image(image, header)
        encoded = derive(stock, item)
        assert built.sha256 == item.sha256 == encoded.sha256
        assert item.source is not None  # every S2 image is derived, none is [[generated]]
        source = t.stock_image(stock, item.source).pixmap()
        expected = source
        for transform in item.transforms:
            expected = transform.apply(expected)
        assert built.pixmap() == expected
        assert item.slot is None
        assert item.retarget is None
    heights = {
        i.name: t.read_image(image, _cell(image, i.address)).header.height for i in s2.images
    }
    assert {heights[n] for n in heights if n.startswith(("meter-", "overlay-"))} <= {30, 13}
    assert heights["box-124-118"] == 118
    assert heights["box-145-36"] == 36
    assert {heights[n] for n in heights if n.startswith("frame-")} == {73, 106}  # S2, S3b
    # state 2 keeps the stock centre lines (§13.1); the full-screen states get 104-row ones,
    # the New layout 40-row (SPLIT) and 113-row (SPECTRUM ONLY) ones (PR 3b)
    assert {heights[n] for n in heights if n.startswith("centre-line-")} == {40, 104, 113}
    assert {heights[n] for n in heights if n.startswith("wf-sprite-")} == {20}
    for item in s2.images:  # the painter blocks take a sprite's data as its cell + 4
        assert t.read_image(image, _cell(image, item.address)).header.data == item.address + 4


def _cell(image: bytes, address: int) -> int:
    return int.from_bytes(image[address - t.LOAD_ADDRESS :][:4], "big")
