"""Golden test for WS8's scope-layout patch set, stage S1 (``patches/scope-layout/``).

The set builds on stock TFT V02-00 into a pinned image, alone and together with
``tft-waterfall`` (no overlap, order-independent). The image differs from stock only inside
the declared bytes. A model of the stock hit test (``analysis/tft/scope_layouts.md`` §2)
over the patched table 0 shows that the soft keys are unchanged, the scope frame now
matches code 0xF0, and no other table changes. The pins are in the README.
"""

from collections.abc import Callable
from pathlib import Path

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
GUARD = 0x0C001290  # pad slot of the frame-0x21 settings refresh (PR #62); bench-trace claims it

#: patch-set files built together -> output SHA-256
PINS = {
    (SCOPE_LAYOUT,): "a2f825c608d7fb26c0755bddfaa7077e4ec59dd7451c5b092ef9997f64baa7db",
    (SCOPE_LAYOUT, WATERFALL): "3c1cae694188379b5799e3f37056d3f72cfa7818cb3195897dfa547bdbfec440",
}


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
    _, patched = images
    assert patched[0x1B80:0x1C00] == bytes(0x80)
    assert patched[0x1C40:0x2000] == bytes(0x3C0)


def test_bench_trace_differs_only_in_the_state_address() -> None:
    """The bench overlay is S1 with the counter moved onto the tft-waterfall trace mode."""
    s1 = PatchSet.from_bytes(SCOPE_LAYOUT.read_bytes(), source=SCOPE_LAYOUT.name)
    bench = PatchSet.from_bytes(BENCH_TRACE.read_bytes(), source=BENCH_TRACE.name)
    *bench_entries, guard = bench.entries
    assert (guard.address, guard.expected, guard.replacement) == (GUARD, bytes(4), b"S1BT")
    assert [(e.address, e.expected) for e in bench_entries] == [
        (e.address, e.expected) for e in s1.entries
    ]
    for old, new in zip(s1.entries, bench_entries, strict=True):
        start = STATE_LITERAL - old.address
        if 0 <= start < len(old.replacement):
            assert old.replacement[start : start + 4] == bytes.fromhex("0c001b80")
            assert new.replacement[start : start + 4] == bytes.fromhex("0c001802")
            assert new.replacement[:start] + new.replacement[start + 4 :] == (
                old.replacement[:start] + old.replacement[start + 4 :]
            )
        else:
            assert new.replacement == old.replacement


#: A patch set that uses the pad slot 0x0C001290 the way PR #62's settings refresh does
#: (region "pad-settings-refresh", 0x2C bytes). Only its address and size matter here.
SETTINGS_REFRESH = f"""
format = 1
name = "settings-refresh-slot"
description = "Test stand-in for the frame-0x21 settings refresh of PR #62."
target = "display"
base = "7df2119ce0d9b9074b1a0720bc20bf6f0189696884b2a8cc069fdf5104582fd4"

[[region]]
name = "pad-settings-refresh"
start = 0x{GUARD:X}
size = 0x2C
evidence = "analysis/tft/scope_layouts.md#5-s1-catch-scope-taps-inside-the-tft-verified"

[[patch]]
address = 0x{GUARD:X}
expected = "{"00" * 0x2C}"
replacement = "{"09" * 0x2C}"
reason = "Stand-in for the settings refresh code."
evidence = "analysis/tft/scope_layouts.md#5-s1-catch-scope-taps-inside-the-tft-verified"
"""


def test_bench_trace_refuses_the_frame_0x21_settings_refresh(firmware_file: Loader) -> None:
    """``ft991a build`` refuses bench-trace with any set that uses #62's settings slot."""
    stock = firmware_file("TFT_AH067M_V02-00.bin", "V02.00")
    bench = PatchSet.from_bytes(BENCH_TRACE.read_bytes(), source=BENCH_TRACE.name)
    refresh = PatchSet.from_bytes(SETTINGS_REFRESH.encode(), source="settings-refresh")
    for sets in ([bench, refresh], [refresh, bench]):
        with pytest.raises(PatchError, match=f"overlaps patch .* 0x{GUARD:X}"):
            apply_patch_sets(stock, sets)


def test_bench_trace_is_refused_with_the_current_tft_waterfall(firmware_file: Loader) -> None:
    """Since #62, tft-waterfall itself refreshes the trace byte, so the pair is refused."""
    stock = firmware_file("TFT_AH067M_V02-00.bin", "V02.00")
    sets = [PatchSet.from_bytes(p.read_bytes(), source=p.name) for p in (BENCH_TRACE, WATERFALL)]
    for order in (sets, list(reversed(sets))):
        with pytest.raises(PatchError, match=f"overlaps patch .* 0x{GUARD:X}"):
            apply_patch_sets(stock, order)
