"""Golden test for WS8's New-layout art (``patches/scope-layout/new-layout.toml``).

The set builds on stock TFT V02-00 into a pinned image, alone and with ``tft-waterfall``,
and passes ``ft991a preflight`` (T7: the repacked frames keep their stock pixels and every
generated image decodes to what the build draws). Nothing draws the art yet, so the image
differs from stock only in the frame block and the eight table entries of the repacked
frames, and ``tft-waterfall``'s bytes are exactly those of ``tft-waterfall`` built alone.
The pins are in ``patches/scope-layout/new-layout.md``.
"""

import re
from collections.abc import Callable
from pathlib import Path

import pytest

from ft991a import fonts, known_files, preflight, tft_images
from ft991a.build import apply_patch_sets
from ft991a.patchset import PatchSet
from ft991a.preflight import Status

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
BASE = tft_images.LOAD_ADDRESS
NEW_LAYOUT = REPO_ROOT / "patches" / "scope-layout" / "new-layout.toml"
WATERFALL = REPO_ROOT / "patches" / "tft-waterfall" / "tft-waterfall.toml"
TABLE_825 = tft_images.TABLE + 4 * 825

#: patch-set files built together -> output SHA-256
PINS = {
    (NEW_LAYOUT,): "c94a906584d41fbce917ade07dfc14b7d3cb3e25803d20a7c051089197413226",
    (NEW_LAYOUT, WATERFALL): "f6cc83546e656edba2dc796c03d201b4032d92c3ece0f172a8721bb73a66e24c",
}


def _sets(paths: tuple[Path, ...]) -> list[PatchSet]:
    return [PatchSet.from_bytes(p.read_bytes(), source=p.name) for p in paths]


@pytest.fixture(name="stock")
def _stock(firmware_file: Loader) -> bytes:
    return firmware_file("TFT_AH067M_V02-00.bin", "V02.00")


@pytest.fixture(name="loaded", scope="module")
def _loaded() -> dict[str, object]:
    return dict(fonts.load(REPO_ROOT, ["saira-italic", "saira-medium"]))


@pytest.mark.parametrize("paths", list(PINS), ids=lambda p: "+".join(x.stem for x in p))
def test_builds_pass_preflight_and_match_their_pins(
    stock: bytes, loaded: dict[str, object], paths: tuple[Path, ...]
) -> None:
    sets = _sets(paths)
    result = apply_patch_sets(stock, sets, loaded)  # type: ignore[arg-type]
    assert known_files.sha256(result.image) == PINS[paths]
    report = preflight.run(result.image, stock, sets, result.manifest, loaded)  # type: ignore[arg-type]
    assert report.passed
    t7 = next(c for c in report.checks if c.ident == "T7")
    assert t7.status is Status.PASS
    assert "13 derived image(s) decode as derived" in t7.detail
    # issue #157: T5/T6 skip the cells, headers and pixel data of every derived image,
    # slotted or not, so no mov.l-shaped pixel in the frame block is reported as code
    for ident in ("T5", "T6"):
        check = next(c for c in report.checks if c.ident == ident)
        sites = [int(word, 16) for word in re.findall(r"literal at (0x[0-9A-F]{8})", check.detail)]
        frame = range(*tft_images.FRAME_BLOCK)
        assert not [hex(site) for site in sites if site in frame], ident
    if paths == (NEW_LAYOUT,):
        assert next(c for c in report.checks if c.ident == "T6").status is Status.PASS


def test_only_the_frame_block_and_its_table_entries_change(
    stock: bytes, loaded: dict[str, object]
) -> None:
    image = apply_patch_sets(stock, _sets((NEW_LAYOUT,)), loaded).image  # type: ignore[arg-type]
    start, end = (a - BASE for a in tft_images.FRAME_BLOCK)
    table = TABLE_825 - BASE
    assert image[:start] == stock[:start]
    assert image[end:table] == stock[end:table]
    assert image[table + 32 :] == stock[table + 32 :]


def test_tft_waterfall_bytes_are_untouched(stock: bytes, loaded: dict[str, object]) -> None:
    alone = apply_patch_sets(stock, _sets((WATERFALL,))).image
    both = apply_patch_sets(stock, _sets((NEW_LAYOUT, WATERFALL)), loaded).image  # type: ignore[arg-type]
    start, end = (a - BASE for a in tft_images.FRAME_BLOCK)
    table = TABLE_825 - BASE
    assert both[:start] == alone[:start]
    assert both[end:table] == alone[end:table]
    assert both[table + 32 :] == alone[table + 32 :]


def test_every_generated_cell_points_at_its_header(stock: bytes, loaded: dict[str, object]) -> None:
    (patch_set,) = _sets((NEW_LAYOUT,))
    image = apply_patch_sets(stock, [patch_set], loaded).image  # type: ignore[arg-type]
    for derived in patch_set.images:
        cell = derived.address - BASE
        header = int.from_bytes(image[cell : cell + 4], "big")
        read = tft_images.read_image(image, header)
        assert read.header.type == (derived.encoding or tft_images.ImageType.RLE), derived.name
        assert read.sha256 == derived.sha256, derived.name
