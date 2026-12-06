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

import combined_pins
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

#: patch-set files built together -> output SHA-256 (tests/golden/combined_pins.toml)
PINS = combined_pins.section("new-layout")


def _sets(paths: tuple[Path, ...]) -> list[PatchSet]:
    return [PatchSet.from_bytes(p.read_bytes(), source=p.name) for p in paths]


@pytest.fixture(name="stock")
def _stock(firmware_file: Loader) -> bytes:
    return firmware_file("TFT_AH067M_V02-00.bin", "V02.00")


@pytest.fixture(name="loaded", scope="module")
def _loaded() -> dict[str, object]:
    return dict(
        fonts.load(REPO_ROOT, ["saira-italic", "saira-medium", "saira-semicondensed-italic"])
    )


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
    assert "23 derived image(s) decode as derived" in t7.detail
    # issue #157: T5/T6 skip the cells, headers and pixel data of every derived image,
    # slotted or not, so no mov.l-shaped pixel in the frame block is reported as code
    for ident in ("T5", "T6"):
        check = next(c for c in report.checks if c.ident == ident)
        sites = [int(word, 16) for word in re.findall(r"literal at (0x[0-9A-F]{8})", check.detail)]
        frame = range(*tft_images.FRAME_BLOCK)
        assert not [hex(site) for site in sites if site in frame], ident
    if paths == (NEW_LAYOUT,):
        assert next(c for c in report.checks if c.ident == "T6").status is Status.PASS


#: The literal-pool words the hooks take over (scope_layouts.md §7.8, §7.5, §7.14): each holds
#: a stock routine (meter 0x0C014EBE, VFO-A digits 0x0C0136AC, MENU page 0x0C00B300) and
#: becomes its hook's address.
HOOKED = {
    0x0C00A704: (0x0C014EBE, 0x0C0D9200),
    0x0C00AF2C: (0x0C014EBE, 0x0C0D9200),
    0x0C009C24: (0x0C0136AC, 0x0C0D8E00),
    0x0C008BEC: (0x0C00A082, 0x0C0D7C00),
    0x0C009C28: (0x0C013B86, 0x0C0D7C04),
    0x0C008C10: (0x0C00B300, 0x0C0D0800),
    0x0C00946C: (0x0C019D02, 0x0C0D0808),
}


def _unhooked(image: bytes, reference: bytes) -> bytes:
    """``image`` with the hooked literals put back as in ``reference``, after checking them."""
    out = bytearray(image)
    for word, (stock, hook) in HOOKED.items():
        at = word - BASE
        assert reference[at : at + 4] == stock.to_bytes(4, "big")
        assert image[at : at + 4] == hook.to_bytes(4, "big")
        out[at : at + 4] = reference[at : at + 4]
    return bytes(out)


def test_the_digits_literal_is_only_called_through(stock: bytes) -> None:
    """0x0C009C24 is the only word holding the stock digit routine, loaded once for a jsr/n."""
    target = (0x0C0136AC).to_bytes(4, "big")
    holders = [BASE + i for i in range(0, len(stock) - 3, 2) if stock[i : i + 4] == target]
    assert holders == [0x0C009C24]
    sites = []
    for offset in range(0, len(stock) - 1, 2):
        op = int.from_bytes(stock[offset : offset + 2], "big")
        if op >> 12 == 0xD and ((BASE + offset) & ~3) + 4 + 4 * (op & 0xFF) == 0x0C009C24:
            sites.append(offset)
    assert [BASE + s for s in sites] == [0x0C009B3C]
    register = (int.from_bytes(stock[sites[0] : sites[0] + 2], "big") >> 8) & 0xF
    assert int.from_bytes(stock[sites[0] + 2 : sites[0] + 4], "big") == 0x404B | register << 8


def test_the_dgid_literal_is_only_called_through(stock: bytes) -> None:
    """0x0C009C28 is the only word holding the stock DG-ID routine, read by one ``mov.l`` +
    ``jsr/n`` in the top bar, and by no ``mova`` or PC-relative ``mov.w``."""
    target = (0x0C013B86).to_bytes(4, "big")
    holders = [BASE + i for i in range(0, len(stock) - 3, 2) if stock[i : i + 4] == target]
    assert holders == [0x0C009C28]
    sites = _pc_loads(stock, 0x0C009C28)
    assert sites == [0x0C009B46]
    at = sites[0] - BASE
    register = (int.from_bytes(stock[at : at + 2], "big") >> 8) & 0xF
    assert int.from_bytes(stock[at + 2 : at + 4], "big") == 0x404B | register << 8
    words = []
    for offset in range(0, len(stock) - 1, 2):
        op = int.from_bytes(stock[offset : offset + 2], "big")
        if op >> 12 == 0x9 and BASE + offset + 4 + 2 * (op & 0xFF) in (0x0C009C28, 0x0C009C2A):
            words.append(BASE + offset)
    assert words == []


def test_the_menu_page_literal_is_only_called_through(stock: bytes) -> None:
    """0x0C008C10 is the only word holding the stock MENU page routine 0x0C00B300, read by one
    ``mov.l`` + ``jsr/n`` in the MENU frame routine, and by no ``mova`` or PC-relative
    ``mov.w``."""
    target = (0x0C00B300).to_bytes(4, "big")
    holders = [BASE + i for i in range(0, len(stock) - 3, 2) if stock[i : i + 4] == target]
    assert holders == [0x0C008C10]
    sites = _pc_loads(stock, 0x0C008C10)
    assert sites == [0x0C008BC6]
    assert MENU < sites[0] < 0x0C008C10
    at = sites[0] - BASE
    register = (int.from_bytes(stock[at : at + 2], "big") >> 8) & 0xF
    following = [int.from_bytes(stock[k : k + 2], "big") for k in range(at + 2, at + 8, 2)]
    assert 0x404B | register << 8 in following
    words = []
    for offset in range(0, len(stock) - 1, 2):
        op = int.from_bytes(stock[offset : offset + 2], "big")
        if op >> 12 == 0x9 and BASE + offset + 4 + 2 * (op & 0xFF) in (0x0C008C10, 0x0C008C12):
            words.append(BASE + offset)
    assert words == []


#: The ten readers of 0x0C00946C (scope_layouts.md §7.15), each a mov.l + jsr/n call of the
#: record lookup; the one at 0x0C00935A returns to 0x0C00935E in the frame-0x75 routine.
CLOCK_READERS = [0x0C0091FC, 0x0C009222, 0x0C00924C, 0x0C009272, 0x0C00929C, 0x0C00935A,
                 0x0C009382, 0x0C0093D4, 0x0C0093FA, 0x0C00944C]  # fmt: skip


def test_the_clock_literal_is_only_called_through(stock: bytes) -> None:
    """0x0C00946C holds the record lookup 0x0C019D02 and is read only by ``mov.l`` +
    ``jsr/n`` (no ``mova``, no PC-relative ``mov.w``); the frame-0x75 routine's header
    lookup is the call that returns to 0x0C00935E, and its header call follows."""
    word = 0x0C00946C
    assert stock[word - BASE : word - BASE + 4] == (0x0C019D02).to_bytes(4, "big")
    assert _pc_loads(stock, word) == CLOCK_READERS
    for site in CLOCK_READERS:
        at = site - BASE
        op = int.from_bytes(stock[at : at + 2], "big")
        register = (op >> 8) & 0xF
        assert int.from_bytes(stock[at + 2 : at + 4], "big") == 0x404B | register << 8
    assert CLOCK_READERS[5] + 4 == 0x0C00935E
    assert stock[0x0C009370 - BASE : 0x0C009372 - BASE] == bytes.fromhex("b0f7")  # bsr header
    words = []
    for offset in range(0, len(stock) - 1, 2):
        op = int.from_bytes(stock[offset : offset + 2], "big")
        if op >> 12 == 0x9 and BASE + offset + 4 + 2 * (op & 0xFF) in (word, word + 2):
            words.append(BASE + offset)
    assert words == []


def _pc_loads(stock: bytes, word: int) -> list[int]:
    """Every ``mov.l @(disp,PC)`` and ``mova`` whose target is ``word`` (at even offsets)."""
    sites = []
    for offset in range(0, len(stock) - 1, 2):
        op = int.from_bytes(stock[offset : offset + 2], "big")
        target = ((BASE + offset) & ~3) + 4 + 4 * (op & 0xFF)
        if op >> 12 == 0xD and target == word:
            sites.append(BASE + offset)
        if op >> 8 == 0xC7 and target == word:  # mova: an address taken, not a call
            sites.append(-(BASE + offset))
    return sites


#: The stock sub display, its literal-pool word, and the main-screen and MENU routines.
SUB, SUB_WORD, MAIN_SCREEN, MENU = 0x0C00A082, 0x0C008BEC, 0x0C008A04, 0x0C008B58
#: The pool data that decodes as a mov.w aimed at the word (bytes of the 0x0C019D02 literal).
POOL_DATA = 0x0C008BE6


def test_the_sub_display_literal_is_only_called_through(stock: bytes) -> None:
    """0x0C008BEC is read by five ``mov.l`` + ``jsr/n``: four main-screen calls, one MENU call.

    The other holder of 0x0C00A082 (0x0C008EE0) is read only after the main-screen routine,
    so on frames 0x20 and 0x21 every sub-display call goes through the hooked word.
    """
    target = SUB.to_bytes(4, "big")
    holders = [BASE + i for i in range(0, len(stock) - 3, 2) if stock[i : i + 4] == target]
    assert holders == [SUB_WORD, 0x0C008EE0]
    sites = _pc_loads(stock, SUB_WORD)
    assert sites == [0x0C008A66, 0x0C008ABA, 0x0C008AE4, 0x0C008B0E, 0x0C008B96]
    for site in sites:
        at = site - BASE
        register = (int.from_bytes(stock[at : at + 2], "big") >> 8) & 0xF
        assert int.from_bytes(stock[at + 2 : at + 4], "big") == 0x404B | register << 8
        assert MAIN_SCREEN < site < MENU or site > MENU
    assert all(s > MENU for s in _pc_loads(stock, 0x0C008EE0))
    # no PC-relative 16-bit read of either half: the one mov.w-shaped halfword is pool data
    words = []
    for offset in range(0, len(stock) - 1, 2):
        op = int.from_bytes(stock[offset : offset + 2], "big")
        if op >> 12 == 0x9 and BASE + offset + 4 + 2 * (op & 0xFF) in (SUB_WORD, SUB_WORD + 2):
            words.append(BASE + offset)
    assert words == [POOL_DATA]
    assert stock[POOL_DATA - 2 - BASE : POOL_DATA + 2 - BASE] == bytes.fromhex("0c019d02")


def test_only_the_frame_block_its_table_entries_and_the_hooked_literals_change(
    stock: bytes, loaded: dict[str, object]
) -> None:
    image = apply_patch_sets(stock, _sets((NEW_LAYOUT,)), loaded).image  # type: ignore[arg-type]
    image = _unhooked(image, stock)
    start, end = (a - BASE for a in tft_images.FRAME_BLOCK)
    table = TABLE_825 - BASE
    assert image[:start] == stock[:start]
    assert image[end:table] == stock[end:table]
    assert image[table + 32 :] == stock[table + 32 :]


def test_tft_waterfall_bytes_are_untouched(stock: bytes, loaded: dict[str, object]) -> None:
    alone = apply_patch_sets(stock, _sets((WATERFALL,))).image
    both = apply_patch_sets(stock, _sets((NEW_LAYOUT, WATERFALL)), loaded).image  # type: ignore[arg-type]
    both = _unhooked(both, alone)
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
