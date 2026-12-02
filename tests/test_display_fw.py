"""The TFT image model and its refusals (protected ranges, pointers and branches)."""

from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ft991a import display_fw, evidence
from ft991a.display_fw import (
    BRANCH_TARGETS,
    LITERAL_TARGETS,
    LOAD_ADDRESS,
    POINTER_TARGETS,
    PROTECTED,
    DisplayFirmware,
    Range,
)
from ft991a.errors import FormatError, PatchError

REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "analysis").is_dir())
DRIVER = 0x0C002A84
DRIVER_END = 0x0C002F34
SIZE = 0x4000  # covers the driver, like the real 0x2A0010-byte image
FREE = 0x0C001174  # the zero-filled gap in the real image


def image(size: int = SIZE, reset_pc: int = 0x0C000800) -> bytes:
    return reset_pc.to_bytes(4, "big") + (0xFFF80400).to_bytes(4, "big") + bytes(size - 8)


BASE = DisplayFirmware.from_bytes(image())


def test_refused_ranges_are_the_verified_ones() -> None:
    assert [(r.start, r.end) for r in PROTECTED] == [
        (LOAD_ADDRESS, LOAD_ADDRESS + 8),
        (DRIVER, DRIVER_END),
    ]
    assert [(r.start, r.end) for r in POINTER_TARGETS] == [(DRIVER, DRIVER_END)]
    assert [(r.start, r.end) for r in LITERAL_TARGETS] == [
        (0x20000000, 0x24000000),
        (DRIVER, DRIVER_END),
    ]
    assert [(r.start, r.end) for r in BRANCH_TARGETS] == [(DRIVER, DRIVER_END)]


def test_every_refused_range_cites_a_verified_section() -> None:
    links = {r.evidence for r in (*PROTECTED, *LITERAL_TARGETS, *BRANCH_TARGETS)}
    assert links == {
        "analysis/tft/display_options.md#12-ranges-a-tft-patch-must-never-touch-verified"
    }
    evidence.check(sorted(links), REPO_ROOT)
    assert all(r.reason for r in (*PROTECTED, *LITERAL_TARGETS))


def test_range_bounds() -> None:
    r = Range(0x10, 0x20, "x", "e.md#a")
    assert r.contains(0x10)
    assert r.contains(0x1F)
    assert not r.contains(0x20)
    assert not r.contains(0x0F)
    assert r.overlaps(0x1F, 0x21)
    assert r.overlaps(0x0F, 0x11)
    assert not r.overlaps(0x20, 0x30)
    assert not r.overlaps(0x00, 0x10)


def test_parses_reads_and_round_trips() -> None:
    raw = image()
    firmware = DisplayFirmware.from_bytes(raw)
    assert firmware.to_bytes() == raw
    assert firmware.end == LOAD_ADDRESS + SIZE
    assert firmware.read(LOAD_ADDRESS, 4) == bytes.fromhex("0c000800")
    assert firmware.read(LOAD_ADDRESS + SIZE - 2, 2) == b"\0\0"
    assert firmware.read(LOAD_ADDRESS + 4, 0) == b""


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        (b"", r"^a TFT image is a multiple of 4 bytes, at least 8, not 0$"),
        (image()[:4], "at least 8, not 4$"),
        (image() + b"\0\0", f"not {SIZE + 2}$"),
        (image() + b"\0", f"not {SIZE + 1}$"),
        (image(reset_pc=0x0C000000 + SIZE), r"^reset PC 0x0C004000 is outside the image$"),
        (image(reset_pc=0x0BFFFFFE), r"^reset PC 0x0BFFFFFE is outside the image$"),
    ],
)
def test_refuses_malformed_images(raw: bytes, message: str) -> None:
    with pytest.raises(FormatError, match=message):
        DisplayFirmware.from_bytes(raw)


def test_accepts_edge_reset_pcs() -> None:
    assert DisplayFirmware.from_bytes(image(reset_pc=LOAD_ADDRESS)).end == LOAD_ADDRESS + SIZE
    last = LOAD_ADDRESS + SIZE - 1
    assert DisplayFirmware.from_bytes(image(reset_pc=last)).read(LOAD_ADDRESS, 4) == bytes.fromhex(
        "0c003fff"
    )
    assert len(DisplayFirmware.from_bytes(image(8, reset_pc=LOAD_ADDRESS + 7)).data) == 8


@pytest.mark.parametrize(
    ("address", "length"),
    [(LOAD_ADDRESS - 1, 1), (LOAD_ADDRESS + SIZE - 1, 2), (LOAD_ADDRESS, -1)],
)
def test_refuses_reads_outside_the_image(address: int, length: int) -> None:
    with pytest.raises(ValueError, match=rf"^read 0x{address:X}\+{length} is outside the image$"):
        BASE.read(address, length)


def test_patch_writes_in_place_without_changing_the_size() -> None:
    patched = BASE.patch(FREE, b"\x12\x34")
    assert patched.read(FREE - 2, 6) == b"\0\0\x12\x34\0\0"
    assert len(patched.to_bytes()) == SIZE
    assert BASE.read(FREE, 2) == b"\0\0"  # the original is untouched
    assert BASE.patch(LOAD_ADDRESS + 8, b"\1").read(LOAD_ADDRESS + 8, 1) == b"\1"
    assert BASE.patch(LOAD_ADDRESS + SIZE - 1, b"\1").end == LOAD_ADDRESS + SIZE
    assert BASE.patch(DRIVER - 4, b"\1\2\3\4").read(DRIVER - 4, 4) == b"\1\2\3\4"
    assert BASE.patch(DRIVER_END, b"\1").read(DRIVER_END, 1) == b"\1"


@pytest.mark.parametrize(
    ("address", "data", "message"),
    [
        (FREE, b"", r"^empty patch$"),
        (LOAD_ADDRESS - 1, b"\1", r"^patch 0xBFFFFFF\.\.0xC000000 is outside the image$"),
        (LOAD_ADDRESS + SIZE - 1, b"\1\2", r"^patch 0xC003FFF\.\.0xC004001 is outside the image$"),
        (LOAD_ADDRESS, b"\0", r"^patch 0xC000000\.\.0xC000001 writes the reset PC and stack"),
        (LOAD_ADDRESS + 7, b"\0\0", "writes the reset PC and stack pointer"),
        (DRIVER - 1, b"\0\0", r"^patch 0xC002A83\.\.0xC002A85 writes the dead NOR-flash"),
        (DRIVER_END - 1, b"\0", r"writes the dead NOR-flash erase/program driver \(analysis/"),
    ],
)
def test_refuses_writes_to_protected_ranges(address: int, data: bytes, message: str) -> None:
    with pytest.raises(PatchError, match=message):
        BASE.patch(address, data)


@pytest.mark.parametrize("value", [DRIVER, DRIVER_END - 1, DRIVER + 0x100])
def test_refuses_plain_words_pointing_into_the_driver(value: int) -> None:
    with pytest.raises(PatchError, match=rf"^the word at 0x{FREE:X} points to 0x{value:08X} in"):
        BASE.patch(FREE, value.to_bytes(4, "big"))


def test_plain_words_in_the_flash_window_are_allowed() -> None:
    # Ordinary instructions such as 0x22E2 (mov.l r14,@r2) form such words all the time.
    for value in (0x20000000, 0x22E2426A, 0x23FFFFFF):
        assert BASE.patch(FREE, value.to_bytes(4, "big")).read(FREE, 4) == value.to_bytes(4, "big")


def test_word_check_covers_every_word_the_patch_touches() -> None:
    half = BASE.patch(FREE + 2, b"\x2a\x84")  # the patch below completes the pointer
    with pytest.raises(PatchError, match=rf"word at 0x{FREE:X} points to 0x0C002A84 in the dead"):
        half.patch(FREE, b"\x0c\x00")
    with pytest.raises(PatchError, match=rf"word at 0x{FREE + 4:X} points to 0x0C002A84"):
        BASE.patch(FREE + 3, b"\x00\x0c\x00\x2a\x84")
    for value in (DRIVER - 1, DRIVER_END):
        assert BASE.patch(FREE, value.to_bytes(4, "big")).read(FREE, 1) == b"\x0c"
    message = (
        r"\(analysis/tft/display_options\.md#12-ranges-a-tft-patch-must-never-touch-verified\)$"
    )
    with pytest.raises(PatchError, match=message):
        BASE.patch(FREE, DRIVER.to_bytes(4, "big"))


def mov_l(at: int, literal: int, register: int = 1) -> bytes:
    """``mov.l @(disp,PC),Rn`` at ``at`` that loads the word at ``literal``."""
    return (0xD000 | register << 8 | (literal - (at & ~3) - 4) // 4).to_bytes(2, "big")


@pytest.mark.parametrize("value", [0x20000000, 0x20000AAA, 0x23FFFFFF, DRIVER, DRIVER_END - 1])
@pytest.mark.parametrize("at", [FREE, FREE + 2])
def test_refuses_a_new_load_of_a_refused_literal(value: int, at: int) -> None:
    pool = FREE + 0x40
    with_pool = BASE.patch(pool, value.to_bytes(4, "big")) if value >> 28 == 2 else BASE
    if with_pool is BASE:  # a driver pointer cannot be written as a plain word: build it raw
        raw = bytearray(BASE.data)
        raw[pool - LOAD_ADDRESS : pool - LOAD_ADDRESS + 4] = value.to_bytes(4, "big")
        with_pool = DisplayFirmware.from_bytes(bytes(raw))
    with pytest.raises(PatchError, match=rf"^the literal at 0x{pool:X} points to 0x{value:08X}"):
        with_pool.patch(at, mov_l(at, pool))


def test_refuses_a_new_refused_value_in_an_existing_literal() -> None:
    pool = FREE + 0x400  # the farthest a load at FREE reaches
    loaded = BASE.patch(FREE, mov_l(FREE, pool))
    with pytest.raises(PatchError, match=rf"^the literal at 0x{pool:X} points to 0x20000000 in "):
        loaded.patch(pool, b"\x20")
    loaded_late = BASE.patch(pool - 2, mov_l(pool - 2, pool))  # the nearest load
    with pytest.raises(PatchError, match="literal at"):
        loaded_late.patch(pool, b"\x20")
    unloaded = BASE.patch(FREE, mov_l(FREE, pool - 4))
    assert unloaded.patch(pool, b"\x20").read(pool, 1) == b"\x20"
    too_far = BASE.patch(FREE - 2, b"\xd1\xff")  # loads FREE + 0x3FC, one word short of pool
    assert too_far.patch(pool, b"\x20").read(pool, 1) == b"\x20"


def test_literal_loads_near_the_image_edges() -> None:
    last = LOAD_ADDRESS + SIZE - 4
    at = last - 4 - 4 * 0xFF
    assert BASE.patch(at, b"\xd1\xff").read(at, 2) == b"\xd1\xff"  # loads the last word
    beyond = at + 4
    assert BASE.patch(beyond, b"\xd1\xff").read(beyond, 2) == b"\xd1\xff"  # past the end
    # A word near the start has loaders only from the image start onwards.
    early = BASE.patch(LOAD_ADDRESS + 8, b"\xd1\x00")  # loads 0x0C00000C
    with pytest.raises(PatchError, match=r"^the literal at 0xC00000C points to 0x20000000"):
        early.patch(LOAD_ADDRESS + 0xC, b"\x20")
    assert early.patch(LOAD_ADDRESS + 0x10, b"\x20").read(LOAD_ADDRESS + 0x10, 1) == b"\x20"


def branch(op: int, at: int, target: int, bits: int) -> int:
    displacement = (target - at - 4) // 2
    return op | (displacement & ((1 << bits) - 1))


@pytest.mark.parametrize(
    ("op", "bits", "name"),
    [
        (0xA000, 12, "bra"),
        (0xB000, 12, "bsr"),
        (0x8900, 8, "bt"),
        (0x8B00, 8, "bf"),
        (0x8D00, 8, "bt/s"),
        (0x8F00, 8, "bf/s"),
    ],
)
def test_refuses_branches_into_the_driver(op: int, bits: int, name: str) -> None:
    at = DRIVER - 0x80  # backward and forward reach both cover this
    for target in (DRIVER, DRIVER_END - 2):
        if bits == 8 and target - at - 4 > 0xFE:
            continue
        word = branch(op, at, target, bits)
        with pytest.raises(PatchError, match=rf"halfword 0x{word:04X} at 0x{at:X} branches to "):
            BASE.patch(at, word.to_bytes(2, "big"))
    after = DRIVER_END + 0x10
    word = branch(op, after, DRIVER_END - 2, bits)
    with pytest.raises(PatchError, match=rf"branches to 0x{DRIVER_END - 2:X} in the dead"):
        BASE.patch(after, word.to_bytes(2, "big"))
    for target in (DRIVER - 2, DRIVER_END):  # just outside: allowed
        word = branch(op, at if target < DRIVER else after, target, bits)
        where = at if target < DRIVER else after
        assert BASE.patch(where, word.to_bytes(2, "big")).read(where, 2) == word.to_bytes(
            2, "big"
        ), name


def test_branch_check_covers_the_odd_byte_and_ignores_other_opcodes() -> None:
    at = DRIVER - 0x10
    word = branch(0xA000, at, DRIVER, 12)
    first = BASE.patch(at, bytes([word >> 8]))  # 0xA0 00: bra to at+4, not the driver
    with pytest.raises(PatchError, match="branches to 0xC002A84"):
        first.patch(at + 1, bytes([word & 0xFF]))
    for op in (0x9000, 0xC000, 0x8800, 0x8A00, 0x8C00, 0x8E00):  # mov.w, others, cmp/eq #, ...
        word = op | 0x06
        assert BASE.patch(at, word.to_bytes(2, "big")).read(at, 2) == word.to_bytes(2, "big")


@given(st.integers(0, 0xFFFF))
def test_any_halfword_far_from_the_driver_is_accepted(op: int) -> None:
    # From FREE, no branch reaches the driver (more than 4 KiB away), and the image is zero, so
    # a literal load there reads 0.
    assert DRIVER - FREE > 0x1000 + 4
    assert BASE.patch(FREE, op.to_bytes(2, "big")).read(FREE, 2) == op.to_bytes(2, "big")


@pytest.mark.parametrize(("word", "reach"), [(b"\xa8\x00", 0x1000), (b"\x89\x80", 0x100)])
def test_backward_branch_sign_extension(word: bytes, reach: int) -> None:
    # The most negative displacement lands at (at + 4 - reach).
    at = DRIVER_END - 2 - 4 + reach
    with pytest.raises(PatchError, match=rf"at 0x{at:X} branches to 0x{DRIVER_END - 2:X} in"):
        BASE.patch(at, word)
    assert BASE.patch(at + 2, word).read(at + 2, 2) == word


def test_module_exports_the_tables() -> None:
    assert display_fw.LOAD_ADDRESS == 0x0C000000


def raw_patch(firmware: DisplayFirmware, address: int, data: bytes) -> DisplayFirmware:
    """Write without any checks, to set up a base that already holds something."""
    raw = bytearray(firmware.data)
    raw[address - LOAD_ADDRESS : address - LOAD_ADDRESS + len(data)] = data
    return DisplayFirmware.from_bytes(bytes(raw))


def test_every_halfword_and_word_of_a_long_patch_is_checked() -> None:
    pool = FREE + 0x40
    flash = raw_patch(BASE, pool, (0x20000000).to_bytes(4, "big"))
    load_second = b"\x00\x09" + mov_l(FREE + 2, pool)  # nop; mov.l
    with pytest.raises(PatchError, match=rf"literal at 0x{pool:X}"):
        flash.patch(FREE, load_second)
    branch_second = b"\x00\x09" + branch(0xA000, DRIVER - 0x10 + 2, DRIVER, 12).to_bytes(2, "big")
    with pytest.raises(PatchError, match="branches to 0xC002A84"):
        BASE.patch(DRIVER - 0x10, branch_second)
    loaded = BASE.patch(FREE, mov_l(FREE, pool + 4))  # loads the second word of the patch
    with pytest.raises(PatchError, match=rf"literal at 0x{pool + 4:X}"):
        loaded.patch(pool, bytes(4) + (0x20000000).to_bytes(4, "big"))
    # A patch that starts inside a literal (an odd address with bit 2 set) still checks it.
    odd = FREE + 0x44 + 1
    loads_odd = raw_patch(BASE.patch(FREE, mov_l(FREE, odd - 1)), odd - 1, b"\x20")
    with pytest.raises(PatchError, match=rf"literal at 0x{odd - 1:X}"):
        loads_odd.patch(odd, b"\x00")


def test_data_patches_do_not_read_their_own_halfwords_as_instructions() -> None:
    pool = FREE + 0x40
    flash = raw_patch(BASE, pool, (0x20000000).to_bytes(4, "big"))
    load = mov_l(FREE, pool)
    with pytest.raises(PatchError, match=rf"literal at 0x{pool:X}"):
        flash.patch(FREE, load)
    assert flash.patch(FREE, load, code=False).read(FREE, 2) == load
    at = DRIVER - 0x80
    word = branch(0xA000, at, DRIVER, 12).to_bytes(2, "big")
    with pytest.raises(PatchError, match="branches to"):
        BASE.patch(at, word)
    assert BASE.patch(at, word, code=False).read(at, 2) == word
    assert BASE.patch(at + 1, word, code=False).read(at + 1, 2) == word  # odd start


def test_data_patches_keep_the_word_check_and_the_check_of_existing_loads() -> None:
    with pytest.raises(PatchError, match=rf"^the word at 0x{FREE:X} points to 0x{DRIVER:08X}"):
        BASE.patch(FREE, DRIVER.to_bytes(4, "big"), code=False)
    pool = FREE + 0x400
    loaded = BASE.patch(FREE, mov_l(FREE, pool))
    with pytest.raises(PatchError, match=rf"^the literal at 0x{pool:X} points to 0x20000000"):
        loaded.patch(pool, b"\x20", code=False)
    loaded_late = BASE.patch(pool - 2, mov_l(pool - 2, pool))  # the nearest load before it
    with pytest.raises(PatchError, match="literal at"):
        loaded_late.patch(pool, b"\x20", code=False)
    # The halfword just before the data is still code: its load of a data word is checked.
    pool = FREE + 8
    edge = BASE.patch(FREE + 6, mov_l(FREE + 6, pool))
    with pytest.raises(PatchError, match=rf"^the literal at 0x{pool:X}"):
        edge.patch(FREE + 8, (0x20000000).to_bytes(4, "big"), code=False)
