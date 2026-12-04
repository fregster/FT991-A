"""Golden test for WS8's scope-layout patch set, stage S1 (``patches/scope-layout/``).

The set builds on stock TFT V02-00 into a pinned image, alone and together with
``tft-waterfall`` (no overlap, order-independent). The image differs from stock only inside
the declared bytes. A model of the stock hit test (``analysis/tft/scope_layouts.md`` §2)
over the patched table 0 shows that the soft keys are unchanged, the scope frame now
matches code 0xF0, and no other table changes. The pins are in the README.
"""

import dataclasses
from collections.abc import Callable
from pathlib import Path

import combined_pins
import pytest

from ft991a import evidence, known_files
from ft991a.build import apply_patch_sets
from ft991a.errors import PatchError
from ft991a.patchset import PatchSet

pytestmark = pytest.mark.firmware
Loader = Callable[[str, str], bytes]
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "patches").is_dir())
BASE = 0x0C000000
TABLES = 0x0C258E50
SCREEN = 408
SIZE = 0x2A0010
SCOPE_CODE = 0xF0

SCOPE_LAYOUT = REPO_ROOT / "patches" / "scope-layout" / "scope-layout.toml"
WATERFALL = REPO_ROOT / "patches" / "tft-waterfall" / "tft-waterfall.toml"
BENCH_TRACE = REPO_ROOT / "patches" / "scope-layout" / "bench-trace.toml"
STATE_LITERAL = 0x0C001C3C  # the filter's literal for the state byte
WRAP_TABLE = 0x0C001B81  # the tap cycle: next state per state byte (c2: 1 -> 2 -> 5)
FILTER = 0x0C001C00
ADVANCE = 0x0C001B90  # PR 3b: S1's tap step, moved out of the filter
#: S1's filter before PR 3b, with the tap step inside it: the bench overlay keeps this form.
FILTER_V1 = bytes.fromhex(
    "d10c62126023e30a4380336c843888f089032b002a22000be200e0002b00d106501420088b04d105601070"
    "01001c2100000be2ff0c31fc0c0c31f1d40c001b80"
)
SETTINGS = 0x0C001800  # tft-waterfall settings: ref, k, trace mode, lock
BENCH_OVERLAYS = [
    REPO_ROOT / "patches" / "tft-waterfall" / f"bench-{n}.toml" for n in ("window", "averaged")
]

#: patch-set files built together -> output SHA-256 (tests/golden/combined_pins.toml)
PINS = combined_pins.section("scope-layout")


def _u16(image: bytes, address: int) -> int:
    return int.from_bytes(image[address - BASE : address - BASE + 2], "big")


def _u32(image: bytes, address: int) -> int:
    return int.from_bytes(image[address - BASE : address - BASE + 4], "big")


def _entries(image: bytes, screen: int) -> list[tuple[int, int, int, int, int]]:
    """Table ``screen`` as (code, x, y, w, h) entries."""
    table = TABLES + SCREEN * screen
    assert _u32(image, table) == screen
    entries = []
    for i in range(_u32(image, table + 4)):
        entry = table + 8 + 10 * i
        x, y, w, h = (_u16(image, entry + 2 + 2 * k) for k in range(4))
        entries.append((image[entry - BASE], x, y, w, h))
    return entries


def _hit(image: bytes, x: int, y: int) -> int | None:
    """The stock hit test 0x0C01D9F0 on table 0: the first entry with x..x+w, y..y+h."""
    for code, ex, ey, ew, eh in _entries(image, 0):
        if ex <= x <= ex + ew and ey <= y <= ey + eh:
            return code
    return None


@pytest.fixture(name="images")
def _images(firmware_file: Loader) -> tuple[bytes, bytes]:
    stock = firmware_file("TFT_AH067M_V02-00.bin", "V02.00")
    patch_set = PatchSet.from_bytes(SCOPE_LAYOUT.read_bytes(), source=SCOPE_LAYOUT.name)
    return stock, apply_patch_sets(stock, [patch_set]).image


@pytest.mark.parametrize("paths", sorted(PINS))
def test_scope_layout_builds_to_the_pinned_image(
    firmware_file: Loader, paths: tuple[Path, ...]
) -> None:
    sets = [PatchSet.from_bytes(p.read_bytes(), source=p.name) for p in paths]
    for patch_set in sets:
        evidence.check(patch_set.evidence_links(), REPO_ROOT)
    stock = firmware_file("TFT_AH067M_V02-00.bin", "V02.00")
    result = apply_patch_sets(stock, sets)
    assert (known_files.sha256(result.image), len(result.image)) == (PINS[paths], SIZE)
    assert apply_patch_sets(stock, list(reversed(sets))) == result

    declared = {
        e.address - BASE + i for s in sets for e in s.entries for i in range(len(e.replacement))
    }
    differs = {i for i, (a, b) in enumerate(zip(stock, result.image, strict=True)) if a != b}
    assert differs
    assert differs <= declared


def test_soft_keys_unchanged_and_scope_frame_is_code_f0(images: tuple[bytes, bytes]) -> None:
    stock, patched = images
    assert _entries(patched, 0) == [*_entries(stock, 0), (SCOPE_CODE, 2, 137, 315, 60)]
    for x, y in [(3, 209), (100, 220), (200, 236), (317, 237)]:
        assert _hit(stock, x, y) is not None
        assert _hit(patched, x, y) == _hit(stock, x, y)
    for x, y in [(2, 137), (160, 167), (317, 197)]:
        assert _hit(stock, x, y) is None
        assert _hit(patched, x, y) == SCOPE_CODE
    for x, y in [(1, 150), (318, 150), (160, 136), (160, 198), (160, 40)]:
        assert _hit(patched, x, y) is None


def test_no_other_table_changes_or_uses_code_f0(images: tuple[bytes, bytes]) -> None:
    stock, patched = images
    for screen in range(1, 25):
        assert _entries(patched, screen) == _entries(stock, screen)
        assert all(entry[0] != SCOPE_CODE for entry in _entries(stock, screen))


def test_state_byte_starts_at_zero_and_pad_tail_stays_free(images: tuple[bytes, bytes]) -> None:
    """State 1 at power-on; the tap cycle table (S3b: 1 -> 2 -> 3 -> 4 -> 5) follows it."""
    _, patched = images
    assert patched[0x1B80] == 0
    assert patched[0x1B81:0x1B86] == bytes((1, 2, 3, 4, 0))
    assert patched[0x1B86:0x1B90] == bytes(10)
    assert patched[0x1B90 + 34 : 0x1C00] == bytes(0x70 - 34)  # after S1's tap step
    assert patched[0x1C40:0x2000] == bytes(0x3C0)


def test_bench_trace_differs_only_in_the_state_address() -> None:
    """The bench overlay is S1 with the counter moved onto the tft-waterfall trace mode.

    It keeps the original ``and #3`` wrap (trace modes 0-3), where S1 now reads its next
    state from the table after the state byte (``mov.b @(r0,r1),r0``). It also keeps S1's
    filter as it was before PR 3b moved the tap step to 0x0C001B90 (:data:`FILTER_V1`).
    """
    s1 = PatchSet.from_bytes(SCOPE_LAYOUT.read_bytes(), source=SCOPE_LAYOUT.name)
    bench = PatchSet.from_bytes(BENCH_TRACE.read_bytes(), source=BENCH_TRACE.name)
    *bench_entries, lock = bench.entries
    assert (lock.address, lock.expected, lock.replacement) == (SETTINGS + 3, b"\x00", b"\x01")
    s1_entries = [e for e in s1.entries if e.address not in {WRAP_TABLE, ADVANCE}]
    assert len(s1_entries) == len(s1.entries) - 2
    assert [e.address for e in bench_entries] == [e.address for e in s1_entries]
    s1_entries = [
        e if e.address != FILTER else dataclasses.replace(e, replacement=FILTER_V1)
        for e in s1_entries
    ]
    assert [(e.address, e.expected) for e in bench_entries if e.address != FILTER] == [
        (e.address, e.expected) for e in s1_entries if e.address != FILTER
    ]
    for old, new in zip(s1_entries, bench_entries, strict=True):
        start = STATE_LITERAL - old.address
        if 0 <= start < len(old.replacement):
            want = bytearray(old.replacement)
            assert want[start : start + 4] == bytes.fromhex("0c001b80")
            want[start : start + 4] = bytes.fromhex("0c001802")
            wrap = want.index(bytes.fromhex("7001001c")) + 2  # add #1,r0; mov.b @(r0,r1),r0
            want[wrap : wrap + 2] = bytes.fromhex("c903")  # LT keeps and #3,r0
            assert new.replacement == bytes(want)
        else:
            assert new.replacement == old.replacement


def test_bench_trace_locks_the_settings_and_refuses_the_bench_overlays(
    firmware_file: Loader,
) -> None:
    """LT sets the lock (byte 3), so the frame-0x21 refresh never overwrites the counter."""
    stock = firmware_file("TFT_AH067M_V02-00.bin", "V02.00")
    bench, waterfall = (
        PatchSet.from_bytes(p.read_bytes(), source=p.name) for p in (BENCH_TRACE, WATERFALL)
    )
    image = apply_patch_sets(stock, [bench, waterfall]).image
    assert image[SETTINGS - BASE : SETTINGS - BASE + 4] == bytes([0, 0, 0, 1])
    for path in BENCH_OVERLAYS:
        overlay = PatchSet.from_bytes(path.read_bytes(), source=path.name)
        with pytest.raises(PatchError, match="overlaps"):
            apply_patch_sets(stock, [bench, waterfall, overlay])
